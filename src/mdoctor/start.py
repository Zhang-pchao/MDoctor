"""Bounded, read-only first look at a directory, before or during a run."""
import math
import os
import stat
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path

from .audit import ADAPTERS, inspect_run
from .io import CLOCK_NAMES, STEP_NAMES
from .model import SCHEMA_VERSION, VERSION

_PREFIX = 65536
_INPUTS = {"lammps_input", "plumed_input"}
_TABLES = {"colvar", "model_devi", "table"}


def _prefix(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Choose a regular file without symlinks.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        if not os.path.samestat(info, os.fstat(fd)):
            raise ValueError("Source changed during selection.")
        raw = f.read(_PREFIX)
        if not os.path.samestat(info, path.lstat()):
            raise ValueError("Source was replaced.")
    return raw


def _preview(path, *, raw=None):
    if raw is None:
        raw = _prefix(path)
    if b"\0" in raw:
        raise ValueError("Binary data are unsupported.")
    header = None
    times = []
    for line in raw.split(b"\n")[:-1]:
        text = line.decode("utf-8-sig").strip()
        if not text:
            continue
        if text.split(None, 2)[:2] == ["#!", "FIELDS"]:
            fields = text.split()[2:]
        elif (text.lstrip("# ").split(maxsplit=1) or [""])[0] in CLOCK_NAMES:
            fields = text.lstrip("# ").split()
        elif text.startswith("#"):
            continue
        else:
            if header is None or len(text.split()) != len(header):
                raise ValueError("No supported header or mismatched field count.")
            values = list(map(float, text.split()))
            if not all(map(math.isfinite, values)):
                raise ValueError("Non-finite preview value.")
            if header[0] in STEP_NAMES and (not values[0].is_integer() or abs(values[0]) >= 2**53):
                raise ValueError("Use integer step indices below 2**53.")
            times.append(values[0])
            if len(times) == 3:
                break
            continue
        if header is not None:
            break
        if (
            not 2 <= len(fields) <= 4096
            or fields[0] not in CLOCK_NAMES
            or len(set(fields)) != len(fields)
            or not all(v.isprintable() for v in fields)
        ):
            raise ValueError("Expected unique fields starting with time or step.")
        header = fields
    if header is None:
        raise ValueError("No complete supported header in first 64 KiB.")
    hint = None
    if len(times) == 3:
        a, b = times[1] - times[0], times[2] - times[1]
        if a > 0 and math.isfinite(a) and math.isclose(a, b, rel_tol=1e-6):
            hint = a
    return {
        "fields": header,
        "preview_rows": len(times),
        "spacing_hint": hint,
        "prefix_sha256": sha256(raw).hexdigest(),
        "prefix_bytes": len(raw),
    }


def _selection(root, explicit):
    if explicit is not None:
        if not isinstance(explicit, dict) or not explicit:
            raise ValueError("Supply a filename-to-role mapping.")
        for name, role in explicit.items():
            if (
                not isinstance(name, str)
                or name in {"", ".", ".."}
                or Path(name).name != name
                or "\0" in name
            ):
                raise ValueError("Use direct child filenames.")
            if role not in tuple(a.role for a in ADAPTERS) + ("xvg",):
                raise ValueError("Unknown role.")
        return explicit
    selected = {}
    for n, p in enumerate(root.iterdir(), 1):
        if n > 10000:
            raise ValueError("More than 10000 directory entries. Use --file to narrow the scope.")
        for a in ADAPTERS:
            if any(fnmatchcase(p.name, pat) for pat in a.patterns):
                selected[p.name] = a.role
                break
        if p.suffix.lower() == ".xvg":
            selected.setdefault(p.name, "xvg")
        if len(selected) > 64:
            raise ValueError("More than 64 candidates. Use --file to narrow the scope.")
    return selected


def _args(item):
    return item["options"].get("ARG", "").split(",")


def _preflight(scan, field, issue):
    facts = scan.facts
    if scan.role == "lammps_input":
        if facts.get("timestep", 1) <= 0:
            issue("input.timestep", "Verify the nonpositive integration step.")
        if facts.get("plumed_files"):
            for file in facts["plumed_files"]:
                issue("input.link", "Confirm the PLUMED file referenced by LAMMPS.", target=file)
        return
    prints = facts["prints"]
    for entry in prints + facts["biases"]:
        attr = "STRIDE" if entry["action"] == "PRINT" else "PACE"
        val = entry["options"].get(attr)
        if val is not None and not (val.isascii() and val.isdecimal() and int(val) > 0):
            issue(
                "input.cadence",
                f"Check the declared {attr}. A positive integer is expected.",
                entry["line"],
            )
    if not (field or facts["biases"]):
        return
    if not prints:
        issue(
            "input.no_print", "No explicit PRINT found. Verify how the observable will be recorded."
        )
        return
    declared = {x for p in prints for x in _args(p)}
    if any(not x or "*" in x or x == "<unresolved>" or ":" in x for x in declared):
        issue("input.dynamic_print", "Resolve wildcard or dynamic PRINT columns at runtime.")
        return
    if field and field not in declared:
        issue("input.field", "The requested field is absent from literal PRINT arguments.")
    for bias in facts["biases"]:
        for x in _args(bias):
            if x and x not in declared and x != "<unresolved>":
                issue(
                    "input.cv_unrecorded",
                    f"Verify how bias argument {x} will be recorded.",
                    bias["line"],
                )


def start_run(directory=".", *, files=None, field=None):
    """Preview input declarations and discover the next applicable diagnostic."""
    root = Path(directory)
    if not root.is_dir():
        raise ValueError("Select an existing run directory.")
    if field is not None and (
        not isinstance(field, str) or not field.isprintable() or field.split() != [field]
    ):
        raise ValueError("Select one field name without whitespace.")
    chosen = _selection(root, files)
    if len(chosen) > 64:
        raise ValueError("Select at most 64 files.")
    records = []
    findings = []
    routes = []
    for name, role in sorted(chosen.items()):
        entry = {"name": name, "role": role}
        records.append(entry)

        def issue(code, message, line=None, *, target=None):
            if target is not None and chosen.get(target) == "plumed_input":
                return
            findings.append(dict(code=code, message=message, name=name, line=line))

        path = root / name
        try:
            st = path.lstat()
            if not stat.S_ISREG(st.st_mode):
                raise ValueError("Choose a regular file without symlinks.")
            if role in _INPUTS:
                if st.st_size > 2**20:
                    raise ValueError("Input larger than 1 MiB. Use check for full inspection.")
                scan = inspect_run(root, files={name: role}, checks=()).files[0]
                for finding in scan.findings:
                    issue(finding.code, finding.action, finding.line)
                if not scan.complete:
                    issue("input.incomplete", "Retry on a stable, readable input.")
                    continue
                entry.update(declarations=scan.facts, sha256=scan.sha256)
                _preflight(scan, field, issue)
            elif role in _TABLES:
                entry.update(_preview(path))
                if field:
                    entry["has_field"] = field in entry["fields"][1:]
                if entry["preview_rows"] == 3 and entry["spacing_hint"] is None:
                    issue(
                        "table.cadence",
                        "The first two saved intervals disagree or the clock reset.",
                    )
            else:
                entry["selection"] = "name_only"
        except (OSError, ValueError) as exc:
            issue(
                "preview.unavailable",
                str(exc)
                if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError)
                else "Cannot preview this text file.",
            )
    tables = [r for r in records if "fields" in r]
    if field and tables and not any(r["has_field"] for r in tables):
        findings.append(
            dict(
                code="table.field",
                message="The requested field is absent from all previewed tables.",
                name="table headers",
                line=None,
            )
        )
    roles = {r["role"] for r in records}
    if roles & _INPUTS:
        routes.append(
            "Before launch, confirm units, integrator, output fields and restart history with the runtime."
        )
    if any("fields" in r for r in records):
        routes.extend(
            [
                "During a run, use watch with a named field and confirmed saved spacing.",
                "On a stable segment, use cv for state returns and dependence for correlation.",
            ]
        )
    if "xvg" in roles:
        routes.append("Use xvg on a single labeled GROMACS series.")
    if roles - {"xvg"}:
        routes.append("For full file checks, use check on stable inputs with the same selection.")
    if not routes:
        routes.append(
            "Select a file with --file table=NAME or --file lammps_input=NAME. Use demo for a worked example."
        )
    return dict(
        kind="start",
        schema_version=SCHEMA_VERSION,
        tool_version=VERSION,
        status="review" if findings else "inspected" if records else "inconclusive",
        field=field,
        inventory=records,
        findings=findings,
        routes=routes,
        limitations=[
            "Input declarations only. No runtime, accelerator, plugin or restart validation.",
            "Prefix hints use up to three complete rows. Confirm clock units and saved spacing. Other outputs are listed by name only.",
        ],
    )
