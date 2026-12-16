"""Apply the repository's TypeCare pipeline to completed CrossDomain TypeT5 exports."""

import argparse
from collections import Counter
from functools import partial
import json
import multiprocessing
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys

from extract_targets import RETURN, ROOT, SPECS, load_json, manifest_hash, positive
from extract_targets import project_path, verify_project, write_json


BENCHMARK = Path("BetterTypes4Py/repos/test")
MODELS = ("random_forest_model.pkl", "ret_random_forest_model.pkl")
TOP_K = (1, 3, 5)


def identity(row):
    return row["repo_name"], row["file_path"], row["target"]


def check_input(domain, domain_projects, targets, records):
    projects = {project["id"]: project for project in domain_projects}
    expected = {}
    for target in targets:
        if target["project"] not in projects:
            continue
        key = (projects[target["project"]]["repo"], target["file"], target["target"])
        labels = target["labels"]
        params = [*[name for name in labels if name != RETURN], RETURN]
        expected[key] = params, [labels.get(name) for name in params]
    if Counter(map(identity, records)) != Counter({key: 1 for key in expected}) or not records:
        raise ValueError(f"{domain}: predictions do not cover the frozen target set exactly")
    for row in records:
        if (row["params"], row["expects"]) != expected[identity(row)]:
            raise ValueError(f"Prediction labels do not match the manifest: {identity(row)}")
        if len(row["predictions"]) != 10:
            raise ValueError(f"Expected ten candidate signatures: {identity(row)}")


def verify_diagnostics(analysis, records):
    for row in records:
        directory = analysis.get_result_path(*identity(row))
        if directory is None:
            raise ValueError(f"Pre-analysis produced no diagnostics for {identity(row)}")
        for name in ["removed.json", *(f"modified_{i}.json" for i in range(10))]:
            report = load_json(directory / name)
            if not isinstance(report.get("generalDiagnostics"), list):
                raise ValueError(f"Invalid Pyright report: {directory / name}")


def summarize(problems, parse_type_str):
    rows = []
    counts = {match: {phase: [0] * len(TOP_K) for phase in ("before", "after")}
              for match in ("exact", "base")}
    denominator = 0

    def normalize(typ):
        try:
            return parse_type_str(str(typ)).normalized()
        except SyntaxError:
            return None

    for problem in problems:
        vectors = {phase: [[str(typ) for typ in problem.preds[i]] for i in ranking]
                   for phase, ranking in (("before", problem.before_solutions),
                                          ("after", problem.after_solutions))}
        if any(len(vec) != len(problem.expects) for phase in vectors.values() for vec in phase):
            raise ValueError(f"Invalid ranked signature width for {problem.target}")
        rows.append({"repo_name": problem.repo_name, "file_path": problem.file_path,
                     "target": problem.target, "params": problem.params,
                     "expects": [str(typ) for typ in problem.expects], **vectors})
        denominator += len(problem.expects)
        for phase, ranking in vectors.items():
            for slot, expected in enumerate(problem.expects):
                ref = parse_type_str(str(expected)).normalized()
                candidates = [normalize(vector[slot]) for vector in ranking[:max(TOP_K)]]
                for index, k in enumerate(TOP_K):
                    counts["exact"][phase][index] += any(
                        typ is not None and str(typ) == str(ref) for typ in candidates[:k]
                    )
                    counts["base"][phase][index] += any(
                        typ is not None and typ.head == ref.head for typ in candidates[:k]
                    )
    return rows, {"labeled_slots": denominator, "top_k": list(TOP_K), "correct_counts": counts}


def run_domain(args, domain, manifest):
    from analysis import run as analysis_module
    from pre_analysis import run as preprocessing
    from run import rerank as refinement
    from typet5.type_check import parse_type_str

    projects = [project for project in manifest["projects"] if project["domain"] == domain]
    predictions = args.predictions / domain / "prediction" / "TypeT5" / "transformed_result.json"
    records = load_json(predictions)
    check_input(domain, projects, manifest["targets"], records)
    output = args.output / domain
    output.mkdir(parents=True, exist_ok=False)
    status = {"status": "preparing", "targets": len(records),
              "predictions_sha256": manifest_hash(predictions),
              "pyright": subprocess.check_output(["pyright", "--version"], text=True).strip()}
    write_json(output / "run_report.json", status)
    try:
        for project in projects:
            repo = project_path(args.dataset, project)
            verify_project(repo, project["commit"])
            shutil.copytree(repo, output / BENCHMARK / project["repo"], symlinks=True,
                            ignore=shutil.ignore_patterns(".git"))
        staged_predictions = output / "prediction" / "TypeT5" / "transformed_result.json"
        staged_predictions.parent.mkdir(parents=True)
        shutil.copyfile(predictions, staged_predictions)

        analysis_module.DATA_PATH = output / "data"
        analysis_module.MODEL_PATH = args.models
        analysis_module.TYPET5_TRANSFORM_PATH = staged_predictions
        limited_pool = partial(multiprocessing.Pool, processes=args.workers)
        preprocessing.Pool = limited_pool
        refinement.Pool = limited_pool
        status["status"] = "preprocessing"
        write_json(output / "run_report.json", status)
        original = Path.cwd()
        try:
            os.chdir(output)
            print(f"{domain}: TypeCare pre-analysis on {len(records)} functions", flush=True)
            preprocessing.TypeT5PreAnalysis().run()
            analysis = analysis_module.TypeT5Analysis()
            verify_diagnostics(analysis, records)
            status["status"] = "reranking"
            write_json(output / "run_report.json", status)
            print(f"{domain}: TypeCare re-ranking", flush=True)
            analysis.get_after_solutions()
        finally:
            os.chdir(original)

        problems = analysis.problem_list.get_problem_list()
        expected = Counter(map(identity, records))
        found = Counter((p.repo_name, p.file_path, p.target) for p in problems if p.after_solutions)
        if found != expected:
            raise ValueError("TypeCare did not return rankings for every selected function")
        with (output / "typet5_result.pkl").open("wb") as handle:
            pickle.dump(analysis, handle)
        rankings, metrics = summarize(problems, parse_type_str)
        write_json(output / "ranked_predictions.json", rankings)
        write_json(output / "metrics.json", metrics)
        status["status"] = "complete"
        print(f"{domain}: {json.dumps(metrics)}", flush=True)
    except Exception as error:
        status["status"] = "failed"
        status["error"] = str(error)
        raise
    finally:
        write_json(output / "run_report.json", status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True, help="Completed baseline run directory")
    parser.add_argument("--output", type=Path, required=True, help="New directory for TypeCare results")
    parser.add_argument("--models", type=Path, default=ROOT / "prediction" / "typesim_model")
    parser.add_argument("--domain", choices=("all", *SPECS), default="all")
    parser.add_argument("--workers", type=positive, default=2)
    args = parser.parse_args()
    for name in ("dataset", "targets", "predictions", "output", "models"):
        setattr(args, name, getattr(args, name).resolve())
    baseline = load_json(args.predictions / "run_report.json")
    if baseline["model"] != "typet5" or baseline["status"] != "complete":
        parser.error("Expected a complete TypeT5 baseline run")
    if baseline["manifest_sha256"] != manifest_hash(args.targets):
        parser.error("The selected targets differ from the baseline run")
    if any(not (args.models / model).is_file() for model in MODELS):
        parser.error(f"Missing pretrained TypeCare similarity models under {args.models}")
    if shutil.which("pyright") is None:
        parser.error("Pyright is required on PATH")

    sys.path.insert(0, str(ROOT))
    manifest = load_json(args.targets)
    domains = baseline["domains"] if args.domain == "all" else [args.domain]
    failed = False
    for domain in domains:
        try:
            run_domain(args, domain, manifest)
        except Exception as error:
            print(f"{domain}: {error}", file=sys.stderr, flush=True)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
