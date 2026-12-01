"""Small regression checks for run isolation and the inherited scoring risk.

The lightweight test parser is only for control-flow tests. The actual runner
imports the real TypeT5 parser and has no fallback parser.
"""

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from replication import run_subset as runner
from replication.author_metrics import author_table


class TestNode:
    def __init__(self, text):
        self.text = text
        self.head = text.split("[")[0]

    def normalized(self):
        return self

    def __str__(self):
        return self.text


class RunnerTests(unittest.TestCase):
    def make_case(self, directory):
        item = {"repo_name": "owner/project", "file_path": "module.py", "target": "f",
                "params": ["x"], "predictions": [["str"], ["int"]], "expects": ["int"]}
        problem = SimpleNamespace(**item, proj_result_path=Path(directory),
                                  preds=[["str"], ["int"]], before_solutions=[0, 1],
                                  after_solutions=[1, 0], correct_num_list=[1])
        analysis = SimpleNamespace(problem_list=SimpleNamespace(get_problem_list=lambda: [problem]))
        return item, problem, analysis

    def test_paired_counts_and_successful_audit(self):
        with tempfile.TemporaryDirectory() as d:
            item, _, analysis = self.make_case(d)
            _, counts, issues, _ = runner.score_and_audit(analysis, [item], TestNode)
            self.assertFalse(issues)
            self.assertEqual(counts["before"]["Exact T1"], 0)
            self.assertEqual(counts["after"]["Exact T1"], 1)
            self.assertEqual(counts["before"]["Exact T3"], 1)

    def test_detects_incorrect_stored_flag(self):
        with tempfile.TemporaryDirectory() as d:
            item, problem, analysis = self.make_case(d)
            problem.correct_num_list = [0]
            _, _, issues, _ = runner.score_and_audit(analysis, [item], TestNode)
            self.assertEqual(len(issues), 2)

    def test_detects_reused_augmented_string_even_if_both_are_wrong(self):
        with tempfile.TemporaryDirectory() as d:
            item, problem, analysis = self.make_case(d)
            problem.preds += [None] * 8 + [["Response"], ["Response"]]
            problem.after_solutions = [10, 11, 1, 0]
            (Path(d) / "candidate_types.json").write_text(json.dumps([["JsonType", "Response"]]))
            _, _, issues, _ = runner.score_and_audit(analysis, [item], TestNode)
            self.assertTrue(any(i.get("recorded_generated_type") == "JsonType" for i in issues))

    def test_refuses_silently_omitted_target(self):
        analysis = SimpleNamespace(problem_list=SimpleNamespace(get_problem_list=lambda: []))
        with self.assertRaisesRegex(ValueError, "omitted"):
            runner.score_and_audit(analysis, [{"repo_name": "a", "file_path": "b", "target": "c", "params": ["d"]}], TestNode)

    def test_refuses_existing_directory_without_changing_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            output = root / "output/replication/existing/Tiger"
            output.mkdir(parents=True)
            sentinel = output / "sentinel"
            sentinel.write_bytes(b"preserve")
            before = hashlib.sha256(sentinel.read_bytes()).hexdigest()
            with patch.object(runner, "ROOT", root), patch.object(runner, "load_selection", return_value=([], [])), \
                    patch.object(runner, "fingerprint", return_value={}), \
                    patch.object(runner.platform, "system", return_value="Linux"), \
                    patch.object(runner.shutil, "which", return_value="pyright"), \
                    patch.object(runner, "check_environment", return_value={}), \
                    patch.object(runner.sys, "argv", ["run_subset.py", "--run-id", "existing"]):
                with self.assertRaises(FileExistsError), redirect_stdout(io.StringIO()):
                    runner.main()
            self.assertEqual(hashlib.sha256(sentinel.read_bytes()).hexdigest(), before)

    def test_hundred_target_check_does_not_start_or_create_a_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.object(runner, "ROOT", root), \
                    patch.object(runner.Path, "is_mount", return_value=True), \
                    patch.object(runner, "load_selection", return_value=([{}] * 100, [{}] * 100)) as load, \
                    patch.object(runner, "fingerprint", return_value={}), \
                    patch.object(runner, "check_environment", return_value={"checked": True}), \
                    patch.object(runner.shutil, "copytree") as copy, \
                    patch.object(runner.os, "chdir") as chdir, \
                    patch.object(runner.sys, "argv", ["run_subset.py", "--selection", "tiger-100-001",
                                 "--evaluation", "author", "--run-id", "dry-check", "--check",
                                 "--check-environment"]), redirect_stdout(io.StringIO()) as out:
                runner.main()
                result = json.loads(out.getvalue())
                self.assertEqual(result["targets_validated"], 100)
                self.assertEqual(result["evaluation"], "author")
                self.assertEqual(result["workspace"].replace("\\", "/"),
                                 "/typecare-data/runs/dry-check/Tiger/workspace")
                load.assert_called_once_with(None, "tiger-100-001")
                copy.assert_not_called()
                chdir.assert_not_called()
                self.assertFalse((root / "output").exists())

    def test_hundred_target_profile_keeps_reference_and_workspace_separate(self):
        manifest, sources, receipt, workspaces = runner.selection_paths("tiger-100-001")
        self.assertEqual(manifest.parent.name, "tiger-100-001")
        self.assertEqual(receipt.parent.name, "source-preparation-linux")
        self.assertNotEqual(sources, workspaces)
        self.assertEqual(workspaces.as_posix(), "/typecare-data/runs")

    def test_author_metrics_use_original_method_returns(self):
        from unittest.mock import Mock
        exact = [list(range(i * 100, i * 100 + 15)) for i in range(6)]
        base = [list(range(i * 1000, i * 1000 + 15)) for i in range(6)]
        analysis = SimpleNamespace(return_top_k=Mock(return_value=exact),
                                   return_base_top_k=Mock(return_value=base))
        rows, raw = author_table(analysis)
        self.assertEqual(rows[0]["Exact T1"], 100)
        self.assertEqual(rows[1]["Exact T3"], 302)
        self.assertEqual(rows[1]["Base T5"], 3004)
        self.assertEqual(rows[2]["Base T3"], 5002)
        self.assertEqual(raw, {"Exact": exact, "Base": base})
        analysis.return_top_k.assert_called_once_with()
        analysis.return_base_top_k.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
