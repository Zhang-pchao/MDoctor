"""Empirical histogram intersections on a declared umbrella coordinate."""

from bisect import bisect_right
from collections.abc import Sequence
from fractions import Fraction
from itertools import combinations, pairwise
from math import isclose, pi, ulp
from pathlib import Path

from .io import CLOCK_NAMES, STEP_NAMES, read_lines
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number
from .xvg import read_xvg

_KEYS = {
    "version",
    "coordinate",
    "value_unit",
    "time_unit",
    "interval",
    "period",
    "range",
    "bins",
    "threshold",
    "windows",
}
_CLOCKS = CLOCK_NAMES


def _grid(spec: dict, n: int) -> list[float]:
    if not isinstance(spec, dict) or set(spec) - {"clock_atol"} != _KEYS:
        raise ValueError("Supply all fields of the version 1 window specification.")
    if (
        isinstance(spec["version"], bool)
        or not isinstance(spec["version"], int)
        or spec["version"] != 1
    ):
        raise ValueError("Expected window specification version 1.")
    for key in ("coordinate", "time_unit", "value_unit"):
        label = _label(spec[key], key)
        if label != label.strip():
            raise ValueError("Remove surrounding whitespace from labels.")
    if spec["coordinate"] in _CLOCKS:
        raise ValueError("Use a coordinate distinct from the recording clock.")
    if spec["time_unit"] not in {"fs", "ps", "ns", "us", "ms", "s", "step"}:
        raise ValueError("Expected a supported time unit or step.")
    interval = _number(spec["interval"], "interval", positive=True)
    if spec["time_unit"] == "step" and not interval.is_integer():
        raise ValueError("Expected an integer step interval.")
    tolerance = _number(spec.get("clock_atol", 0), "clock_atol")
    if not 0 <= tolerance <= 0.01 * interval or (spec["time_unit"] == "step" and tolerance):
        raise ValueError("Use clock_atol up to 1% of the saved interval, or zero for steps.")
    if _number(spec["threshold"], "threshold", positive=True) > 1:
        raise ValueError("Select an overlap threshold in (0, 1].")
    bins = spec["bins"]
    if not isinstance(bins, int) or not 2 <= bins <= 2048:
        raise ValueError("Use 2 to 2048 bins.")
    if not isinstance(spec["range"], list) or len(spec["range"]) != 2:
        raise ValueError("Supply one common [low, high] range.")
    low, high = (_number(v, "range") for v in spec["range"])
    if low >= high:
        raise ValueError("Expected increasing histogram bounds.")
    a, b = Fraction(str(low)), Fraction(str(high))
    if spec["period"] is not None:
        period = _number(spec["period"], "period", positive=True)
        if b - a != Fraction(str(period)):
            raise ValueError("The declared histogram range must span exactly one period.")
    windows = spec["windows"]
    if not isinstance(windows, list) or len(windows) != n or not 2 <= n <= 128:
        raise ValueError("Supply one file per window for 2 to 128 windows.")
    seen = set()
    previous = None
    for w in windows:
        if not isinstance(w, dict) or set(w) != {"id", "center"}:
            raise ValueError("Each window needs an id and center.")
        name = _label(w["id"], "window id")
        if name in seen or name.strip() != name:
            raise ValueError("Supply unique window IDs without surrounding whitespace.")
        seen.add(name)
        center = _number(w["center"], "center")
        if (
            not low <= center <= high
            or (spec["period"] is not None and center == high)
            or (previous is not None and center <= previous)
        ):
            raise ValueError("Supply strictly increasing centers within the histogram range.")
        previous = center

    # Avoid moving a decimal edge (e.g. 0.3) by repeated floating-point additions.
    edges = [float(a + (b - a) * i / bins) for i in range(bins + 1)]
    if any(x >= y for x, y in pairwise(edges)):
        raise ValueError("Some histogram edges are indistinguishable at this precision.")
    return edges


def _period_metadata(tokens, spec, line):
    coordinate = spec["coordinate"]
    key = tokens[2] if len(tokens) > 2 else ""
    fields = {
        "period": spec["period"],
        "periodic": True,
        f"periodic_{coordinate}": True,
        f"min_{coordinate}": spec["range"][0],
        f"max_{coordinate}": spec["range"][1],
    }
    if key not in fields:
        return
    if spec["period"] is None or len(tokens) != 4:
        raise ValueError(f"Unexpected periodic metadata at line {line}.")
    value = tokens[3].lower()
    if fields[key] is True:
        matches = value in {"true", "yes", "1"}
    else:
        constants = {"-pi": -pi, "pi": pi, "+pi": pi, "2pi": 2 * pi}
        try:
            observed = constants[value] if value in constants else float(value)
        except ValueError:
            raise ValueError(f"Invalid periodic metadata at line {line}.") from None
        matches = observed == fields[key]
    if not matches:
        raise ValueError(f"Conflicting periodic metadata at line {line}.")


def _records(path: Path, spec: dict, info: dict):
    coordinate = spec["coordinate"]
    if path.suffix.lower() == ".xvg":
        meta, rows = read_xvg(path)
        if any(meta[k] != spec[k] for k in ("coordinate", "time_unit", "value_unit")):
            raise ValueError("XVG coordinate or units differ from the window specification.")
        info.update({key: meta[key] for key in ("name", "sha256", "bytes_read")})
        yield from rows
        return

    fields = None
    index = None
    with read_lines(path) as source:
        for line, raw in source:
            tokens = raw.split()
            if not tokens:
                continue
            if tokens[:2] == ["#!", "SET"]:
                key = tokens[2] if len(tokens) > 2 else ""
                _period_metadata(tokens, spec, line)
                if key in {"time_unit", "value_unit"} and tokens[3:] != [spec[key]]:
                    raise ValueError(f"Declared units differ at line {line}.")
                continue
            if tokens[:2] == ["#!", "FIELDS"]:
                header = tokens[2:]
            elif tokens[0] in _CLOCKS:
                header = tokens
            elif len(tokens) > 1 and tokens[0] == "#" and tokens[1] in _CLOCKS:
                header = tokens[1:]
            elif tokens[0].startswith("#"):
                continue
            else:
                if fields is None or len(tokens) != len(fields):
                    raise ValueError(f"Missing header or malformed row at line {line}.")
                try:
                    values = [float(x) for x in tokens]
                except ValueError:
                    raise ValueError(f"Invalid observation at line {line}.") from None
                if not all(abs(x) < 1e100 for x in values):
                    raise ValueError(f"Non-finite or out-of-range observation at line {line}.")
                yield line, values[0], values[index]
                continue
            valid_clocks = STEP_NAMES if spec["time_unit"] == "step" else {"time"}
            if (
                fields is not None
                or not header
                or header[0] not in valid_clocks
                or len(header) > 4096
                or len(set(header)) != len(header)
                or coordinate not in header
            ):
                raise ValueError(f"Missing, repeated or incompatible window header at line {line}.")
            fields = header
            index = fields.index(coordinate)
    info.update(name=source.name, sha256=source.sha256, bytes_read=source.bytes_read)


def _histogram(path, spec, window, edges):
    info = dict(window, wrapped_rows=0, max_interval_error=0.0, relaxed_intervals=0)
    counts = [0] * spec["bins"]
    periodic = spec["period"] is not None
    if periodic:
        origin = Fraction(str(edges[0]))
        period = Fraction(str(float(spec["period"])))
    rtol = 0 if spec["time_unit"] == "step" else 1e-6
    atol = spec.get("clock_atol", 0)
    interval = spec["interval"]
    last = None
    for line, time, x in _records(Path(path), spec, info):
        if spec["time_unit"] == "step" and (not time.is_integer() or abs(time) >= 2**53):
            raise ValueError(f"Invalid step index at line {line}.")
        if last is None:
            info["first_time"] = time
        else:
            dt = time - last
            if dt <= 0 or not isclose(dt, interval, rel_tol=rtol, abs_tol=atol):
                raise ValueError(f"Repeated, reversed or irregular clock at line {line}.")
            info["max_interval_error"] = max(info["max_interval_error"], abs(dt - interval))
            if not isclose(dt, interval, rel_tol=rtol):
                info["relaxed_intervals"] += 1
        last = time
        if periodic and not (edges[0] <= x < edges[-1]):
            if ulp(x) * 1024 * len(counts) > spec["period"]:
                raise ValueError(f"Insufficient precision to wrap observation at line {line}.")
            # Preserve decimal bin edges even across multiple turns.
            x = float(origin + (Fraction(str(x)) - origin) % period)
            info["wrapped_rows"] += 1
        elif x < edges[0] or x > edges[-1]:
            raise ValueError(f"Observation outside the common range at line {line}.")
        # Internal edges belong to the right bin. The linear upper bound is inclusive.
        counts[min(len(counts) - 1, bisect_right(edges, x) - 1)] += 1
    if sum(counts) < 2:
        raise ValueError("Each window requires at least two observed rows.")
    return dict(info, last_time=last, rows=sum(counts), counts=counts)


def _pair(a, b):
    n, m = a["rows"], b["rows"]
    common = sum(min(x * m, y * n) for x, y in zip(a["counts"], b["counts"], strict=True))
    return {"left": a["id"], "right": b["id"], "overlap": common / (m * n)}


def _graph(order, pairs, neighbors, threshold):
    links = {name: set() for name in order}
    for pair in pairs:
        if pair["overlap"] >= threshold:
            left, right = pair["left"], pair["right"]
            links[left].add(right)
            links[right].add(left)
    components = []
    seen = set()
    for name in order:
        if name in seen:
            continue
        pending = [name]
        component = set()
        while pending:
            node = pending.pop()
            if node not in component:
                component.add(node)
                pending.extend(links[node] - component)
        seen.update(component)
        components.append([x for x in order if x in component])
    return {
        "threshold": threshold,
        "connected": len(components) == 1,
        "components": components,
        "weak_neighbors": [p for p in neighbors if p["overlap"] < threshold],
    }


def analyze_overlap(spec: dict, paths: Sequence[str | Path]) -> dict:
    """Screen empirical support on a common grid, without bias correction or pooling."""
    if not isinstance(paths, Sequence) or isinstance(paths, (str, bytes)):
        raise ValueError("Supply an ordered sequence of window paths.")
    edges = _grid(spec, len(paths))
    windows = []
    digests = set()
    for path, desc in zip(paths, spec["windows"], strict=True):
        if not isinstance(path, (str, Path)):
            raise ValueError("Expected a window file path.")
        window = _histogram(path, spec, desc, edges)
        if window["sha256"] in digests:
            raise ValueError("Duplicate window source or byte-identical copy.")
        digests.add(window["sha256"])
        windows.append(window)
    names = [w["id"] for w in windows]
    pairs = [_pair(a, b) for a, b in combinations(windows, 2)]
    neighbors = [_pair(a, b) for a, b in pairwise(windows)]
    if spec["period"] is not None and len(windows) > 2:
        neighbors.append(_pair(windows[-1], windows[0]))
    t = spec["threshold"]
    primary = _graph(names, pairs, neighbors, t)
    base = Fraction(str(t))
    levels = sorted({v for v in (float(base / 2), t, min(1.0, float(3 * base / 2))) if v > 0})
    sensitivity = [_graph(names, pairs, neighbors, v) for v in levels]
    return {
        "kind": "overlap",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "status": "review" if primary["weak_neighbors"] else "no_issues_detected",
        **spec,
        **primary,
        "clock_atol": spec.get("clock_atol", 0.0),
        "range": list(spec["range"]),
        "windows": windows,
        "edges": edges,
        "neighbors": neighbors,
        "pairs": pairs,
        "sensitivity": sensitivity,
        "limitations": [
            "Empirical histogram intersection only. No MBAR overlap, PMF or convergence test.",
            "A projected coordinate and coarse bins can hide barriers. Rows may be correlated.",
            "The declared threshold is a screening choice. Weights and time correlation are omitted.",
            "For plain tables verify the coordinate units, common protocol and production windows.",
        ],
    }
