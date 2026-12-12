"""Compact, auditable human summaries of one-factor assessment contrasts."""


from .witness import witness_text


def _setting(kind, row, item):
    if kind == "boundary":
        return " · ".join(f"{k} [{lo:g}, {hi:g})" for k, (lo, hi) in sorted(row["states"].items()))
    if kind == "stride":
        return (
            f"stride ×{row['stride']} · phase {item['phase']} · "
            f"omitted {item['excluded_head_rows']} head / {item['excluded_tail_rows']} tail"
        )
    if kind == "block":
        return f"block 1 vs {item['block_index']+1}"
    if kind == "label":
        return f"labels {row['reference']['field']}"
    return f"dwell {row['min_dwell']:g}"


def _window(row):
    s = row["support"]
    text = f"round trips {s['round_trips']} [{s['start']}, {s['end']}]"
    ref = row["reference"]
    if ref:
        rank = ref["directional_auc"]
        text += f" · rank {rank:.4g}" if rank is not None else " · rank withheld"
    return text


def assessment_rows(report):
    plan = report["plan"]
    yield "Assessment", report["status"]
    yield "Target", plan["target"]
    yield "Observable", f"{plan['coordinate']} ({plan['value_unit']}) · {plan['estimator']}"
    if "bead_index" in plan:
        yield "Bead index", str(plan["bead_index"])
    if plan["period"] is not None:
        yield "Period", str(plan["period"])
    yield "Clock", f"{plan['interval']:g} {plan['time_unit']} between observations"
    yield "Plan SHA-256", report["plan_sha256"]
    if "histories" not in report:
        return
    if not report["equal_parent_durations"]:
        yield "Parent histories", "Unequal spans. Compare each screen separately."
    for reason in report["reasons"]:
        yield "Evidence gap", reason
    for label, key in [
        ("First decision change", "first_change"),
        ("First scope change", "first_scope_change"),
        ("First count change", "first_count_change"),
    ]:
        item = report[key]
        if item:
            tail = " · unequal spans" if item.get("equal_duration") is False else ""
            yield label, item["evidence"] + tail
    change = report["first_change"] or report["first_scope_change"]
    if change:
        yield (
            "Next check",
            {
                "boundary": "Compare the rows near the two state boundaries against an independent state definition.",
                "dwell": "Check contiguous residence near the dwell cutoff and the saved spacing.",
                "block": "Inspect support in each window and the excluded block crossings.",
                "window": "Check the lost evidence at the window edges before comparing outcomes.",
                "stride": "Inspect the skipped records for short visits at the original cadence.",
                "parent": "Check parent lineage, initial conditions and state coverage separately.",
                "label": "Review disagreements between independent label sources.",
            }[change["kind"]],
        )
    elif report["status"] == "reproduced":
        yield "Next check", "Check for a slower companion observable outside this coordinate."
    base = report["histories"][0]["baseline"]
    yield "Original states", _setting("boundary", base, {}) + f" · dwell {base['min_dwell']:g}"
    if "reference" in plan:
        ref = plan["reference"]
        yield "Labels", f"{ref['field']} · {ref['provenance']}"
        if "min_auc" in ref:
            yield (
                "Ranking rule",
                f"Class 1 {ref['direction']} · directional AUC ≥ {ref['min_auc']:g}",
            )
    for h in report["histories"]:
        row = h["baseline"]
        yield h["parent"], f"{h['name']} · {row['rows']} rows · " + _window(row)
        source = h.get("label_source", {})
        if "grid" in source:
            yield (
                "Label grid",
                (
                    f"{source['matched_rows']} matched · omitted "
                    f"{source['omitted_coordinate_rows']} coordinate rows and "
                    f"{source['omitted_label_rows']} label rows"
                ),
            )
        if h["bias_columns_detected"]:
            yield "Bias fields", "Detected. All checks use raw saved rows."
        ref = row["reference"]
        if ref:
            c = ref["counts"]
            yield (
                "Label counts",
                f"0 = {c['0']} · 1 = {c['1']} · unassigned {c['2']} ({ref['unassigned_fraction']:.1%})",
            )
            if ref["reason"]:
                yield "Rank withheld", ref["reason"]
        for grid in h["stride_grids"]:
            if grid["mode"] == "all":
                yield (
                    f"Stride ×{grid['stride']} phases",
                    f"Trip range {grid['trip_range']} · matched difference range {grid['difference_range']} "
                    f"· unresolved {grid['unresolved_phases']}",
                )
        for item in h["comparisons"]:
            left, right = item["baseline"], item["variant"]
            text = f"{_window(left)} → {_window(right)}"
            if right["reference"] and not right["reference"]["class_support"]:
                text += " · insufficient label support"
            if not item["equal_duration"]:
                text += " · unequal spans, count difference withheld"
            if item["changed"]:
                text += " · changed " + ", ".join(item["changed"])
            yield _setting(item["kind"], right, item), text
            if item.get("witness"):
                yield "Changed events", witness_text(item["witness"])
