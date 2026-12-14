"""Freeze TypeGen's paired Tiger sample or a seeded TypeT5 function sample."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from replication.run_subset import identity, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=("TypeGen", "TypeT5"))
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=520)
    args = parser.parse_args()
    name = args.model.lower() + "-100-001"
    destination = ROOT / "replication/manifests" / name
    if destination.exists():
        raise FileExistsError("Frozen selection already exists")
    input_path = ROOT / "prediction" / args.model / "transformed_result.json"
    items = json.loads(input_path.read_text())
    input_sha = sha(input_path)
    keys = [identity(item) for item in items]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate input identities")
    if args.count != 100:
        raise ValueError("These named profiles are fixed at 100 records")
    if args.model == "TypeGen":
        with (ROOT / "replication/manifests/tiger-100-001/targets.csv").open(newline="") as stream:
            tiger_rows = list(csv.DictReader(stream))
        tiger_items = json.loads((ROOT / "prediction/Tiger/transformed_result.json").read_text())
        mapping = {key: i for i, key in enumerate(keys)}
        original = [tiger_items[int(row["original_index"])] for row in tiger_rows]
        if any(identity(item) not in mapping for item in original):
            raise ValueError("Some frozen Tiger targets are absent from TypeGen; do not substitute")
        indexes = [mapping[identity(item)] for item in original]
        if any(items[index]["expects"] != item["expects"] for index, item in zip(indexes, original)):
            raise ValueError("Paired reference labels differ")
        policy = "Exact same 100 target identities and labels as the frozen Tiger sample; no substitutions."
    else:
        indexes = sorted(random.Random(args.seed).sample(range(len(items)), args.count))
        policy = f"100 complete function records sampled without replacement from all {len(items)} records, seed {args.seed}."
    selected = [items[i] for i in indexes]
    rows = []
    for i, item in zip(indexes, selected):
        params = item["params"]
        if not params or len(params) != len(item["expects"]) or not any(x is not None for x in item["expects"]):
            raise ValueError("Invalid reference slots in selected target")
        if (args.model == "TypeT5" and len(item["predictions"]) != 10) or any(len(p) != len(params) for p in item["predictions"]):
            raise ValueError("Invalid candidate shape in selected target")
        key = json.dumps(identity(item), ensure_ascii=False, separators=(",", ":"))
        rows.append({"target_id": hashlib.sha256(key.encode()).hexdigest(), "original_index": i,
                     "repo_name": item["repo_name"], "file_path": item["file_path"], "target": item["target"],
                     "parameter": params[0] if len(params) == 1 else "",
                     "parameters_json": json.dumps(params, ensure_ascii=False, separators=(",", ":"))})
    slots = sum(sum(x is not None for x in item["expects"]) for item in selected)
    returns = sum(sum(p == "__RET__" and e is not None for p,e in zip(item["params"],item["expects"])) for item in selected)
    destination.mkdir(parents=True, exist_ok=False)
    with (destination / "targets.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = (f"# {args.model} frozen subset\n\n{policy}\n\n"
              f"100 records across {len({x['repo_name'] for x in selected})} projects; "
              f"{slots} labeled type slots ({slots-returns} parameters, {returns} returns).\n\n"
              "Selection does not use correctness or file availability. Keep all original candidate vectors, "
              "reference labels, unlabeled slots and function grouping unchanged. "
              "For TypeT5, the main-table denominator is labeled type slots, not function count.\n\n"
              f"Input SHA-256: {input_sha}\n\nManifest SHA-256: {sha(destination / 'targets.csv')}\n\n"
              f"Selector SHA-256: {sha(Path(__file__))}\n\nNo experiment was run by selection.\n")
    (destination / "selection_report.md").write_text(report, encoding="utf-8")
    assert sha(input_path) == input_sha
    print(report)


if __name__ == "__main__":
    main()
