"""Download new pinned repositories and freeze one function per checkout."""

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock


BENCHMARK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCHMARK))
from extract_targets import collect_file, load_json, read_tree, source_files, write_json
from cdtypes_top_up import SPECS, fetch, read_spec, run_git


DATA = Path(os.environ.get("TYPECARE_RQ3_DATA", BENCHMARK.parents[1] / "data/cdtypes")).resolve()
OUTPUT = Path(os.environ.get("TIGER_DATASET", DATA / "sources-200-more")).resolve()
MANIFEST = Path(os.environ.get("TIGER_MANIFEST", DATA / "tiger-targets-next-200-seed520.json")).resolve()
GOAL = int(os.environ.get("TIGER_REPOS_PER_DOMAIN", "100"))
WORKERS = 6
SEED = 520
EXCLUDED_PARTS = {"site-packages", "dist-packages", "vendor", "vendored", "_vendor"}
SUCCESS = {"downloaded", "skipped"}


def report_rows(folder):
    report = folder / "download_report.json"
    return load_json(report) if report.exists() else []


def pick_target(repo, project_id, commit, excluded=()):
    rng = Random(f"{SEED}:{project_id}:{commit}")
    files = [file for file in source_files(repo) if not EXCLUDED_PARTS.intersection(Path(file).parts)]
    rng.shuffle(files)
    for file in files:
        try:
            functions = [item for item in collect_file(read_tree(repo / file), Counter())
                         if f"{project_id}:{file}:{item[0]}" not in excluded]
        except (OSError, LookupError, SyntaxError, ValueError, RecursionError):
            continue
        if functions:
            target, line, labels = rng.choice(functions)
            return {"id": f"{project_id}:{file}:{target}", "project": project_id,
                    "file": file, "target": target, "line": line, "labels": labels}
    return None


def prepare(entry, domain, folder):
    name, url, commit = entry
    destination = folder / "repos" / name
    with TemporaryDirectory(prefix=".candidate-", dir=folder) as scratch:
        if destination.exists():
            row = fetch(entry, folder / "repos")
            repo = destination
        else:
            row = fetch(entry, Path(scratch))
            repo = Path(row["path"])
        row["path"] = str(destination)
        if row["status"] not in SUCCESS:
            return row
        try:
            target = pick_target(repo, f"{domain}/{name}", commit)
            if target is None:
                row.update(status="ineligible", error="No eligible annotated function in tracked project files")
            else:
                if repo != destination:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    repo.rename(destination)
                row["selected_target"] = target
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            row.update(status="failed", error=str(error))
        return row


def download(domain, spec, reserved, gate):
    folder = OUTPUT / domain
    folder.mkdir(exist_ok=True)
    rows = report_rows(folder)
    ready = [row for row in rows if row["status"] in SUCCESS]
    pins = {name: commit for name, _, commit in read_spec(spec)}
    for row in ready:
        repo = folder / "repos" / row["repo_name"]
        if (not (repo / ".git").is_dir() or row["commit"] != pins.get(row["repo_name"])
                or run_git("-C", repo, "rev-parse", "HEAD", timeout=60) != row["commit"]):
            raise ValueError(f"Invalid saved checkout: {repo}")
    entries = iter(read_spec(spec))

    def claim():
        with gate:
            for entry in entries:
                name = entry[0].casefold()
                if name not in reserved:
                    reserved.add(name)
                    return entry
        return None

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        pending = set()
        while len(ready) < GOAL:
            while len(pending) < min(WORKERS, GOAL - len(ready)):
                entry = claim()
                if entry is None:
                    break
                pending.add(executor.submit(prepare, entry, domain, folder))
            if not pending:
                raise RuntimeError(f"Only {len(ready)} usable {domain} checkouts")
            completed, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                row = future.result()
                rows.append(row)
                if row["status"] in SUCCESS:
                    ready.append(row)
                write_json(folder / "download_report.json", sorted(rows, key=lambda item: item["repo_name"]))
                print(f"DOWNLOAD {domain} {len(ready)}/{GOAL} {row['status']} {row['repo_name']}", flush=True)
                if row["status"] not in SUCCESS:
                    print(row["error"], flush=True)
    return sorted(ready, key=lambda row: row["repo_name"])


def main():
    OUTPUT.mkdir(exist_ok=True)
    with (DATA / ".tiger-repository-acquisition.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pools = {DATA / "sources", DATA / "tiger-smoke-sources", OUTPUT, *DATA.glob("sources-*-more")}
        reserved = {row["repo_name"].casefold() for folder in pools
                    for domain in SPECS for row in report_rows(folder / domain)}
        gate = Lock()
        with ThreadPoolExecutor(max_workers=len(SPECS)) as executor:
            jobs = {domain: executor.submit(download, domain, spec, reserved, gate)
                    for domain, spec in SPECS.items()}
            selections = {domain: job.result() for domain, job in jobs.items()}

        projects, targets = [], []
        counts = {}
        for domain, rows in selections.items():
            if len(rows) != GOAL:
                raise ValueError(f"Expected {GOAL} repositories for {domain}")
            for row in rows:
                name = row["repo_name"]
                projects.append({"id": f"{domain}/{name}", "repo": name, "domain": domain, "commit": row["commit"]})
                targets.append(row["selected_target"])
            counts[domain] = {"selected_functions": len(rows),
                              "selected_slots": sum(len(row["selected_target"]["labels"]) for row in rows)}
        if len({project["repo"].casefold() for project in projects}) != 2 * GOAL:
            raise ValueError("A repository was selected more than once")
        manifest = {"version": 1, "seed": SEED, "selection": "one eligible function per repository",
                    "domain_counts": counts, "projects": projects, "targets": targets}
        if MANIFEST.exists() and load_json(MANIFEST) != manifest:
            raise ValueError(f"Saved manifest disagrees with verified checkouts: {MANIFEST}")
        write_json(MANIFEST, manifest)
        print(f"FROZEN {2 * GOAL} functions from {2 * GOAL} repositories: {counts}", flush=True)


if __name__ == "__main__":
    main()
