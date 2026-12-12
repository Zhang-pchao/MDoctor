"""Describe saved CV increments, committed returns and optional independent labels."""
from bisect import bisect_left, bisect_right
from math import isclose, pi, remainder, ulp
from pathlib import Path

from .io import CLOCK_NAMES, Source
from .model import SCHEMA_VERSION, VERSION
from .sampling import (
    _MAX_ROWS,
    Point,
    _contains,
    _counts,
    _label,
    _number,
    _table_records,
    _validate,
)


def _period_guard(field, period, bounds):
    """Check explicit metadata without choosing a period or evaluating expressions."""
    low, high = f"min_{field}", f"max_{field}"
    flags = {"periodic", f"periodic_{field}"}
    keys = flags | {low, high, "period", f"period_{field}"}
    constants = {"-pi": -pi, "pi": pi, "+pi": pi, "2pi": 2 * pi}

    def check(line, parts):
        if len(parts) < 3 or parts[2] not in keys:
            return
        key = parts[2]
        error = f"Verify period and metadata for {field} at line {line}."
        if len(parts) != 4:
            raise ValueError(error)
        value = parts[3].lower()
        if key in flags:
            expected = {"no", "false", "0"} if period is None else {"yes", "true", "1"}
            if value not in expected:
                raise ValueError(error)
            return
        if period is None:
            raise ValueError(error)
        try:
            number = constants[value] if value in constants else float(value)
        except ValueError:
            raise ValueError(error) from None
        if key in (low, high):
            if not abs(number) < 1e100 or bounds.setdefault(key, number) != number:
                raise ValueError(error)
            if len(bounds) == 2 and not isclose(bounds[high] - bounds[low], period, rel_tol=1e-6):
                raise ValueError(error)
        elif not isclose(number, period, rel_tol=1e-6):
            raise ValueError(error)

    return check


def _reference(field, values, cross, period, *, direction=None):
    """Directed, unweighted empirical rank discrimination. Ties receive half credit."""
    zeros, ones, unassigned = values
    auc = reason = None
    if not zeros or not ones:
        reason = "Need both independent reference classes 0 and 1."
    elif period is not None:
        reason = "Linear AUC depends on the cut of a periodic coordinate. Inspect state counts."
    else:
        zeros.sort()
        twice = sum(bisect_left(zeros, x) + bisect_right(zeros, x) for x in ones)
        total = 2 * len(zeros) * len(ones)
        auc = twice / total
    result = {
        "field": field,
        "counts": {"0": len(zeros), "1": len(ones), "2": len(unassigned)},
        "auc": auc,
        "reason": reason,
        "by_state": cross,
    }
    if direction is not None:
        score = auc
        if direction == "lower" and auc is not None:
            score = (total - twice) / total
        result["directional_auc"] = score
    return result


def _columns(field, reference):
    names = [_label(field, "field")]
    if reference is not None:
        names.append(_label(reference, "reference"))
    if len(set(names)) != len(names) or any(k in CLOCK_NAMES or k.split() != [k] for k in names):
        raise ValueError("Supply distinct non-clock column names without whitespace.")


def _regular_rows(
    path, field, interval, period, reference, info, flags, *, extra_labels=(), clock_info=None
):
    """Apply the same clock, wrap and label checks to every CV workflow."""
    bounds = {}
    check_metadata = _period_guard(field, period, bounds)
    rows, last = 0, None
    for line, t, x, extra in _table_records(
        path,
        field,
        reference,
        info,
        flags,
        metadata=check_metadata,
        extra_columns=extra_labels,
        clock_info=clock_info,
    ):
        if t is None:
            raise ValueError(f"Repeated header at line {line}. Select one continuous table.")
        if abs(t) >= 1e99:
            raise ValueError(f"Clock outside supported range at line {line}.")
        if rows >= _MAX_ROWS:
            raise ValueError(f"Select at most {_MAX_ROWS} rows.")
        if period is not None and ulp(x) > period / 1024:
            raise ValueError(f"Insufficient precision for periodic wrapping at line {line}.")
        if last is not None and (t <= last or not isclose(t - last, interval, rel_tol=1e-6)):
            raise ValueError(
                f"Irregular or reset clock at line {line}. Select one regular segment."
            )
        for name in (reference, *extra_labels) if reference is not None else ():
            if extra.get(name) not in (0, 1, 2):
                raise ValueError(f"Expected reference column {name} with 0, 1 or 2 at line {line}.")
        yield line, t, x, extra
        last = t
        rows += 1
    if len(bounds) == 1:
        raise ValueError("Need both periodic metadata bounds to check the declared period.")
    if rows < 2:
        raise ValueError("Need at least two recorded observations.")


def analyze_cv(
    path: str | Path | Source,
    *,
    field: str,
    interval: float,
    states: dict | None = None,
    period: float | None = None,
    reference: str | None = None,
    max_jump: float | None = None,
    min_dwell: float = 0.0,
    dwell_grid: list[float] | None = None,
) -> dict:
    """Inspect a single regular scalar table without deriving independent labels from the CV."""
    _columns(field, reference)
    interval = _number(interval, "interval", positive=True)
    if period is not None:
        period = _number(period, "period", positive=True)
    if max_jump is not None:
        max_jump = _number(max_jump, "max_jump", positive=True)
        if period is not None and max_jump > period / 2:
            raise ValueError("A minimum-image jump cannot exceed half the period.")
    min_dwell = _number(min_dwell, "min_dwell")
    if states is not None:
        _validate(
            dict(
                version=1,
                coordinate=field,
                time_unit="recorded",
                interval=interval,
                states=states,
                period=period,
                min_dwell=min_dwell,
            ),
            1,
        )
    elif min_dwell:
        raise ValueError("Supply states A and B to specify min_dwell.")

    levels = []
    if dwell_grid is not None:
        if states is None or not isinstance(dwell_grid, list) or not 1 <= len(dwell_grid) <= 8:
            raise ValueError("Supply both states and 1 to 8 dwell values.")
        levels = sorted({min_dwell, *(_number(d, "dwell") for d in dwell_grid)})
        if levels[0] < 0 or len(levels) < 2:
            raise ValueError(
                "Supply nonnegative dwells including a value different from min_dwell."
            )

    info, flags = {}, set()
    points = []
    values = ([], [], [])
    cross = None
    if reference is not None and states is not None:
        cross = {str(k): {"A": 0, "B": 0, "other": 0} for k in range(3)}
    first = last = previous = largest = largest_line = first_jump_line = None
    jumps = rows = 0
    for line, t, x, extra in _regular_rows(path, field, interval, period, reference, info, flags):
        if last is None:
            first = t
        else:
            dx = x - previous
            jump = abs(dx if period is None else remainder(dx, period))
            if largest is None or jump > largest:
                largest, largest_line = jump, line
            if max_jump is not None and jump > max_jump:
                jumps += 1
                if first_jump_line is None:
                    first_jump_line = line
        if states is not None:
            state = next((s for s, span in states.items() if _contains(x, span, period)), "other")
            points.append(Point(line, t, x, state, {}))
        if reference is not None:
            label = extra[reference]
            values[int(label)].append(x)
            if cross is not None:
                cross[str(int(label))][state] += 1
        rows += 1
        last, previous = t, x

    support = _counts(points, min_dwell) if points else None
    ref = _reference(reference, values, cross, period) if reference is not None else None
    sweep = []
    reasons = []
    for level in levels:
        totals = support if level == min_dwell else _counts(points, level)
        sweep.append(
            {"min_dwell": level, **{k: totals[k] for k in ("a_to_b", "b_to_a", "round_trips")}}
        )
    if len({x["round_trips"] for x in sweep}) > 1:
        reasons.append(
            "Round trips change across the declared dwell times. Check residence and recording cadence."
        )
    if largest == 0:
        reasons.append("No recorded change in the coordinate.")
    if jumps:
        reasons.append(
            "Saved increments exceed the specified threshold. Inspect cadence and wrapping."
        )
    if support is not None and not support["round_trips"]:
        reasons.append("No committed return across the declared state intervals.")
    if ref and ref["reason"] and (cross is None or not values[0] or not values[1]):
        reasons.append(ref["reason"])

    return {
        "kind": "cv",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        **info,
        "status": "review" if reasons else "observed",
        "reasons": reasons,
        "field": field,
        "rows": rows,
        "first_time": first,
        "last_time": last,
        "interval": interval,
        "period": period,
        "states": states,
        "min_dwell": min_dwell,
        "max_jump": max_jump,
        "largest_jump": largest,
        "largest_jump_line": largest_line,
        "jump_count": jumps if max_jump is not None else None,
        "first_jump_line": first_jump_line,
        "support": support,
        "dwell_sensitivity": sweep,
        "reference": ref,
        "bias_columns_detected": "bias_columns" in flags,
        "limitations": [
            "Unweighted observations on the saved grid only. No equilibrium or kinetic inference.",
            "Increments cannot establish differentiability, resolve aliasing or detect every hidden barrier.",
            "Returns depend on declared states and dwell. They do not establish adequate sampling.",
            "Independent labels must come from outside this coordinate. Their provenance cannot be verified here.",
        ],
    }
