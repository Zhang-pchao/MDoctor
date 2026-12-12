"""A bounded first observation. No background polling or engine access."""
import math
import os
import stat
from hashlib import sha256
from pathlib import Path

from .io import CLOCK_NAMES, STEP_NAMES
from .model import SCHEMA_VERSION, VERSION
from .readers.lammps import halt_event, quit_code
from .start import _INPUTS, _TABLES, _prefix, _preview, _selection, start_run

_LOG_BYTES = 65536


def _log_tail(path):
    """Check a fixed suffix twice. Offsets are absolute, even across appends."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Choose a regular log without symlinks.")
    end = info.st_size
    pos = max(0, end - _LOG_BYTES)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as f:

        def read():
            f.seek(pos)
            return f.read(end - pos)

        data = read()
        if (
            len(data) != end - pos
            or data != read()
            or b"\0" in data
            or not os.path.samestat(info, os.fstat(f.fileno()))
            or not os.path.samestat(info, path.lstat())
        ):
            raise ValueError("Unstable or binary log tail. Retry on a stable file.")
    offset = pos
    result = dict(name=path.name, start=pos, end=end, sha256=sha256(data).hexdigest())
    for raw in data.split(b"\n")[:-1]:
        if offset > pos or not pos:
            line = raw.decode("utf-8-sig").strip()
            halt = halt_event(line)
            if halt:
                result.setdefault("halt", dict(offset=offset, **halt))
                result["halt_count"] = result.get("halt_count", 0) + 1
            elif line.startswith("Fix halt condition for fix-id "):
                result["unknown_halt_offset"] = offset
            elif line.startswith(("ERROR:", "ERROR on proc")):
                result["error_offset"] = offset
            elif line.startswith("WARNING:"):
                result["warning_offset"] = offset
                if "PlumedMain" in line:
                    result["plugin_warning_offset"] = offset
            elif (code := quit_code(line)) is not None:
                result["quit"] = dict(offset=offset, code=code)
                if code:
                    result.setdefault("first_nonzero_quit", result["quit"])
        offset += len(raw) + 1
    return result


def _tables(root, selected):
    # The first pass only selects names. Never execute or walk into these files.
    candidates = [name for name, role in selected.items() if role in _TABLES or role == "xvg"]
    # Include ordinary named tables alongside engine defaults, even if this
    # requires the user to choose explicitly between several possible clocks.
    extras = []
    for item in root.iterdir():
        if item.name in selected or item.suffix.lower() not in {".dat", ".txt", ".tsv", ".out"}:
            continue
        extras.append(item)
        if len(extras) > 32:
            raise ValueError("Too many potential tables. Choose one with --table NAME.")
    for item in extras:
        if item.is_symlink() or not item.is_file():
            continue
        try:
            raw = _prefix(item)
        except (OSError, ValueError):
            candidates.append(item.name)
            continue
        first = next(
            (
                x.strip()
                for x in raw.split(b"\n")[:-1]
                if x.strip()
                and (
                    not x.strip().startswith(b"#")
                    or x.strip().startswith((b"#! FIELDS", b"# Step", b"# TimeStep", b"# time"))
                )
            ),
            b"",
        )
        first = first.removeprefix(b"\xef\xbb\xbf")
        if first.startswith(b"#! FIELDS") or first.lstrip(b"# \t").split()[:1] in (
            [k.encode()] for k in CLOCK_NAMES
        ):
            candidates.append(item.name)
    return sorted(candidates)


def _units(raw, name, fields, inputs):
    units = set()
    for raw_line in raw.split(b"\n")[:-1]:
        parts = raw_line.decode("utf-8-sig").split()
        if parts[:3] == ["#!", "SET", "time_unit"]:
            units.add(parts[3] if len(parts) == 4 else None)
    if fields[0] in STEP_NAMES:
        if units - {"step", "steps"}:
            return None, "step index conflicts with declared unit"
        return "step", "step column"
    links = []
    for info in inputs:
        facts = info.get("declarations", {})
        for item in facts.get("prints", []):
            if item["options"].get("FILE") == name:
                links.append(facts)
    if len(links) > 1 or any(f.get("units_declarations", 0) > 1 for f in links):
        return None, "ambiguous declarations"
    if links and "TIME" in links[0]["units"]:
        units.add(links[0]["units"]["TIME"])
    if len(units) != 1 or not units.issubset({"fs", "ps", "ns", "us", "ms", "s"}):
        return None, "missing, unsupported or conflicting time units"
    return units.pop(), "explicit declaration in prefix or linked PRINT input"


def diagnose(path=".", *, table=None, log=None):
    """List defensible facts and the next read-only check without choosing states."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Choose a regular file or directory without a symlink.")
    direct = path.is_file()
    if not direct and not path.is_dir():
        raise ValueError("Select a run directory or a named text table.")
    for option, name in (("--table", table), ("--log", log)):
        if name is not None and (
            direct
            or not isinstance(name, str)
            or not name
            or Path(name).name != name
            or name in (".", "..")
            or "\0" in name
        ):
            raise ValueError(f"Use {option} NAME for a direct child of a run directory.")
    if log is not None and table == log:
        raise ValueError("Choose distinct log and table filenames.")
    root = path.parent if direct else path
    chosen = {} if direct else _selection(root, None)
    log_only = direct and (path.name.startswith("log.lammps") or path.suffix == ".log")
    if log_only:
        chosen[path.name] = "lammps_log"
    if log is not None:
        chosen = {n: r for n, r in chosen.items() if r != "lammps_log"}
        chosen[log] = "lammps_log"
    elif not direct and (root / "screen.log").is_file():
        chosen["screen.log"] = "lammps_log"
    files = {n: r for n, r in chosen.items() if r in _INPUTS}
    declarations = start_run(root, files=files) if files else {}
    inputs = declarations.get("inventory", [])
    findings = list(declarations.get("findings", []))
    candidates = [path.name] if direct else [table] if table else _tables(root, chosen)
    if log_only:
        candidates = []
    elif log is not None and not candidates:
        log_only = True
    logs = []
    for name, role in sorted(chosen.items()):
        if role != "lammps_log":
            continue
        try:
            detail = _log_tail(root / name)
        except (OSError, ValueError):
            findings.append(
                dict(
                    code="log.unavailable",
                    name=name,
                    message="Check the log type and read permissions.",
                )
            )
            continue
        logs.append(detail)
        for key, code in [
            ("halt", "lammps.halt"),
            ("unknown_halt_offset", "lammps.halt"),
            ("error_offset", "lammps.error"),
            ("first_nonzero_quit", "lammps.quit"),
        ]:
            if key in detail:
                findings.append(
                    dict(
                        code=code,
                        name=name,
                        message="Check the recorded condition and the exit status separately.",
                    )
                )
    preview = None
    if len(candidates) == 1:
        name = candidates[0]
        file = root / name
        try:
            raw = _prefix(file)
            data = _preview(file, raw=raw)
            unit, basis = _units(raw, name, data["fields"], inputs)
            spacing = data["spacing_hint"]
            preview = dict(name=name, **data, time_unit=unit, unit_basis=basis)
            if unit is None or spacing is None or not math.isfinite(spacing):
                findings.append(
                    dict(
                        code="clock.unconfirmed",
                        name=name,
                        message="Confirm saved spacing and clock units before comparing times.",
                    )
                )
        except (OSError, ValueError):
            findings.append(
                dict(
                    code="table.unavailable",
                    name=name,
                    message="Use xvg for stable labeled XVG, or verify the text header and complete records.",
                )
            )
    elif not log_only:
        findings.append(
            dict(
                code="table.selection",
                name=path.name,
                message="Choose one table explicitly. Use --table NAME or give a single file path.",
            )
        )
    guards, intermittent = [], []
    for item in inputs:
        facts = item.get("declarations", {})
        guards.extend(dict(name=item["name"], **g) for g in facts.get("halt_conditions", []))
        for wall in facts.get("walls", []):
            stride = wall["options"].get("STRIDE", "1")
            if stride != "1":
                intermittent.append(dict(name=item["name"], **wall))
    if intermittent:
        findings.append(
            dict(
                code="input.restraint_cadence",
                name=intermittent[0]["name"],
                message="Compare restraint STRIDE, monitoring cadence and per-atom force vectors. A stride alone cannot identify a cause.",
            )
        )
    halted = any(f["code"] in {"lammps.halt", "lammps.error", "lammps.quit"} for f in findings)
    route = (
        "Inspect the runtime event and same-frame evidence before changing any settings."
        if halted
        else "Select one table and confirm its clock."
        if not preview or not preview["time_unit"] or not preview["spacing_hint"]
        else "Choose a physical field. Use watch on growing output or assess on a stable table."
    )
    return dict(
        kind="diagnose",
        schema_version=SCHEMA_VERSION,
        tool_version=VERSION,
        status="review"
        if halted
        else "inconclusive"
        if not preview
        else "review"
        if findings
        else "observed",
        candidates=candidates,
        table=preview,
        inputs=inputs,
        logs=logs,
        guards=guards,
        intermittent_restraints=intermittent,
        findings=findings,
        next_check=route,
        limitations=[
            "Only input declarations, table prefixes of up to 64 KiB and up to 64 KiB per log tail are inspected.",
            "A halt may be intentional. A later warning, a force magnitude or an input stride alone cannot attribute the cause.",
            "No inferred states, runtime certification, process status or convergence assessment.",
        ],
    )


def diagnose_rows(r):
    yield "Scope", r["status"]
    for log in r["logs"]:
        if "halt" in log:
            event = log["halt"]
            yield (
                "Halt condition",
                (
                    f"{log['name']} byte {event['offset']} · {event['fix']} · "
                    f"step {event['step']} · value {event['value']}"
                ),
            )
        if "plugin_warning_offset" in log:
            relation = (
                "after the observed halt"
                if log.get("halt", {}).get("offset", math.inf) < log["plugin_warning_offset"]
                else "order relative to a halt unconfirmed"
            )
            yield (
                "PLUMED warning",
                f"{log['name']} byte {log['plugin_warning_offset']} · {relation}",
            )
        if "first_nonzero_quit" in log and log["first_nonzero_quit"] != log["quit"]:
            yield "First nonzero quit", f"{log['name']} · code {log['first_nonzero_quit']['code']}"
        if "quit" in log:
            yield "Recorded quit", f"{log['name']} · code {log['quit']['code']}"
    for g in r["guards"]:
        yield (
            "Declared halt",
            (
                f"{g['fix']} · every {g['every']} steps · "
                f"{g['quantity']} {g['operator']} {g['threshold']}"
            ),
        )
    for entry in r["intermittent_restraints"]:
        yield (
            "Restraint cadence",
            (
                f"{entry['label'] or entry['action']} · "
                f"STRIDE {entry['options']['STRIDE']} · {entry['name']} line {entry['line']}"
            ),
        )
    if r["table"]:
        t = r["table"]
        yield "Table", t["name"] + " · " + ", ".join(t["fields"])
        yield (
            "Saved spacing hint",
            f"{t['spacing_hint']} · {t['time_unit'] or 'unit unknown'} · {t['unit_basis']}",
        )
    else:
        yield "Candidates", ", ".join(r["candidates"]) or "None"
    for f in r["findings"]:
        yield f["code"], f["name"] + " · " + f["message"]
    yield "Next check", r["next_check"]
