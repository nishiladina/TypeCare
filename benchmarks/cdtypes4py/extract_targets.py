"""Select engine-compatible CrossDomainTypes4Py functions from downloaded commits."""

import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tokenize

if __package__:
    from .download_crossdomaintypes4py import SPECS, read_spec
else:
    from download_crossdomaintypes4py import SPECS, read_spec


ROOT = Path(__file__).resolve().parents[2]
RETURN = "__RET__"
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, encoding="utf-8",
    ).stdout


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def manifest_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project_path(dataset, project):
    path = dataset / project["domain"] / "repos"
    parts = project["repo"].split("/")
    if project["domain"] not in SPECS or len(parts) != 2 or any(
        not p or p in (".", "..") or Path(p).name != p or ":" in p or "\\" in p for p in parts
    ):
        raise ValueError(f"Invalid project identity: {project}")
    repo = path.joinpath(*parts)
    if not repo.is_dir() or not repo.resolve().is_relative_to(path.resolve()):
        raise ValueError(f"Missing or invalid Git checkout: {repo}")
    return repo


def verify_project(repo, commit):
    if git(repo, "rev-parse", "HEAD").strip() != commit:
        raise ValueError(f"{repo} is not at recorded commit {commit}")
    if git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError(f"{repo} has modified tracked files")


def source_files(repo):
    for name in sorted(set(git(repo, "ls-files", "-z", "--", "*.py").split("\0")) - {""}):
        path = repo / name
        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(repo.resolve()):
            yield name


def read_tree(path):
    with tokenize.open(path) as source:
        return ast.parse(source.read(), filename=str(path))


def direct_functions(tree):
    for node in tree.body:
        if isinstance(node, FUNCTIONS):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, FUNCTIONS):
                    yield f"{node.name}.{method.name}", method


def label_text(annotation):
    value = annotation.value if isinstance(annotation, ast.Constant) else None
    if isinstance(value, str):
        return ast.unparse(ast.parse(value.strip(), mode="eval").body)
    return ast.unparse(annotation)


def collect_file(tree, counts):
    # The current TypeCare annotators can be ambiguous around overloads,
    # nested functions, and top-level functions sharing a method's name.
    functions = list(direct_functions(tree))
    by_target = Counter(target for target, _ in functions)
    by_name = Counter(node.name for node in ast.walk(tree) if isinstance(node, FUNCTIONS))
    classes = Counter(node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
    method_names = {
        cls.name: Counter(node.name for node in ast.walk(cls) if isinstance(node, FUNCTIONS))
        for cls in tree.body if isinstance(cls, ast.ClassDef)
    }
    for target, node in functions:
        class_name, is_method, _ = target.partition(".")
        if by_target[target] != 1 or (
            not is_method and by_name[node.name] != 1
        ) or (is_method and (
            classes[class_name] != 1 or class_name == "global"
            or method_names[class_name][node.name] != 1
        )):
            counts["ambiguous_function"] += 1
            continue

        regular = [arg for arg in node.args.args if arg.arg not in {"self", "cls"}]
        # LibCST's TypeT5 annotator in TypeCare rewrites only regular parameters.
        # Skip other labeled slots so the three models can share the same targets.
        other = [*node.args.posonlyargs, *node.args.kwonlyargs, node.args.vararg, node.args.kwarg]
        if any(arg and arg.annotation for arg in other):
            counts["unsupported_parameter_kind"] += 1
            continue
        annotated = [(arg.arg, arg.annotation) for arg in regular if arg.annotation is not None]
        if node.returns is not None:
            annotated.append((RETURN, node.returns))
        if not annotated:
            continue
        try:
            labels = {name: label_text(annotation) for name, annotation in annotated}
        except (SyntaxError, ValueError):
            counts["unparseable_annotation"] += 1
            continue
        yield target, node.lineno, labels


def extract(args):
    randomizer = random.Random(args.seed)
    spec = {domain: {name.casefold(): (name, commit) for name, _, commit in read_spec(path)}
            for domain, path in SPECS.items()}
    domains = list(SPECS) if args.domain == "all" else [args.domain]
    shared = spec["web"].keys() & spec["scientific"].keys()
    exclusions = set()
    for path in args.exclude_repos:
        exclusions.update(
            line.strip().casefold() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )

    projects = []
    targets = []
    problems = []
    counts = Counter()
    domain_counts = {}
    for domain in domains:
        pool = []
        report = args.dataset / domain / "download_report.json"
        for entry in load_json(report):
            if entry["status"] not in {"downloaded", "skipped"}:
                counts[f"{domain}_download_failed"] += 1
                continue
            key = entry["repo_name"].casefold()
            if key not in spec[domain] or spec[domain][key][1] != entry["commit"]:
                raise ValueError(f"Download report disagrees with the {domain} manifest: {key}")
            if key in exclusions or (args.disjoint_domains and key in shared):
                counts[f"{domain}_excluded_repositories"] += 1
                continue
            pool.append(spec[domain][key])
        pool = sorted(set(pool))
        domain_projects = 0
        # Reservoir sampling keeps the memory bound independent of corpus size.
        selected = []
        eligible = 0
        for name, commit in pool:
            project = {"id": f"{domain}/{name}", "repo": name, "domain": domain, "commit": commit}
            repo = project_path(args.dataset, project)
            verify_project(repo, commit)
            domain_projects += 1
            for file in source_files(repo):
                try:
                    tree = read_tree(repo / file)
                except (OSError, LookupError, SyntaxError, UnicodeError, ValueError) as error:
                    problems.append({"project": project["id"], "file": file, "error": str(error)})
                    continue
                for target, line, labels in collect_file(tree, counts):
                    eligible += 1
                    item = {"id": f"{project['id']}:{file}:{target}", "project": project["id"],
                            "file": file, "target": target, "line": line, "labels": labels}
                    if len(selected) < args.functions_per_domain:
                        selected.append(item)
                    else:
                        index = randomizer.randrange(eligible)
                        if index < args.functions_per_domain:
                            selected[index] = item
            projects.append(project)
        if len(selected) < args.functions_per_domain:
            raise ValueError(
                f"{domain}: selected {len(selected)} eligible functions, requested "
                f"{args.functions_per_domain}. Download more projects, relax exclusions, "
                "or lower --functions-per-domain."
            )
        domain_counts[domain] = {"repositories_scanned": domain_projects, "eligible_functions": eligible,
                                 "selected_functions": len(selected),
                                 "selected_slots": sum(len(item["labels"]) for item in selected)}
        targets.extend(sorted(selected, key=lambda item: item["id"]))
    used = {item["project"] for item in targets}
    return {
        "version": 1, "seed": args.seed, "disjoint_domains": args.disjoint_domains,
        "exclusion_files": {str(path): manifest_hash(path) for path in args.exclude_repos},
        "domain_counts": domain_counts, "skips": dict(counts), "file_errors": problems,
        "projects": [project for project in projects if project["id"] in used], "targets": targets,
    }


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "CrossDomainTypes4Py")
    parser.add_argument("--domain", choices=["all", *SPECS], default="all")
    parser.add_argument("--functions-per-domain", type=positive, default=10)
    parser.add_argument("--seed", type=int, default=520)
    parser.add_argument("--disjoint-domains", action="store_true")
    parser.add_argument("--exclude-repos", type=Path, action="append", default=[],
                        help="Text file containing one owner/repository per line")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Selection already exists: {args.output}")
    try:
        manifest = extract(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    write_json(args.output, manifest)
    print(json.dumps(manifest["domain_counts"], indent=2))


if __name__ == "__main__":
    main()
