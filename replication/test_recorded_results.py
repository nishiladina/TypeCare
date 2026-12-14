"""Check snapshot integrity and sample preservation without an approximate parser."""

import csv
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from replication import recorded_results as replay
from replication.recorded_results import RUNS, read_bundle, sha, source_sha, validate_state


def sample_payload(model):
    records = []
    for i in range(100):
        size = 3 if model == "TypeT5" and i < 17 else 2 if model == "TypeT5" else 1
        records.append(dict(repo_name="test/project", file_path="test.py", target=f"f{i}",
            params=[f"p{j}" for j in range(size)], expects=["str"] * size,
            preds=[["str"] * size], before_solutions=[0], after_solutions=[0], correct_num_list=[0]))
    return {"format_version": 1, "model": model, "records": records}


class RecordedOutputTests(unittest.TestCase):
    def test_rejects_changed_type_denominator(self):
        payload = sample_payload("TypeT5")
        validate_state(payload)
        payload["records"].pop()
        with self.assertRaisesRegex(ValueError, "denominator"):
            validate_state(payload)

    def test_rejects_out_of_bounds_candidate_index(self):
        payload = sample_payload("Tiger")
        payload["records"][0]["after_solutions"] = [999]
        with self.assertRaisesRegex(ValueError, "out of bounds"):
            validate_state(payload)

    def test_checksum_catches_modified_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            inventory = []
            for model in RUNS:
                data = gzip.compress(json.dumps(sample_payload(model)).encode(), mtime=0)
                filename = model.lower() + ".json.gz"
                (root / filename).write_bytes(data)
                inventory.append(dict(model=model, file=filename, sha256=sha(data), bytes=len(data),
                                      records=100, labeled_types=RUNS[model][2]))
            with (root / "checksums.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(inventory[0]))
                writer.writeheader()
                writer.writerows(inventory)
            self.assertEqual(len(read_bundle(root)), 3)
            data = json.loads(gzip.decompress((root / "tiger.json.gz").read_bytes()))
            data["records"][0]["expects"] = ["int"]
            (root / "tiger.json.gz").write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
            with self.assertRaisesRegex(ValueError, "checksum"):
                read_bundle(root)

    def test_combined_evaluator_matches_original_except_two_zero_guards(self):
        payload = read_bundle(replay.BUNDLE)[0]
        expected = payload["evaluator_sources_lf_sha256"]
        actual = dict(expected, **{"evaluation/eval.py": source_sha(replay.ROOT / "evaluation/eval.py")})
        self.assertTrue(replay.check_evaluator_sources(expected, actual))

    def test_source_policy_rejects_other_code_or_parser_changes(self):
        payload = read_bundle(replay.BUNDLE)[0]
        expected = payload["evaluator_sources_lf_sha256"]
        actual = dict(expected, **{"evaluation/eval.py": source_sha(replay.ROOT / "evaluation/eval.py")})
        changed_parser = dict(actual, **{"typet5.type_check": "changed"})
        with self.assertRaisesRegex(ValueError, "normalizer"):
            replay.check_evaluator_sources(expected, changed_parser)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "evaluation").mkdir()
            source = (replay.ROOT / "evaluation/eval.py").read_text()
            (root / "evaluation/eval.py").write_text(source + "\n# Unreviewed change\n")
            with patch.object(replay, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "exceed"):
                    replay.check_evaluator_sources(expected, actual)
                (root / "evaluation/eval.py").write_text(source.replace(' else "inf"', ' else 0'))
                with self.assertRaisesRegex(ValueError, "exceed"):
                    replay.check_evaluator_sources(expected, actual)

    def test_source_hash_tolerates_git_line_endings_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sample.py"
            path.write_bytes(b"a = 1\nb = 2\n")
            expected = source_sha(path)
            path.write_bytes(b"a = 1\r\nb = 2\r\n")
            self.assertEqual(source_sha(path), expected)
            path.write_bytes(b"a = 9\r\nb = 2\r\n")
            self.assertNotEqual(source_sha(path), expected)


if __name__ == "__main__":
    unittest.main()
