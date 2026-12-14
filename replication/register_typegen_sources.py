"""Verify paired TypeGen targets against the immutable prepared Tiger sources."""

import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from replication.run_subset import sha


def main():
    manifest = ROOT / "replication/manifests/typegen-100-001/targets.csv"
    original = ROOT / "output/replication/tiger-100-001/source-preparation-linux/verification.json"
    destination = ROOT / "output/replication/typegen-100-001/source-preparation-linux"
    if destination.exists():
        raise FileExistsError("Source registration already exists; preserving it")
    with manifest.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    with (ROOT / "replication/manifests/tiger-100-001/targets.csv").open(newline="", encoding="utf-8") as stream:
        tiger_rows = list(csv.DictReader(stream))
    if [x["target_id"] for x in rows] != [x["target_id"] for x in tiger_rows]:
        raise ValueError("TypeGen and Tiger frozen target populations differ")
    receipt = json.loads(original.read_text())
    lookup = {t["target_id"]: t for t in receipt["targets"]}
    targets = [lookup[row["target_id"]] for row in rows]
    root = Path("/typecare-data/benchmarks/tiger-100-001")
    for target in targets:
        member = Path(target["archive_member"])
        if member.is_absolute() or ".." in member.parts:
            raise ValueError("Unsafe source receipt member")
        if sha(root / member) != target["source_sha256"]:
            raise ValueError("Prepared source differs from verified archive extraction")
    updated = dict(receipt, manifest_sha256=sha(manifest), targets=targets,
                   reused_prepared_sources="tiger-100-001", source_receipt_sha256=sha(original))
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "verification.json").write_text(json.dumps(updated, indent=2))
    print(f"Verified {len(targets)} paired TypeGen sources; Tiger inputs unchanged.")


if __name__ == "__main__":
    main()
