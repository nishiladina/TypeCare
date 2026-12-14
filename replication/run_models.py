"""Fresh TypeGen/TypeT5 subset runs with original code and isolated Linux sources."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import copy
import csv
from datetime import datetime, timezone
from functools import partial
import json
import multiprocessing
import os
from pathlib import Path
import pickle
import re
import shutil
import sys
import time
from types import SimpleNamespace
import traceback

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from replication.run_subset import (Tee, check_environment, git, identity, read_json,
                                   score_and_audit, sha, write_json, EXPECTED_MODELS)
from replication.author_metrics import author_table

MODEL_INPUT_HASHES = {
    "TypeGen": "4d5c7c17169f4e4683322c7a9f2602009fe76a703f67efcfcdc18295b4f3ada1",
    "TypeT5": "54554aac69e25db3f18c691cdbe627da69a1466ef6f1a4525ce87e6d12ddbdec",
}
BETTER_MODELS = {
    "random_forest_model.pkl": "a65b3a996d95dc20f53fa44629ef867e992df37cc0a59bfe2c637a2dc51251c0",
    "ret_random_forest_model.pkl": "1597571d16328a395b5969d3e6e97b4a4abe526318544b5105623a688e893ab2",
}


def profile(model):
    selection = model.lower() + "-100-001"
    benchmark = "tiger-100-001" if model == "TypeGen" else selection
    prefix = Path("ManyTypes4Py/repos" if model == "TypeGen" else "BetterTypes4Py/repos/test")
    return selection, Path("/typecare-data/benchmarks") / benchmark, prefix


def load_inputs(model, limit=None):
    selection, benchmark, prefix = profile(model)
    manifest = ROOT / "replication/manifests" / selection / "targets.csv"
    receipt_folder = "source-preparation-linux" if model == "TypeGen" else "source-preparation-linux-002"
    receipt_path = ROOT / "output/replication" / selection / receipt_folder / "verification.json"
    receipt = read_json(receipt_path)
    input_path = ROOT / "prediction" / model / "transformed_result.json"
    if sha(input_path) != MODEL_INPUT_HASHES[model] or sha(manifest) != receipt["manifest_sha256"]:
        raise ValueError("Reference input or frozen manifest hash mismatch")
    with manifest.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if limit is not None:
        if not 1 <= limit <= len(rows):
            raise ValueError("Invalid smoke-test limit")
        rows = rows[:limit]
    items = read_json(input_path)
    sources = {x["target_id"]: x for x in receipt["targets"]}
    selected = []
    for row in rows:
        item = items[int(row["original_index"])]
        params = json.loads(row["parameters_json"])
        if identity(item) != (row["repo_name"], row["file_path"], row["target"], tuple(params)):
            raise ValueError("Target identity mismatch")
        key = json.dumps(identity(item), ensure_ascii=False, separators=(",", ":"))
        import hashlib
        if hashlib.sha256(key.encode()).hexdigest() != row["target_id"]:
            raise ValueError("Target hash mismatch")
        record = sources[row["target_id"]]
        member = Path(record["archive_member"])
        if member.is_absolute() or ".." in member.parts or member.parts[:len(prefix.parts)] != prefix.parts:
            raise ValueError("Unsafe source receipt path")
        path = benchmark / member
        if not path.is_file() or sha(path) != record["source_sha256"]:
            raise ValueError(f"Prepared source missing or changed: {member}")
        if len(item["expects"]) != len(params) or any(len(p) != len(params) for p in item["predictions"]):
            raise ValueError("Inconsistent candidate/reference slots")
        resolved = record.get("resolved_file_path", row["file_path"])
        if resolved not in (row["file_path"], "src/" + row["file_path"]):
            if not (model == "TypeT5" and row["repo_name"] == "linw1995__data_extractor"
                    and row["file_path"] == "data_extractor/contrib/mypy.py"
                    and resolved == "data_extractor/contrib/mypy/__init__.py"
                    and record["source_sha256"] == "8c53df123b42b5463e78b82ffb8ed9b66143bf8aceda0bd629e34ea2581e8052"):
                raise ValueError("Source mapping is not the approved data adjustment")
            item = copy.deepcopy(item)
            item["_original_file_path"] = item["file_path"]
            item["file_path"] = resolved
        selected.append(item)
    if len({identity(x) for x in selected}) != len(selected):
        raise ValueError("Execution path mapping collapsed distinct selected records")
    weights = EXPECTED_MODELS if model == "TypeGen" else BETTER_MODELS
    if any(sha(ROOT / "prediction/typesim_model" / name) != digest for name, digest in weights.items()):
        raise ValueError("Original similarity model hash mismatch")
    code = sorted(p for folder in ("analysis", "pre_analysis", "evaluation", "run")
                  for p in (ROOT / folder).glob("*.py")) + sorted(ROOT.glob("*.py"))
    code += [Path(__file__), ROOT / "replication/run_subset.py", ROOT / "replication/author_metrics.py"]
    signature = {"model": model, "selection": selection, "target_ids": [r["target_id"] for r in rows],
                 "input_sha256": sha(input_path), "manifest_sha256": sha(manifest),
                 "source_receipt_sha256": sha(receipt_path), "model_hashes": weights,
                 "code_hashes": {p.relative_to(ROOT).as_posix(): sha(p) for p in code}}
    return rows, selected, signature


def diagnostic_path(model, item):
    _, _, prefix = profile(model)
    relative = item["file_path"]
    if not (prefix / item["repo_name"] / relative).is_file():
        relative = "src/" + relative
    folder = (item["repo_name"] + "_" + relative)[:-3].replace("/", "_")
    path = Path("data") / model / folder / item["target"].replace(".", "_")
    return path / item["params"][0] if model == "TypeGen" else path


def check_saved_diagnostics(model, selected, preprocessor=None):
    skipped = []
    for item in selected:
        path = diagnostic_path(model, item)
        for name in ["removed.json"] + [f"modified_{i}.json" for i in range(len(item["predictions"]))]:
            if not (path / name).exists() and name != "removed.json" and preprocessor is not None:
                _, _, prefix = profile(model)
                source = prefix / item["repo_name"] / item["file_path"]
                if not source.is_file():
                    source = prefix / item["repo_name"] / "src" / item["file_path"]
                code = source.read_text()
                candidates = preprocessor.run_pre_analysis(code, copy.deepcopy(item["predictions"]))
                preprocessor.make_annotator(code, item["target"], item["params"])
                index = int(name.removeprefix("modified_").removesuffix(".json"))
                if preprocessor.annotate(candidates[index]) is None:
                    skipped.append({"target": list(identity(item)), "candidate_index": index,
                                    "prediction": item["predictions"][index],
                                    "reason": "Original annotator returned None; no diagnostics generated"})
                    continue
            if not isinstance(read_json(path / name).get("generalDiagnostics"), list):
                raise ValueError(f"Invalid saved diagnostics: {path / name}")
        read_json(path / "info.json")
    return skipped


def prepare_empty_typegen(preprocessor, item):
    """Keep zero-candidate targets in the denominator; no synthetic predictions."""
    _, _, prefix = profile("TypeGen")
    project = prefix / item["repo_name"]
    relative = Path(item["file_path"])
    if not (project / relative).is_file():
        relative = Path("src") / relative
    path = diagnostic_path("TypeGen", item)
    path.mkdir(parents=True, exist_ok=False)
    preprocessor.make_annotator((project / relative).read_text(), item["target"], item["params"])
    write_json(path / "info.json", {"correct": [], "incorrect": []})
    write_json(path / "file_info.json", {"file_path": str(project / relative),
                                        "sig_name": item["target"], "var_name": item["params"]})
    preprocessor.process_single((None, [], project, project / relative, relative, item["params"], path))


def audit_model(analysis, selected, parse_type):
    canonical = []
    for item in selected:
        active = [i for i, expect in enumerate(item["expects"]) if expect is not None]
        item = copy.deepcopy(item)
        item["params"] = [item["params"][i] for i in active]
        item["expects"] = [item["expects"][i] for i in active]
        item["predictions"] = [[p[i] for i in active] for p in item["predictions"]]
        canonical.append(item)
    problems = analysis.problem_list.get_problem_list()
    if [identity(vars(p)) for p in problems] != [identity(x) for x in canonical]:
        raise ValueError("Analysis omitted, reordered or changed selected records")
    nonempty_items, nonempty_problems, empty_results = [], [], []
    for problem, item in zip(problems, canonical):
        if not item["predictions"]:
            if problem.before_solutions or problem.after_solutions:
                raise ValueError("Unexpected predictions for an empty-candidate target")
            empty_results.append({"repo_name": item["repo_name"], "file_path": item["file_path"],
                                  "target": item["target"], "params": item["params"],
                                  "reference": item["expects"], "before": [], "after": [],
                                  "status": "no_supplied_candidates; counted_as_miss"})
        else:
            nonempty_items.append(item)
            nonempty_problems.append(problem)
    proxy = SimpleNamespace(problem_list=SimpleNamespace(get_problem_list=lambda: nonempty_problems))
    labels, counts, issues, results = score_and_audit(proxy, nonempty_items, parse_type)
    lookup = {identity(x): x for x in results + empty_results}
    return counts, issues, [lookup[identity(x)] for x in canonical]


def model_table(analysis, model):
    if model == "TypeGen":
        rows, raw = author_table(analysis)
        rows[0]["Model"] = model
        return rows, raw
    raw = analysis.return_arg_ret_top_k()
    labels = [f"{kind} T{k}" for kind in ("Exact", "Base") for k in (1, 3, 5)]
    rows = []
    for name, field in ((model, 1), ("+ TypeCare", 3), ("Relative improvement (%)", 5)):
        values = [raw[kind]["Total"][field][k - 1] for kind in ("Exact", "Base") for k in (1, 3, 5)]
        rows.append({"Model": name, **dict(zip(labels, values))})
    return rows, raw


def route_diagnostics(model, selected):
    """Meet original hardcoded reader paths using only private folder aliases."""
    aliases = []
    pairs = []
    if model == "TypeGen":
        pairs.append((Path("data/Tiger"), Path("data/TypeGen")))
    else:
        _, _, prefix = profile(model)
        for item in selected:
            if (prefix / item["repo_name"] / item["file_path"]).is_file():
                continue
            real = diagnostic_path(model, item)
            alias = real.parent / item["target"]
            if alias != real:
                pairs.append((alias, real))
    for alias, real in pairs:
        if not real.is_dir():
            raise FileNotFoundError(f"Fresh diagnostic folder missing: {real}")
        if not alias.exists():
            alias.symlink_to(real.name, target_is_directory=True)
        if alias.resolve() != real.resolve():
            raise ValueError("Diagnostic alias differs from private expected folder")
        aliases.append({"alias": str(alias), "target": str(real), "reason": "Original reader path compatibility"})
    return aliases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=("TypeGen", "TypeT5"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,70}", args.run_id) or args.workers != 1:
        parser.error("Use a unique simple run ID and one worker")
    if not Path("/typecare-data").is_mount():
        raise RuntimeError("Run inside the configured Linux storage container")
    rows, selected, signature = load_inputs(args.model, args.limit)
    versions = check_environment()
    signature["workers"] = args.workers
    signature["versions"] = versions
    output = ROOT / "output/replication" / args.run_id / args.model
    workspace = Path("/typecare-data/runs") / args.run_id / args.model / "workspace"
    if args.check:
        print(json.dumps({"records_validated": len(selected), "labeled_type_slots": sum(
            sum(x is not None for x in item["expects"]) for item in selected),
            "zero_candidate_records": sum(not x["predictions"] for x in selected),
            "output": str(output), "workspace": str(workspace), "versions": versions,
            "existing_output": output.exists(), "existing_workspace": workspace.exists()}, indent=2))
        return
    metadata = output / "run_info.json"
    if output.exists() or workspace.parent.exists():
        if not args.resume:
            raise FileExistsError("Existing run refused; use a new ID or validated --resume")
        state = read_json(metadata)
        if state["signature"] != signature:
            raise ValueError("Resume inputs/code/settings differ")
        if state["status"].startswith("completed"):
            print(f"Already completed: {output}")
            return
        if state["status"] != "preprocessed":
            raise ValueError("No safe preprocessing boundary to resume")
    else:
        output.mkdir(parents=True, exist_ok=False)
        workspace.mkdir(parents=True, exist_ok=False)
        state = {"status": "preparing", "signature": signature, "created_utc": datetime.now(timezone.utc).isoformat(),
                 "git_commit": git("rev-parse", "HEAD"), "git_status": git("status", "--short"),
                 "command": sys.argv, "python": sys.version}
        write_json(metadata, state)
        _, benchmark, prefix = profile(args.model)
        for repo in sorted({x["repo_name"] for x in selected}):
            destination = workspace / prefix / repo
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(benchmark / prefix / repo, destination)
        write_json(output / "selected_inputs.json", selected)
        (workspace / "prediction" / args.model).mkdir(parents=True)
        write_json(workspace / "prediction" / args.model / "transformed_result.json", selected)
    with (output / "run.log").open("a", encoding="utf-8") as log:
        with redirect_stdout(Tee(sys.stdout, log)), redirect_stderr(Tee(sys.stderr, log)):
            started = time.monotonic()
            try:
                os.chdir(workspace)
                import config
                config.ours = workspace
                config.DATA_PATH = workspace / "data"
                config.PRED_PATH = workspace / "prediction"
                config.OUTPUT_PATH = output
                setattr(config, args.model.upper() + "_TRANSFORM_PATH", workspace / "prediction" / args.model / "transformed_result.json")
                config.MODEL_PATH = ROOT / "prediction/typesim_model"
                from pre_analysis import run as preprocessing
                from run import rerank as refinement
                from analysis.run import TypeGenAnalysis, TypeT5Analysis
                from typet5.type_check import parse_type_str
                preprocessing.Pool = partial(multiprocessing.Pool, processes=1)
                refinement.Pool = partial(multiprocessing.Pool, processes=1)
                preprocessor = preprocessing.TypeGenPreAnalysis() if args.model == "TypeGen" else preprocessing.TypeT5PreAnalysis()
                if state["status"] != "preprocessed":
                    state["status"] = "preprocessing"
                    write_json(metadata, state)
                    private_input = workspace / "prediction" / args.model / "transformed_result.json"
                    try:
                        # The original loop cannot process an empty candidate list.
                        # Handle its removed-annotation baseline with the same original
                        # annotator/checker, retaining zero predictions and full denominator.
                        write_json(private_input, [x for x in selected if x["predictions"]])
                        preprocessor.run()
                        for item in selected:
                            if not item["predictions"]:
                                if args.model != "TypeGen":
                                    raise ValueError("Unexpected empty TypeT5 candidates")
                                prepare_empty_typegen(preprocessor, item)
                    finally:
                        write_json(private_input, selected)
                    skips = check_saved_diagnostics(args.model, selected, preprocessor)
                    write_json(output / "annotation_skips.json", skips)
                    state["status"] = "preprocessed"
                    write_json(metadata, state)
                else:
                    check_saved_diagnostics(args.model, selected, preprocessor)
                write_json(output / "diagnostic_aliases.json", route_diagnostics(args.model, selected))
                state["status"] = "refining"
                write_json(metadata, state)
                analysis = TypeGenAnalysis() if args.model == "TypeGen" else TypeT5Analysis()
                analysis.get_after_solutions()
                with (output / "result.pkl").open("xb") as stream:
                    pickle.dump(analysis, stream)
                counts, issues, targets = audit_model(analysis, selected, parse_type_str)
                for row, item, target in zip(rows, selected, targets):
                    target["target_id"] = row["target_id"]
                    target["original_file_path"] = item.get("_original_file_path", item["file_path"])
                write_json(output / "target_results.json", targets)
                write_json(output / "scoring_audit.json", {"passed": not issues, "issues": issues})
                table, raw = model_table(analysis, args.model)
                write_json(output / "author_evaluation.json", {"model": args.model, "original_evaluator_returns": raw,
                    "method": "Original return_arg_ret_top_k Total fields" if args.model == "TypeT5" else "Original return_top_k and return_base_top_k",
                    "audit_issue_count": len(issues), "independent_audit_passed": not issues,
                    "audit_scope": "Whole-record normalized correctness flags; generated-type string crosscheck only for single-slot records",
                    "limitation": "Authors implementation unchanged; report audit findings; subset differs from full-paper population"})
                with (output / "metrics.csv").open("x", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(table[0]))
                    writer.writeheader()
                    writer.writerows(table)
                load_inputs(args.model, args.limit)
                state.update(status="completed_with_audit_findings" if issues else "completed",
                             records=len(selected), labeled_type_slots=sum(sum(e is not None for e in x["expects"]) for x in selected),
                             zero_candidate_records=sum(not x["predictions"] for x in selected),
                             audit_issue_count=len(issues), independent_function_counts=counts,
                             elapsed_seconds=round(time.monotonic() - started, 2))
                write_json(metadata, state)
                print(json.dumps(table, indent=2), flush=True)
                print(f"Saved: {output / 'metrics.csv'}", flush=True)
            except Exception as exc:
                state.update(status="failed", error=f"{type(exc).__name__}: {exc}", elapsed_seconds=round(time.monotonic()-started,2))
                write_json(metadata, state)
                traceback.print_exc()
                raise


if __name__ == "__main__":
    main()
