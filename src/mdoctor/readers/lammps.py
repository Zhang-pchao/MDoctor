"""Read LAMMPS input declarations and thermo logs without executing commands."""

import math
import re
import shlex
from collections.abc import Iterator

from ..model import Lines, Scan

_ERROR = re.compile(r"^ERROR(?:\s+on\s+proc(?:essor)?s?\s+[^:]+)?:")
_HEADER = re.compile(r"[A-Za-z_][^#,:=]*")
_MAX_COMMAND = 64 * 1024


# Standard LAMMPS thermo_style multi, including optional volume for changing boxes.
_MULTI_START = re.compile(r"^-{3,}\s+Step\b")
_MULTI_HEADER = re.compile(
    r"-{3,}\s+Step\s+([+-]?[0-9]{1,19})\s+-{3,}\s+CPU\s*=\s*(\S+)\s+\(sec\)\s+-{3,}"
)
_MULTI_FIELDS = frozenset(
    "TotEng KinEng Temp PotEng E_bond E_angle E_dihed E_impro E_vdwl E_coul E_long Press".split()
)
_ASSIGNMENT = re.compile(r"^[^\s=]+\s*=")


def _observe(scan: Scan, step: int, temp: float | None, line: int, previous: int | None) -> None:
    stats = scan.facts
    if previous is not None and step <= previous:
        scan.add(
            "lammps.step_order",
            "warning",
            "Step did not increase within one table.",
            "Check for clock resets or repeated records before joining data.",
            line,
        )
    stats["thermo_rows"] += 1
    stats.setdefault("first_step", step)
    stats["last_step"] = step
    if temp is not None:
        stats["temperature_min"] = min(temp, stats.get("temperature_min", temp))
        stats["temperature_max"] = max(temp, stats.get("temperature_max", temp))


def _open_table(scan: Scan, line: int) -> None:
    scan.add(
        "lammps.open_thermo",
        "warning",
        "No matching Loop time for a thermo table.",
        "Check whether the run is active, interrupted, or continued in another log.",
        line,
    )


class _MultiRow:
    """Retain at most one record. Count only a complete, unambiguous standard payload."""

    def __init__(self, scan: Scan, line: int, text: str):
        self.scan = scan
        self.line = line
        self.fields: dict[str, float] = {}
        self.valid = True
        header = _MULTI_HEADER.fullmatch(text)
        if not header:
            self._reject(line)
            return
        self.step = int(header[1])
        self._number(header[2], line)  # CPU is not a physical observable, but must parse.

    def _reject(self, line: int) -> None:
        self.valid = False
        self.scan.add(
            "lammps.multi_format",
            "warning",
            "Incomplete, ambiguous or unsupported multi-line thermo record.",
            "Check the Step header, field names, values and whether the write completed.",
            line,
        )

    def _number(self, token: str, line: int) -> float | None:
        try:
            value = float(token)
        except ValueError:
            self._reject(line)
            return None
        if math.isfinite(value):
            return value
        self.valid = False
        self.scan.add(
            "lammps.nonfinite",
            "error",
            "Non-finite value in a thermo record.",
            "Locate the affected field and inspect earlier finite frames.",
            line,
        )
        return None

    def add_fields(self, line: int, text: str) -> None:
        fields = text.replace("=", " = ").split()
        if len(fields) % 3:
            self._reject(line)
            return
        for i in range(0, len(fields), 3):
            key, sep, token = fields[i : i + 3]
            value = self._number(token, line)
            if sep != "=" or key in self.fields or (key not in _MULTI_FIELDS and key != "Volume"):
                self._reject(line)
                return
            if value is not None:
                self.fields[key] = value

    def finish(self, volume: bool | None, previous: int | None) -> tuple[bool | None, int | None]:
        has_volume = "Volume" in self.fields
        if self.valid and (
            not _MULTI_FIELDS.issubset(self.fields) or (volume is not None and has_volume != volume)
        ):
            self._reject(self.line)
        stats = self.scan.facts
        if not self.valid:
            stats["multi_rejected"] += 1
            return volume, previous
        if previous is None and self.step < stats.get("last_step", self.step):
            self.scan.add(
                "lammps.step_order",
                "warning",
                "Step decreased across thermo tables.",
                "Review restart lineage and clock resets before combining records.",
                self.line,
            )
        _observe(self.scan, self.step, self.fields["Temp"], self.line, previous)
        stats["multi_rows"] += 1
        return has_volume, self.step


def _numeric(token: str) -> bool:
    try:
        float(token)
    except ValueError:
        return False
    return True


_HALT = re.compile(
    r"Fix halt condition for fix-id (\S{1,128}) met on step ([0-9]{1,19}) with value (\S{1,96})"
)


def quit_code(text):
    """Return a literal echoed quit command, never a process exit status."""
    return int(text.split()[1]) if re.fullmatch(r"quit\s+[+-]?\d{1,10}", text) else None


def halt_event(text):
    """A halt is an observed runtime condition. It may be intentional."""
    match = _HALT.fullmatch(text.strip())
    if not match:
        return None
    try:
        value = float(match[3])
    except ValueError:
        value = None
    return dict(
        fix=match[1],
        step=int(match[2]),
        value=value if value is not None and math.isfinite(value) else None,
    )


def read_log(scan: Scan, lines: Lines) -> None:
    """Read one-line tables and standard multi-line records in a single pass."""
    stats = scan.facts
    stats.update(
        total_wall_time_seen=False,
        thermo_blocks=0,
        thermo_rows=0,
        loop_summaries=0,
        error_lines=0,
        warning_lines=0,
    )
    columns: list[str] = []
    step_index = 0
    temp_index = None
    previous = None
    open_table = None
    multi = None
    multi_active = False
    volume = None
    for line, text in lines:
        text = text.strip()
        if not text or text.startswith("#"):
            continue
        if multi is not None and not text.startswith("WARNING:"):
            if _ASSIGNMENT.match(text):
                multi.add_fields(line, text)
                continue
            volume, previous = multi.finish(volume, previous)
            multi = None
        if _MULTI_START.match(text):
            if not multi_active:
                if open_table is not None:
                    _open_table(scan, open_table)
                columns = []
                stats.setdefault("multi_rows", 0)
                stats.setdefault("multi_rejected", 0)
                stats["thermo_blocks"] += 1
                multi_active = True
                previous = volume = None
                open_table = line
            multi = _MultiRow(scan, line, text)
            continue
        if multi_active and text.startswith(
            ("LAMMPS (", "read_restart ", "reset_timestep ", "Total wall time:")
        ):
            _open_table(scan, open_table)
            multi_active = False
            open_table = None
        if text.startswith("Fix halt condition for fix-id "):
            event = halt_event(text)
            if event:
                stats.setdefault("first_halt", dict(line=line, **event))
            scan.add(
                "lammps.halt",
                "warning",
                "LAMMPS reported a halt condition.",
                "Match the fix ID and recorded step to the runtime condition. Check the exit status separately.",
                line,
            )
            # The final thermo record can follow the halt message before Loop time.
            continue
        code = quit_code(text)
        if code:
            stats.setdefault("first_nonzero_quit", dict(line=line, code=code))
            scan.add(
                "lammps.quit",
                "warning",
                "A nonzero quit command was recorded.",
                "Check the run log and actual exit status independently.",
                line,
            )
            continue
        if _ERROR.match(text):
            stats["error_lines"] += 1
            scan.add(
                "lammps.error",
                "error",
                "LAMMPS emitted an error.",
                "Inspect the first error and preceding commands in this log.",
                line,
            )
            columns = []
            continue
        if text.startswith("WARNING:"):
            stats["warning_lines"] += 1
            if "lost atoms" in text.lower():
                scan.add(
                    "lammps.lost_atoms",
                    "warning",
                    "LAMMPS reported lost atoms.",
                    "Check the box boundaries, integration and forces before the warning.",
                    line,
                )
            continue
        if text.startswith("Total wall time:"):
            stats["total_wall_time_seen"] = True
            columns = []
            continue
        if text.startswith("Loop time of "):
            multi_active = False
            open_table = None
            stats["loop_summaries"] += 1
            columns = []
            continue
        fields = text.split()
        if "Step" in fields and len(fields) > 1 and all(_HEADER.fullmatch(x) for x in fields):
            if multi_active:
                _open_table(scan, open_table)
                multi_active = False
            open_table = line
            columns = fields
            step_index = fields.index("Step")
            temp_index = fields.index("Temp") if "Temp" in fields else None
            stats["thermo_blocks"] += 1
            previous = None
            continue
        if not columns:
            continue
        try:
            if len(fields) != len(columns):
                raise ValueError
            row = [float(value) for value in fields]
        except ValueError:
            # Text ends the table, but a damaged leading cell must not hide later rows.
            if not (
                _numeric(fields[0])
                or not fields[0].strip("*")
                or (len(fields) == len(columns) and all(map(_numeric, fields[1:])))
            ):
                columns = []
                continue
            scan.add(
                "lammps.malformed_row",
                "warning",
                "Unexpected row in a thermo table.",
                "Check the table format, column count and whether the write completed.",
                line,
            )
            continue
        if not all(math.isfinite(x) for x in row):
            scan.add(
                "lammps.nonfinite",
                "error",
                "Non-finite value in a thermo table.",
                "Locate the first affected column and inspect earlier finite frames.",
                line,
            )
            continue
        if not re.fullmatch(r"[+-]?[0-9]{1,19}", fields[step_index]):
            scan.add(
                "lammps.invalid_step",
                "warning",
                "Expected an integer Step value.",
                "Verify the thermo format before interpreting the step clock.",
                line,
            )
            continue
        step = int(fields[step_index])
        _observe(scan, step, row[temp_index] if temp_index is not None else None, line, previous)
        previous = step
    if multi is not None:
        multi.finish(volume, previous)
    if open_table is not None:
        _open_table(scan, open_table)
    if not stats["thermo_rows"]:
        scan.add(
            "lammps.no_thermo",
            "info",
            "No finite supported thermo records with Step found.",
            "Check the log selection, output cadence and thermo_style.",
        )


def _commands(scan: Scan, lines: Lines) -> Iterator[tuple[int, list[str]]]:
    """Join ampersand continuations and skip unsupported quoted blocks."""
    pending = ""
    start = 0
    block = False
    skipping = False
    for line, text in lines:
        if not block and (not text.strip() or text.lstrip().startswith("#")):
            continue
        if not pending and not skipping:
            start = line
        quoted = text if block else text.partition("#")[0]
        if block or '"""' in quoted:
            block ^= bool(quoted.count('"""') % 2)
            pending = ""
            scan.add(
                "lammps.multiline",
                "info",
                "Skipped a triple-quoted block.",
                "Review commands in multiline strings separately.",
                line,
            )
            continue
        text = text.rstrip()
        continued = text.endswith("&")
        if skipping or len(pending) + len(text) > _MAX_COMMAND:
            scan.add(
                "lammps.command_limit",
                "warning",
                "Command exceeds the parser size limit.",
                "Review the long command manually.",
                start,
            )
            pending = ""
            skipping = continued
            continue
        if continued:
            pending += text[:-1]
            continue
        try:
            tokens = shlex.split(pending + text, comments=True)
        except ValueError:
            scan.add(
                "lammps.quoting",
                "warning",
                "Could not tokenize a LAMMPS command.",
                "Review quotes and line continuations at this location.",
                start,
            )
        else:
            if tokens:
                yield start, tokens
        pending = ""
    if pending or block:
        scan.add(
            "lammps.incomplete",
            "warning",
            "Input ended inside a command.",
            "Check for a truncated input or unsupported quoting.",
            start,
        )


def read_input(scan: Scan, lines: Lines) -> None:
    """Record declarations only. Includes, variables and control flow stay unevaluated."""
    files: list[str] = []
    styles: list[str] = []
    scan.facts.update(plumed_files=files, read_restart=False, pair_styles=styles)
    for line, fields in _commands(scan, lines):
        command = fields[0]
        if command in {"units", "timestep"}:
            key = command + "_declarations"
            scan.facts[key] = scan.facts.get(key, 0) + 1
        if command in {"include", "jump", "if", "clear", "rerun"} or (
            command == "fix" and len(fields) > 3 and fields[3].startswith("dt/reset")
        ):
            scan.facts["clock_indirect"] = True
        if command == "read_restart" and len(fields) >= 2:
            scan.facts["read_restart"] = True
        if command in {"include", "jump", "if"}:
            scan.add(
                "lammps.indirect",
                "info",
                "Input contains indirect commands.",
                "Review includes and runtime branches in the executed log.",
                line,
            )
        if len(fields) < 2:
            continue
        value = fields[1]
        if command == "fix" and len(fields) >= 8 and fields[3] == "halt":
            guards = scan.facts.setdefault("halt_conditions", [])
            if len(guards) < 64:
                guards.append(
                    dict(
                        line=line,
                        fix=fields[1],
                        every=fields[4],
                        quantity=fields[5],
                        operator=fields[6],
                        threshold=fields[7],
                    )
                )
        if command == "units":
            scan.facts.pop("units", None)
            if re.fullmatch(r"[a-zA-Z]+", value):
                scan.facts["units"] = value
        elif (
            command == "pair_style"
            and len(value) <= 128
            and re.fullmatch(r"[a-zA-Z][\w-]*(?:/[\w-]+)*", value)
        ):
            if value not in styles and len(styles) < 16:
                styles.append(value)
        elif command == "timestep":
            scan.facts.pop("timestep", None)
            try:
                timestep = float(value)
            except ValueError:
                continue
            if math.isfinite(timestep):
                scan.facts["timestep"] = timestep
        elif command == "fix" and len(fields) >= 4 and fields[3] == "plumed":
            for key, arg in zip(fields[4::2], fields[5::2]):
                if key != "plumedfile":
                    continue
                name = arg.removeprefix("./")
                if name in {".", ".."} or not re.fullmatch(r"[\w.-]{1,256}", name):
                    scan.add(
                        "lammps.dynamic_plumed",
                        "warning",
                        "PLUMED file reference is nonlocal or unresolved.",
                        "Identify the actual PLUMED input from the run log.",
                        line,
                    )
                elif name not in files:
                    if len(files) < 32:
                        files.append(name)
                    else:
                        scan.add(
                            "lammps.file_limit",
                            "warning",
                            "Too many PLUMED inputs.",
                            "Inspect remaining PLUMED file declarations manually.",
                            line,
                        )
