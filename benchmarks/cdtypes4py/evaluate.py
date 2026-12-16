"""Score CrossDomain baselines or print the tables for a TypeCare run."""

import argparse
from pathlib import Path
import sys

if __package__:
    from .extract_targets import RETURN, ROOT, SPECS, load_json, manifest_hash
else:
    from extract_targets import RETURN, ROOT, SPECS, load_json, manifest_hash


RANKS = range(1, 6)
MATCH_KEYS = {"Exact": str, "Base": lambda typ: typ.head}


def percentages(before, after, total):
    """Use the original evaluator's rounding and represent undefined gains."""
    baseline = [round(count / total * 100, 1) if total else None for count in before]
    refined = [round(count / total * 100, 1) if total else None for count in after]
    difference = [
        round((new - old) / old * 100, 1) if old and new is not None else None
        for old, new in zip(baseline, refined)
    ]
    return before, baseline, after, refined, [b - a for a, b in zip(before, after)], difference


def match_counts(ranking, width):
    slots = [False] * width
    slot_counts, signature_counts = [], []
    whole_signature = False
    for rank in RANKS:
        if rank <= len(ranking):
            matches = ranking[rank - 1]
            slots = [hit or match for hit, match in zip(slots, matches)]
            whole_signature = whole_signature or all(matches)
        slot_counts.append(slots)
        signature_counts.append(whole_signature)
    return slot_counts, signature_counts


def ranking_matches(vectors, expected, parse_type_str):
    candidates = []
    for vector in vectors:
        normalized = []
        for typ in vector:
            try:
                normalized.append(parse_type_str(typ).normalized())
            except (SyntaxError, TypeError, ValueError):
                normalized.append(None)
        candidates.append(normalized)
    for match, key in MATCH_KEYS.items():
        yield match, [[pred is not None and key(pred) == key(ref)
                       for pred, ref in zip(candidate, expected)]
                      for candidate in candidates]


class CrossDomainScores:
    def __init__(self, rows, parse_type_str):
        totals = {"Args": 0, "Returns": 0, "Total": 0, "Signature": len(rows)}
        counts = {match: {phase: {group: [0] * len(RANKS) for group in totals}
                          for phase in ("before", "after")} for match in ("Exact", "Base")}

        for row in rows:
            params = row["params"]
            expected = [parse_type_str(typ).normalized() for typ in row["expects"]]
            if not expected or len(params) != len(expected) or not row["before"] or not row["after"]:
                raise ValueError(f"Incomplete ranked signature: {row['target']}")
            groups = ["Returns" if param == RETURN else "Args" for param in params]
            totals["Total"] += len(groups)
            for group in groups:
                totals[group] += 1

            for phase in ("before", "after"):
                vectors = row[phase][:max(RANKS)]
                if any(len(vector) != len(expected) for vector in vectors):
                    raise ValueError(f"Candidate width does not match {row['target']}")
                for match, ranking in ranking_matches(vectors, expected, parse_type_str):
                    slot_hits, signature_hits = match_counts(ranking, len(expected))
                    for index, (hits, signature) in enumerate(zip(slot_hits, signature_hits)):
                        aggregate = counts[match][phase]
                        aggregate["Signature"][index] += signature
                        aggregate["Total"][index] += sum(hits)
                        for group, hit in zip(groups, hits):
                            aggregate[group][index] += hit

        self.metrics = {
            match: {
                group: percentages(phases["before"][group], phases["after"][group], total)
                for group, total in totals.items()
            }
            for match, phases in counts.items()
        }

    def return_arg_ret_top_k(self):
        return self.metrics

    def return_top_k(self):
        return self.metrics["Exact"]["Signature"]

    def return_base_top_k(self):
        return self.metrics["Base"]["Signature"]


class CrossDomainTigerScores:
    def __init__(self, rows, parse_type_str):
        scorable = []
        categories = {"Elem": [], "Param": [], "User": []}
        for row in rows:
            if len(row["params"]) != 1 or len(row["expects"]) != 1:
                raise ValueError(f"Expected a single TIGER annotation slot for {row['target']}")
            try:
                parse_type_str(row["expects"][0]).normalized()
            except (SyntaxError, TypeError, ValueError):
                continue
            scorable.append(row)
            category = "User"
            if row["cat"] == "builtins":
                category = "Param" if row["generic"] else "Elem"
            categories[category].append(row)

        self.scored_slots = len(scorable)
        self.scores = CrossDomainScores(scorable, parse_type_str)
        self.categories = {
            category: CrossDomainScores(items, parse_type_str).metrics["Exact"]["Total"]
            for category, items in categories.items()
        }

    def return_top_k(self):
        return self.scores.metrics["Exact"]["Total"]

    def return_base_top_k(self):
        return self.scores.metrics["Base"]["Total"]

    def return_arg_ret_top_k(self):
        return self.scores.return_arg_ret_top_k()

    def return_categorized_top_k(self):
        return self.categories


def print_tiger_typecare_tables(results, parse_type_str):
    from evaluation.print_table import PrintTable, extract_top_k

    report = load_json(results / "run_report.json")
    if report["status"] != "complete":
        raise ValueError(f"Run has status {report['status']!r}")

    for domain in SPECS:
        rows = load_json(results / domain / "ranked_predictions.json")
        metrics = report["domains"][domain]
        if not rows or len(rows) != metrics["slots_reranked"]:
            raise ValueError(f"Ranked predictions do not cover the reported targets for {domain}")
        scores = CrossDomainTigerScores(rows, parse_type_str)
        if scores.scored_slots != metrics["slots_scored"]:
            raise ValueError(f"Scorable annotation count differs from the run report for {domain}")
        stats = scores.return_arg_ret_top_k()
        for name in MATCH_KEYS:
            before, _, after, *_ = stats[name]["Total"]
            actual = {"before": extract_top_k(before), "after": extract_top_k(after)}
            if actual != metrics["correct_counts"][name.lower()]:
                raise ValueError(f"{domain} {name} hit counts differ from the run report")

        table = PrintTable(None, None, scores)
        print(f"\nCrossDomainTypes4Py ({domain}, {scores.scored_slots:,}/{len(rows):,} scored slots)")
        print("\n=== Main Table ===")
        table.print_main_table()
        print("\n=== Param and Return Type Table ===")
        table.print_param_return_table()
        print("\n=== Categorized Table ===")
        table.print_categorized_table()


def baseline_scores(rows, targets, projects, model, parse_type_str):
    expected_slots = {
        (projects[target["project"]], target["file"], target["target"], param): label
        for target in targets if target["project"] in projects
        for param, label in target["labels"].items()
    }
    counts = {match: [0] * len(RANKS) for match in MATCH_KEYS}
    seen = set()
    for row in rows:
        identity = row["repo_name"], row["file_path"], row["target"]
        params, labels, predictions = row["params"], row["expects"], row["predictions"]
        if (not params or len(labels) != len(params) or not predictions
                or any(len(vector) != len(params) for vector in predictions)
                or (model == "tiger" and (len(params) != 1 or labels[0] is None))):
            raise ValueError(f"Invalid prediction record for {identity}")
        indices = []
        for index, (param, label) in enumerate(zip(params, labels)):
            key = (*identity, param)
            if label is None and model == "typet5" and param == RETURN and key not in expected_slots:
                continue
            if label is None or expected_slots.get(key) != label or key in seen:
                raise ValueError(f"Unexpected, duplicate, or mismatched slot {key}")
            seen.add(key)
            indices.append(index)
        if not indices:
            raise ValueError(f"Prediction record has no labeled slots for {identity}")
        expected = [parse_type_str(labels[index]).normalized() for index in indices]
        vectors = [[vector[index] for index in indices] for vector in predictions[:max(RANKS)]]
        for match, ranking in ranking_matches(vectors, expected, parse_type_str):
            slot_hits, _ = match_counts(ranking, len(expected))
            for rank, hits in enumerate(slot_hits):
                counts[match][rank] += sum(hits)
    if not expected_slots or seen != expected_slots.keys():
        raise ValueError("Predictions do not cover the frozen annotation slots")
    return len(seen), counts


def print_baseline(baseline, targets, domain, parse_type_str):
    from evaluation.print_table import extract_top_k, format_percent

    manifest = load_json(targets)
    report = load_json(baseline / "run_report.json")
    model = report["model"]
    model_names = {"tiger": "Tiger", "typet5": "TypeT5"}
    if model not in model_names or report["status"] != "complete":
        raise ValueError("Expected a complete TIGER or TypeT5 baseline run")
    if report["manifest_sha256"] != manifest_hash(targets):
        raise ValueError("The selected targets differ from the baseline run")

    domains = [name for name in SPECS if name in report["domains"]] if domain == "all" else [domain]
    if not domains or any(name not in report["domains"] for name in domains):
        raise ValueError(f"No completed results for {domain}")
    for name in domains:
        projects = {project["id"]: project["repo"]
                    for project in manifest["projects"] if project["domain"] == name}
        path = baseline / name / "prediction" / model_names[model] / "transformed_result.json"
        total, counts = baseline_scores(load_json(path), manifest["targets"], projects, model, parse_type_str)
        print(f"{model_names[model]} on {name} ({total} labeled slots)")
        for match, hits in counts.items():
            values = [f"Top-{k} {format_percent(count / total * 100)} ({count}/{total})"
                      for k, count in zip((1, 3, 5), extract_top_k(hits))]
            print(f"  {match}  " + "  ".join(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--results", type=Path, default=ROOT / "data" / "cdtypes" / "pilot-typecare")
    inputs.add_argument("--baseline", type=Path, help="Completed TIGER or TypeT5 candidate directory")
    parser.add_argument("--targets", type=Path, help="Frozen manifest for --baseline")
    parser.add_argument("--domain", choices=("all", *SPECS), default="all")
    args = parser.parse_args()
    if (args.baseline is None) != (args.targets is None):
        parser.error("--baseline and --targets must be used together")

    sys.path.insert(0, str(ROOT))
    from evaluation.print_table import PrintTable
    from typet5.type_check import parse_type_str

    if args.baseline is not None:
        try:
            print_baseline(args.baseline, args.targets, args.domain, parse_type_str)
        except (OSError, KeyError, ValueError, SyntaxError) as error:
            parser.error(f"{args.baseline}: {error}")
        return

    domains = list(SPECS) if args.domain == "all" else [args.domain]
    results = {}
    for domain in domains:
        directory = args.results / domain
        try:
            report = load_json(directory / "run_report.json")
            if report["status"] != "complete":
                raise ValueError(f"Run has status {report['status']!r}")
            rows = load_json(directory / "ranked_predictions.json")
            if not rows or len(rows) != report["targets"]:
                raise ValueError("Ranked predictions do not cover the reported targets")
            results[domain] = CrossDomainScores(rows, parse_type_str)
        except (OSError, KeyError, ValueError, SyntaxError) as error:
            parser.error(f"{directory}: {error}")

    for index, (domain, scores) in enumerate(results.items()):
        if index:
            print()
        print(f"CrossDomainTypes4Py ({domain})")
        print()
        table = PrintTable(scores, None, None)
        print("=== Main Table ===")
        table.print_main_table()
        print()
        print("=== Function Signature Table ===")
        table.print_signature_table()
        print()
        print("=== Param and Return Type Table ===")
        table.print_param_return_table()
        print()
        print("=== Categorized Table ===")
        table.print_categorized_table()
        print("This table uses TIGER and TypeGen results in the original evaluator.")


if __name__ == "__main__":
    main()
