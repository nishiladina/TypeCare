"""Extract the six Tiger metrics using the original main-table evaluator methods."""


def author_table(analysis):
    # Same calls, tuple fields and Top-K indices as PrintTable.print_main_table.
    exact = analysis.return_top_k()
    base = analysis.return_base_top_k()
    labels = [f"{kind} T{k}" for kind in ("Exact", "Base") for k in (1, 3, 5)]
    rows = []
    for name, field in (("Tiger", 1), ("+ TypeCare", 3), ("Relative improvement (%)", 5)):
        values = [metrics[field][k - 1] for metrics in (exact, base) for k in (1, 3, 5)]
        rows.append({"Model": name, **dict(zip(labels, values))})
    return rows, {"Exact": exact, "Base": base}
