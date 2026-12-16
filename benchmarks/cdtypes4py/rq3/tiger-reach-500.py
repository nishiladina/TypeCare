"""Expand TIGER prediction coverage to 500 distinct repositories per domain."""

from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock
from types import SimpleNamespace
from unittest.mock import patch


STAGE = Path(__file__).resolve().parent
sys.path[:0] = [str(STAGE), str(STAGE.parent)]
from extract_targets import load_json, manifest_hash, project_path, write_json
from infer_slots import build_tiger
import generate_candidates
from cdtypes_top_up import SPECS, read_spec
from tiger_repository_selection import pick_target, prepare, report_rows, SUCCESS


DATA = Path(os.environ.get("TYPECARE_RQ3_DATA", STAGE.parents[2] / "data/cdtypes")).resolve()
HISTORICAL_RUNTIME = DATA / "tools/tiger-runtime"
OUTPUT = DATA / "tiger-coverage-500"
ADDITIONAL = DATA / "sources-coverage-500-more"
GOAL = 500
DOMAINS = tuple(SPECS)
TERMINAL = {"complete", "incomplete"}
HISTORY = (
    ("tiger-100-seed520", "tiger-targets-100-seed520.json"),
    ("tiger-next-100-seed520", "tiger-targets-next-100-seed520.json"),
    ("tiger-next-200-seed520", "tiger-targets-next-200-seed520.json"),
    ("tiger-next-400-seed520", "tiger-targets-next-400-seed520.json"),
    ("tiger-to-500-seed520", "tiger-targets-to-500-seed520.json"),
)


def successful_repos(run, manifest):
    report = load_json(run / "run_report.json")
    if report["status"] not in TERMINAL or report["manifest_sha256"] != manifest_hash(manifest):
        raise ValueError(f"Unverified TIGER export: {run}")
    covered = {}
    for domain, summary in report["domains"].items():
        folder = run / domain / "prediction/Tiger"
        filename = "transformed_result.json" if summary["expected_records"] == summary["records_with_candidates"] else "partial_result.json"
        rows = load_json(folder / filename) if summary.get("records_with_candidates", 0) else []
        if len(rows) != summary.get("records_with_candidates", 0):
            raise ValueError(f"Wrong export size: {folder}")
        covered[domain] = {row["repo_name"].casefold() for row in rows if row["predictions"]}
    return covered


def historical_coverage():
    covered = {domain: set() for domain in DOMAINS}
    runs = [(DATA / run, DATA / manifest) for run, manifest in HISTORY]
    runs.append((HISTORICAL_RUNTIME / "tiger-smoke", HISTORICAL_RUNTIME / "tiger-smoke-targets.json"))
    for run, manifest in runs:
        for domain, names in successful_repos(run, manifest).items():
            covered[domain].update(names)
    return covered


def resolve_repo(dataset, project):
    pool = project["source_pool"]
    if Path(pool).name != pool or (pool != "sources" and not pool.startswith("sources-")):
        raise ValueError(f"Invalid dataset pool: {pool}")
    return project_path(dataset / pool, project)


def make_project(domain, name, commit, pool):
    return {"id": f"{domain}/{name}", "repo": name, "domain": domain,
            "commit": commit, "source_pool": pool.name}


def known_repos():
    pools = [DATA / "sources", *sorted(DATA.glob("sources-*-more"))]
    repos = {domain: {} for domain in DOMAINS}
    reserved = set()
    for domain in DOMAINS:
        pins = {name.casefold(): (name, commit) for name, _, commit in read_spec(SPECS[domain])}
        for pool in pools:
            for row in report_rows(pool / domain):
                key = row["repo_name"].casefold()
                reserved.add(key)
                if row["status"] in SUCCESS:
                    name, commit = pins[key]
                    if commit != row["commit"]:
                        raise ValueError(f"Unverified pin in {pool}: {name}")
                    repos[domain][key] = make_project(domain, name, commit, pool)
    return repos, reserved


def replacements(domain, needed, reserved, gate):
    folder = ADDITIONAL / domain
    folder.mkdir(parents=True, exist_ok=True)
    rows = report_rows(folder)
    entries = iter(read_spec(SPECS[domain]))
    selected = []

    def claim():
        with gate:
            for entry in entries:
                key = entry[0].casefold()
                if key not in reserved:
                    reserved.add(key)
                    return entry
        return None

    with ThreadPoolExecutor(max_workers=6) as executor:
        pending = set()
        while len(selected) < needed:
            while len(pending) < min(6, needed - len(selected)):
                entry = claim()
                if entry is None:
                    break
                pending.add(executor.submit(prepare, entry, domain, folder))
            if not pending:
                raise RuntimeError(f"Exhausted the {domain} manifest with {len(selected)}/{needed} replacements")
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for task in done:
                row = task.result()
                rows.append(row)
                write_json(folder / "download_report.json", sorted(rows, key=lambda item: item["repo_name"]))
                if row["status"] in SUCCESS:
                    project = make_project(domain, row["repo_name"], row["commit"], ADDITIONAL)
                    selected.append((project, row["selected_target"]))
                print(f"REPLACEMENT {domain} {len(selected)}/{needed} {row['status']} {row['repo_name']}", flush=True)
    return selected


def plan_domain(domain, needed, eligible, covered, tried, reserved, gate):
    print(f"PLAN {domain}: {len(covered)} covered, {needed} more needed", flush=True)
    selected = []
    for key, project in eligible.items():
        if len(selected) == needed:
            break
        attempts = tried.get(project["id"], set())
        if key in covered or len(attempts) >= 2:
            continue
        try:
            repo = resolve_repo(DATA, project)
            target = pick_target(repo, project["id"], project["commit"], attempts)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(f"SELECTION {project['id']}: {error}", flush=True)
            continue
        if target:
            selected.append((project, target))
    print(f"PLAN {domain}: selected {len(selected)} from existing checkouts", flush=True)
    selected.extend(replacements(domain, needed - len(selected), reserved, gate))
    return sorted(selected, key=lambda pair: pair[0]["id"])


def plan(covered, tried):
    with (DATA / ".tiger-repository-acquisition.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        eligible, reserved = known_repos()
        gate = Lock()
        with ThreadPoolExecutor(max_workers=len(DOMAINS)) as executor:
            jobs = [executor.submit(plan_domain, domain, max(0, GOAL - len(covered[domain])),
                                    eligible[domain], covered[domain], tried, reserved, gate)
                    for domain in DOMAINS]
            selected = [pair for job in jobs for pair in job.result()]
    return {"version": 1, "seed": 520, "selection": "one eligible function per repository per round",
            "projects": [project for project, _ in selected], "targets": [target for _, target in selected]}


def infer(manifest, output, backend):
    if (output / "run_report.json").exists() and load_json(output / "run_report.json")["status"] in TERMINAL:
        return
    weights = DATA / "tiger-weights/models"
    args = SimpleNamespace(
        dataset=DATA, targets=manifest, output=output, domain="all", model="tiger", device="cpu",
        upstream=DATA / "tiger-upstream", base_model=str(DATA / "codet5-pilot"), model_version="v1.0",
        generation_checkpoint=weights / "generation-model/model-best.ckpt",
        similarity_checkpoint=weights / "similarity-model/model-best.ckpt",
        resume=(output / "checkpoints.sqlite3").exists(), target_progress=True,
    )
    with patch.object(generate_candidates, "project_path", resolve_repo):
        result = generate_candidates.run(args, backend)
    if result not in (0, 1):
        raise RuntimeError(f"TIGER interrupted with exit status {result}")


def main():
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / ".workflow.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        covered = historical_coverage()
        previous = {domain: len(names) for domain, names in covered.items()}
        print(f"STARTING COVERAGE {previous}", flush=True)
        tried = defaultdict(set)
        loaded_model = None

        def backend(args):
            nonlocal loaded_model
            if loaded_model is None:
                loaded_model = build_tiger(args)

            def predict(repo, targets):
                from hityper import usertype_finder

                usertype_finder.scaned_files.clear()
                return loaded_model(repo, targets)

            return predict

        def finish_round(manifest):
            run = manifest.with_suffix("")
            infer(manifest, run, backend)
            for target in load_json(manifest)["targets"]:
                tried[target["project"]].add(target["id"])
            for domain, names in successful_repos(run, manifest).items():
                covered[domain].update(names)
            save_coverage()

        def save_coverage():
            counts = {domain: len(names) for domain, names in covered.items()}
            status = "complete" if all(count >= GOAL for count in counts.values()) else "running"
            write_json(OUTPUT / "coverage-report.json", {
                "status": status, "goal_per_domain": GOAL, "previous": previous, "covered": counts,
                "repositories": {domain: sorted(names) for domain, names in covered.items()},
            })
            print(f"COVERAGE {status} {counts}", flush=True)

        prior = sorted(OUTPUT.glob("round-*.json"))
        for manifest in prior:
            finish_round(manifest)
        round_number = len(prior) + 1
        save_coverage()
        while any(len(names) < GOAL for names in covered.values()):
            manifest = OUTPUT / f"round-{round_number:03d}.json"
            write_json(manifest, plan(covered, tried))
            finish_round(manifest)
            round_number += 1


if __name__ == "__main__":
    main()
