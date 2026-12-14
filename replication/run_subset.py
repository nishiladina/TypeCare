"""Run a frozen Tiger selection using original TypeCare code in isolated directories.

Example (inside the existing container):
    python replication/run_subset.py --run-id tiger-smoke-001 --limit 1

No shared TypeCare source is edited. Paths and multiprocessing limits are bound
inside this process. Real TypeT5 normalization is mandatory. Independent scoring
blocks discrepancies; explicit author evaluation retains and discloses the audit.
"""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import csv
from datetime import datetime, timezone
from functools import partial
import hashlib
import importlib.metadata
import json
import multiprocessing
import os
from pathlib import Path
import pickle
import platform
import re
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
INPUT = ROOT / "prediction/Tiger/transformed_result.json"
SELECTIONS = ("tiger-pilot-001", "tiger-100-001")
EXPECTED_MODELS = {
    "many_random_forest_model.pkl": "2f678ef161c46618e58d174614ee4bc261619a60e0684f4fd4039cd7647f2640",
    "many_ret_random_forest_model.pkl": "cfaf8653ea1078388394d64af8d5f3da273767f25c9376497244bcc6f9b6d0c2",
}
EXPECTED_TYPET5_REVISION = "d8ff8638f4d00f03042db5780a8d4fa09a72916d"


def selection_paths(selection_id):
    if selection_id not in SELECTIONS:
        raise ValueError(f"Unknown frozen selection: {selection_id}")
    manifest = ROOT / "replication/manifests" / selection_id / "targets.csv"
    if selection_id == "tiger-100-001":
        sources = Path("/typecare-data/benchmarks/tiger-100-001/ManyTypes4Py/repos")
        receipt = ROOT / "output/replication/tiger-100-001/source-preparation-linux/verification.json"
        workspaces = Path("/typecare-data/runs")
    else:
        sources = ROOT / "data/replication/tiger-pilot-001/Tiger/benchmark/ManyTypes4Py/repos"
        receipt = ROOT / "output/replication/tiger-pilot-001/source-preparation/verification.json"
        workspaces = ROOT / "data/replication"
    return manifest, sources, receipt, workspaces


def check_environment():
    """Inspect/import prerequisites only: never invoke preprocessing or refinement."""
    expected = {"libcst": "0.4.2", "pyright": "1.1.414", "scikit-learn": "1.6.1",
                "numpy": "1.26.4", "transformers": "4.55.2"}
    versions = {name: importlib.metadata.version(name) for name in expected}
    if versions != expected:
        raise ValueError(f"Dependencies differ from pilot versions: {versions}")
    if not shutil.which("pyright"):
        raise RuntimeError("Pyright executable is missing")
    import libcst
    from typet5.type_check import parse_type_str
    revision = subprocess.run(["git", "-C", "/home/TypeT5", "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
    if revision != EXPECTED_TYPET5_REVISION:
        raise ValueError("TypeT5 source revision differs from the validated parser dependency")
    if str(parse_type_str("str").normalized()) != "str":
        raise ValueError("Real TypeT5 parser check failed")
    # Provision/check Pyright's node runtime without checking any dataset file.
    subprocess.run(["pyright", "--version"], check=True, capture_output=True, text=True)
    return versions


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def identity(item):
    return (item["repo_name"], item["file_path"], item["target"], tuple(item["params"]))


def git(*args):
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", check=False)
    return result.stdout.strip() if result.returncode == 0 else "unavailable"


def load_selection(limit=None, selection_id="tiger-pilot-001"):
    manifest, source_root, receipt_path, _ = selection_paths(selection_id)
    receipt = read_json(receipt_path)
    if sha(manifest) != receipt["manifest_sha256"]:
        raise ValueError("Frozen manifest differs from source-preparation receipt")
    expected = re.search(r"Input SHA-256: ([0-9a-f]{64})", (manifest.parent / "selection_report.md").read_text())
    if expected is None or sha(INPUT) != expected.group(1):
        raise ValueError("Supplied prediction file differs from frozen selection provenance")
    with manifest.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if limit:
        if limit > len(rows):
            raise ValueError("Limit exceeds the frozen manifest size")
        rows = rows[:limit]
    all_inputs = read_json(INPUT)
    sources = {item["target_id"]: item for item in receipt["targets"]}
    selected = []
    for row in rows:
        item = all_inputs[int(row["original_index"]) ]
        expected_key = (row["repo_name"], row["file_path"], row["target"], (row["parameter"],))
        if identity(item) != expected_key:
            raise ValueError(f"Target identity mismatch: {row['target_id']}")
        key_json = json.dumps(identity(item), ensure_ascii=False, separators=(",", ":"))
        if hashlib.sha256(key_json.encode()).hexdigest() != row["target_id"]:
            raise ValueError("Target ID hash mismatch")
        member = Path(sources[row["target_id"]]["archive_member"])
        if member.is_absolute() or ".." in member.parts or member.parts[:2] != ("ManyTypes4Py", "repos"):
            raise ValueError("Unsafe source path in receipt")
        source = source_root.parent.parent / member
        if not source.is_file() or sha(source) != sources[row["target_id"]]["source_sha256"]:
            raise ValueError(f"Prepared source missing or changed: {row['target_id']}")
        if not 1 <= len(item["predictions"]) <= 10 or any(len(p) != 1 for p in item["predictions"]):
            raise ValueError("Tiger pilot requires one to ten single-target candidates")
        if len(item["expects"]) != 1 or item["expects"][0] is None:
            raise ValueError("Initial pilot requires one reference type per target")
        selected.append(item)
    return rows, selected


def fingerprint(rows, workers, selection_id="tiger-pilot-001", evaluation="independent"):
    manifest, _, receipt, _ = selection_paths(selection_id)
    core_files = sorted(p for folder in ("analysis", "pre_analysis", "evaluation", "run")
                        for p in (ROOT / folder).glob("*.py"))
    core_files += sorted(ROOT.glob("*.py")) + [Path(__file__), ROOT / "replication/author_metrics.py"]
    models = {name: sha(ROOT / "prediction/typesim_model" / name) for name in EXPECTED_MODELS}
    if models != EXPECTED_MODELS:
        raise ValueError("Similarity model files differ from the original pilot inputs")
    return {
        "model": "Tiger", "workers": workers,
        "selection_id": selection_id, "evaluation": evaluation,
        "typet5_revision": EXPECTED_TYPET5_REVISION,
        "source_receipt_sha256": sha(receipt),
        "target_ids": [r["target_id"] for r in rows],
        "manifest_sha256": sha(manifest), "input_sha256": sha(INPUT),
        "core_and_runner_hashes": {p.relative_to(ROOT).as_posix(): sha(p) for p in core_files},
        "model_hashes": models,
    }


class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, value):
        for stream in self.streams:
            stream.write(value)
            stream.flush()
        return len(value)

    def flush(self):
        for stream in self.streams:
            stream.flush()


def check_diagnostics(selected):
    for item in selected:
        name = (item["repo_name"] + "_" + item["file_path"])[:-3].replace("/", "_")
        path = (Path("data/Tiger") / name / item["target"].replace(".", "_")
                / item["params"][0])
        for name in ["removed.json"] + [f"modified_{i}.json" for i in range(len(item["predictions"]))]:
            payload = read_json(path / name)
            if not isinstance(payload.get("generalDiagnostics"), list):
                raise ValueError(f"Invalid Pyright diagnostics: {path / name}")
        if len(read_json(path / "info.json")["correct"]) > 10:
            raise ValueError("Unexpected candidate correctness metadata")


def score_and_audit(analysis, selected, parse_type):
    problems = analysis.problem_list.get_problem_list()
    if [identity(vars(p)) for p in problems] != [identity(x) for x in selected]:
        raise ValueError("Analysis omitted, reordered or changed selected targets")
    labels = [f"{kind} T{k}" for kind in ("Exact", "Base") for k in (1, 3, 5)]
    counts = {side: dict.fromkeys(labels, 0) for side in ("before", "after")}
    issues, target_results = [], []

    def normalized(pred):
        try:
            return [parse_type(x).normalized() for x in pred] if pred else None
        except (SyntaxError, ValueError, TypeError):
            return None

    def matches(pred, expected, base=False):
        actual, reference = normalized(pred), normalized(expected)
        if actual is None or reference is None or len(actual) != len(reference):
            return False
        if base:
            return all(a.head == b.head for a, b in zip(actual, reference))
        return [str(x) for x in actual] == [str(x) for x in reference]

    for problem, item in zip(problems, selected):
        if not problem.after_solutions:
            raise ValueError(f"No refined predictions: {identity(item)}")
        before = item["predictions"][:10]
        after = [problem.preds[i] for i in problem.after_solutions]
        # Check the original correctness flags against the actual candidate strings.
        for index in set(problem.before_solutions + problem.after_solutions):
            flagged = index in problem.correct_num_list
            actual = matches(problem.preds[index], item["expects"])
            if flagged != actual:
                issues.append({"target": list(identity(item)), "candidate_index": index,
                               "prediction": problem.preds[index], "reference": item["expects"],
                               "stored_correct": flagged, "normalized_exact_match": actual})
        # The inherited augmentation loop can reuse the final candidate's string
        # for earlier candidate IDs. Check the recorded generated types as well,
        # even when all such candidates happen to be incorrect for this target.
        candidate_file = Path(problem.proj_result_path) / "candidate_types.json"
        if candidate_file.exists():
            generated = read_json(candidate_file)
            if len(generated) == 1 and len(item["params"]) == 1:
                for i, generated_type in enumerate(generated[0]):
                    index = 10 + i
                    if index in problem.after_solutions and not matches(problem.preds[index], [generated_type]):
                        issues.append({"target": list(identity(item)), "candidate_index": index,
                                       "prediction": problem.preds[index],
                                       "recorded_generated_type": generated_type,
                                       "issue": "Augmented candidate string disagrees with its generated type"})
        for side, predictions in (("before", before), ("after", after)):
            for kind in ("Exact", "Base"):
                for k in (1, 3, 5):
                    counts[side][f"{kind} T{k}"] += int(any(
                        matches(p, item["expects"], base=kind == "Base") for p in predictions[:k]))
        target_results.append({"repo_name": item["repo_name"], "file_path": item["file_path"],
                               "target": item["target"], "params": item["params"],
                               "reference": item["expects"], "before": before, "after": after})
    return labels, counts, issues, target_results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--selection", choices=SELECTIONS, default="tiger-pilot-001")
    parser.add_argument("--evaluation", choices=("independent", "author"), default="independent",
                        help="Author uses unchanged evaluator and retains audit findings as limitations")
    parser.add_argument("--limit", type=int, help="First N frozen targets for a smoke test")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--check", action="store_true", help="Read-only input validation; no dependencies needed")
    parser.add_argument("--check-environment", action="store_true", help="With --check, also validate runtime dependencies")
    parser.add_argument("--prepare-only", action="store_true", help="Copy private inputs only; works on Windows")
    parser.add_argument("--resume", action="store_true", help="Resume only a verified completed stage")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,70}", args.run_id):
        parser.error("Use a simple unique run ID with letters, digits, underscores or hyphens")
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        parser.error("Worker count and limit must be positive")
    if args.check_environment and not args.check:
        parser.error("--check-environment requires --check; it never runs an experiment")
    manifest, source_root, source_receipt, workspace_base = selection_paths(args.selection)
    if args.selection == "tiger-100-001" and not Path("/typecare-data").is_mount():
        raise RuntimeError("Use the Linux container with the persistent volume mounted at /typecare-data")
    rows, selected = load_selection(args.limit, args.selection)
    signature = fingerprint(rows, args.workers, args.selection, args.evaluation)
    output = ROOT / "output/replication" / args.run_id / "Tiger"
    data = workspace_base / args.run_id / "Tiger"
    workspace = data / "workspace"
    if args.check:
        print(json.dumps({"targets_validated": len(selected), "workers": args.workers,
                          "selection": args.selection, "evaluation": args.evaluation,
                          "source_root": str(source_root),
                          "environment": check_environment() if args.check_environment else "not checked",
                          "output": str(output), "workspace": str(workspace),
                          "existing_output": output.exists(), "existing_data": data.exists()}, indent=2))
        return
    if not args.prepare_only and platform.system() != "Linux":
        raise RuntimeError("Execute experiments inside the Linux TypeCare container; --check works on Windows")
    if not args.prepare_only and not shutil.which("pyright"):
        raise RuntimeError("Pyright is missing from this environment")
    if not args.prepare_only:
        check_environment()
    metadata = output / "run_info.json"
    if output.exists() or data.exists():
        if not args.resume:
            raise FileExistsError("Run directories already exist; choose another ID or explicitly --resume")
        state = read_json(metadata)
        if state["signature"] != signature:
            raise ValueError("Resume refused: inputs, settings, code or models differ")
        if state["status"] in ("completed", "completed_with_audit_findings"):
            print(f"Already completed: {output / 'metrics.csv'}")
            return
        if state["status"] not in ("prepared", "preprocessed"):
            raise ValueError("No safe stage boundary to resume; preserve this run and use a new ID")
    else:
        output.mkdir(parents=True, exist_ok=False)
        workspace.mkdir(parents=True, exist_ok=False)
        state = {"signature": signature, "status": "preparing", "git_commit": git("rev-parse", "HEAD"),
                 "git_status": git("status", "--short"), "created_utc": datetime.now(timezone.utc).isoformat(),
                 "preparation_command": sys.argv, "preparation_python": sys.version,
                 "scope": "Original supplied Tiger candidates; fresh TypeCare processing; no algorithm fixes"}
        write_json(metadata, state)
        # Private project copies isolate temporary annotations from prepared inputs and other runs.
        for repo in sorted({item["repo_name"] for item in selected}):
            destination = workspace / "ManyTypes4Py/repos" / repo
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source_root / repo, destination)
        prediction_path = workspace / "prediction/Tiger/transformed_result.json"
        prediction_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(prediction_path, selected)
        state["status"] = "prepared"
        write_json(metadata, state)

    if args.prepare_only:
        print(f"Private inputs prepared: {workspace}")
        return

    with (output / "run.log").open("a", encoding="utf-8") as log:
        with redirect_stdout(Tee(sys.stdout, log)), redirect_stderr(Tee(sys.stderr, log)):
            started = time.monotonic()
            try:
                state["command"] = sys.argv
                state["python"] = sys.version
                os.chdir(workspace)
                # Bind original artifact imports to this run without editing shared source files.
                import config
                config.ours = workspace
                config.DATA_PATH = workspace / "data"
                config.PRED_PATH = workspace / "prediction"
                config.OUTPUT_PATH = output
                config.TIGER_TRANSFORM_PATH = workspace / "prediction/Tiger/transformed_result.json"
                config.TIGER_OUTPUT_PATH = output / "result.pkl"
                config.MODEL_PATH = ROOT / "prediction/typesim_model"
                from pre_analysis import run as preprocessing
                from run import rerank as refinement
                from analysis.run import TigerAnalysis
                from typet5.type_check import parse_type_str
                preprocessing.Pool = partial(multiprocessing.Pool, processes=args.workers)
                refinement.Pool = partial(multiprocessing.Pool, processes=args.workers)
                state["versions"] = {}
                for name in ("libcst", "pyright", "scikit-learn", "numpy", "transformers"):
                    state["versions"][name] = importlib.metadata.version(name)
                print(f"Run {args.run_id}: {len(selected)} targets, {args.workers} worker(s)", flush=True)
                preprocessor = preprocessing.TigerPreAnalysis()
                if state["status"] != "preprocessed":
                    state["status"] = "preprocessing"
                    write_json(metadata, state)
                    preprocessor.run()
                    check_diagnostics(selected)
                    state["status"] = "preprocessed"
                    write_json(metadata, state)
                else:
                    check_diagnostics(selected)
                state["status"] = "refining"
                write_json(metadata, state)
                analysis = TigerAnalysis()
                analysis.get_after_solutions()
                with (output / "result.pkl").open("xb") as stream:
                    pickle.dump(analysis, stream)
                labels, counts, issues, targets = score_and_audit(analysis, selected, parse_type_str)
                write_json(output / "target_results.json", targets)
                write_json(output / "scoring_audit.json", {"passed": not issues, "issues": issues})
                if issues and args.evaluation != "author":
                    raise RuntimeError(f"{len(issues)} candidate correctness discrepancies; "
                                       "stopping before publishing metrics. See scoring_audit.json")
                table = []
                before = {k: round(counts["before"][k] / len(selected) * 100, 1) for k in labels}
                after = {k: round(counts["after"][k] / len(selected) * 100, 1) for k in labels}
                table.append({"Model": "Tiger", **before})
                table.append({"Model": "+ TypeCare", **after})
                table.append({"Model": "Relative improvement (%)", **{
                    k: round((after[k] - before[k]) / before[k] * 100, 1) if before[k] else "undefined"
                    for k in labels}})
                if args.evaluation == "author":
                    from replication.author_metrics import author_table
                    table, raw_metrics = author_table(analysis)
                    write_json(output / "author_evaluation.json", {
                        "method": "Unchanged return_top_k and return_base_top_k methods",
                        "target_count": len(selected), "original_evaluator_returns": raw_metrics,
                        "independent_audit_passed": not issues, "audit_issue_count": len(issues),
                        "limitation": "Original implementation behavior; disclose unresolved audit findings; "
                                      "subset percentages are not the full-paper results"})
                with (output / "metrics.csv").open("x", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=["Model", *labels])
                    writer.writeheader()
                    writer.writerows(table)
                # Confirm the prepared target files and original inputs remain unchanged.
                load_selection(args.limit, args.selection)
                state.update(status="completed_with_audit_findings" if issues else "completed",
                             evaluation=args.evaluation, target_count=len(selected),
                             independent_counts=counts, audit_issue_count=len(issues),
                             elapsed_seconds=round(time.monotonic() - started, 2))
                write_json(metadata, state)
                print(json.dumps(table, indent=2), flush=True)
                print(f"Saved: {output / 'metrics.csv'}", flush=True)
            except Exception as exc:
                state.update(status="failed", error=f"{type(exc).__name__}: {exc}",
                             elapsed_seconds=round(time.monotonic() - started, 2))
                write_json(metadata, state)
                traceback.print_exc()
                raise


if __name__ == "__main__":
    main()
