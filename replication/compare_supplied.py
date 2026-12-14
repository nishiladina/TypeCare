"""Compare a fresh subset table with author-supplied outputs on identical records.

Only loads trusted local artifact pickles and invokes original evaluator methods.
Does not regenerate predictions, alter saved runs or change target selection.
"""

import argparse
import copy
import csv
import json
from pathlib import Path
import pickle
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from replication.run_models import model_table
from replication.run_subset import identity, sha


class ArtifactUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if module == "__main__":
            from analysis import run
            if name in ("TigerAnalysis", "TypeGenAnalysis", "TypeT5Analysis"):
                return getattr(run, name)
        return super().find_class(module, name)


def artifact_key(problem):
    repo, path, target, params = identity(vars(problem))
    # Artifacts retain old absolute dataset roots or a repos/<owner>/<repo> prefix.
    prefix = "repos/" + repo + "/"
    marker = "/repos/test/" + repo + "/"
    if path.startswith(prefix):
        path = path.removeprefix(prefix)
    elif marker in path:
        path = path.split(marker, 1)[1]
    return repo, path, target, params


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=("TypeGen", "TypeT5"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-name", default="supplied_comparison.json")
    args = parser.parse_args()
    if any(x in args.run_id for x in ("/", "\\", "..")):
        parser.error("Use a simple run ID")
    output = ROOT / "output/replication" / args.run_id / args.model
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.json", args.output_name):
        parser.error("Use a simple JSON output filename")
    destination = output / args.output_name
    if destination.exists():
        raise FileExistsError("Comparison already exists; preserving it")
    supplied = ROOT / "output" / (args.model.lower() + "_result.pkl")
    with supplied.open("rb") as stream:
        analysis = ArtifactUnpickler(stream).load()
    all_problems = analysis.problem_list.get_problem_list()
    lookup = {}
    for problem in all_problems:
        key = artifact_key(problem)
        if key in lookup:
            raise ValueError("Author outputs contain duplicate identities")
        lookup[key] = problem
    selected = json.loads((output / "selected_inputs.json").read_text())
    with (output / "result.pkl").open("rb") as stream:
        fresh_analysis = ArtifactUnpickler(stream).load()
    fresh_lookup = {identity(vars(p)): p for p in fresh_analysis.problem_list.get_problem_list()}
    missing, matched, fresh_matched = [], [], []
    from typet5.type_check import parse_type_str
    for item in selected:
        active = [i for i,e in enumerate(item["expects"]) if e is not None]
        key = (item["repo_name"], item.get("_original_file_path", item["file_path"]),
               item["target"], tuple(item["params"][i] for i in active))
        variants = {key, (key[0], "src/" + key[1], key[2], key[3]),
                    (key[0], item["file_path"], key[2], key[3])}
        hits = [variant for variant in variants if variant in lookup]
        if len(hits) > 1:
            raise ValueError(f"Ambiguous source path match: {key}")
        if not hits:
            missing.append(key)
            continue
        problem = lookup[hits[0]]
        expected = [str(parse_type_str(item["expects"][i]).normalized()) for i in active]
        actual = [str(parse_type_str(x).normalized()) for x in problem.expects]
        if actual != expected:
            raise ValueError(f"Reference labels differ: {key}")
        matched.append(problem)
        execution_key = (item["repo_name"], item["file_path"], item["target"],
                         tuple(item["params"][i] for i in active))
        fresh_matched.append(fresh_lookup[execution_key])
    result = {"model": args.model, "supplied_file": str(supplied), "supplied_sha256": sha(supplied),
              "fresh_records": len(selected), "matched_records": len(matched), "missing": missing,
              "note": "Same selected records and normalized labels; supplied outputs are reference artifacts, "
                      "not evidence of the exact code/environment used for published paper numbers."}
    if matched:
        subset = copy.copy(analysis)
        subset.problem_list = copy.copy(analysis.problem_list)
        subset.problem_list.problem_list = matched
        table, raw = model_table(subset, args.model)
        fresh_subset = copy.copy(fresh_analysis)
        fresh_subset.problem_list = copy.copy(fresh_analysis.problem_list)
        fresh_subset.problem_list.problem_list = fresh_matched
        fresh_rows, fresh_raw = model_table(fresh_subset, args.model)
        fields = list(table[0])[1:]
        differences = []
        for fresh, reference in zip(fresh_rows[:2], table[:2]):
            differences.append({"Model": fresh["Model"], **{
                field: round(float(fresh[field]) - reference[field], 1) for field in fields}})
        result.update(supplied_subset_table=table, fresh_subset_table=fresh_rows,
                      comparison_labeled_types=sum(len(p.expects) for p in matched),
                      comparison_scope="Matching intersection only; unmatched records are not substituted",
                      fresh_minus_supplied_percentage_points=differences,
                      original_evaluator_returns=raw)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    summary = {k:v for k,v in result.items() if k not in ("original_evaluator_returns", "missing")}
    summary["missing_count"] = len(missing)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
