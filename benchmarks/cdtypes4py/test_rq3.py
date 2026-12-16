import json
from pathlib import Path
import tempfile
import unittest

from extract_targets import manifest_hash, write_json
from rq3.prepare import frozen_manifest, records_from_baseline


class FrozenRQ3Tests(unittest.TestCase):
    def test_full_reported_sample(self):
        manifest = frozen_manifest()
        self.assertEqual(len(manifest["projects"]), 1000)
        self.assertEqual(len(manifest["targets"]), 1140)
        projects = {project["id"]: project for project in manifest["projects"]}
        for domain, slots in (("web", 1219), ("scientific", 1192)):
            self.assertEqual(sum(project["domain"] == domain for project in projects.values()), 500)
            self.assertEqual(sum(len(target["labels"]) for target in manifest["targets"]
                                 if projects[target["project"]]["domain"] == domain), slots)

    def test_fresh_export_must_match_every_frozen_slot(self):
        manifest = frozen_manifest(pilot=True)
        projects = {project["id"]: project for project in manifest["projects"]}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            targets = root / "targets.json"
            baseline = root / "tiger"
            write_json(targets, manifest)
            write_json(baseline / "run_report.json", {"model": "tiger", "status": "complete",
                                                      "manifest_sha256": manifest_hash(targets)})
            for domain in ("scientific", "web"):
                rows = [
                    {"repo_name": projects[target["project"]]["repo"], "file_path": target["file"],
                     "target": target["target"], "params": [slot], "expects": [label],
                     "predictions": [["fresh_candidate"]]}
                    for target in manifest["targets"] if projects[target["project"]]["domain"] == domain
                    for slot, label in target["labels"].items()
                ]
                write_json(baseline / domain / "prediction/Tiger/transformed_result.json", rows)
            records = records_from_baseline(baseline, targets)
            self.assertEqual(len(records), 2)
            self.assertEqual(sum(len(entry["records"]) for entry in records), 4)
            self.assertTrue(all(row["predictions"] == [["fresh_candidate"]]
                                for entry in records for row in entry["records"]))

            web_result = baseline / "web/prediction/Tiger/transformed_result.json"
            rows = json.loads(web_result.read_text(encoding="utf-8"))
            write_json(web_result, rows[:-1])
            with self.assertRaisesRegex(ValueError, "1 frozen RQ3 slots are missing"):
                records_from_baseline(baseline, targets)
