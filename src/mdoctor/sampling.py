"""Two-state observations on ordered, explicitly selected trajectory records."""
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from math import isclose, isfinite, ulp
from pathlib import Path

from .io import CLOCK_NAMES, Source, read_lines
from .model import SCHEMA_VERSION, VERSION

_STATES = ("A", "B", "other")
_MAX_ROWS = 500_000


def _number(value, key, *, positive=False):
    if type(value) not in (float, int) or not -1e100 < value < 1e100 or (positive and value <= 0):
        raise ValueError(f"Invalid finite value for {key}.")
    return float(value)


def _label(value, name):
    if (
        not isinstance(value, str)
        or not value.isprintable()
        or not value.strip()
        or len(value) > 128
    ):
        raise ValueError(f"Expected a nonempty {name}.")
    return value


def _contains(x, interval, period):
    lo, hi = interval
    if period is None:
        return lo <= x < hi
    return (x - lo) % period < (hi - lo) % period


def _validate(spec, count):
    keys = {
        "version",
        "coordinate",
        "states",
        "period",
        "interval",
        "time_unit",
        "start",
        "stop",
        "min_dwell",
        "blocks",
        "sources",
        "observable",
        "weights",
        "target_ensemble",
        "uncertainty_goal_kj_mol",
    }
    if (
        not isinstance(spec, dict)
        or spec.keys() - keys
        or not isinstance(spec.get("version"), int)
        or isinstance(spec.get("version"), bool)
        or spec["version"] != 1
    ):
        raise ValueError("Expected a version 1 objective with supported keys.")
    _label(spec.get("coordinate"), "coordinate")
    _label(spec.get("time_unit"), "time_unit")
    _number(spec.get("interval"), "interval", positive=True)
    if _number(spec.get("min_dwell", 0), "min_dwell") < 0:
        raise ValueError("min_dwell must be nonnegative.")
    if _number(spec.get("start", -1e99), "start") >= _number(spec.get("stop", 1e99), "stop"):
        raise ValueError("Expected start < stop.")
    blocks = spec.get("blocks", 4)
    if not isinstance(blocks, int) or isinstance(blocks, bool) or not 1 <= blocks <= 64:
        raise ValueError("Expected 1 to 64 diagnostic blocks.")
    period = spec.get("period")
    if period is not None:
        _number(period, "period", positive=True)
    states = spec.get("states")
    if not isinstance(states, dict) or set(states) != {"A", "B"}:
        raise ValueError("Supply two interval states A and B.")
    for interval in states.values():
        if not isinstance(interval, list) or len(interval) != 2:
            raise ValueError("States use half-open [low,high) pairs.")
        lo, hi = (_number(x, "state bound") for x in interval)
        if (period is None and lo >= hi) or (period is not None and not 0 < abs(lo - hi) < period):
            raise ValueError("Invalid interval or ambiguous periodic width.")
    if any(_contains(states[a][0], states[b], period) for a, b in (("A", "B"), ("B", "A"))):
        raise ValueError("State intervals overlap.")
    if spec.get("observable", "support") not in ("support", "delta_f"):
        raise ValueError("Unknown observable.")
    if "weights" in spec and (
        not isinstance(spec["weights"], dict) or spec.get("observable") != "delta_f"
    ):
        raise ValueError("Weights require a delta_f objective and an explicit configuration.")
    if spec.get("observable") == "delta_f":
        _label(spec.get("target_ensemble"), "target_ensemble")
    if "uncertainty_goal_kj_mol" in spec:
        _number(spec["uncertainty_goal_kj_mol"], "uncertainty_goal_kj_mol", positive=True)
    sources = spec.get("sources", [{"run": "run-1"}] if count == 1 else [])
    if not isinstance(sources, list) or len(sources) != count or not 1 <= count <= 128:
        raise ValueError("Supply one source descriptor per table, up to 128.")
    for desc in sources:
        if not isinstance(desc, dict) or desc.keys() - {
            "run",
            "bias_group",
            "walker",
            "branch",
            "time_scale",
        }:
            raise ValueError("Invalid source descriptor.")
        _label(desc.get("run"), "run")
        for key in ("bias_group", "walker", "branch"):
            if key in desc:
                _label(desc[key], key)
        if "walker" in desc and "bias_group" not in desc:
            raise ValueError("Declare the shared bias_group for walkers.")
        _number(desc.get("time_scale", 1), "time_scale", positive=True)
    return sources


@dataclass(slots=True)
class Point:
    line: int
    time: float
    value: float
    state: str
    data: dict


def _table_records(
    path, coord, bias, info, flags, *, metadata=None, extra_columns=(), clock_info=None
):
    fields = None
    with nullcontext(path) if isinstance(path, Source) else read_lines(path) as source:
        for line, raw in source:
            text = raw.strip()
            if not text:
                continue
            parts = text.split()
            if clock_info is not None and parts[:3] == ["#!", "SET", "time_unit"]:
                if (
                    len(parts) != 4
                    or clock_info.setdefault("declared_time_unit", parts[3]) != parts[3]
                ):
                    raise ValueError(f"Invalid or conflicting time_unit at line {line}.")
            if metadata is not None and parts[:2] == ["#!", "SET"]:
                metadata(line, parts)
            if parts[:2] == ["#!", "FIELDS"]:
                columns = parts[2:]
            elif (text.lstrip("# ").split(maxsplit=1) or [""])[0] in CLOCK_NAMES:
                columns = text.lstrip("# ").split()
            elif text.startswith("#"):
                continue
            else:
                columns = None
            if columns is not None:
                if (
                    not columns
                    or columns[0] not in CLOCK_NAMES
                    or len(columns) > 4096
                    or len(columns) != len(set(columns))
                    or coord not in columns
                ):
                    raise ValueError(f"Missing or ambiguous time or coordinate at line {line}.")
                if fields is not None:
                    if columns != fields:
                        raise ValueError(f"Changed column order or definition at line {line}.")
                    yield line, None, None, None
                if clock_info is not None:
                    clock_info["clock"] = "time" if columns[0] == "time" else "step"
                fields = columns
                column = fields.index(coord)
                indices = {
                    key: fields.index(key) for key in (bias, *extra_columns) if key in fields
                }
                if any(key.endswith((".bias", ".rbias")) for key in fields):
                    flags.add("bias_columns")
                if any(key.endswith(".rbias") for key in fields):
                    flags.add("metadynamics_columns")
                if any(key.endswith(".bias") and key != bias for key in fields):
                    flags.add("additional_bias")
                continue
            if fields is None or len(parts) != len(fields):
                raise ValueError(f"Missing header or malformed row at line {line}.")
            try:
                values = [float(v) for v in parts]
            except ValueError:
                raise ValueError(f"Invalid numeric record at line {line}.") from None
            if not all(isfinite(v) and abs(v) < 1e100 for v in values):
                raise ValueError(f"Invalid or non-finite observation at line {line}.")
            if clock_info is not None and clock_info["clock"] == "step":
                if not values[0].is_integer() or abs(values[0]) >= 2**53:
                    raise ValueError(f"Use integer step indices below 2**53 at line {line}.")
            data = {key: values[i] for key, i in indices.items()}
            yield line, values[0], values[column], data
    info.update(name=source.name, sha256=source.sha256, bytes_read=source.bytes_read)


def _xvg_records(path, spec, desc, info, flags):
    from .xvg import read_xvg

    meta, rows = read_xvg(path)
    if (
        meta["coordinate"] != spec["coordinate"]
        or meta["time_unit"] != spec["time_unit"]
        or desc.get("time_scale", 1) != 1
    ):
        raise ValueError("Match the XVG coordinate and time unit exactly and use time_scale=1.")
    info.update({key: meta[key] for key in ("name", "sha256", "bytes_read", "value_unit")})
    if meta["coordinate"].endswith((".bias", ".rbias")):
        flags.add("bias_columns")
    for line, time, x in rows:
        yield line, time, x, {}


def _read(path, spec, desc):
    info = {}
    stretches = []
    current = []
    breaks = []
    skipped = total = 0
    coord = spec["coordinate"]
    bias = spec.get("weights", {}).get("bias_column")
    flags = set()
    period = spec.get("period")
    stream = (
        _xvg_records(path, spec, desc, info, flags)
        if Path(path).suffix.lower() == ".xvg"
        else _table_records(path, coord, bias, info, flags)
    )
    for line, clock, x, data in stream:
        if clock is None:
            breaks.append({"line": line, "kind": "repeated_header"})
            current = []
            if len(breaks) > 5000:
                raise ValueError("Too many segments. Select smaller inputs.")
            continue
        time = clock * desc.get("time_scale", 1)
        if abs(time) >= 1e99:
            raise ValueError(f"Clock outside supported range at line {line}.")
        if not spec.get("start", -1e99) <= time < spec.get("stop", 1e99):
            skipped += 1
            if current:
                breaks.append({"line": line, "kind": "window_exit"})
                current = []
            continue
        if current:
            dt = time - current[-1].time
            if dt <= 0 or not isclose(dt, spec["interval"], rel_tol=1e-6):
                kind = "interval_change" if dt > 0 else "clock_reset"
                if dt == 0:
                    kind = (
                        "equal_coordinate" if current[-1].value == x else "conflicting_coordinate"
                    )
                breaks.append({"line": line, "kind": kind})
                current = []
        if not current:
            current = []
            stretches.append(current)
        state = next((k for k, v in spec["states"].items() if _contains(x, v, period)), "other")
        current.append(Point(line, time, x, state, data))
        total += 1
        if total > _MAX_ROWS or len(breaks) > 5000:
            raise ValueError("Limit exceeded. Select a smaller window or separate segments.")
    if not stretches:
        raise ValueError("No observations in selected window.")
    return stretches, {
        **info,
        "membership": desc,
        "excluded": skipped,
        "boundaries": breaks,
        "signals": sorted(flags),
    }


def _meets_dwell(start, end, dwell):
    """Include a cutoff tie even after subtracting two large saved clocks."""
    duration = end - start
    if duration >= dwell:
        return True
    if not duration:
        return False
    # Each parsed endpoint can differ by half a unit in the last place.
    # Cap the allowance at the relative tolerance used for interval checks.
    tolerance = min((ulp(start) + ulp(end)) / 2, dwell * 1e-6)
    return isclose(duration, dwell, abs_tol=tolerance)


def _counts(points, dwell):
    counts = {s: 0 for s in _STATES}
    visits = {"A": 0, "B": 0}
    residence = {s: 0.0 for s in _STATES}
    ab = ba = 0
    last = None
    start = 0
    for i, p in enumerate(points):
        counts[p.state] += 1
        if i and points[i - 1].state == p.state:
            residence[p.state] += p.time - points[i - 1].time
        if i + 1 < len(points) and points[i + 1].state == p.state:
            continue
        if p.state != "other" and _meets_dwell(points[start].time, p.time, dwell):
            visits[p.state] += 1
            ab += int(last == "A" and p.state == "B")
            ba += int(last == "B" and p.state == "A")
            last = p.state
        start = i + 1
    return {
        "first_line": points[0].line,
        "last_line": points[-1].line,
        "start": points[0].time,
        "end": points[-1].time,
        "counts": counts,
        "visits": visits,
        "observed_residence": residence,
        "a_to_b": ab,
        "b_to_a": ba,
        "round_trips": min(ab, ba),
    }


def _segment(points, spec):
    dwell = spec.get("min_dwell", 0)
    n = len(points)
    k = min(n, spec.get("blocks", 4))
    return {
        **_counts(points, dwell),
        "first_coordinate": points[0].value,
        "last_coordinate": points[-1].value,
        "blocks": [_counts(points[n * i // k : n * (i + 1) // k], dwell) for i in range(k)],
    }


def _weight_result(spec, info, stretches):
    from .statistics import assess_weights

    cfg = spec.get("weights")
    reasons = []
    if not cfg:
        reasons.append("No explicit weight provider.")
    if "bias_group" in info["membership"]:
        reasons.append("A shared bias needs a joint estimator.")
    if len(stretches) != 1 or any(b["kind"] != "window_exit" for b in info["boundaries"]):
        reasons.append("Discontinuous recording or restart boundary.")
    if not any(s["round_trips"] for s in info["segments"]):
        reasons.append("No committed round trip in a continuous stretch.")
    if cfg and cfg.get("method") == "unbiased" and "bias_columns" in info["signals"]:
        reasons.append("Apparent bias columns conflict with an unbiased declaration.")
    if cfg and cfg.get("method") == "OPES_METAD":
        if "metadynamics_columns" in info["signals"]:
            reasons.append("MetaD columns require a separate estimator.")
        if "additional_bias" in info["signals"]:
            reasons.append("Additional bias columns need explicit target review.")
    if reasons:
        return {"status": "withheld", "reasons": reasons, "delta_f_kj_mol": None}
    return assess_weights(cfg, [[(p.state, p.data) for p in stretch] for stretch in stretches])


def analyze_sampling(spec: dict, paths: Sequence[str | Path]) -> dict:
    """Describe each source separately. Never pool segments, walkers or weights."""
    descriptions = _validate(spec, len(paths))
    results = []
    for path, desc in zip(paths, descriptions, strict=True):
        stretches, info = _read(path, spec, desc)
        info["segments"] = [_segment(chunk, spec) for chunk in stretches]
        if spec.get("observable") == "delta_f":
            info["estimate"] = _weight_result(spec, info, stretches)
        results.append(info)
    if len({r.get("value_unit") for r in results}) > 1:
        raise ValueError(
            "Use the same explicit XVG value units for every source. Do not mix formats."
        )
    comparisons = []
    for i, first in enumerate(results):
        for j, second in enumerate(results[i + 1 :], i + 1):
            same_run = all(
                first["membership"].get(k) == second["membership"].get(k)
                for k in ("run", "walker", "branch")
            )
            if first["sha256"] == second["sha256"]:
                comparisons.append({"sources": [i, j], "relation": "identical_content"})
            if same_run:
                left, right = first["segments"], second["segments"]
                if len(left) * len(right) > 10000:
                    comparisons.append({"sources": [i, j], "relation": "too_many_boundaries"})
                    continue
                relations = set()
                for a in left:
                    for b in right:
                        if a["end"] < b["start"] or b["end"] < a["start"]:
                            continue
                        if a["end"] == b["start"]:
                            pair = a["last_coordinate"], b["first_coordinate"]
                        elif b["end"] == a["start"]:
                            pair = b["last_coordinate"], a["first_coordinate"]
                        else:
                            relations.add("overlap")
                            continue
                        relations.add(
                            "same_boundary_value" if pair[0] == pair[1] else "boundary_disagreement"
                        )
                comparisons.extend({"sources": [i, j], "relation": r} for r in sorted(relations))
    support = {
        state: sorted(
            {
                s["membership"]["run"]
                for s in results
                if any(seg["visits"][state] for seg in s["segments"])
            }
        )
        for state in ("A", "B")
    }
    return {
        "kind": "sampling",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "objective": spec,
        "sources": results,
        "comparisons": comparisons,
        "runs_visiting": support,
        "round_trips": sum(seg["round_trips"] for r in results for seg in r["segments"]),
        "limitations": [
            "Each file is counted separately, including possible overlap. No pooled estimate.",
            "Run labels are declarations. Neither independence nor convergence was established.",
            "Requested uncertainty is not certified. Observed times are on the recorded clock.",
        ],
    }
