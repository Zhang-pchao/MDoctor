"""Numeric time series. Preserve source order, including overlap evidence."""
from __future__ import annotations

import math
import re

from ..model import Lines, Scan

# STATE and deposition files can have several kernels at a single timestamp.
CLOCK_ROLES = {"colvar", "model_devi", "table"}
MAX_COLUMNS = 4096


def _check_clock(scan: Scan, line: int, clock: float, previous: float, identical: bool) -> None:
    if clock < previous:
        scan.add(
            "table.clock_reset",
            "warning",
            f"Clock moved backwards from {previous:g} to {clock:g}.",
            "Identify the segment, clock origin and walker before combining records.",
            line,
        )
    elif clock == previous and scan.role in CLOCK_ROLES:
        if identical:
            scan.add(
                "table.duplicate",
                "warning",
                "Consecutive rows have identical time and values.",
                "Check output precision and restart boundaries before deduplicating.",
                line,
            )
        else:
            scan.add(
                "table.conflicting_time",
                "warning",
                "Consecutive rows disagree at equal time.",
                "Keep both rows. Check clock precision, walker identity and restart history.",
                line,
            )


def _parse_fields(scan: Scan, tokens: list[str], line: int) -> list[str] | None:
    if not tokens or len(tokens) > MAX_COLUMNS or len(tokens) != len(set(tokens)):
        scan.add(
            "table.invalid_fields",
            "error",
            "Empty, duplicate or excessive column names.",
            "Provide a supported, uniquely labelled numeric table.",
            line,
        )
        return None
    if "fields" in scan.facts and tokens != scan.facts["fields"]:
        scan.add(
            "table.schema_change",
            "warning",
            "Column names or order changed within a file.",
            "Separate the sections and match fields by name and unit before combining.",
            line,
        )
    scan.facts.setdefault("fields", tokens)
    return tokens


def read_table(scan: Scan, lines: Lines) -> None:
    """Check PLUMED FIELDS tables, DeePMD model_devi or a labelled whitespace table."""
    fields = None
    previous = None
    previous_time = None
    clock_index = None
    header_count = rows = rejected = 0
    for line, raw in lines:
        text = raw.strip()
        if not text:
            continue
        if text.startswith("#!"):
            tokens = text[2:].split()
            if tokens[:1] == ["FIELDS"]:
                header_count += 1
                fields = _parse_fields(scan, tokens[1:], line)
                if fields and "time" in fields:
                    clock_index = fields.index("time")
                elif fields and "step" in fields:
                    clock_index = fields.index("step")
                else:
                    clock_index = None
                    if scan.role != "table":
                        scan.add(
                            "table.no_clock",
                            "warning",
                            "No time or step field in header.",
                            "Check the file role and supply a recorded clock.",
                            line,
                        )
            elif (
                len(tokens) == 3
                and tokens[0] == "SET"
                and tokens[2].lower().lstrip("+-") in {"nan", "inf", "infinity"}
            ):
                scan.add(
                    "table.nonfinite_metadata",
                    "warning",
                    "Non-finite PLUMED metadata.",
                    "Review the header quantity and producer before using this history.",
                    line,
                )
            elif tokens[:2] == ["SET", "action"] and len(tokens) == 3:
                value = tokens[2]
                if scan.facts.setdefault("action", value) != value:
                    scan.add(
                        "table.action_change",
                        "warning",
                        "PLUMED action metadata changed.",
                        "Check that the file contains only one method and history.",
                        line,
                    )
            continue
        if scan.role in {"table", "model_devi"}:
            columns = text.lstrip("#").split()
            if columns and columns[0].lower() in {"step", "time", "timestep"}:
                header_count += 1
                fields = _parse_fields(scan, columns, line)
                clock_index = 0
                continue
        if text.startswith("#"):
            continue
        if fields is None:
            rejected += 1
            scan.add(
                "table.missing_header",
                "error",
                "Data encountered without a usable header.",
                "Check the format and recover the original column definitions.",
                line,
            )
            continue
        values = text.split("#", 1)[0].split()
        if len(values) != len(fields):
            rejected += 1
            scan.add(
                "table.width",
                "error",
                f"Expected {len(fields)} columns, found {len(values)}.",
                "Inspect this record and the write boundary. Preserve the source before repair.",
                line,
            )
            continue
        try:
            numbers = tuple(map(float, values))
        except ValueError:
            rejected += 1
            scan.add(
                "table.nonnumeric",
                "error",
                "A column is not numeric.",
                "Check the format and the original producer output.",
                line,
            )
            continue
        bad = next((i for i, x in enumerate(numbers) if not math.isfinite(x)), None)
        if bad is not None:
            rejected += 1
            scan.add(
                "table.nonfinite",
                "error",
                f"Non-finite value in column {bad + 1}.",
                "Inspect the first affected step and the preceding engine and bias logs.",
                line,
            )
            continue
        if clock_index is not None:
            clock = numbers[clock_index]
            if fields[clock_index].lower() == "step" and re.fullmatch(
                r"[+-]?[0-9]{1,20}", values[clock_index]
            ):
                clock = int(values[clock_index])
            if previous_time is not None:
                _check_clock(scan, line, clock, previous_time, numbers == previous)
            scan.facts.setdefault("first_time", clock)
            scan.facts["last_time"] = clock
            scan.facts["clock"] = fields[clock_index]
            previous_time, previous = clock, numbers
        rows += 1
    scan.facts.update(rows=rows, rejected_rows=rejected, headers=header_count)
    if rows and scan.role in {"kernels", "state", "hills"}:
        names = scan.facts["fields"]
        if "height" not in names or not any(key.startswith("sigma_") for key in names):
            scan.add(
                "table.history_fields",
                "warning",
                "Expected kernel widths or height are absent.",
                "Verify the history format, file role and method version.",
            )
        if scan.role != "hills" and "action" not in scan.facts:
            scan.add(
                "table.history_action",
                "warning",
                "No SET action identifying this OPES history.",
                "Check the original header before drawing conclusions about the bias method.",
            )
    if not rows:
        scan.add(
            "table.no_rows",
            "warning",
            "No valid numeric records were observed.",
            "Check the selected output, write cadence and flush status before using this file.",
        )


_PLUMED_ERROR = re.compile(r"^(?:PLUMED:\s*)?(?:\+*\s*)?ERROR\b", re.IGNORECASE)
_ACTION = re.compile(r"\bto action ([a-zA-Z0-9_]+)\b")


def read_plumed_log(scan: Scan, lines: Lines) -> None:
    """Report explicit diagnostics without copying arbitrary log text into the report."""
    for line, raw in lines:
        if _PLUMED_ERROR.match(raw.strip()):
            action = _ACTION.search(raw)
            context = f" for action {action[1][:80]}" if action else ""
            scan.add(
                "plumed.log_error",
                "error",
                f"PLUMED reported an error{context}.",
                "Read the surrounding PLUMED exception and inspect earlier engine records.",
                line,
            )
