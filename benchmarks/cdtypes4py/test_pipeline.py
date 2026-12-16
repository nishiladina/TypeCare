import argparse
import ast
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import extract_targets
from evaluate import CrossDomainScores, baseline_scores
from extract_targets import RETURN, collect_file, write_json
from generate_candidates import lock_run, run, validate_rows
from infer_slots import MASK, print_tiger_progress, project_files, rank_typegen, tiger_input
from infer_typet5 import generation_options, select_slots


class CrossDomainInputsTest(unittest.TestCase):
    def test_targets_are_compatible_and_hidden_from_single_slot_inputs(self):
        source = (
            "def target(value: 'list[int]', other=0) -> str:\n"
            "    return str(value)\n\n"
            "class C:\n"
            "    async def method(self, flag: bool):\n"
            "        return flag\n"
            "    def ambiguous(self, value: int):\n"
            "        def ambiguous(value):\n"
            "            return value\n"
            "        return ambiguous(value)\n"
            "    def unsupported(self, *, flag: bool):\n"
            "        return flag\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "fixture.py"
            path.write_text(source, encoding="utf-8")
            counts = Counter()
            selected = list(collect_file(ast.parse(source), counts))
            self.assertEqual(counts, {"ambiguous_function": 1, "unsupported_parameter_kind": 1})
            targets = [{"target": name, "line": line, "file": path.name, "labels": labels}
                       for name, line, labels in selected]
            self.assertEqual(targets[0]["labels"], {"value": "list[int]", RETURN: "str"})
            self.assertEqual(targets[1]["labels"], {"flag": "bool"})
            _, tree, entries = next(project_files(root, targets))
            self.assertIsNone(tree.body[0].returns)
            self.assertIsNone(tree.body[0].args.args[0].annotation)
            self.assertIn(f"value: {MASK}", tiger_input(entries[0][1], "value"))
            self.assertIn(f"-> {MASK}", tiger_input(entries[0][1], RETURN))
            self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_joint_beams_preserve_slot_order_and_unlabeled_return(self):
        decoded = [["str", "bool", "int"], ["float", "None", "bytes"]]
        labels = {"selected": "str"}
        rows = select_slots(decoded, ["unlabeled", RETURN, "selected"], labels)
        self.assertEqual(rows, [["int", None], ["bytes", None]])
        self.assertEqual(validate_rows(rows, 2, {1}), rows)
        with self.assertRaises(ValueError):
            validate_rows([["int", "unknown"]], 2, {1})
        with self.assertRaises(ValueError):
            validate_rows(rows, 2, {1}, required=10)

    def test_tiger_progress_reports_failed_slots_for_one_function(self):
        target = {"id": "web/o/r:f.py:f", "project": "web/o/r", "file": "f.py",
                  "target": "f", "line": 1, "labels": {"x": "int", RETURN: "str"}}
        stdout = StringIO()
        with redirect_stdout(stdout):
            print_tiger_progress(target, {"x": [["int"]], RETURN: [["unknown"]]})
        line, = stdout.getvalue().splitlines()
        prefix, _, payload = line.partition(" ")
        self.assertEqual(prefix, "TIGER_TARGET")
        event = json.loads(payload)
        self.assertEqual(event["id"], target["id"])
        self.assertEqual(event["slots"], 2)
        self.assertEqual(list(event["failures"]), [RETURN])

    def test_typet5_generation_defaults_are_valid_for_transformers(self):
        args = SimpleNamespace(
            num_beams=None, num_beam_groups=None, diversity_penalty=None, do_sample=False,
            length_penalty=1.0,
        )
        rollout = generation_options(args, 1, ranked=False)
        self.assertEqual((rollout["num_beams"], rollout["num_beam_groups"]), (1, 1))
        ranked = generation_options(args, 10, ranked=True)
        self.assertEqual((ranked["num_beams"], ranked["num_beam_groups"]), (10, 1))
        self.assertEqual(ranked["diversity_penalty"], 0.0)
    def test_typegen_ranks_valid_final_answer_votes(self):
        ranks = rank_typegen([
            "It may be `str`. Final answer: `list[int]`.",
            "`list[int]`",
            "`float`",
            "I cannot tell.",
            "`type`",
        ])
        self.assertEqual(ranks, [("list[int]", 2), ("float", 1), ("type", 1)])

    def test_evaluation_counts_whole_signatures_and_handles_zero_baseline(self):
        class ParsedType(str):
            @property
            def head(self):
                return self.split("[")[0]

            def normalized(self):
                return self

        row = {
            "target": "f",
            "params": ["x", RETURN],
            "expects": ["list[int]", "str"],
            "before": [["list[str]", "str"], ["list[int]", "bool"]],
            "after": [["list[int]", "str"]],
        }
        scores = CrossDomainScores([row], ParsedType)
        self.assertEqual(scores.return_top_k()[1][:2], [0.0, 0.0])
        self.assertEqual(scores.return_top_k()[3][:2], [100.0, 100.0])
        self.assertIsNone(scores.return_top_k()[5][0])
        self.assertEqual(scores.return_base_top_k()[1][0], 100.0)
        exact = scores.return_arg_ret_top_k()["Exact"]
        self.assertEqual(exact["Total"][1][:2], [50.0, 100.0])

    def test_baseline_scoring_uses_the_same_labeled_slots(self):
        class ParsedType(str):
            @property
            def head(self):
                return self.split("[")[0]

            def normalized(self):
                return self

        identity = {"repo_name": "owner/repo", "file_path": "source.py", "target": "f"}
        projects = {"web/owner/repo": "owner/repo"}
        targets = [{"project": "web/owner/repo", "file": "source.py", "target": "f",
                    "labels": {"x": "list[int]"}}]
        tiger = {**identity, "params": ["x"], "expects": ["list[int]"],
                 "predictions": [["list[str]"], ["list[int]"]]}
        typet5 = {**identity, "params": ["x", RETURN], "expects": ["list[int]", None],
                  "predictions": [["list[str]", None], ["list[int]", None]]}
        expected = (1, {"Exact": [0, 1, 1, 1, 1], "Base": [1, 1, 1, 1, 1]})
        self.assertEqual(baseline_scores([tiger], targets, projects, "tiger", ParsedType), expected)
        self.assertEqual(baseline_scores([typet5], targets, projects, "typet5", ParsedType), expected)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            baseline_scores([tiger, tiger], targets, projects, "tiger", ParsedType)
        with self.assertRaisesRegex(ValueError, "cover"):
            baseline_scores([], targets, projects, "tiger", ParsedType)

    def test_frozen_selection_and_domain_export(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            dataset = base / "dataset"
            specs = {}
            for domain in ("web", "scientific"):
                name = f"owner/{domain}"
                domain_path = dataset / domain
                repo = domain_path / "repos" / name
                repo.mkdir(parents=True)

                def git(*args):
                    return subprocess.check_output(
                        ["git", "-C", str(repo), "-c", "user.name=Fixture",
                         "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                         *args], text=True,
                    ).strip()

                git("init", "-q")
                (repo / "module.py").write_text(
                    "def target(value: int) -> str:\n    return str(value)\n", encoding="utf-8",
                )
                git("add", "--", "module.py")
                git("commit", "-qm", "fixture")
                commit = git("rev-parse", "HEAD")
                specs[domain] = base / f"{domain}.spec"
                specs[domain].write_text(f"https://github.com/{name}.git {commit}\n",
                                         encoding="utf-8")
                write_json(domain_path / "download_report.json", [
                    {"repo_name": name, "commit": commit, "status": "downloaded"},
                ])

            selection = argparse.Namespace(
                dataset=dataset, seed=520, domain="all", disjoint_domains=True,
                exclude_repos=[], functions_per_domain=1,
            )
            with patch.object(extract_targets, "SPECS", specs):
                manifest = extract_targets.extract(selection)
                self.assertEqual(extract_targets.extract(selection), manifest)
            path = base / "targets.json"
            write_json(path, manifest)

            def fake_model(missing_return):
                def build(args):
                    def generate(repo, targets):
                        predictions = {}
                        for item in targets:
                            slots = {"value": [["int"]]}
                            if not missing_return:
                                slots[RETURN] = [["str"]]
                            predictions[item["id"]] = slots
                        return predictions, {}
                    return generate
                return build

            args = argparse.Namespace(
                dataset=dataset, targets=path, output=base / "complete",
                domain="all", model="tiger",
            )
            self.assertEqual(run(args, fake_model(False)), 0)
            for domain in specs:
                output = args.output / domain / "prediction" / "Tiger" / "transformed_result.json"
                records = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual([row["params"] for row in records], [["value"], [RETURN]])
                self.assertEqual([row["expects"] for row in records], [["int"], ["str"]])
                self.assertEqual({row["repo_name"] for row in records}, {f"owner/{domain}"})

            def joint_model(args):
                def generate(repo, targets):
                    return {item["id"]: {None: [["int", "str"]] * 10} for item in targets}, {}
                return generate

            args.output = base / "joint"
            args.domain = "scientific"
            args.model = "typet5"
            self.assertEqual(run(args, joint_model), 0)
            output = args.output / "scientific" / "prediction" / "TypeT5" / "transformed_result.json"
            records = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["params"], ["value", RETURN])
            self.assertEqual(len(records[0]["predictions"]), 10)
            self.assertFalse((args.output / "web").exists())

            args.output = base / "incomplete"
            args.domain = "all"
            args.model = "tiger"
            self.assertEqual(run(args, fake_model(True)), 1)
            output = args.output / "web" / "prediction" / "Tiger"
            self.assertTrue((output / "partial_result.json").is_file())
            self.assertFalse((output / "transformed_result.json").exists())

            args.resume = True
            args.retry_failed = True
            self.assertEqual(run(args, fake_model(False)), 0)
            self.assertTrue((output / "transformed_result.json").is_file())
            self.assertFalse((output / "partial_result.json").exists())

            calls = []

            def record_projects(options):
                generate = joint_model(options)

                def record(repo, targets):
                    calls.append(repo.name)
                    return generate(repo, targets)

                return record

            args.output = base / "batched"
            args.model = "typet5"
            args.context = "project"
            args.resume = args.retry_failed = False
            args.batch_size = 1
            self.assertEqual(run(args, record_projects), 0)
            status = json.loads((args.output / "run_report.json").read_text(encoding="utf-8"))
            self.assertEqual(status["status"], "paused")
            self.assertEqual(calls, ["web"])
            self.assertFalse(list(args.output.rglob("transformed_result.json")))

            args.resume = True
            args.context = "target-file"
            with self.assertRaisesRegex(ValueError, "same manifest"):
                run(args, record_projects)
            args.context = "project"
            with lock_run(args.output):
                with self.assertRaisesRegex(ValueError, "Another process"):
                    run(args, record_projects)
            self.assertEqual(run(args, record_projects), 0)
            self.assertEqual(calls, ["web", "scientific"])
            self.assertEqual(len(list(args.output.rglob("transformed_result.json"))), 2)

            args.output = base / "interrupted"
            args.resume = False
            args.batch_size = None
            calls.clear()

            def interrupt_second_project(options):
                generate = record_projects(options)

                def interrupt(repo, targets):
                    if repo.name == "scientific":
                        raise KeyboardInterrupt
                    return generate(repo, targets)

                return interrupt

            self.assertEqual(run(args, interrupt_second_project), 130)
            report_path = args.output / "run_report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "interrupted")
            self.assertEqual(report["domains"]["web"]["projects_checkpointed"], 1)
            # A hard kill can leave a stale report. The database is authoritative.
            write_json(report_path, {"status": "running"})
            args.resume = True
            self.assertEqual(run(args, record_projects), 0)
            self.assertEqual(calls, ["web", "scientific"])
            self.assertEqual(len(list(args.output.rglob("transformed_result.json"))), 2)


if __name__ == "__main__":
    unittest.main()
