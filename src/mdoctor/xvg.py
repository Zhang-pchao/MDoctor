"""Read explicitly labeled two-column GROMACS XVG time series offline."""

import math
import re
from pathlib import Path
from statistics import median_low

from .io import read_lines
from .model import SCHEMA_VERSION, VERSION

_MAX_ROWS = 500_000
_TIME_UNITS = {"fs", "ps", "ns", "us", "ms", "s"}
_UNITS = _TIME_UNITS | {
    "nm",
    "pm",
    "Å",
    "nm^2",
    "nm^3",
    "nm/ps",
    "nm/ps^2",
    "K",
    "bar",
    "Pa",
    "kJ/mol",
    "kcal/mol",
    "eV",
    "kJ/mol/nm",
    "pN",
    "kg/m^3",
    "g/cm^3",
    "degrees",
    "deg",
    "rad",
    "1",
    "dimensionless",
}
_ALIASES = {
    "µs": "us",
    "μs": "us",
    r"\xm\f{}s": "us",
    r"\xm\4s": "us",
    r"kJ mol\S-1\N": "kJ/mol",
    "kJ mol^-1": "kJ/mol",
    "kJ mol⁻¹": "kJ/mol",
    r"kg/m\S3\N": "kg/m^3",
    r"nm\S3\N": "nm^3",
    r"nm\S2\N": "nm^2",
}
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
_LABEL = re.compile(r'(xaxis label|yaxis label|s0 legend|legend string 0) "([^"]*)"', re.I)
_Row = tuple[int, float, float]


def _directive(text: str, line: int, labels: dict[str, str]) -> None:
    directive = " ".join(text[1:].split())
    match = _LABEL.fullmatch(directive)
    if match:
        key = match[1].lower().split()[0]
        if key == "s0":
            key = "legend"
        value = match[2].strip()
        if key in labels or not value or not value.isprintable() or len(value) > 128:
            raise ValueError(f"Duplicate or invalid XVG label at line {line}.")
        labels[key] = value
    elif directive.lower() in ("type xy", "type nxy"):
        if "type" in labels:
            raise ValueError(f"Repeated XVG type at line {line}.")
        labels["type"] = directive.lower()
    elif not re.match(r"(?:title |subtitle |view |legend (?!string\b))", directive, re.I):
        raise ValueError(f"Unsupported or ambiguous XVG directive at line {line}.")


def _quantity(text: str, *, allow_bare_unit: bool = False) -> tuple[str, str | None]:
    """Separate a trailing parenthesized or bracketed unit from a label."""
    match = re.fullmatch(r"(.*?)(?:\(([^()]*)\)|\[([^\[\]]*)\])", text)
    if match:
        name, unit = match[1].strip(), (match[2] or match[3] or "").strip()
        if any(c in name for c in "()[]"):
            raise ValueError("Ambiguous XVG unit or label.")
    elif allow_bare_unit and (text in _UNITS or text in _ALIASES):
        name, unit = "", text
    elif any(c in text for c in "()[]"):
        raise ValueError("Malformed XVG unit or label.")
    else:
        return text, None
    unit = _ALIASES.get(unit, unit)
    if unit not in _UNITS:
        raise ValueError("Unsupported XVG unit.")
    return name, unit


def _axes(labels: dict[str, str]) -> tuple[str, str, str]:
    x, time_unit = _quantity(labels.get("xaxis", ""))
    if x.lower() != "time" or time_unit not in _TIME_UNITS:
        raise ValueError("XVG requires a Time axis with an explicit supported time unit.")
    y, axis_unit = _quantity(labels.get("yaxis", ""), allow_bare_unit=True)
    legend, legend_unit = _quantity(labels.get("legend", ""))
    if not y and not legend:
        raise ValueError("XVG requires a named series on the y axis or legend.")
    units = {u for u in (axis_unit, legend_unit) if u}
    if len(units) != 1:
        raise ValueError("Missing or conflicting XVG value units.")
    return legend or y, time_unit, units.pop()


def read_xvg(path: str | Path) -> tuple[dict, list[_Row]]:
    """Return a summary and ordered (one-based source line, time, value) records."""
    labels = {}
    rows: list[_Row] = []
    with read_lines(path) as source:
        for line, raw in source:
            text = raw.strip()
            # Older GROMACS exports prefix Grace directives with a hash.
            if text.startswith("#@"):
                text = text[1:]
            if not text or text.startswith("#"):
                continue
            if text.startswith("@"):
                if rows:
                    raise ValueError(f"XVG directives after data at line {line}.")
                _directive(text, line, labels)
                continue
            if text.startswith("&"):
                raise ValueError(f"XVG dataset separator at line {line}. Select one series.")
            parts = text.split()
            if len(parts) != 2 or not all(_NUMBER.fullmatch(p) for p in parts):
                raise ValueError(f"Expected two numeric XVG columns at line {line}.")
            t, value = map(float, parts)
            if not abs(t) < 1e99 or not abs(value) < 1e100:
                raise ValueError(f"Invalid or out-of-range XVG value at line {line}.")
            if rows and t <= rows[-1][1]:
                raise ValueError(f"XVG time must strictly increase at line {line}.")
            if len(rows) >= _MAX_ROWS:
                raise ValueError("XVG row limit exceeded. Select a shorter trace.")
            rows.append((line, t, value))

    coordinate, time_unit, value_unit = _axes(labels)
    if len(rows) < 2:
        raise ValueError("At least two XVG observations are required.")
    steps = [rows[i][1] - rows[i - 1][1] for i in range(1, len(rows))]
    interval = median_low(steps)
    count = 0
    first = None
    for index, step in enumerate(steps, 1):
        if not math.isclose(step, interval, rel_tol=1e-6):
            count += 1
            if first is None:
                first = rows[index][0]
    summary = {
        "kind": "xvg",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "name": source.name,
        "sha256": source.sha256,
        "bytes_read": source.bytes_read,
        "coordinate": coordinate,
        "time_unit": time_unit,
        "value_unit": value_unit,
        "rows": len(rows),
        "first_time": rows[0][1],
        "last_time": rows[-1][1],
        "min_value": min(r[2] for r in rows),
        "max_value": max(r[2] for r in rows),
        "mean_value": math.fsum(r[2] for r in rows) / len(rows),
        "interval": interval,
        "regular": count == 0 if len(steps) > 1 else None,
        "irregular_intervals": count,
        "first_irregular_line": first,
        "status": "review"
        if count
        else ("inconclusive" if len(steps) < 2 else "no_issues_detected"),
        "limitations": [
            "Intervals are compared to the observed lower median. A constant stride can hide gaps.",
            "The mean is over saved rows. No time weighting, bias correction or convergence test.",
        ],
    }
    return summary, rows


def analyze_xvg(path: str | Path) -> dict:
    """Summarize one labeled series in the file's original units."""
    return read_xvg(path)[0]
