"""Cross-file checks. A declaration or a file alone never proves restoration."""
from math import isclose, isfinite

from .model import Scan


def _check_bias(source: Scan, bias: dict, by_name: dict[str, Scan]) -> None:
    options = bias["options"]
    method = bias["action"]
    line = bias["line"]
    opes = method.startswith("OPES_")
    mode = options.get("RESTART", "AUTO").upper()
    requested = mode == "YES" or (mode == "AUTO" and source.facts["restart"])
    if mode not in {"YES", "NO", "AUTO"}:
        source.add(
            "restart.mode_unknown",
            "warning",
            "Unrecognized restart mode.",
            "Check the effective restart directive in the PLUMED log.",
            line,
        )
        return
    if any(key.startswith("WALKERS_") for key in options):
        source.add(
            "restart.walkers",
            "warning",
            "Multi-walker history is outside this check.",
            "Identify each walker, shared bias and synchronization policy.",
            line,
        )
        return
    # An engine may read an equilibrated restart to initialize a fresh bias.
    state = options.get("STATE_RFILE" if opes else "GRID_RFILE")
    if not requested and state is None:
        return
    if state is not None and not opes:
        source.add(
            "restart.grid",
            "warning",
            "Grid history was declared but not evaluated.",
            "Check the grid version, units and correspondence to the checkpoint.",
            line,
        )
        return
    if state is not None and not requested:
        source.add(
            "restart.state_declaration",
            "info",
            "A state input is declared without explicit restart.",
            "Verify whether the engine requested bias restoration.",
            line,
        )
    if method == "PBMETAD":
        source.add(
            "restart.parallel_bias",
            "warning",
            "PBMETAD histories need separate review.",
            "Check all hill files and the bias groups before joining segments.",
            line,
        )
        return
    role = "state" if state else ("kernels" if opes else "hills")
    name = state or options.get("FILE", role.upper())
    if name == "<unresolved>":
        return
    history = by_name.get(name)
    record = {
        "action": method,
        "line": line,
        "source": name,
        "role": role,
        "restoration": "unverified",
    }
    source.facts.setdefault("history_references", []).append(record)
    if history is None or history.role != role:
        record["observation"] = "not_inspected"
        source.add(
            "restart.history_unseen",
            "warning",
            f"Expected {role} history is absent from the inspected selection.",
            "Locate the original history and include it explicitly with the correct role.",
            line,
        )
        return
    if (
        not history.complete
        or not history.facts.get("rows")
        or any(f.severity != "info" for f in history.findings)
    ):
        record["observation"] = "requires_review"
        source.add(
            "restart.history_unusable",
            "warning",
            "Referenced history needs review.",
            "Check the referenced table before evaluating the restart.",
            line,
        )
        return
    action = history.facts.get("action")
    if opes and action and action.lower() != f"{method}_{role}".lower():
        record["observation"] = "action_mismatch"
        source.add(
            "restart.method_mismatch",
            "error",
            "History method or kind differs from the declaration.",
            "Compare the SET action line with the requested method and file role.",
            line,
        )
        return
    if opes:
        arguments = options.get("ARG", "").split(",")
        columns = history.facts["fields"]
        if not all(arg and all(c.isalnum() or c in "_-." for c in arg) for arg in arguments):
            record["observation"] = "unresolved_arguments"
            source.add(
                "restart.arguments",
                "warning",
                "Bias arguments could not be resolved.",
                "Compare the expanded CV list with the history columns.",
                line,
            )
            return
        expected = ["time", *arguments, *("sigma_" + a for a in arguments), "height"]
        if role == "kernels":
            expected.append("logweight")
        if columns != expected:
            record["observation"] = "field_mismatch"
            source.add(
                "restart.fields",
                "warning",
                "History columns differ from the declared OPES CV order or expected layout.",
                "Check CV names, order, widths and method version before using this history.",
                line,
            )
            return
    record["observation"] = "table_present"
    if role == "kernels":
        source.add(
            "restart.kernels_only",
            "warning",
            "Only a KERNELS restart is declared.",
            "Check kernel precision and adaptive widths. Locate paired STATE data for exact bias recovery.",
            line,
        )
    else:
        source.add(
            "restart.unverified",
            "info",
            "History table present. Restoration remains unverified.",
            "Compare the parent checkpoint, step convention, bias settings and execution log.",
            line,
        )


def _compare_clock(engine: Scan, source: Scan, table: Scan, output: dict) -> None:
    """Compare mean output intervals only when a static clock can be linked by name."""
    data, series = engine.facts, table.facts
    if (
        engine.findings
        or data.get("clock_indirect")
        or data.get("timestep_declarations") != 1
        or data.get("units_declarations") != 1
        or data.get("plumed_files") != [source.name]
        or not table.complete
        or table.findings
        or series.get("clock") != "time"
        or series.get("rows", 0) < 3
        or series["headers"] != 1
        or not data.get("timestep")
        or any(f.code == "plumed.partial" for f in source.findings)
    ):
        return
    units = source.facts["units"]
    md_ps = {"real": 0.001, "metal": 1.0}.get(data.get("units"))
    unit = units.get("TIME", "ps")
    cv_ps = {"fs": 0.001, "ps": 1.0, "ns": 1000.0}.get(unit)
    stride = output["options"].get("STRIDE", "")
    if (
        "NATURAL" in units
        or not md_ps
        or not cv_ps
        or not stride.isdecimal()
        or len(stride) > 12
        or not int(stride)
    ):
        return
    expected = data["timestep"] * md_ps * int(stride) / cv_ps
    measured = (series["last_time"] - series["first_time"]) / (series["rows"] - 1)
    if not (isfinite(expected) and expected > 0 and isfinite(measured)):
        return
    series["cadence"] = {
        "unit": unit,
        "mean_interval": measured,
        "declared_interval": expected,
        "engine_input": engine.name,
        "plumed_input": source.name,
    }
    if not isclose(measured, expected, rel_tol=1e-5, abs_tol=1e-12):
        source.add(
            "clock.interval",
            "warning",
            f"Mean PRINT interval {measured:.8g} {unit} differs from declared {expected:.8g} {unit}.",
            "Check units, precision, skipped records, segment boundaries and runtime timestep.",
            output["line"],
        )


def check_links(scans: list[Scan]) -> None:
    """Resolve local references only against the user's selection. Never open an input-supplied path."""
    by_name = {scan.name: scan for scan in scans}
    engines = [s for s in scans if s.role == "lammps_input" and s.complete]
    for scan in scans:
        if not scan.complete:
            continue
        if scan.role == "lammps_input":
            for name in scan.facts["plumed_files"]:
                if name not in by_name or by_name[name].role != "plumed_input":
                    scan.add(
                        "lammps.plumed_unseen",
                        "warning",
                        "A declared PLUMED input was not inspected.",
                        "Select the actual PLUMED input and confirm its runtime location.",
                    )
        if scan.role != "plumed_input":
            continue
        for bias in scan.facts["biases"]:
            _check_bias(scan, bias, by_name)
        for output in scan.facts["prints"]:
            options = output["options"]
            name = options.get("FILE")
            if not name or name == "<unresolved>":
                continue
            table = by_name.get(name)
            if table is None or table.role != "colvar":
                scan.add(
                    "plumed.print_unseen",
                    "warning",
                    "A PRINT output was not inspected as COLVAR.",
                    "Check output names, replica suffixes and the selected files.",
                    output["line"],
                )
                continue
            if len(engines) == 1 and len(scan.facts["prints"]) == 1:
                _compare_clock(engines[0], scan, table, output)
            fields = table.facts.get("fields", [])
            args = options.get("ARG", "").split(",")
            if fields and any(
                arg
                and arg not in fields
                and "*" not in arg
                and "@" not in arg
                and arg != "<unresolved>"
                for arg in args
            ):
                scan.add(
                    "plumed.print_fields",
                    "warning",
                    "A literal PRINT argument is absent from the first header.",
                    "Check expanded components, runtime input and the selected COLVAR.",
                    output["line"],
                )


def compare_parent_state(scans: list[Scan], parent: Scan) -> None:
    """Compare bytes of one explicitly supplied reference with one declared OPES input."""
    refs = [
        ref
        for scan in scans
        if scan.role == "plumed_input"
        for ref in scan.facts.get("history_references", [])
        if ref["role"] == "state"
    ]
    if len(refs) != 1 or refs[0]["observation"] != "table_present" or not parent.complete:
        parent.add(
            "restart.parent_unresolved",
            "warning",
            "Cannot select one structurally compatible reference and child state.",
            "Select one PLUMED input, its STATE_RFILE and a stable parent STATE.",
        )
        return
    child = next(s for s in scans if s.name == refs[0]["source"])
    same = parent.sha256 == child.sha256
    parent.facts.update(compared_with=child.name, identical_bytes=same)
    if same:
        parent.add(
            "restart.parent_equal",
            "info",
            "Parent and declared input STATE are byte-identical.",
            "Verify MD step and execution provenance independently.",
        )
    else:
        parent.add(
            "restart.parent_differs",
            "warning",
            "Parent and declared input STATE differ in bytes.",
            "Check generation, representation and step before assuming continuity.",
        )
