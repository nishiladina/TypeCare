"""Save a seeded Tiger pilot manifest without changing source inputs.

Run from any directory with Python 3.9+:
    python replication/select_subset.py

Selection uses the full supplied target list, never correctness or file availability.
Missing source files are reported rather than silently replacing selected targets.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import platform
import random
import subprocess
import sys
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent.parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else "unavailable"


def safe_relative(value):
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError(f"Expected a relative POSIX path: {value!r}")
    return Path(*path.parts)


def locate_source(root, item):
    repo = root / safe_relative(item["repo_name"])
    relative = safe_relative(item["file_path"])
    for path in (repo / relative, repo / "src" / relative):
        if path.is_file():
            return path
    return None


def target_key(item):
    return (item["repo_name"], item["file_path"], item["target"], tuple(item["params"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=ROOT / "prediction/Tiger/transformed_result.json")
    parser.add_argument("--benchmark-dir", type=Path, default=ROOT / "ManyTypes4Py/repos")
    parser.add_argument("--output-dir", type=Path,
                        default=ROOT / "replication/manifests/tiger-pilot-001")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=520)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error(f"Output already exists; refusing to overwrite: {args.output_dir}")
    if args.count < 1:
        parser.error("--count must be positive")

    input_path = args.input.resolve()
    benchmark = args.benchmark_dir.resolve()
    items = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        parser.error("Input must be a nonempty list of targets")
    if args.count > len(items):
        parser.error(f"Requested {args.count} targets, but input contains {len(items)}")
    keys = []
    for item in items:
        if (not isinstance(item.get("params"), list) or len(item["params"]) != 1
                or not isinstance(item["params"][0], str)):
            parser.error("Tiger input must contain one parameter/return slot per target")
        safe_relative(item["repo_name"])
        safe_relative(item["file_path"])
        keys.append(target_key(item))
    if len(set(keys)) != len(keys):
        parser.error("Input contains duplicate target identities")

    # Availability is deliberately checked independently of selection.
    indexes = sorted(random.Random(args.seed).sample(range(len(items)), args.count))
    input_hash = sha256(input_path)
    source_paths = [locate_source(benchmark, item) for item in items]
    rows = []
    for index in indexes:
        item = items[index]
        path = source_paths[index]
        identity = json.dumps(keys[index], ensure_ascii=False, separators=(",", ":"))
        rows.append({
            "target_id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
            "original_index": index,
            "repo_name": item["repo_name"],
            "file_path": item["file_path"],
            "target": item["target"],
            "parameter": item["params"][0],
            "slot": "return" if item["params"][0] == "__RET__" else "parameter",
            "category": item.get("cat", ""),
            "generic": item.get("generic", ""),
            "source_available": "yes" if path else "no",
            "resolved_source_path": path.relative_to(benchmark).as_posix() if path else "",
            "source_sha256": sha256(path) if path else "",
        })

    # A new directory is required; original files are never used as outputs.
    args.output_dir.mkdir(parents=True, exist_ok=False)
    manifest = args.output_dir / "targets.csv"
    with manifest.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    repositories = len({row["repo_name"] for row in rows})
    returns = sum(row["slot"] == "return" for row in rows)
    available = sum(row["source_available"] == "yes" for row in rows)
    inventory_available = sum(path is not None for path in source_paths)
    report = f"""# Tiger pilot selection

Selected {args.count} targets across {repositories} repositories from the complete
{len(items)}-target supplied Tiger list. This is a workflow pilot, not a full-test
reproduction or a statistically representative guarantee.

## Selection policy

- Algorithm: Python random.Random(seed).sample over original input indices, without replacement.
- Seed: {args.seed}
- Count: {args.count}
- Saved row order: original input order.
- Correctness, predictions and ground-truth labels do not influence selection.
- Local file availability does not influence selection. No targets are substituted.
- Coverage: {args.count - returns} parameter targets, {returns} return targets.

## Provenance

- Created UTC: {datetime.now(timezone.utc).isoformat()}
- Python: {platform.python_version()}
- Git branch: {git('branch', '--show-current')}
- Git commit: {git('rev-parse', 'HEAD')}
- Selector SHA-256: {sha256(Path(__file__))}
- Input path: {input_path.as_posix()}
- Input SHA-256: {input_hash}
- Source repository root: {benchmark.as_posix()}
- Manifest SHA-256: {sha256(manifest)}

## Source availability at selection time

The selected sample has **{available}/{args.count}** available source files and
**{args.count - available}** missing source files. The full target inventory has
{inventory_available}/{len(items)} available source files. The source check tries
the original file path and the existing pipeline's src/ fallback. A file being
present does not verify its repository commit or all surrounding context.

The CSV records availability, resolved paths and hashes for available selected files.
Obtain or locate the missing pinned repositories before running this selected pilot.
Do not quietly replace missing targets or report this pilot as ready to run.

No predictions were generated, no TypeCare processing ran, and original input files
were not changed. Reference answers and candidates remain in the original prediction
file, retrievable by original_index after verifying its hash and target identity.
"""
    (args.output_dir / "selection_report.md").write_text(report, encoding="utf-8")
    if sha256(input_path) != input_hash:
        raise RuntimeError("Input changed during selection; discard this manifest")
    print(f"Manifest: {manifest}")
    print(f"Selected {args.count} targets, {repositories} repositories, "
          f"{args.count - returns} parameters, {returns} returns")
    print(f"Source available: {available}/{args.count}; missing: {args.count - available}")
    print("Selection saved. No experiment started.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Selection failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
