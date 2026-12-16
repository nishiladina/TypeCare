"""Extend the existing container dataset to 100 verified snapshots per domain."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_crossdomaintypes4py import SPECS, read_spec, run_git


ROOT = Path(os.environ.get("TYPECARE_RQ3_DATA", Path(__file__).resolve().parents[3] / "data/cdtypes")).resolve() / "sources"
GOAL = 100
TIMEOUT = 240
WORKERS = 4


def fetch(entry, repos):
    name, url, commit = entry
    destination = repos / name
    row = {"repo_name": name, "url": url, "commit": commit, "path": str(destination)}
    try:
        if destination.exists():
            if (not (destination / ".git").is_dir()
                    or run_git("-C", destination, "rev-parse", "HEAD", timeout=TIMEOUT) != commit):
                raise ValueError("The existing path is not a checkout at the pinned commit")
            row["status"] = "skipped"
            return row

        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".cdtypes-", dir=destination.parent) as temporary:
            staging = Path(temporary) / "repo"
            run_git("init", "-q", staging, timeout=TIMEOUT)
            run_git("-C", staging, "remote", "add", "origin", url, timeout=TIMEOUT)
            run_git("-C", staging, "fetch", "--depth=1", "--no-tags", "origin", commit, timeout=TIMEOUT)
            run_git("-C", staging, "checkout", "--detach", commit, timeout=TIMEOUT)
            if run_git("-C", staging, "rev-parse", "HEAD", timeout=TIMEOUT) != commit:
                raise ValueError("The new checkout has a different HEAD")
            staging.rename(destination)
        row["status"] = "downloaded"
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        row.update(status="failed", error=str(error))
    return row


def top_up(domain, spec):
    directory = ROOT / domain
    repos = directory / "repos"
    report = directory / "download_report.json"
    rows = {row["repo_name"]: row for row in json.loads(report.read_text())}
    manifest = read_spec(spec)
    pins = {name: commit for name, _, commit in manifest}
    valid = 0
    for name, row in rows.items():
        if row["status"] in {"downloaded", "skipped"}:
            actual = run_git("-C", repos / name, "rev-parse", "HEAD", timeout=TIMEOUT)
            if actual != pins.get(name) or actual != row["commit"]:
                raise ValueError(f"{domain}: existing checkout no longer matches its pinned commit: {name}")
            valid += 1

    print(f"{domain}: {valid} verified checkouts before download", flush=True)
    remaining = (entry for entry in manifest if entry[0] not in rows)
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        while valid < GOAL:
            batch = [next(remaining, None) for _ in range(min(WORKERS, GOAL - valid))]
            pending = [executor.submit(fetch, entry, repos) for entry in batch if entry is not None]
            if not pending:
                raise ValueError(f"{domain}: exhausted the manifest at {valid} checkouts")
            for future in as_completed(pending):
                row = future.result()
                rows[row["repo_name"]] = row
                if row["status"] in {"downloaded", "skipped"}:
                    valid += 1
                temporary = report.with_suffix(".tmp")
                temporary.write_text(json.dumps(sorted(rows.values(), key=lambda item: item["repo_name"]),
                                                indent=2) + "\n", encoding="utf-8")
                temporary.replace(report)
                print(f"{domain} [{valid}/{GOAL}] {row['status']}: {row['repo_name']}", flush=True)
                if row["status"] == "failed":
                    print(f"{domain}: {row['error']}", flush=True)
    return valid


if __name__ == "__main__":
    import fcntl

    with (ROOT / ".top-up.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with ThreadPoolExecutor(max_workers=len(SPECS)) as executor:
            jobs = {domain: executor.submit(top_up, domain, spec) for domain, spec in SPECS.items()}
            for domain, job in jobs.items():
                print(f"{domain}: done with {job.result()} verified checkouts", flush=True)
