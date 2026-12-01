"""Checks for model-specific grouping, missing candidates and original metrics."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock

from replication.run_models import audit_model, check_saved_diagnostics, diagnostic_path, model_table, route_diagnostics
from replication.test_run_subset import TestNode


class ModelRunnerTests(unittest.TestCase):
    def test_typet5_keeps_only_labeled_slots_for_identity_audit(self):
        with tempfile.TemporaryDirectory() as d:
            item = dict(repo_name="owner/project", file_path="a.py", target="f",
                        params=["x", "y", "__RET__"], expects=["str", None, "int"],
                        predictions=[["str", "Any", "int"], ["str", "Any", "str"]])
            problem = SimpleNamespace(repo_name="owner/project", file_path="a.py", target="f",
                params=["x", "__RET__"], expects=["str", "int"], preds=[["str", "int"], ["str", "str"]],
                before_solutions=[0, 1], after_solutions=[0, 1], correct_num_list=[0], proj_result_path=Path(d))
            analysis = SimpleNamespace(problem_list=SimpleNamespace(get_problem_list=lambda: [problem]))
            # A single generated slot is not a complete multi-slot signature.
            # Do not compare that slot alone with the entire prediction vector.
            (Path(d) / "candidate_types.json").write_text(json.dumps([["str"]]))
            problem.preds += [None] * 8 + [["str", "int"]]
            problem.after_solutions = [10, 0, 1]
            problem.correct_num_list = [0, 10]
            counts, issues, results = audit_model(analysis, [item], TestNode)
            self.assertEqual(counts["before"]["Exact T1"], 1)
            self.assertFalse(issues)
            self.assertEqual(results[0]["params"], ["x", "__RET__"])
            self.assertEqual(item["params"], ["x", "y", "__RET__"])

    def test_zero_candidate_target_is_retained_as_miss(self):
        item = dict(repo_name="owner/project", file_path="a.py", target="f", params=["x"],
                    expects=["int"], predictions=[])
        problem = SimpleNamespace(**item, before_solutions=[], after_solutions=[])
        analysis = SimpleNamespace(problem_list=SimpleNamespace(get_problem_list=lambda: [problem]))
        counts, issues, results = audit_model(analysis, [item], TestNode)
        self.assertEqual(counts["before"]["Exact T1"], 0)
        self.assertEqual(counts["after"]["Exact T1"], 0)
        self.assertEqual(len(results), 1)
        self.assertIn("counted_as_miss", results[0]["status"])

    def test_typet5_table_uses_original_total_type_metrics(self):
        raw = {kind: {"Total": [list(range(i * 100, i * 100 + 10)) for i in range(6)]}
               for kind in ("Exact", "Base")}
        analysis = SimpleNamespace(return_arg_ret_top_k=Mock(return_value=raw),
                                   return_top_k=Mock(side_effect=AssertionError("Wrong signature metrics")))
        rows, returned = model_table(analysis, "TypeT5")
        self.assertEqual(rows[0]["Model"], "TypeT5")
        self.assertEqual(rows[0]["Exact T3"], 102)
        self.assertEqual(rows[1]["Base T5"], 304)
        self.assertIs(raw, returned)
        analysis.return_arg_ret_top_k.assert_called_once_with()
        analysis.return_top_k.assert_not_called()

    def test_only_intentional_annotator_skips_allow_missing_diagnostics(self):
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as d:
            try:
                os.chdir(d)
                item = dict(repo_name="owner/project", file_path="a.py", target="f", params=["x"],
                            expects=["int"], predictions=[["bad syntax"]])
                source = Path("ManyTypes4Py/repos/owner/project/a.py")
                source.parent.mkdir(parents=True)
                source.write_text("def f(x): pass")
                path = diagnostic_path("TypeGen", item)
                path.mkdir(parents=True)
                (path / "removed.json").write_text(json.dumps({"generalDiagnostics": []}))
                (path / "info.json").write_text(json.dumps({"correct": []}))
                processor = SimpleNamespace(run_pre_analysis=lambda code,preds:preds,
                                            make_annotator=Mock(), annotate=Mock(return_value=None))
                skips = check_saved_diagnostics("TypeGen", [item], processor)
                self.assertEqual(len(skips), 1)
                self.assertEqual(skips[0]["candidate_index"], 0)
                processor.annotate.return_value = "def f(x: int): pass"
                with self.assertRaises(FileNotFoundError):
                    check_saved_diagnostics("TypeGen", [item], processor)
            finally:
                os.chdir(old_cwd)

    @unittest.skipIf(os.name == "nt", "Symlink layout is exercised inside the Linux execution container")
    def test_typet5_src_class_method_reader_alias(self):
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as d:
            try:
                os.chdir(d)
                item = dict(repo_name="owner__project", file_path="module.py", target="Class.method", params=["x"])
                source = Path("BetterTypes4Py/repos/test/owner__project/src/module.py")
                source.parent.mkdir(parents=True)
                source.write_text("class Class: pass")
                real = diagnostic_path("TypeT5", item)
                real.mkdir(parents=True)
                (real / "info.json").write_text("{}")
                aliases = route_diagnostics("TypeT5", [item])
                reader_path = real.parent / "Class.method"
                self.assertEqual(len(aliases), 1)
                self.assertEqual(reader_path.resolve(), real.resolve())
                self.assertTrue((reader_path / "info.json").is_file())
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
