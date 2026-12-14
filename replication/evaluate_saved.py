"""Export the original evaluator's metrics from a trusted local pilot pickle.

Does not rerun inference/refinement or repair candidate strings/correctness flags.
Preserves the original run and its independent audit, writing a new subdirectory.
Run inside the existing TypeCare container from the repository root.
"""

import argparse
import csv
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import pickle
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from replication.run_subset import identity, load_selection, read_json, sha
from replication.author_metrics import author_table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,70}", args.run_id):
        parser.error("Use a simple run ID")
    source = ROOT / "output/replication" / args.run_id / "Tiger"
    destination = source / "author-evaluation"
    if destination.exists():
        raise FileExistsError(f"Evaluation already exists; preserving it: {destination}")
    state = read_json(source / "run_info.json")
    audit = read_json(source / "scoring_audit.json")
    # Reuse exactly the code and dependencies recorded for this saved run.
    for name, digest in state["signature"]["core_and_runner_hashes"].items():
        if sha(ROOT / name) != digest:
            raise ValueError(f"Code differs from saved run: {name}")
    for name, version in state["versions"].items():
        if importlib.metadata.version(name) != version:
            raise ValueError(f"Dependency differs from saved run: {name}")
    _, selected = load_selection(len(state["signature"]["target_ids"]),
                                 state["signature"].get("selection_id", "tiger-pilot-001"))
    preserved = {p.name: sha(p) for p in source.iterdir() if p.is_file()}
    with (source / "result.pkl").open("rb") as stream:
        analysis = pickle.load(stream)
    problems = analysis.problem_list.get_problem_list()
    if [identity(vars(p)) for p in problems] != [identity(p) for p in selected]:
        raise ValueError("Saved analysis targets differ from the frozen selection")

    # Same methods and tuple positions used for Tiger by PrintTable.print_main_table.
    rows, raw_metrics = author_table(analysis)
    labels = [f"{kind} T{k}" for kind in ("Exact", "Base") for k in (1, 3, 5)]
    metadata = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": args.run_id, "target_count": len(problems),
        "method": "Unmodified analysis.return_top_k() and return_base_top_k(); "
                  "same Tiger extraction as evaluation/print_table.py::PrintTable.print_main_table",
        "code_modified": False,
        "independent_audit_passed": audit["passed"],
        "audit_issue_count": len(audit["issues"]),
        "limitations": f"Authors' implementation output on {len(problems)} selected targets; "
                       "independent candidate discrepancies remain unresolved; "
                       "not evidence of an exact match to full-paper results.",
        "input_file_hashes": preserved,
        "evaluator_hashes": {name: sha(ROOT / name) for name in
                             ("evaluation/eval.py", "evaluation/print_table.py")},
        "export_script_sha256": sha(Path(__file__)),
        "original_evaluator_returns": raw_metrics,
        "command": sys.argv,
    }
    if any(sha(source / name) != digest for name, digest in preserved.items()):
        raise ValueError("A saved input changed during evaluation")
    destination.mkdir(exist_ok=False)
    with (destination / "metrics.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["Model", *labels])
        writer.writeheader()
        writer.writerows(rows)
    (destination / "evaluation_info.json").write_text(json.dumps(metadata, indent=2) + "\n")
    lines = ["# Tiger pilot — original evaluator", "",
             f"{len(problems)} frozen ManyTypes4Py targets; authors' code unchanged.", "",
             "| Model | " + " | ".join(labels) + " |",
             "| --- | " + " | ".join(["---:"] * len(labels)) + " |"]
    for row in rows:
        values = [f"{row[label]:.1f}%" for label in labels]
        lines.append("| " + row["Model"] + " | " + " | ".join(values) + " |")
    lines += ["", "Difference is relative percentage improvement, not percentage points.", "",
              "This table uses the original evaluator's stored correctness flags and saved "
              f"prediction strings as-is. Independent audit: passed={audit['passed']}, "
              f"findings={len(audit['issues'])}. See the parent scoring_audit.json "
              "and the selection's status report. These are implementation-replication results "
              "on a small subset, not a validated match to the full-paper table.", ""]
    rendered = "\n".join(lines)
    (destination / "metrics.md").write_text(rendered, encoding="utf-8")
    print(rendered)
    print(f"Saved: {destination}")


if __name__ == "__main__":
    main()
