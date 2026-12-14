"""Inspect a verified archive, then extract only the frozen pilot's projects.

Requires Python 3.11+ and zstd (Windows uses Python 3.13+). The destination must be
new. Original extracted data and supplied predictions are never overwritten.
Unsupported paths/links stop preparation before extraction rather than dropping
project context silently.
"""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import time


ROOT = Path(__file__).resolve().parent.parent
EXPECTED_SHA256 = "2fe621b4ad4fbfd0e79df644b17317b07a168335cb862be819b5bbfc42e99b87"
APPROVED_BETTER_LINKS = {
    "BetterTypes4Py/repos/test/ocf__slackbridge/.activate.sh": "venv/bin/activate",
    "BetterTypes4Py/repos/test/albertyw__albertyw.com/logs/nginx": "/var/log/nginx/albertyw.com",
    "BetterTypes4Py/repos/test/webrecorder__browsertrix/frontend/.vscode": "../.vscode",
}
APPROVED_BETTER_PATH = ("linw1995__data_extractor", "data_extractor/contrib/mypy.py",
                        "data_extractor/contrib/mypy/__init__.py")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def members(archive):
    process = subprocess.Popen(["zstd", "-dc", "--", str(archive)], stdout=subprocess.PIPE)
    try:
        options = {"stream": True} if sys.version_info >= (3, 13) else {}
        with tarfile.open(fileobj=process.stdout, mode="r|", **options) as tar:
            yield tar
        if process.wait() != 0:
            raise RuntimeError("Archive decompression failed")
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.terminate()
            process.wait()


def selected_path(member, repos, dataset="ManyTypes4Py"):
    parts = PurePosixPath(member.name).parts
    prefix = ("ManyTypes4Py", "repos") if dataset == "ManyTypes4Py" else ("BetterTypes4Py", "repos", "test")
    if (len(parts) >= 4 and parts[:len(prefix)] == prefix
            and "/".join(parts[len(prefix):4]) in repos):
        if ".." in parts or "\\" in member.name:
            raise ValueError(f"Unsafe archive path: {member.name}")
        return PurePosixPath(*parts)
    return None


def io_path(path):
    # Long paths remain valid inside the mounted Linux container as well.
    return Path("\\\\?\\" + str(path.resolve())) if os.name == "nt" else path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("ManyTypes4Py", "BetterTypes4Py"), default="ManyTypes4Py")
    parser.add_argument("--approved-typet5-adjustments", action="store_true",
                        help="Apply only Nicholas-approved path mapping and three non-source link omissions")
    parser.add_argument("--archive", type=Path, default=ROOT / "ManyTypes4Py.verified.tar.zst")
    parser.add_argument("--manifest", type=Path,
                        default=ROOT / "replication/manifests/tiger-pilot-001/targets.csv")
    parser.add_argument("--destination", type=Path,
                        default=ROOT / "data/replication/tiger-pilot-001/Tiger/benchmark")
    parser.add_argument("--report-dir", type=Path,
                        default=ROOT / "output/replication/tiger-pilot-001/source-preparation",
                        help="Separate receipts directory for this selection")
    args = parser.parse_args()
    if args.approved_typet5_adjustments and args.dataset != "BetterTypes4Py":
        parser.error("Approved TypeT5 adjustments only apply to BetterTypes4Py")
    expected_sha = EXPECTED_SHA256 if args.dataset == "ManyTypes4Py" else "aacafb23f350618de547050547e387ee5c301ee3a71a2be2347ea766731c6412"
    archive_prefix = "ManyTypes4Py/repos" if args.dataset == "ManyTypes4Py" else "BetterTypes4Py/repos/test"
    if args.destination.exists():
        parser.error("Destination already exists; refusing overwrite")
    if args.report_dir.exists():
        parser.error("Report directory already exists; refusing overwrite")
    if not shutil.which("zstd"):
        parser.error("zstd is required")
    print("Verifying archive SHA-256 before source preparation...", flush=True)
    if digest(args.archive) != expected_sha:
        raise ValueError("Archive does not match the publisher checksum")
    with args.manifest.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    repos = {r["repo_name"] for r in rows}
    if not rows:
        raise ValueError("Empty target manifest")

    found, regular_names, folded_names = set(), set(), {}
    issues, total_bytes, scanned, selected_files = [], 0, 0, 0
    omitted_links, path_mappings = [], []
    started = last = time.monotonic()
    print("Inspecting archive for the selected projects before extracting...", flush=True)
    for tar in members(args.archive):
        for member in tar:
            # Older Python caches TarInfo objects even in pipe mode. Nothing in
            # this sequential scan needs that cache, so keep its memory bounded.
            tar.members.clear()
            scanned += 1
            relative = selected_path(member, repos, args.dataset)
            if relative is not None:
                name = relative.as_posix()
                found.add(name)
                if os.name == "nt" and any(os.path.isreserved(p) for p in relative.parts):
                    issues.append(f"Unsupported Windows path: {name}")
                folded = name.casefold() if os.name == "nt" else name
                if folded in folded_names and folded_names[folded] != name:
                    issues.append(f"Filesystem case collision: {name}")
                folded_names[folded] = name
                if member.isfile():
                    if name in regular_names:
                        issues.append(f"Repeated file entry: {name}")
                    regular_names.add(name)
                    selected_files += 1
                    total_bytes += member.size
                elif (member.issym() and args.approved_typet5_adjustments
                      and APPROVED_BETTER_LINKS.get(name) == member.linkname):
                    omitted_links.append({"archive_member": name, "link_target": member.linkname,
                                          "reason": "Approved non-source environment/log/editor link omission"})
                elif not member.isdir():
                    issues.append(f"Unsupported link/special entry: {name} -> {member.linkname}")
            now = time.monotonic()
            if now - last >= 20:
                print(f"Inspected {scanned:,} entries; selected {selected_files:,} files "
                      f"({total_bytes / 1e9:.2f} GB)", flush=True)
                last = now

    target_members = {}
    for row in rows:
        prefix = f"{archive_prefix}/{row['repo_name']}/"
        choices = [prefix + row["file_path"], prefix + "src/" + row["file_path"]]
        if (args.approved_typet5_adjustments
                and (row["repo_name"], row["file_path"]) == APPROVED_BETTER_PATH[:2]):
            choices.append(prefix + APPROVED_BETTER_PATH[2])
        match = next((p for p in choices if p in regular_names), None)
        if match is None:
            issues.append(f"Selected target absent from archive: {row['target_id']}")
        target_members[row["target_id"]] = match
        if match and match == prefix + APPROVED_BETTER_PATH[2] and row["file_path"] == APPROVED_BETTER_PATH[1]:
            path_mappings.append({"target_id": row["target_id"], "logical_file_path": row["file_path"],
                                  "resolved_file_path": APPROVED_BETTER_PATH[2], "archive_member": match})

    report_dir = args.report_dir
    report_dir.mkdir(parents=True, exist_ok=False)
    preflight = {"repositories": sorted(repos), "selected_files": selected_files,
                 "selected_bytes": total_bytes, "target_members": target_members,
                 "issues": issues, "archive_sha256": expected_sha,
                 "omitted_links": omitted_links, "path_mappings": path_mappings,
                 "manifest_sha256": digest(args.manifest)}
    with (report_dir / "inventory.json").open("x", encoding="utf-8") as stream:
        json.dump(preflight, stream, indent=2)
    if issues:
        print(json.dumps(issues[:20], indent=2), flush=True)
        raise RuntimeError(f"Preflight found {len(issues)} issues; no projects extracted")
    if shutil.disk_usage(ROOT).free < total_bytes + 2 * 1024 ** 3:
        raise RuntimeError("Insufficient free space for selected projects")

    args.destination.mkdir(parents=True, exist_ok=False)
    extracted = 0
    print(f"Extracting {selected_files:,} files from {len(repos)} projects "
          f"({total_bytes / 1e9:.2f} GB) to a new replication folder...", flush=True)
    last = time.monotonic()
    for tar in members(args.archive):
        for member in tar:
            tar.members.clear()
            relative = selected_path(member, repos, args.dataset)
            if relative is None:
                continue
            output = io_path(args.destination / Path(*relative.parts))
            if member.isdir():
                output.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                output.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, output.open("xb") as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
                if output.stat().st_size != member.size:
                    raise RuntimeError(f"Size mismatch for {relative}")
                extracted += 1
            elif (member.issym() and args.approved_typet5_adjustments
                  and APPROVED_BETTER_LINKS.get(relative.as_posix()) == member.linkname):
                continue
            else:
                raise RuntimeError("Archive member types changed after preflight")
            now = time.monotonic()
            if now - last >= 20:
                print(f"Extracted {extracted:,}/{selected_files:,} selected files", flush=True)
                last = now
    verification = []
    for row in rows:
        relative = target_members[row["target_id"]]
        path = io_path(args.destination / Path(*PurePosixPath(relative).parts))
        if not path.is_file():
            raise RuntimeError(f"Target not extracted: {relative}")
        resolved = relative.removeprefix(f"{archive_prefix}/{row['repo_name']}/")
        file_hash = digest(path)
        if (row["repo_name"], row["file_path"]) == APPROVED_BETTER_PATH[:2] and resolved == APPROVED_BETTER_PATH[2]:
            if file_hash != "8c53df123b42b5463e78b82ffb8ed9b66143bf8aceda0bd629e34ea2581e8052":
                raise ValueError("Approved mapped source hash differs")
        verification.append({"target_id": row["target_id"], "archive_member": relative,
                             "logical_file_path": row["file_path"], "resolved_file_path": resolved,
                             "source_sha256": file_hash})
    receipt = {"targets_verified": len(verification), "files_extracted": extracted,
               "benchmark_root": str(args.destination / archive_prefix),
               "archive_sha256": expected_sha, "manifest_sha256": digest(args.manifest),
               "omitted_links": omitted_links, "path_mappings": path_mappings,
               "seconds": round(time.monotonic() - started, 1), "targets": verification}
    with (report_dir / "verification.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
    print(f"Verified {len(verification)}/{len(rows)} selected target files. "
          "No experiment started.", flush=True)


if __name__ == "__main__":
    main()
