"""Run a baseline on a frozen selection and export TypeCare prediction JSON."""

import argparse
import ast
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import traceback
import typing

from extract_targets import (
    RETURN, ROOT, SPECS, positive, project_path,
    verify_project, write_json,
)


def type_text(value):
    text = value.strip().removesuffix(".").strip()
    if text == "NoneType":
        text = "None"
    if text == "TYPE" or text.casefold() in {"", "unknown", "n/a"}:
        return None
    try:
        node = ast.parse(text, mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.BinOp, ast.Constant)):
        return None
    if isinstance(node, ast.BinOp) and not isinstance(node.op, ast.BitOr):
        return None
    if isinstance(node, ast.Constant) and not (node.value is None or isinstance(node.value, str)):
        return None
    return ast.unparse(node)


def category(expected):
    node = ast.parse(expected, mode="eval").body
    generic = isinstance(node, (ast.Subscript, ast.BinOp))
    head = ast.unparse(node.value if isinstance(node, ast.Subscript) else node).split(".")[-1]
    known = set(typing.__all__) | {
        "bool", "bytes", "bytearray", "complex", "dict", "float", "frozenset", "int", "list",
        "memoryview", "None", "object", "range", "set", "slice", "str", "tuple", "type",
    }
    return ("builtins" if head in known or isinstance(node, ast.BinOp) else "user-defined"), generic


def prediction_record(project, target, predictions, slot=None):
    labels = target["labels"]
    params = [slot] if slot is not None else [*[key for key in labels if key != RETURN], RETURN]
    expects = [labels.get(key) for key in params]
    record = {"repo_name": project["repo"], "file_path": target["file"], "target": target["target"],
              "params": params, "expects": expects, "predictions": predictions,
              "total_predictions": None}
    if slot is not None:
        record["cat"], record["generic"] = category(expects[0])
    return record


def validate_rows(rows, width, optional_indices, required=None):
    if not rows or len(rows) > 10 or (required is not None and len(rows) != required):
        raise ValueError(f"Expected {required or 'one to ten'} ranked candidates, got {len(rows)}")
    checked = []
    for row in rows:
        if len(row) != width:
            raise ValueError(f"Expected a candidate with {width} slots, got {len(row)}")
        vector = []
        for index, value in enumerate(row):
            if index in optional_indices and value is None:
                vector.append(None)
            elif index not in optional_indices and isinstance(value, str) and (parsed := type_text(value)):
                vector.append(parsed)
            else:
                raise ValueError(f"Invalid candidate vector: {row!r}")
        checked.append(vector)
    return checked


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "CrossDomainTypes4Py")
    parser.add_argument("--targets", type=Path, required=True, help="Manifest from extract_targets.py")
    parser.add_argument("--output", type=Path, required=True, help="Run directory for checkpoints and exports")
    parser.add_argument("--domain", choices=["all", *SPECS], default="all")
    parser.add_argument("--batch-size", type=positive, metavar="PROJECTS",
                        help="Process at most this many repositories in this invocation")
    parser.add_argument("--resume", action="store_true", help="Continue an existing run in --output")
    parser.add_argument("--retry-failed", action="store_true",
                        help="With --resume, retry previously saved projects with failures")
    models = parser.add_subparsers(dest="model", required=True)
    typet5 = models.add_parser("typet5", help="Rank joint signatures with pretrained TypeT5")
    typet5.add_argument("--checkpoint", default="MrVPlusOne/TypeT5-v7", help="Hub ID or local path")
    typet5.add_argument("--device", default="auto")
    typet5.add_argument("--workers", type=positive, default=1)
    typet5.add_argument("--context", choices=("project", "target-file"), default="project",
                        help="Use full-project double traversal or a target-file smoke test")
    tiger = models.add_parser("tiger", help="Generate and rank candidates with pretrained TIGER")
    tiger.add_argument("--upstream", type=Path, required=True, help="TIGER source checkout")
    tiger.add_argument("--generation-checkpoint", type=Path, required=True)
    tiger.add_argument("--similarity-checkpoint", type=Path, required=True)
    tiger.add_argument("--base-model", help="Local or Hub CodeT5 model used to initialize TIGER")
    tiger.add_argument("--device", default="auto")
    tiger.add_argument("--target-progress", action="store_true", help="Print one JSON event per finished function")
    typegen = models.add_parser("typegen", help="Run TypeGen prompts through the OpenAI API")
    typegen.add_argument("--upstream", type=Path, required=True, help="TypeGen source checkout")
    typegen.add_argument("--training-dir", type=Path, required=True)
    typegen.add_argument("--chat-model", required=True, help="Chat Completions model ID")
    typegen.add_argument("--samples", type=positive, default=50)
    for model in (typet5, tiger, typegen):
        model.add_argument("--model-version", help="Checkpoint revision or model version for the receipt")
    return parser.parse_args()


def run_settings(args):
    controls = {"batch_size", "resume", "retry_failed", "output", "targets", "target_progress"}
    return {
        key: str(value.resolve()) if isinstance(value, Path) else value
        for key, value in vars(args).items()
        if key not in controls and (key != "base_model" or value is not None)
    }


@contextmanager
def lock_run(output):
    # A separate SQLite lock stays held while result transactions commit.
    # The OS releases it even if the inference process is killed.
    with closing(sqlite3.connect(output / ".run-lock.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if "locked" in str(error).lower():
                raise ValueError(f"Another process is using {output}") from error
            raise
        yield


def open_checkpoints(db, metadata, resume):
    if resume:
        try:
            saved = db.execute("SELECT metadata FROM run_config").fetchone()
        except sqlite3.OperationalError as error:
            raise ValueError("This output has no initialized checkpoints. Start with a new --output.") from error
        if saved is None or json.loads(saved[0]) != metadata:
            raise ValueError("Resume requires the same manifest contents and inference options.")
        return

    with db:
        db.execute("BEGIN")
        db.execute("CREATE TABLE run_config (metadata TEXT NOT NULL)")
        db.execute(
            """CREATE TABLE projects (
               position INTEGER PRIMARY KEY, project_id TEXT UNIQUE NOT NULL,
               records TEXT NOT NULL, details TEXT NOT NULL, failures TEXT NOT NULL,
               record_count INTEGER NOT NULL
            )"""
        )
        db.execute("INSERT INTO run_config VALUES (?)", (json.dumps(metadata),))


def generate_project(args, project, targets, generate):
    try:
        repo = project_path(args.dataset, project)
        verify_project(repo, project["commit"])
        predictions, details = generate(repo, targets)
    except Exception as error:
        return [], None, [{"project": project["id"], "error": str(error),
                           "traceback": traceback.format_exc()}]
    records, failures = [], []
    for target in targets:
        slots = [None] if args.model == "typet5" else target["labels"]
        for slot in slots:
            try:
                candidates = predictions.get(target["id"], {}).get(slot)
                if candidates is None:
                    detail = details.get(target["id"], {})
                    raise ValueError(detail.get("error", "Model returned no candidates"))
                if isinstance(candidates, str):
                    raise ValueError(candidates)
                record = prediction_record(project, target, candidates, slot)
                optional = {i for i, label in enumerate(record["expects"]) if label is None}
                record["predictions"] = validate_rows(
                    candidates, len(record["params"]), optional,
                    required=10 if args.model == "typet5" else None,
                )
            except (KeyError, TypeError, ValueError) as error:
                failures.append({"target": target["id"], "slot": slot, "error": str(error)})
                continue
            records.append(record)
    return records, details, failures


def run_report(db, metadata, projects, selected, status, error=None):
    domains = defaultdict(Counter)
    for project_id, targets in selected.items():
        stats = domains[projects[project_id]["domain"]]
        stats["projects"] += 1
        stats["functions"] += len(targets)
        slots = sum(len(target["labels"]) for target in targets)
        stats["slots"] += slots
        stats["expected_records"] += len(targets) if metadata["model"] == "typet5" else slots

    failures = []
    for project_id, record_count, stored_failures in db.execute(
        "SELECT project_id, record_count, failures FROM projects ORDER BY position"
    ):
        stats = domains[projects[project_id]["domain"]]
        stats["projects_checkpointed"] += 1
        stats["records_with_candidates"] += record_count
        project_failures = json.loads(stored_failures)
        if project_failures:
            stats["projects_with_failures"] += 1
            failures.extend(project_failures)
    if error is not None:
        failures.append({"error": str(error)})
    return {**metadata, "status": status, "domains": dict(domains), "failures": failures}


def write_json_items(path, items, *, mapping=False):
    """Stream a JSON export, keeping only one project's payload in memory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write("{" if mapping else "[")
        separator = "\n"
        for item in items:
            handle.write(separator)
            if mapping:
                key, item = item
                handle.write(json.dumps(key, ensure_ascii=False) + ": ")
            json.dump(item, handle, ensure_ascii=False)
            separator = ",\n"
        handle.write("\n}\n" if mapping else "\n]\n")
    temporary.replace(path)


def export_results(db, output, projects, model_name, report):
    def domain_records(domain):
        for project_id, records in db.execute(
            "SELECT project_id, records FROM projects ORDER BY position"
        ):
            if projects[project_id]["domain"] == domain:
                yield from json.loads(records)

    for domain, stats in report["domains"].items():
        complete = stats["records_with_candidates"] == stats["expected_records"]
        directory = output / domain / "prediction" / model_name
        final = directory / "transformed_result.json"
        partial = directory / "partial_result.json"
        if not stats["records_with_candidates"]:
            final.unlink(missing_ok=True)
            partial.unlink(missing_ok=True)
            continue
        write_json_items(final if complete else partial, domain_records(domain))
        (partial if complete else final).unlink(missing_ok=True)

    raw_results = (
        (project_id, json.loads(details)) for project_id, details in db.execute(
            "SELECT project_id, details FROM projects ORDER BY position"
        ) if details != "null"
    )
    write_json_items(output / "raw_predictions.json", raw_results, mapping=True)


def run(args, build_backend):
    manifest_bytes = args.targets.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest["version"] != 1:
        raise ValueError("Unsupported target manifest version")
    projects = {project["id"]: project for project in manifest["projects"]}
    selected = defaultdict(list)
    for target in manifest["targets"]:
        project = projects[target["project"]]
        if args.domain in ("all", project["domain"]):
            selected[target["project"]].append(target)
    if not selected:
        raise ValueError(f"No targets selected for {args.domain}")

    resume = getattr(args, "resume", False)
    batch_size = getattr(args, "batch_size", None)
    retry_failed = getattr(args, "retry_failed", False)
    if retry_failed and not resume:
        raise ValueError("--retry-failed requires --resume")
    checkpoint_path = args.output / "checkpoints.sqlite3"
    if resume:
        if not checkpoint_path.is_file():
            raise ValueError(f"No resumable checkpoints found under {args.output}. Use a new --output.")
    else:
        args.output.mkdir(parents=True, exist_ok=False)

    metadata = {"checkpoint_version": 1, "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "model": args.model, "settings": run_settings(args)}
    report_path = args.output / "run_report.json"
    model_name = {"typet5": "TypeT5", "tiger": "Tiger", "typegen": "TypeGen"}[args.model]
    with lock_run(args.output), closing(sqlite3.connect(checkpoint_path)) as db:
        open_checkpoints(db, metadata, resume)
        saved = dict(db.execute("SELECT project_id, failures != '[]' FROM projects"))
        ordered = list(enumerate(selected))
        pending = [(position, project_id) for position, project_id in ordered if project_id not in saved]
        if retry_failed:
            pending.extend((position, project_id) for position, project_id in ordered
                           if saved.get(project_id))
        batch = pending[:batch_size]
        write_json(report_path, run_report(db, metadata, projects, selected, "running"))
        try:
            if batch:
                generate = build_backend(args)
                for index, (position, project_id) in enumerate(batch, 1):
                    print(f"{model_name}: project {position + 1}/{len(selected)} {project_id} "
                          f"(batch {index}/{len(batch)})", flush=True)
                    records, details, failures = generate_project(
                        args, projects[project_id], selected[project_id], generate,
                    )
                    with db:
                        db.execute(
                            "INSERT OR REPLACE INTO projects VALUES (?, ?, ?, ?, ?, ?)",
                            (position, project_id, json.dumps(records), json.dumps(details),
                             json.dumps(failures), len(records)),
                        )
                    print(f"{model_name}: saved {project_id} ({len(records)} records, "
                          f"{len(failures)} failures)", flush=True)
            paused = len(batch) < len(pending)
            report = run_report(db, metadata, projects, selected, "paused" if paused else "complete")
            if not paused:
                if report["failures"]:
                    report["status"] = "incomplete"
                export_results(db, args.output, projects, model_name, report)
            write_json(report_path, report)
        except KeyboardInterrupt:
            write_json(report_path, run_report(db, metadata, projects, selected, "interrupted"))
            print(f"{model_name}: interrupted. Resume with --resume. See {report_path}", flush=True)
            return 130
        except Exception as error:
            write_json(report_path, run_report(db, metadata, projects, selected, "failed", error))
            raise

    print(f"{model_name}: {report['status']}. See {report_path}")
    return int(report["status"] == "incomplete")


def main():
    args = parse_args()
    try:
        if args.model == "typet5":
            from infer_typet5 import build_backend
        elif args.model == "tiger":
            from infer_slots import build_tiger as build_backend
        else:
            from infer_slots import build_typegen as build_backend
        return run(args, build_backend)
    except (ImportError, OSError, RuntimeError, ValueError, sqlite3.Error,
            subprocess.CalledProcessError) as error:
        print(f"Baseline failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
