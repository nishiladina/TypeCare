"""Freeze or fetch the exact RQ3 TIGER targets and validate fresh candidate exports."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import sys
import tarfile

BENCHMARK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCHMARK))
from download_crossdomaintypes4py import SPECS, read_spec
from extract_targets import load_json, manifest_hash, positive, write_json

if __package__:
    from .cdtypes_top_up import fetch
else:
    from cdtypes_top_up import fetch

SELECTION = Path(__file__).with_name("recorded-selection.tar.gz")
SNAPSHOT = BENCHMARK / "recorded_outputs/tiger-typecare-coverage-500.tar.gz"
PILOT_REPO = "0hoo/snowball"


def frozen_manifest(pilot=False):
    with tarfile.open(SNAPSHOT) as bundle:
        input_bytes = bundle.extractfile("input.json").read()
        report = json.load(bundle.extractfile("run_report.json"))
    if hashlib.sha256(input_bytes).hexdigest() != report["input_sha256"]:
        raise ValueError("The frozen input does not match the recorded run report")

    original = {}
    with tarfile.open(SELECTION) as bundle:
        coverage = json.load(bundle.extractfile("runs/tiger-coverage-500/coverage-report.json"))
        for name in bundle.getnames():
            if name.endswith("coverage-report.json"):
                continue
            run = Path(name).stem.replace("-targets", "")
            manifest = json.load(bundle.extractfile(name))
            projects = {project["id"]: project for project in manifest["projects"]}
            for target in manifest["targets"]:
                project = projects[target["project"]]
                original[run, project["id"].casefold(), target["file"], target["target"]] = project, target

    selected = {}
    projects = []
    slots = set()
    for group in json.loads(input_bytes):
        project = {key: value for key, value in group["project"].items() if key != "source_pool"}
        projects.append(project)
        for record in group["records"]:
            key = project["id"], record["file_path"], record["target"]
            original_key = (record["tiger_run"], key[0].casefold(), *key[1:])
            source, target = original[original_key]
            slot, = record["params"]
            if source["commit"] != project["commit"] or record["expects"] != [target["labels"][slot]]:
                raise ValueError(f"Recorded slot does not match the original target: {key}, {slot}")
            if key in selected and selected[key] != target:
                raise ValueError(f"Conflicting original targets: {key}")
            selected[key] = target
            slots.add((*key, slot))

    names = {domain: sorted(p["repo"].casefold() for p in projects if p["domain"] == domain)
             for domain in SPECS}
    if coverage["status"] != "complete" or names != coverage["repositories"]:
        raise ValueError("The frozen input does not match the final coverage report")
    if {(*key, slot) for key, target in selected.items() for slot in target["labels"]} != slots:
        raise ValueError("Frozen slots do not match the original annotation masks")
    if pilot:
        projects = [project for project in projects if project["repo"] == PILOT_REPO]
    project_ids = {project["id"] for project in projects}
    targets = [target for key, target in selected.items() if key[0] in project_ids]
    return {"version": 1, "seed": 520, "selection": "recorded RQ3 TIGER cohort",
            "scope": "pilot" if pilot else "full", "projects": projects, "targets": targets}


def download_projects(projects, dataset, workers):
    pins = {domain: {name.casefold(): (name, url, commit) for name, url, commit in read_spec(spec)}
            for domain, spec in SPECS.items()}
    jobs = []
    for project in projects:
        domain, repo = project["domain"], project["repo"]
        _, url, commit = pins[domain][repo.casefold()]
        if commit != project["commit"]:
            raise ValueError(f"The dataset pin differs from the frozen RQ3 commit: {project['id']}")
        jobs.append((domain, (repo, url, commit)))
    failures = 0
    reports = defaultdict(list)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = {executor.submit(fetch, entry, dataset / domain / "repos"): domain
                   for domain, entry in jobs}
        for future in as_completed(pending):
            domain = pending[future]
            row = future.result()
            reports[domain].append(row)
            if row["status"] == "failed":
                failures += 1
                print(f"{domain}/{row['repo_name']}: {row['error']}", file=sys.stderr, flush=True)
    for domain, rows in reports.items():
        write_json(dataset / domain / "download_report.json", sorted(rows, key=lambda row: row["repo_name"]))
    print(f"Source acquisition finished with {failures} failures across {len(jobs)} pinned checkouts.")
    return int(bool(failures))


def records_from_baseline(baseline, targets):
    manifest = load_json(targets)
    if manifest != frozen_manifest(pilot=manifest["scope"] == "pilot"):
        raise ValueError("The manifest differs from the recorded RQ3 cohort")
    report = load_json(baseline / "run_report.json")
    if (report["status"] != "complete" or report["model"] != "tiger"
            or report["manifest_sha256"] != manifest_hash(targets)):
        raise ValueError("Expected a complete TIGER export for the frozen RQ3 manifest")

    projects = {project["id"]: project for project in manifest["projects"]}
    expected = {(target["project"], target["file"], target["target"], slot): label
                for target in manifest["targets"] for slot, label in target["labels"].items()}
    results = {}
    for domain in SPECS:
        path = baseline / domain / "prediction/Tiger/transformed_result.json"
        for row in load_json(path):
            slot, = row["params"]
            key = f"{domain}/{row['repo_name']}", row["file_path"], row["target"], slot
            if key in results or key not in expected or row["expects"] != [expected[key]] or not row["predictions"]:
                raise ValueError(f"Unexpected or incomplete TIGER record: {key}")
            results[key] = row
    if results.keys() != expected.keys():
        missing = expected.keys() - results.keys()
        raise ValueError(f"{len(missing)} frozen RQ3 slots are missing from the TIGER exports")
    grouped = defaultdict(list)
    for (project_id, *_), row in sorted(results.items()):
        grouped[project_id].append(row)
    return [{"project": projects[project_id], "records": rows} for project_id, rows in grouped.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--workers", type=positive, default=6)
    parser.add_argument("--pilot", action="store_true", help="Use one recorded project per domain")
    parser.add_argument("--manifest-only", action="store_true", help="Verify the cohort without fetching sources")
    args = parser.parse_args()
    manifest = frozen_manifest(args.pilot)
    if args.targets.exists() and load_json(args.targets) != manifest:
        parser.error(f"An existing manifest differs from the frozen selection: {args.targets}")
    if not args.targets.exists():
        write_json(args.targets, manifest)
    coverage = Counter(project["domain"] for project in manifest["projects"])
    slots = sum(len(target["labels"]) for target in manifest["targets"])
    print(f"Frozen RQ3 cohort: {dict(coverage)}, {len(manifest['targets'])} functions, {slots} slots")
    if args.manifest_only:
        return 0
    return download_projects(manifest["projects"], args.dataset.resolve(), args.workers)


if __name__ == "__main__":
    raise SystemExit(main())
