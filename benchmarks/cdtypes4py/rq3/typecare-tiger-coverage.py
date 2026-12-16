"""Run TypeCare on the verified CrossDomain TIGER coverage exports."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import pickle
from runpy import run_path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import tokenize
from unittest.mock import patch
from uuid import uuid4


STAGE = Path(__file__).resolve().parent
TYPECARE = STAGE.parents[2]
DATA = Path(os.environ.get("TYPECARE_RQ3_DATA", TYPECARE / "data/cdtypes")).resolve()
HISTORICAL_RUNTIME = DATA / "tools/tiger-runtime"
OUTPUT = DATA / "runs/typecare-tiger-coverage-500"
SOURCE_RUN = DATA / "tiger-coverage-500"
DOMAINS = ("web", "scientific")
TOP_K = (1, 3, 5)
PYRIGHT_TIMEOUT = 120
UNSCORABLE_REFERENCE = "__TypeCareUnscorableReference__"

sys.path[:0] = [str(STAGE), str(STAGE.parent), str(TYPECARE)]
from analysis.naive_static_analysis import ProjectUsageInfos, analyze_code
from analysis.run import count_annotations
from extract_targets import load_json, manifest_hash, project_path, source_files, verify_project, write_json
from prepare import records_from_baseline
from pre_analysis.run import TigerPreAnalysis
from run import rerank as refinement
from run.run_static_analysis import OverrideAnnotationTransformer
from shared_data import find_function_body
from typet5.type_check import parse_type_str
from utils import remove_prefix_filename, remove_suffix_filename
import libcst as cst


def records_for_coverage():
    history = run_path(str(STAGE / "tiger-reach-500.py"))
    pools, _ = history["known_repos"]()
    coverage = load_json(SOURCE_RUN / "coverage-report.json")
    if coverage["status"] != "complete" or coverage["covered"] != dict.fromkeys(DOMAINS, 500):
        raise ValueError("The TIGER input must cover 500 repositories per domain")
    expected = {domain: set(coverage["repositories"][domain]) for domain in DOMAINS}
    runs = [(HISTORICAL_RUNTIME / "tiger-smoke", HISTORICAL_RUNTIME / "tiger-smoke-targets.json")]
    runs.extend((DATA / run, DATA / manifest) for run, manifest in history["HISTORY"])
    runs.extend((path.with_suffix(""), path) for path in sorted(SOURCE_RUN.glob("round-*.json")))
    by_slot = {}
    for run, path in runs:
        report = load_json(run / "run_report.json")
        if (report["model"] != "tiger" or report["status"] not in {"complete", "incomplete"}
                or report["manifest_sha256"] != manifest_hash(path)):
            raise ValueError(f"Unverified TIGER run: {run}")
        manifest = load_json(path)
        projects = {project["id"]: project for project in manifest["projects"]}
        targets = {}
        for target in manifest["targets"]:
            project = projects[target["project"]]
            key = project["domain"], project["repo"].casefold(), target["file"], target["target"]
            targets[key] = project, target["labels"]
        for domain, stats in report["domains"].items():
            count = stats.get("records_with_candidates", 0)
            folder = run / domain / "prediction/Tiger"
            filename = "transformed_result.json" if count == stats["expected_records"] else "partial_result.json"
            rows = load_json(folder / filename) if count else []
            if len(rows) != count:
                raise ValueError(f"Wrong export size: {folder}")
            for row in rows:
                name = row["repo_name"].casefold()
                if name not in expected[domain]:
                    continue
                key = domain, name, row["file_path"], row["target"]
                project, labels = targets[key]
                checkout = pools[domain][name]
                param, = row["params"]
                if (project["commit"] != checkout["commit"] or not row["predictions"]
                        or row["expects"] != [labels[param]]):
                    raise ValueError(f"Export does not match its pinned target: {key}, {param}")
                by_slot[(*key, param)] = {**row, "tiger_run": run.name}

    grouped = defaultdict(list)
    for (domain, name, *_), row in sorted(by_slot.items()):
        grouped[domain, name].append(row)
    for domain in DOMAINS:
        actual = {name for key, name in grouped if key == domain}
        if actual != expected[domain] or len(actual) != 500:
            raise ValueError(f"Missing TIGER predictions for {domain}: {sorted(expected[domain] - actual)}")
    return [{"project": pools[domain][name], "records": rows} for (domain, name), rows in grouped.items()]


@lru_cache(maxsize=1)
def classifiers(folder):
    with (folder / "many_random_forest_model.pkl").open("rb") as args:
        parameters = pickle.load(args)
    with (folder / "many_ret_random_forest_model.pkl").open("rb") as returns:
        return parameters, pickle.load(returns)


def normalize(value):
    try:
        return parse_type_str(value).normalized()
    except (SyntaxError, ValueError, TypeError):
        return None


def pyright(project, filename):
    command = ["pyright", "--outputjson", filename]
    with subprocess.Popen(command, cwd=project, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True) as process:
        try:
            stdout, stderr = process.communicate(timeout=PYRIGHT_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise
    if process.returncode not in (0, 1):
        raise RuntimeError(f"Pyright exited {process.returncode}: {stderr.decode(errors='replace')[-400:]}")
    report = json.loads(stdout)
    if not isinstance(report.get("generalDiagnostics"), list):
        raise ValueError(f"Invalid Pyright report for {filename}")
    return report


def diagnose(project, filename, suffix, code, destination):
    original = project / filename
    expected = original.with_stem(f"{original.stem}_{suffix}")
    variant = expected
    try:
        stream = variant.open("x", encoding="utf-8")
    except FileExistsError:
        variant = original.with_stem(f"{original.stem}_typecare_{uuid4().hex}_{suffix}")
        stream = variant.open("x", encoding="utf-8")
    try:
        with stream:
            stream.write(code)
        report = pyright(project, variant.relative_to(project).as_posix())
        for diagnostic in report["generalDiagnostics"]:
            diagnostic.setdefault("rule", "")
            if diagnostic.get("file") == str(variant):
                diagnostic["file"] = str(expected)
        write_json(destination, report)
        return report["generalDiagnostics"]
    finally:
        variant.unlink()


class SerialPool:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def map(self, fn, tasks):
        return [fn(task) for task in tasks]


def check_augmented(args):
    index, project, filename, diagnostics, target, params, returns, output = args
    with tokenize.open(project / filename) as source:
        module = cst.parse_module(source.read())
    annotated = cst.metadata.MetadataWrapper(module).visit(
        OverrideAnnotationTransformer(target, params, returns)
    )
    diagnose(project, filename, index, annotated.code, diagnostics / output)


def normalize_diagnostics(rows, removed=False):
    return [{**item, "file": remove_suffix_filename(remove_prefix_filename(item["file"]), is_removed=removed)}
            for item in rows]


def annotation_counts(grouped, target):
    counts = defaultdict(Counter)
    for name, groups in grouped.items():
        if name != target:
            for group in groups:
                for slot, annotation in group.items():
                    counts[slot][annotation] += 1
    return counts


@contextmanager
def preserve_backup(path):
    saved = None
    if path.exists() or path.is_symlink():
        saved = path.with_name(f".typecare-{uuid4().hex}")
        path.rename(saved)
    try:
        yield
    finally:
        if saved is not None:
            saved.rename(path)


def rerank_slot(project, row, usage, diagnostics, code, models):
    diagnostics.mkdir(parents=True, exist_ok=True)
    target, filename, params = row["target"], row["file_path"], row["params"]
    annotator = TigerPreAnalysis()
    annotator.make_annotator(code, target, params)
    before = row["predictions"]
    removed = annotator.annotate(before[0], is_removed=True)
    baseline = normalize_diagnostics(diagnose(project, filename, "removed", removed,
                                             diagnostics / "removed.json"), removed=True)
    candidates, indices, differences, skipped = [], [], [], []
    for index, candidate in enumerate(annotator.run_pre_analysis(code, before)):
        try:
            annotated = annotator.annotate(candidate)
            if annotated is None:
                raise ValueError("TypeCare could not parse the candidate annotation")
            rows = diagnose(project, filename, index, annotated, diagnostics / f"modified_{index}.json")
            normalized = [str(parse_type_str(value)) for value in before[index]]
        except (ValueError, SyntaxError, subprocess.TimeoutExpired, OSError, RuntimeError) as error:
            skipped.append({"index": index, "error": str(error)})
            continue
        indices.append(index)
        candidates.append(normalized)
        differences.append(refinement.get_diff_by_remove(normalize_diagnostics(rows), baseline))
    if not candidates:
        raise ValueError(f"No TIGER candidate could be checked by Pyright: {skipped}")

    args, returns = count_annotations(code)
    target_class, _, target_func = target.rpartition(".")
    context = usage.extract_ctx_types(project, filename, target_class, target_func)
    target_context = usage.extract_target_ctx_types(project, filename, target_class, target_func)
    expects = [value if normalize(value) is not None else UNSCORABLE_REFERENCE for value in row["expects"]]
    classifier, return_classifier = classifiers(models)

    with (preserve_backup(Path(str(project / filename) + ".bak")),
          patch.object(refinement, "Pool", SerialPool),
          patch.object(refinement, "run_static_analysis_typet5", check_augmented),
          patch.object(refinement, "get_ast_cache", lambda _p, _f, name, arguments:
                       find_function_body(code, name, arguments))):
        solutions, _ = refinement.rerank(
            project, filename, diagnostics, target, expects, indices, differences, candidates, params,
            annotation_counts(args, target), annotation_counts(returns, target), False,
            context, target_context, row["total_predictions"], classifier, return_classifier,
        )
    if not solutions:
        raise ValueError("TypeCare returned no ranking")
    return {**row, "before": before, "after": [solution.pred for solution in solutions],
            "candidate_errors": skipped}


def process_repo(entry, output, dataset, models):
    info, records = entry["project"], entry["records"]
    domain, name = info["domain"], info["repo"]
    key = hashlib.sha256(info["id"].encode()).hexdigest()[:20]
    checkpoint = output / "checkpoints" / domain / f"{key}.json"
    if checkpoint.exists():
        return load_json(checkpoint)
    result = {"domain": domain, "repo": name, "commit": info["commit"], "rows": [], "failures": []}
    pool = dataset / info["source_pool"] if "source_pool" in info else dataset
    repo = project_path(pool, info)
    verify_project(repo, info["commit"])
    with TemporaryDirectory(prefix="checkout-", dir=output / "work") as temporary:
        project = Path(temporary) / "repos" / name
        shutil.copytree(repo, project, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        usage = ProjectUsageInfos()
        usage_infos = usage.project_usage_infos[project]
        for filename in source_files(repo):
            try:
                with tokenize.open(project / filename) as source:
                    usage_infos[str(project / filename)] = analyze_code(source.read())
            except (OSError, ValueError, SyntaxError, LookupError, RecursionError):
                continue
        for index, row in enumerate(records):
            try:
                source = project / row["file_path"]
                if not source.resolve().is_relative_to(project.resolve()) or source.is_symlink():
                    raise ValueError(f"Invalid target file: {source}")
                with tokenize.open(source) as handle:
                    code = handle.read()
                diagnostic_folder = output / "diagnostics" / domain / key / str(index)
                result["rows"].append(rerank_slot(project, row, usage, diagnostic_folder, code, models))
            except Exception as error:
                result["failures"].append({"file": row["file_path"], "target": row["target"],
                                           "params": row["params"], "error": f"{type(error).__name__}: {error}"})
    write_json(checkpoint, result)
    return result


def collate(results, required):
    for domain in DOMAINS:
        selected = [result for result in results if result["domain"] == domain]
        rows = [row for result in selected for row in result["rows"]]
        failures = [{"repo": result["repo"], **failure}
                    for result in selected for failure in result["failures"]]
        stats = {kind: {phase: [0] * len(TOP_K) for phase in ("before", "after")}
                 for kind in ("exact", "base")}
        scored = 0
        for row in rows:
            expected = normalize(row["expects"][0])
            if expected is None:
                continue
            scored += 1
            for phase in ("before", "after"):
                candidates = [normalize(candidate[0]) for candidate in row[phase][:max(TOP_K)]]
                for i, k in enumerate(TOP_K):
                    stats["exact"][phase][i] += any(x is not None and str(x) == str(expected) for x in candidates[:k])
                    stats["base"][phase][i] += any(x is not None and x.head == expected.head for x in candidates[:k])
        summary = {"expected_repositories": required[domain], "repositories_finished": len(selected),
                   "repositories_with_rankings": sum(bool(result["rows"]) for result in selected),
                   "slots_reranked": len(rows), "slots_failed": len(failures), "slots_scored": scored,
                   "slots_with_skipped_candidates": sum(bool(row["candidate_errors"]) for row in rows),
                   "top_k": TOP_K, "correct_counts": stats}
        yield domain, summary, rows, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Fresh TIGER candidate directory")
    parser.add_argument("--targets", type=Path, help="Frozen RQ3 manifest used for --baseline")
    parser.add_argument("--dataset", type=Path, help="Pinned source tree used for --baseline")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--models", type=Path, default=TYPECARE / "prediction/typesim_model")
    parser.add_argument("--check-inputs", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.baseline:
        if not (args.targets and args.dataset and args.output):
            parser.error("--baseline requires --targets, --dataset and --output")
        dataset = args.dataset.resolve()
        entries = records_from_baseline(args.baseline, args.targets)
    else:
        if args.targets or args.dataset:
            parser.error("--targets and --dataset require --baseline")
        dataset = DATA
        entries = records_for_coverage()
    output = args.output.resolve() if args.output else OUTPUT
    required = Counter(item["project"]["domain"] for item in entries)
    print(f"Frozen input covers {dict(required)} repositories and {sum(len(e['records']) for e in entries)} TIGER slots", flush=True)
    if args.check_inputs:
        return 0
    if args.preflight:
        with TemporaryDirectory(prefix="typecare-tiger-test-") as temporary:
            output = Path(temporary)
            (output / "work").mkdir()
            example = next((entry for entry in entries if entry["project"]["repo"] == "0hoo/snowball"), entries[0])
            result = process_repo(example, output, dataset, args.models)
            if result["failures"] or len(result["rows"]) != len(example["records"]):
                raise RuntimeError(f"TypeCare TIGER preflight failed: {result['failures']}")
            print(f"Preflight re-ranked {len(result['rows'])} slots with the released TypeCare models", flush=True)
        return 0

    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (output / "work").mkdir(exist_ok=True)
        input_file = output / "input.json"
        if input_file.exists() and load_json(input_file) != entries:
            raise ValueError("The verified TIGER inputs differ from the checkpointed run")
        if not input_file.exists():
            write_json(input_file, entries)
        report = {"status": "running", "expected_repositories": dict(required), "finished": 0,
                  "input_sha256": manifest_hash(input_file)}
        report_path = output / "run_report.json"
        write_json(report_path, report)
        results = []
        with ProcessPoolExecutor(max_workers=4) as executor:
            jobs = {executor.submit(process_repo, entry, output, dataset, args.models): entry for entry in entries}
            for task in as_completed(jobs):
                entry = jobs[task]
                project = entry["project"]
                try:
                    result = task.result()
                except Exception as error:
                    result = {"domain": project["domain"], "repo": project["repo"], "rows": [],
                              "failures": [{"file": row["file_path"], "target": row["target"],
                                            "params": row["params"], "error": f"{type(error).__name__}: {error}"}
                                           for row in entry["records"]]}
                results.append(result)
                print(f"TYPECARE {len(results)}/{len(entries)} {result['domain']}/{result['repo']} "
                      f"{len(result['rows'])} re-ranked, {len(result['failures'])} failed", flush=True)
                if len(results) % 10 == 0:
                    report["finished"] = len(results)
                    write_json(report_path, report)
        summaries = {}
        for domain, summary, rows, failures in collate(sorted(results, key=lambda x: (x["domain"], x["repo"])), required):
            write_json(output / domain / "ranked_predictions.json", rows)
            write_json(output / domain / "failures.json", failures)
            write_json(output / domain / "metrics.json", summary)
            summaries[domain] = summary
        partial = any(item["slots_failed"] or item["repositories_with_rankings"] != item["expected_repositories"]
                      for item in summaries.values())
        report.update(status="incomplete" if partial else "complete", finished=len(results), domains=summaries)
        write_json(report_path, report)
        print(f"TYPECARE {report['status']}: {report_path}", flush=True)
        return int(partial)


if __name__ == "__main__":
    raise SystemExit(main())
