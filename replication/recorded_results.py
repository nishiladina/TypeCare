"""Export/re-evaluate frozen result states; never run model inference or TypeCare.

Export reads only this laptop's trusted local experiment pickles. Verification
reads portable gzip JSON, reconstructs stored state without recalculating flags,
and calls the original evaluator with the real TypeT5 normalizer. The integrated
Type4Py zero-baseline guards are checked against the original source pin.
"""

import argparse
import csv
import gzip
import hashlib
import inspect
import io
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BUNDLE = ROOT / "replication/recorded_outputs"
RUNS = {"Tiger": ("tiger-100-run-001", "tiger-100-001", 100),
        "TypeGen": ("typegen-100-run-001", "typegen-100-001", 100),
        "TypeT5": ("typet5-100-run-001", "typet5-100-001", 217)}
FIELDS = ("repo_name", "file_path", "target", "params", "expects", "preds",
          "before_solutions", "after_solutions", "correct_num_list")
COLUMNS = [f"{kind} T{k}" for kind in ("Exact", "Base") for k in (1, 3, 5)]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_sha(path):
    # Git checkouts may use LF or CRLF; source content is pinned independently
    # of that platform-specific byte representation.
    return sha(Path(path).read_bytes().replace(b"\r\n", b"\n"))


def evaluator_sources():
    from typet5.type_check import parse_type_str
    return {"evaluation/eval.py": source_sha(ROOT / "evaluation/eval.py"),
            "typet5.type_check": source_sha(inspect.getfile(parse_type_str))}



def check_evaluator_sources(expected, actual):
    """Permit only main's two zero-baseline guards; retain all other source pins.

    Removing these exact guards must reconstruct the snapshot's original file
    byte-for-byte after LF normalization. Snapshot tables must still match.
    """
    if actual == expected:
        return False
    if set(actual) != set(expected) or any(
            actual[key] != expected[key] for key in expected if key != "evaluation/eval.py"):
        raise ValueError("Original evaluator or real TypeT5 normalizer source differs from the frozen snapshot")
    source = (ROOT / "evaluation/eval.py").read_bytes().replace(b"\r\n", b"\n")
    # The first guard was already in the original Exact printer; retain it.
    # Only the last two guards (the Base methods) were added on main.
    guard = b' if before_top_k_percent[i] != 0 else "inf"'
    if source.count(guard) != 3 or sha(b"".join(source.rsplit(guard, 2))) != expected["evaluation/eval.py"]:
        raise ValueError("Evaluator changes exceed the validated zero-baseline guards")
    return True


def validate_state(payload):
    model = payload["model"]
    if model not in RUNS or payload.get("format_version") != 1:
        raise ValueError("Unsupported result snapshot")
    records = payload["records"]
    if len(records) != 100 or sum(len(x["expects"]) for x in records) != RUNS[model][2]:
        raise ValueError("Recorded sample denominator differs from the reported experiment")
    identities = set()
    for record in records:
        if set(record) != set(FIELDS) or len(record["params"]) != len(record["expects"]):
            raise ValueError("Invalid recorded fields/slots")
        key = (record["repo_name"], record["file_path"], record["target"], tuple(record["params"]))
        if key in identities:
            raise ValueError("Duplicate recorded identity")
        identities.add(key)
        if not all(isinstance(x, str) for x in record["expects"]):
            raise ValueError("Reference types must be strings")
        for pred in record["preds"]:
            if pred is not None and (len(pred) != len(record["expects"])
                                     or not all(isinstance(x, str) for x in pred)):
                raise ValueError("Prediction strings/slots differ from the recorded format")
        for field in ("before_solutions", "after_solutions", "correct_num_list"):
            if not all(type(i) is int and -len(record["preds"]) <= i < len(record["preds"])
                       for i in record[field]):
                raise ValueError("Recorded candidate index is out of bounds")


def evaluate(payload):
    validate_state(payload)
    from evaluation.eval import Problem, ProblemList
    problems = ProblemList()
    for record in payload["records"]:
        # Problem.__init__ recalculates correctness flags. Bypass it so replay
        # preserves the authors' actual recorded flags, including audit findings.
        problem = Problem.__new__(Problem)
        for field in FIELDS:
            setattr(problem, field, record[field])
        problems.add_problem(problem)
    if payload["model"] == "TypeT5":
        raw = problems.return_arg_ret_top_k()
        exact, base = raw["Exact"]["Total"], raw["Base"]["Total"]
    else:
        exact, base = problems.return_top_k(), problems.return_base_top_k()
    rows = []
    for label, index in ((payload["model"], 1), ("+ TypeCare", 3), ("Relative improvement (%)", 5)):
        values = [metrics[index][k - 1] for metrics in (exact, base) for k in (1, 3, 5)]
        rows.append({"Model": label, **dict(zip(COLUMNS, values))})
    return rows


def export_bundle(destination):
    import pickle
    if destination.exists():
        raise FileExistsError("Recorded-output bundle already exists; refusing overwrite")
    sources = evaluator_sources()
    pending, inventory = [], []
    for model, (run, selection, labels) in RUNS.items():
        origin = ROOT / "output/replication" / run / model
        with (origin / "result.pkl").open("rb") as stream:
            analysis = pickle.load(stream)
        records = [{field: getattr(problem, field) for field in FIELDS}
                   for problem in analysis.problem_list.get_problem_list()]
        with (origin / "metrics.csv").open(newline="", encoding="utf-8") as stream:
            expected = [{"Model": row["Model"], **{key: float(row[key]) for key in COLUMNS}}
                        for row in csv.DictReader(stream)]
        manifest = ROOT / "replication/manifests" / selection / "targets.csv"
        state = json.loads((origin / "run_info.json").read_text())
        payload = {"format_version": 1, "model": model, "run_id": run, "selection": selection,
                   "records": records, "expected_table": expected, "evaluator_sources_lf_sha256": sources,
                   "manifest_lf_sha256": source_sha(manifest),
                   "target_ids": state["signature"]["target_ids"],
                   "provenance": {name: sha((origin / name).read_bytes())
                                  for name in ("result.pkl", "metrics.csv", "run_info.json")},
                   "audit": json.loads((origin / "scoring_audit.json").read_text()),
                   "scope": "Frozen-output evaluator replay; not a fresh experiment or independent accuracy validation"}
        # Reject implicit type conversions rather than modifying stored strings.
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        portable = json.loads(encoded)
        if evaluate(portable) != expected:
            raise ValueError(f"Portable state failed exact original-evaluator comparison: {model}")
        packed = gzip.compress(encoded, mtime=0)
        filename = model.lower() + ".json.gz"
        inventory.append({"model": model, "file": filename, "sha256": sha(packed),
                          "bytes": len(packed), "records": len(records), "labeled_types": labels})
        pending.append((filename, packed))
    # Publish no partial bundle if a model cannot reproduce its recorded table.
    destination.mkdir(parents=True, exist_ok=False)
    for filename, packed in pending:
        (destination / filename).write_bytes(packed)
    with (destination / "checksums.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(inventory[0]))
        writer.writeheader()
        writer.writerows(inventory)
    print(f"Exported and checked three exact-table snapshots: {destination}")


def read_bundle(folder):
    with (folder / "checksums.csv").open(newline="", encoding="utf-8") as stream:
        inventory = list(csv.DictReader(stream))
    if [row["model"] for row in inventory] != list(RUNS):
        raise ValueError("Bundle must contain exactly the three reported models")
    payloads = []
    for row in inventory:
        if not re.fullmatch(r"[a-z0-9]+\.json\.gz", row["file"]):
            raise ValueError("Invalid snapshot filename")
        packed = (folder / row["file"]).read_bytes()
        if len(packed) != int(row["bytes"]) or sha(packed) != row["sha256"]:
            raise ValueError(f"Snapshot checksum mismatch: {row['model']}")
        payload = json.loads(gzip.decompress(packed))
        validate_state(payload)
        if payload["model"] != row["model"] or len(payload["records"]) != int(row["records"]):
            raise ValueError("Snapshot and inventory differ")
        if sum(len(x["expects"]) for x in payload["records"]) != int(row["labeled_types"]):
            raise ValueError("Snapshot type count differs from inventory")
        payloads.append(payload)
    return payloads


def verify_bundle(folder):
    payloads = read_bundle(folder)
    sources = evaluator_sources()
    all_rows = []
    for payload in payloads:
        compatible_guards = check_evaluator_sources(payload["evaluator_sources_lf_sha256"], sources)
        if compatible_guards:
            print(f"SOURCE {payload['model']}: validated main's two zero-baseline guards; original provenance retained")
        manifest = ROOT / "replication/manifests" / payload["selection"] / "targets.csv"
        if source_sha(manifest) != payload["manifest_lf_sha256"]:
            raise ValueError("Frozen selection manifest differs")
        with manifest.open(newline="", encoding="utf-8") as stream:
            target_ids = [row["target_id"] for row in csv.DictReader(stream)]
        if target_ids != payload["target_ids"]:
            raise ValueError("Recorded targets differ from the frozen manifest")
        table = evaluate(payload)
        if table != payload["expected_table"]:
            raise ValueError(f"Evaluator output differs from recorded CSV: {payload['model']}")
        print(f"PASS {payload['model']}: 100 records, {RUNS[payload['model']][2]} labeled types; exact table match")
        all_rows.extend(table)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=["Model", *COLUMNS])
    writer.writeheader()
    writer.writerows(all_rows)
    print(stream.getvalue())
    print("All three saved-output tables reproduced exactly. No experiment was rerun.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "verify"))
    parser.add_argument("--bundle-dir", type=Path, default=BUNDLE)
    args = parser.parse_args()
    if args.action == "export":
        export_bundle(args.bundle_dir)
    else:
        verify_bundle(args.bundle_dir)


if __name__ == "__main__":
    main()
