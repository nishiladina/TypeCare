from tabulate import tabulate, SEPARATING_LINE


def extract_top_k(datas):
    return [datas[0], datas[2], datas[4]]


def format_percent(value):
    return "N/A" if value is None else f"{value:.1f}%"


def format_refined(value, difference):
    change = "N/A" if difference is None else f"{difference:+.1f}%"
    return f"({change}) {format_percent(value)}"


def metric_rows(model, metrics):
    return [[label] + [value for metric in metrics for value in extract_top_k(metric[index])]
            for label, index in ((model, 1), ("Ours", 3), ("Improve", 5))]


def join_model_rows(groups):
    rows = []
    for group in groups:
        if rows:
            rows.append(SEPARATING_LINE)
        rows.extend(group)
    return rows


class PrintTable:
    def __init__(self, typet5_analysis, typegen_analysis, tiger_analysis):
        self.typet5_analysis = typet5_analysis
        self.typegen_analysis = typegen_analysis
        self.tiger_analysis = tiger_analysis

    def model_analyses(self):
        return (
            ("TypeT5", self.typet5_analysis),
            ("Tiger", self.tiger_analysis),
            ("TypeGen", self.typegen_analysis),
        )

    def print_main_table(self):
        groups = []
        for name, analysis in self.model_analyses():
            if analysis is None:
                continue
            if name == "TypeT5":
                stats = analysis.return_arg_ret_top_k()
                metrics = [stats[match]["Total"] for match in ("Exact", "Base")]
            else:
                metrics = [analysis.return_top_k(), analysis.return_base_top_k()]
            before = [value for metric in metrics for value in extract_top_k(metric[1])]
            after = [value for metric in metrics for value in extract_top_k(metric[3])]
            change = [value for metric in metrics for value in extract_top_k(metric[5])]
            groups.append([
                [name] + [format_percent(value) for value in before],
                ["+Ours"] + [format_refined(value, gain) for value, gain in zip(after, change)],
            ])

        headers = [
            "Model", "Exact T1(%)", "Exact T3(%)", "Exact T5(%)",
            "Base T1(%)", "Base T3(%)", "Base T5(%)",
        ]
        print(tabulate(join_model_rows(groups), headers=headers, tablefmt="simple", stralign="right"))

    def print_signature_table(self):
        metrics = [self.typet5_analysis.return_top_k(), self.typet5_analysis.return_base_top_k()]
        headers = [
            "Model", "Exact Top-1", "Exact Top-3", "Exact Top-5",
            "Base Top-1", "Base Top-3", "Base Top-5",
        ]
        print(tabulate(metric_rows("TypeT5", metrics), headers=headers, tablefmt="simple",
                       stralign="right", missingval="N/A"))

    def print_param_return_table(self):
        groups = []
        for name, analysis in self.model_analyses():
            if analysis is None:
                continue
            stats = analysis.return_arg_ret_top_k()["Exact"]
            groups.append(metric_rows(name, [stats["Args"], stats["Returns"]]))
        headers = [
            "Model", "Param Top-1", "Param Top-3", "Param Top-5",
            "Return Top-1", "Return Top-3", "Return Top-5",
        ]
        print(tabulate(join_model_rows(groups), headers=headers, tablefmt="simple", stralign="right",
                       missingval="N/A"))

    def print_categorized_table(self):
        groups = []
        for name, analysis in (("Tiger", self.tiger_analysis), ("TypeGen", self.typegen_analysis)):
            if analysis is None:
                continue
            stats = analysis.return_categorized_top_k()
            groups.append(metric_rows(name, [stats["Elem"], stats["Param"], stats["User"]]))
        headers = [
            "Model",
            "Elem Top-1", "Elem Top-3", "Elem Top-5",
            "Param Top-1", "Param Top-3", "Param Top-5",
            "User Top-1", "User Top-3", "User Top-5",
        ]
        print(tabulate(join_model_rows(groups), headers=headers, tablefmt="simple", stralign="right",
                       missingval="N/A"))
