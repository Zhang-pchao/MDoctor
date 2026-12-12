"""Assess prespecified CV checks separately on each evaluation history."""
import hashlib
import math
import struct
from collections.abc import Sequence
from pathlib import Path

from .alignment import aligned_points
from .assessment_plan import register_assessment
from .cv import _reference, _regular_rows
from .io import Source
from .sampling import Point, _contains, _counts
from .witness import witness


def _state(x, states, period):
    for name in ("A", "B"):
        if _contains(x, states[name], period):
            return name
    return "other"


def _labels(points, field, plan):
    if field is None:
        return None
    values = ([], [], [])
    cross = {str(k): {"A": 0, "B": 0, "other": 0} for k in range(3)}
    for p in points:
        if not p.data and "label_grid" in plan:
            continue
        k = int(p.data[field])
        values[k].append(p.value)
        cross[str(k)][p.state] += 1
    criteria = plan["reference"]
    ref = _reference(field, values, cross, plan["period"], direction=criteria.get("direction"))
    matched = sum(map(len, values))
    if "label_grid" in plan:
        ref.update(matched_rows=matched, omitted_coordinate_rows=len(points) - matched)
        if not matched:
            ref["reason"] = "No external labels on this saved grid."
    unassigned = len(values[2]) / matched if matched else None
    enough = (
        min(len(values[0]), len(values[1])) >= criteria["min_per_class"]
        and unassigned <= criteria["max_unassigned"]
    )
    score = ref.get("directional_auc")
    ref.update(
        unassigned_fraction=unassigned,
        class_support=enough,
        directional_auc=score,
        meets_rank=score >= criteria["min_auc"] if enough and score is not None else None,
    )
    return ref


def _screen(plan, points, *, states=None, stride=1, field=None):
    ref = _labels(points, field or plan.get("reference", {}).get("field"), plan)
    dwell = plan.get("min_dwell", 0)
    return {
        "rows": len(points),
        "stride": stride,
        "interval": plan["interval"] * stride,
        "min_dwell": dwell,
        "states": states or plan["states"],
        "support": _counts(points, dwell),
        "reference": ref,
    }


def _signature(screen):
    ref = screen["reference"]
    return {
        "return_observed": screen["support"]["round_trips"] > 0,
        "class_support": ref and ref["class_support"],
        "meets_rank": ref and ref["meets_rank"],
    }


def _pair(kind, baseline, variant, **selection):
    x, y = baseline["support"], variant["support"]
    equal = math.isclose(x["end"] - x["start"], y["end"] - y["start"], rel_tol=1e-6)
    a, b = _signature(baseline), _signature(variant)
    return {
        "kind": kind,
        "baseline": baseline,
        "variant": variant,
        "equal_duration": equal,
        "changed": [key for key in a if a[key] != b[key]],
        "trip_difference": y["round_trips"] - x["round_trips"] if equal else None,
        **selection,
    }


def _contrast(kind, base, variant, before, after, **options):
    item = _pair(kind, base, variant, **options)
    a, b = base["support"], variant["support"]
    if kind != "dwell" or a["visits"] != b["visits"]:
        w = witness(before, after, base["min_dwell"], variant["min_dwell"])
        if w is not None:
            if w["round_trips"]["gained"] - w["round_trips"]["lost"] != item["trip_difference"]:
                raise ValueError("Inconsistent event accounting on matched observations.")
            item["witness"] = w
        elif item["trip_difference"]:
            raise ValueError("Missing event accounting on matched observations.")
    return item


def _comparisons(plan, points, base, grids):
    n = len(points)
    for states in plan.get("variants", []):
        other = [
            Point(p.line, p.time, p.value, _state(p.value, states, plan["period"]), p.data)
            for p in points
        ]
        yield _contrast("boundary", base, _screen(plan, other, states=states), points, other)
    for dwell in plan.get("dwells", []):
        variant = dict(base, min_dwell=dwell, support=_counts(points, dwell))
        yield _contrast("dwell", base, variant, points, points)
    for stride in plan.get("strides", []):
        all_phases = plan.get("phase_mode") == "all"
        if stride >= n and not all_phases:
            raise ValueError(f"Need at least {stride + 1} rows for stride {stride}.")
        unresolved, counts, differences = [], [], []
        for phase in range(stride if all_phases else 1):
            if phase + stride >= n:
                unresolved.append(phase)
                continue
            tail = (n - 1 - phase) % stride
            dense = points[phase : n - tail] if phase or tail else points
            sampled = points[phase::stride]
            matched = _screen(plan, dense) if dense is not points else base
            variant = _screen(plan, sampled, stride=stride)
            pair = _contrast(
                "stride",
                matched,
                variant,
                dense,
                sampled,
                phase=phase,
                excluded_head_rows=phase,
                excluded_tail_rows=tail,
            )
            counts.append(variant["support"]["round_trips"])
            differences.append(pair["trip_difference"])
            yield pair
        grids.append(
            {
                "stride": stride,
                "mode": "all" if all_phases else "first",
                "resolved": len(counts),
                "unresolved_phases": unresolved,
                "trip_range": [min(counts), max(counts)] if counts else None,
                "difference_range": [min(differences), max(differences)] if counts else None,
            }
        )
    blocks = plan.get("blocks", 1)
    if blocks > 1:
        if n < 2 * blocks:
            raise ValueError("Each non-overlapping block needs at least two saved rows.")
        first = _screen(plan, points[: n // blocks])
        for i in range(1, blocks):
            other = _screen(plan, points[i * n // blocks : (i + 1) * n // blocks])
            yield _pair("block", first, other, block_index=i)
    for ref in plan.get("alternative_labels", []):
        yield _pair("label", base, _screen(plan, points, field=ref["field"]))


def _history(plan, parent, path, seen, label_path):
    points, grids = [], []
    observations = bytearray()
    if isinstance(path, Source):
        info, flags = {}, set()
        rows = _regular_rows(
            path,
            plan["coordinate"],
            plan["interval"],
            plan["period"],
            plan.get("reference", {}).get("field"),
            info,
            flags,
            extra_labels=[r["field"] for r in plan.get("alternative_labels", [])],
            clock_info=info,
        )
    else:
        rows, info, flags = aligned_points(plan, path, label_path)
    for line, time, q, data in rows:
        points.append(Point(line, time, q, _state(q, plan["states"], plan["period"]), data))
        # Ignore time origin, comments, signed zero, label and print-format changes.
        observations.extend(struct.pack(">d", q or 0.0))
    if info.get("declared_time_unit", plan["time_unit"]) != plan["time_unit"]:
        raise ValueError("Conflicting time_unit metadata. Check the input units.")
    digest = hashlib.sha256(observations).hexdigest()
    prefix_matches = []
    for other, series in seen.items():
        if observations == series:
            raise ValueError("Duplicate coordinate series. Verify independent parent histories.")
        if observations.startswith(series) or series.startswith(observations):
            prefix_matches.append(other)
    seen[parent] = observations
    base = _screen(plan, points)
    return {
        **info,
        "parent": parent,
        "coordinate_sha256": digest,
        "possible_shared_prefix": prefix_matches,
        "bias_columns_detected": "bias_columns" in flags,
        "baseline": base,
        "comparisons": list(_comparisons(plan, points, base, grids)),
        "stride_grids": grids,
    }


def _change(pair, ref, against=None):
    before, after = [_signature(pair[key]) for key in ("baseline", "variant")]
    fields = pair["changed"]
    return {
        "kind": pair["kind"],
        "ref": ref,
        "against": against,
        "equal_duration": pair["equal_duration"],
        "changed": fields,
        "evidence": pair["kind"]
        + " · "
        + ", ".join(f"{key} {before[key]} to {after[key]}" for key in fields)
        + f" at {ref}",
    }


def _decision(histories):
    changes = []
    first_count = None
    equal_durations = True
    insufficient = []
    if len(histories) < 2:
        insufficient.append("Only one evaluation parent. Check a separate held-out history.")
    if histories[0]["baseline"]["reference"] is None:
        insufficient.append("No independent labels. State discrimination is untested.")
    screens = []
    for i, h in enumerate(histories):
        base = h["baseline"]
        base_ref = f"/histories/{i}/baseline"
        screens.append(base)
        if any(g["unresolved_phases"] for g in h["stride_grids"]):
            insufficient.append(
                f"History {h['parent']} has phases with fewer than two observations."
            )
        if h["possible_shared_prefix"]:
            insufficient.append(
                f"History {h['parent']} shares a complete coordinate prefix. Check parent identity."
            )
        if i:
            pair = _pair("parent", histories[0]["baseline"], base)
            equal_durations &= pair["equal_duration"]
            if pair["changed"]:
                changes.append(_change(pair, base_ref, "/histories/0/baseline"))
        for j, pair in enumerate(h["comparisons"]):
            screens.extend([pair["baseline"], pair["variant"]])
            ref = f"/histories/{i}/comparisons/{j}"
            # Check trimming or a shorter first block separately from the stride/block contrast.
            if pair["baseline"] is not base:
                window = _pair("window", base, pair["baseline"])
                if window["changed"]:
                    changes.append(_change(window, ref + "/baseline", base_ref))
            if pair["changed"]:
                changes.append(_change(pair, ref))
            if pair["trip_difference"] and first_count is None:
                diff = pair["trip_difference"]
                first_count = {
                    "kind": pair["kind"],
                    "ref": ref,
                    "trip_difference": diff,
                    "evidence": f"{pair['kind']} · round trip difference {diff:+d} at {ref}",
                }
    if any(s["reference"] and s["reference"]["reason"] for s in screens):
        insufficient.append("Linear rank unavailable. Check periodicity and both label counts.")
    if any(s["reference"] and not s["reference"]["class_support"] for s in screens):
        insufficient.append("Label counts or unassigned fraction fail the registered limits.")
    first_change = next((c for c in changes if c["equal_duration"]), None)
    first_scope = next((c for c in changes if not c["equal_duration"]), None)
    if first_scope and not first_change:
        insufficient.append(
            "Outcomes differ across unequal spans. Check matched observation windows."
        )
    gates = [_signature(s) for s in screens]
    if insufficient:
        status = "insufficient_evidence"
    elif first_change:
        status = "sensitive"
    elif all(g["return_observed"] and g["meets_rank"] for g in gates):
        status = "reproduced"
    else:
        status = "insufficient_evidence"
    if not any(g["return_observed"] for g in gates):
        insufficient.append("No observed round trip at any checked setting.")
    if all(g["meets_rank"] is False for g in gates):
        insufficient.append("No history meets the specified directional ranking threshold.")
    if status == "insufficient_evidence" and not insufficient:
        insufficient.append("Support did not persist in every requested time window.")
    return {
        "status": status,
        "reasons": insufficient,
        "equal_parent_durations": equal_durations,
        "first_scope_change": first_scope,
        "first_change": first_change,
        "first_count_change": first_count,
    }


def assess_cv(
    plan: dict,
    tables: Sequence[str | Path],
    *,
    expected_sha256: str | None = None,
    labels: Sequence[str | Path] | None = None,
) -> dict:
    """Read one stable segment per evaluation parent. No cross-parent pooling."""
    report = register_assessment(plan)
    if expected_sha256 is not None and expected_sha256 != report["plan_sha256"]:
        raise ValueError("Assessment does not match the registered plan digest.")
    plan = report["plan"]
    if (
        isinstance(tables, (str, bytes))
        or not isinstance(tables, Sequence)
        or (len(tables) != len(plan["parents"]))
    ):
        raise ValueError("Supply one table per evaluation parent, in declared order.")
    if labels is None:
        if "label_time_unit" in plan:
            raise ValueError("Supply one external label table per parent with --labels.")
        labels = [None] * len(tables)
    elif (
        isinstance(labels, (str, bytes))
        or not isinstance(labels, Sequence)
        or "label_time_unit" not in plan
        or len(labels) != len(tables)
        or any(not isinstance(p, (str, Path)) for p in labels)
        or any(isinstance(p, Source) for p in tables)
    ):
        raise ValueError("Supply label_time_unit and one external label table per parent.")
    if labels[0] is not None:
        if len({(stat.st_dev, stat.st_ino) for stat in (Path(p).stat() for p in labels)}) != len(
            labels
        ):
            raise ValueError("Supply a separate external label table for each parent.")
    seen = {}
    histories = [
        _history(plan, parent, path, seen, label_path)
        for parent, path, label_path in zip(plan["parents"], tables, labels, strict=True)
    ]
    if len({h.get("clock") for h in histories}) != 1:
        raise ValueError("Do not mix step and time axes across evaluation histories.")
    step_unit = plan["time_unit"].casefold() in {"step", "steps"}
    if (histories[0]["clock"] == "step") != step_unit:
        raise ValueError("Use step units for a step index. No physical time conversion is applied.")
    return {
        **report,
        "kind": "assessment",
        "histories": histories,
        **_decision(histories),
        "limitations": [
            "Unweighted saved observations only. No conclusion about equilibrium, kinetics or CV forces.",
            "Units, estimator, label independence and parent lineage are declarations. Verify them separately.",
            "Reproduced applies only to the declared return and directional rank checks. Counts can vary.",
        ],
    }
