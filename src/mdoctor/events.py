"""Compare actual observed maxima with a coarser step grid, without running dynamics."""

import math
import re
from collections import deque
from collections.abc import Iterable, Iterator, Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .io import STEP_NAMES, parse_json, read_lines
from .model import SCHEMA_VERSION, VERSION, Lines

Record = Mapping[str, object]
_MAX_STEP = 2**63 - 1
_MAX_CONTEXT = 4096


def _finite(value: object, where: str) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return float(value)
        except OverflowError:
            pass
    raise ValueError(f"{where} must be a finite number")


def _columns(names: list[str], field: str, line: int) -> tuple[int, int]:
    steps = [i for i, name in enumerate(names) if name in STEP_NAMES]
    if len(set(names)) != len(names) or len(steps) != 1 or field not in names:
        raise ValueError(f"line {line}: expected unique columns including step or Step and {field}")
    return steps[0], names.index(field)


def _file_records(lines: Lines, field: str) -> Iterator[tuple[int, Record]]:
    """Parse one format per source. A repeated FIELDS header must be identical."""
    header = None
    jsonl = False
    for number, text in lines:
        text = text.strip()
        if not text:
            continue
        if text.startswith("#"):
            parts = text.split()
            if parts[:2] == ["#", "TimeStep"]:
                parts = ["#!", "FIELDS", *parts[1:]]
            if parts[:2] != ["#!", "FIELDS"]:
                continue
            if jsonl or (header is not None and parts[2:] != header):
                raise ValueError(f"line {number}: source format or columns changed")
            header = parts[2:]
            step_index, field_index = _columns(header, field, number)
            continue
        if jsonl or (header is None and text.startswith("{")):
            jsonl = True
            try:
                record = parse_json(text)
            except (ValueError, RecursionError) as exc:
                raise ValueError(f"line {number}: malformed JSON record") from exc
            yield number, record
            continue

        parts = text.split()
        if header is None:
            header = parts
            step_index, field_index = _columns(header, field, number)
            continue
        if len(parts) != len(header):
            raise ValueError(f"line {number}: row width differs from header")
        # Decimal validates integral scientific notation before conversion, preserving large clocks.
        try:
            step = Decimal(parts[step_index])
            if (
                not step.is_finite()
                or not 0 <= step <= _MAX_STEP
                or step != step.to_integral_value()
            ):
                raise ValueError
            value = float(parts[field_index])
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"line {number}: invalid step or selected value") from exc
        yield number, {"step": int(step), field: value}


def _capture(
    records: Iterable[tuple[int, Record]],
    field: str,
    threshold: float,
    stride: int,
    before: int,
    after: int,
) -> dict:
    if (
        not isinstance(field, str)
        or not re.fullmatch(r"[^\s\x00-\x1f]{1,256}", field)
        or field in STEP_NAMES
    ):
        raise ValueError("select a named numeric field other than the step column")
    threshold = _finite(threshold, "threshold")
    if not isinstance(stride, int) or isinstance(stride, bool) or not 1 <= stride <= _MAX_STEP:
        raise ValueError("stride must be a positive integer within the step range")
    if (
        any(not isinstance(x, int) or isinstance(x, bool) or x < 0 for x in (before, after))
        or before + after > _MAX_CONTEXT
    ):
        raise ValueError(
            f"before and after must be nonnegative integers totaling at most {_MAX_CONTEXT}"
        )

    history = deque(maxlen=before)
    window = []
    peak = sampled_peak = first_hit = first_gap = None
    first_step = previous = None
    rows = sampled_rows = hits = sampled_hits = gaps = missing = 0
    for number, record in records:
        if not isinstance(record, Mapping) or ("step" in record) == ("Step" in record):
            raise ValueError(f"line {number}: expected one step or Step column")
        step = record["step"] if "step" in record else record["Step"]
        if not isinstance(step, int) or isinstance(step, bool) or not 0 <= step <= _MAX_STEP:
            raise ValueError(f"line {number}: expected a nonnegative 64-bit integer step")
        value = _finite(record.get(field), f"line {number}: {field}")
        point = {"step": step, "line": number, "value": value}
        if previous is None:
            first_step = step
        elif step <= previous:
            raise ValueError(f"line {number}: split branches into strictly increasing steps")
        elif step > previous + 1:
            gaps += 1
            missing += step - previous - 1
            if first_gap is None:
                first_gap = {"previous_step": previous, "step": step, "line": number}
            history.clear()
        previous = step
        rows += 1

        if value >= threshold:
            hits += 1
            if first_hit is None:
                first_hit = point
        if (step - first_step) % stride == 0:
            sampled_rows += 1
            sampled_hits += int(value >= threshold)
            if sampled_peak is None or value > sampled_peak["value"]:
                sampled_peak = point

        if peak is None or value > peak["value"]:
            peak = point
            window = [*history, point]
        elif step <= peak["step"] + after and step == window[-1]["step"] + 1:
            window.append(point)
        history.append(point)

    if not rows:
        raise ValueError("no event observations found")
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "field": field,
        "threshold": threshold,
        "stride": stride,
        "before": before,
        "after": after,
        "first_step": first_step,
        "last_step": previous,
        "rows": rows,
        "sampled_rows": sampled_rows,
        "peak": peak,
        "sampled_peak": sampled_peak,
        "threshold_hits": hits,
        "sampled_threshold_hits": sampled_hits,
        "first_hit": first_hit,
        "window": window,
        "gaps": gaps,
        "missing_steps": missing,
        "first_gap": first_gap,
        "limitations": [
            "Peaks and inclusive threshold hits describe recorded observations only.",
            "The sampled grid starts at the first recorded step. Gaps are not interpolated.",
            "No force decomposition, cause of failure or dynamical replay is inferred.",
        ],
    }


def capture_events(
    records: Iterable[Record],
    *,
    field: str,
    threshold: float,
    stride: int = 1,
    before: int = 4,
    after: int = 2,
) -> dict:
    """Summarize one pass over mappings. Line numbers are one-based record positions."""
    return _capture(enumerate(records, 1), field, threshold, stride, before, after)


def analyze_events(
    path: str | Path,
    *,
    field: str,
    threshold: float,
    stride: int = 1,
    before: int = 4,
    after: int = 2,
) -> dict:
    """Inspect a stable JSONL or named whitespace table with original file line numbers."""
    with read_lines(Path(path)) as source:
        result = _capture(_file_records(source, field), field, threshold, stride, before, after)
    result["source"] = {
        "name": source.name,
        "sha256": source.sha256,
        "bytes_read": source.bytes_read,
    }
    return result
