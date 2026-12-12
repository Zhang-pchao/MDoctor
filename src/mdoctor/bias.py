"""Read-only energy accounting and single-walker OPES history checks on a fixed span."""
import math
import re
from copy import deepcopy
from fractions import Fraction

from .evaluation import _hash
from .io import CLOCK_NAMES, STEP_NAMES, read_lines
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number
from .statistics import _R, _TO_KJ_MOL, _mass


def _keys(data, required, optional=()):
    if (
        not isinstance(data, dict)
        or not set(required) <= data.keys()
        or data.keys() - set(required) - set(optional)
    ):
        raise ValueError(f"Expected {sorted(required)} with optional keys {sorted(optional)}.")


def _names(fields):
    if not isinstance(fields, list) or not 1 <= len(fields) <= 128:
        raise ValueError("Supply a list of 1 to 128 column names.")
    for field in fields:
        if _label(field, "column").split() != [field] or field in CLOCK_NAMES:
            raise ValueError("Use non-clock column names.")
    if len(fields) != len(set(fields)):
        raise ValueError("Use distinct column names.")


def _validate(plan):
    required = {"version", "method", "time_unit", "energy_unit", "window", "interval", "terms"}
    opes = isinstance(plan, dict) and plan.get("method") == "OPES_METAD"
    if opes:
        required.update(("coordinates", "kernel_grid"))
    options = {"weights", "total", "tolerance"}
    if opes:
        options.update(("restart", "coordinate_tolerances"))
    _keys(plan, required, options)
    if (
        not isinstance(plan["version"], int)
        or isinstance(plan["version"], bool)
        or plan["version"] != 1
        or plan["method"] not in ("OPES_METAD", "named")
    ):
        raise ValueError("Use version 1 with OPES_METAD or named.")
    if plan["energy_unit"] not in tuple(_TO_KJ_MOL):
        raise ValueError("Use kJ/mol, kcal/mol or eV.")
    _label(plan["time_unit"], "time unit")
    if opes and plan["time_unit"].casefold() in ("step", "steps"):
        raise ValueError("Use a physical time axis for OPES.")
    window = plan["window"]
    if not isinstance(window, list) or len(window) != 2:
        raise ValueError("Use window [start, end].")
    start, end = (_number(x, "time") for x in window)
    if start >= end:
        raise ValueError("Select an increasing time window.")
    _number(plan["interval"], "interval", positive=True)
    _names(plan["terms"])
    if any(t.endswith((".rct", ".neff", ".zed", ".nker")) for t in plan["terms"]):
        raise ValueError("Declare energy terms only. Separate the OPES diagnostic fields.")
    if "total" in plan or "tolerance" in plan:
        _names([*plan["terms"], plan.get("total")])
        if _number(plan.get("tolerance"), "tolerance") < 0:
            raise ValueError("Supply a non-negative absolute tolerance.")
    if "weights" in plan:
        weights = plan["weights"]
        _keys(weights, {"term", "temperature_K", "max_share"})
        term = weights["term"]
        if term not in plan["terms"] or (opes and not term.endswith(".bias")):
            raise ValueError("Select a declared added energy. For OPES use label.bias.")
        if not _R * _number(weights["temperature_K"], "temperature_K", positive=True):
            raise ValueError("Temperature too small to represent RT.")
        if _number(weights["max_share"], "max_share", positive=True) > 1:
            raise ValueError("Use 0 < max_share <= 1.")
    if opes:
        _names(plan["coordinates"])
        if (
            set(plan["coordinates"]) & set(plan["terms"])
            or plan.get("total") in plan["coordinates"]
        ):
            raise ValueError("Separate the bias coordinates and energies.")
        if "coordinate_tolerances" in plan:
            tolerances = plan["coordinate_tolerances"]
            _keys(tolerances, plan["coordinates"])
            if any(_number(t, "coordinate tolerance") < 0 for t in tolerances.values()):
                raise ValueError("Use a non-negative absolute tolerance for each coordinate.")
        grid = plan["kernel_grid"]
        _keys(grid, {"first", "interval"})
        if _number(grid["first"], "first") > end:
            raise ValueError("Select a window reaching the first expected kernel.")
        _number(grid["interval"], "kernel interval", positive=True)
        if "restart" in plan:
            restart = plan["restart"]
            _keys(restart, {"time", "sha256"})
            if not start <= _number(restart["time"], "restart time") <= end:
                raise ValueError("Select a checkpoint inside the window.")
            if not isinstance(restart["sha256"], str) or not re.fullmatch(
                "[a-f0-9]{64}", restart["sha256"]
            ):
                raise ValueError("Supply the expected paired checkpoint SHA-256.")


def _records(path, plan, info, *, expected=None):
    """One stable named numeric table. Reject sections rather than merging clocks."""
    fields = None
    metadata = {}
    info.update(rows=0, selected_rows=0)
    with read_lines(path) as source:
        for line, raw in source:
            text = raw.strip()
            if not text:
                continue
            parts = text.split()
            plain = text.lstrip("# ").split()
            if parts[:2] == ["#!", "SET"]:
                if info["rows"] or len(parts) < 4:
                    raise ValueError(f"Unexpected metadata at line {line}.")
                key = parts[2]
                if key in ("time_unit", "energy_unit", "action", "counter"):
                    if len(parts) != 4 or key in metadata:
                        raise ValueError(f"Ambiguous {key} at line {line}.")
                    metadata[key] = parts[3]
                    if key == "counter" and expected is not None:
                        counter = float(parts[3])
                        if not counter.is_integer() or counter <= 0:
                            raise ValueError(f"Invalid OPES counter at line {line}.")
                    if key.endswith("_unit") and metadata[key] != plan[key]:
                        raise ValueError(f"Conflicting {key} at line {line}.")
                continue
            if parts[:2] == ["#!", "FIELDS"] or (plain and plain[0] in CLOCK_NAMES):
                if fields is not None:
                    raise ValueError(f"Repeated header at line {line}. Select a single segment.")
                fields = parts[2:] if parts[:2] == ["#!", "FIELDS"] else plain
                if (
                    not fields
                    or len(fields) > 4096
                    or len(set(fields)) != len(fields)
                    or fields[0] not in CLOCK_NAMES
                    or (expected is not None and fields != expected)
                ):
                    raise ValueError(f"Unexpected column names or order at line {line}.")
                step_unit = plan["time_unit"].casefold() in ("step", "steps")
                if (fields[0] in STEP_NAMES) != step_unit:
                    raise ValueError(
                        "Use a step column for step units and time for physical units."
                    )
                info.update(fields=fields, metadata=metadata)
                continue
            if text.startswith("#"):
                continue
            if not fields or len(parts) != len(fields):
                raise ValueError(f"Missing header or incorrect row width at line {line}.")
            try:
                numbers = list(map(float, parts))
            except ValueError:
                raise ValueError(f"Invalid numeric row at line {line}.") from None
            if not all(abs(x) < 1e100 for x in numbers):
                raise ValueError(f"Non-finite or out-of-range value at line {line}.")
            now = numbers[0]
            if fields[0] in STEP_NAMES and (not now.is_integer() or abs(now) >= 2**53):
                raise ValueError(f"Fractional or out-of-range step at line {line}.")
            info["rows"] += 1
            if plan["window"][0] <= now <= plan["window"][1]:
                info["selected_rows"] += 1
                info.setdefault("first_time", now)
                info.setdefault("first_line", line)
                info.update(last_time=now, last_line=line)
            yield line, now, dict(zip(fields, numbers))
    info.update(name=source.name, sha256=source.sha256, bytes_read=source.bytes_read)
    if not fields:
        raise ValueError("No table header found.")


def _observe(plan, path, issues):
    info, terms, energies = {}, {}, []
    observed = {} if "coordinate_tolerances" in plan else None
    start, end = plan["window"]
    prev = None
    total = plan.get("total")
    terms_to_read = plan["terms"] + ([total] if total else [])
    for line, now, row in _records(path, plan, info):
        if prev is not None and now <= prev:
            raise ValueError(f"Repeated or decreasing observation clock at line {line}.")
        before, prev = prev, now
        if not start <= now <= end:
            continue
        if info["selected_rows"] == 1:
            for key in terms_to_read:
                if key not in row:
                    issues.append(dict(code="missing_term", field=key))
                else:
                    terms[key] = dict(min=row[key], max=row[key], peak_line=line, peak_time=now)
            for name in plan.get("coordinates", []):
                if name not in row:
                    issues.append(dict(code="missing_coordinate", field=name))
                    observed = None
        elif not math.isclose(now - before, plan["interval"], rel_tol=1e-6):
            info.setdefault("first_gap_line", line)
        if observed is not None:
            if (len(observed) + 1) * len(plan["coordinates"]) > 500_000:
                raise ValueError("Select at most 500000 coordinate values for kernel comparison.")
            observed[now] = (line, tuple(row[k] for k in plan["coordinates"]))
        for key, stats in terms.items():
            v = row[key]
            if abs(v) > max(abs(stats["min"]), abs(stats["max"])):
                stats.update(peak_line=line, peak_time=now)
            stats["min"] = min(v, stats["min"])
            stats["max"] = max(v, stats["max"])
        if total and len(terms) == len(terms_to_read):
            diff = abs(row[total] - math.fsum(row[t] for t in plan["terms"]))
            if diff > info.get("max_abs_error", -1):
                info.update(max_abs_error=diff, max_error_line=line, max_error_time=now)
        if "weights" in plan and plan["weights"]["term"] in terms:
            if len(energies) >= 500_000:
                raise ValueError("Choose at most 500000 rows for the optional weight screen.")
            energies.append(row[plan["weights"]["term"]] * _TO_KJ_MOL[plan["energy_unit"]])
    if info.get("first_time") != start or info.get("last_time") != end:
        issues.append(dict(code="incomplete_window"))
    if "first_gap_line" in info:
        issues.append(dict(code="observation_gap", line=info["first_gap_line"]))
    if "max_abs_error" in info and info["max_abs_error"] > plan["tolerance"]:
        issues.append(
            dict(
                code="total_mismatch", line=info["max_error_line"], difference=info["max_abs_error"]
            )
        )
    return info, terms, energies, observed


def _check_position(plan, check, observed, row, line, now):
    """Compare uncompressed kernels at exact shared times in declared coordinate units."""
    if now not in observed:
        return
    source_line, values = observed[now]
    check["matched_rows"] += 1
    for key, value in zip(plan["coordinates"], values, strict=True):
        error = abs(row[key] - value)
        errors = check["max_abs_error"]
        errors[key] = max(errors.get(key, 0), error)
        if error > plan["coordinate_tolerances"][key] and "first_mismatch" not in check:
            check["first_mismatch"] = dict(
                field=key, time=now, kernel_line=line, table_line=source_line, difference=error
            )


def _history(plan, path, role, issues, observed=None):
    state = role == "state"
    absent = "restart_missing" if state else "missing_kernels"
    if path is None:
        issues.append(dict(code=absent))
        return None
    info = {}
    if observed is not None:
        info["coordinate_check"] = dict(matched_rows=0, max_abs_error={})
    coords = plan["coordinates"]
    sigma = ["sigma_" + c for c in coords]
    expected = ["time", *coords, *sigma, "height"]
    if not state:
        expected.append("logweight")
        # Derive counts from decimal declarations without a floating-point off-by-one.
        grid = plan["kernel_grid"]
        start, end, first, stride = (
            Fraction(str(x)) for x in (*plan["window"], grid["first"], grid["interval"])
        )
        index = max(0, math.ceil((start - first) / stride))
        info["expected_rows"] = max(0, 1 + math.floor((end - first) / stride) - index)
    prev = None
    try:
        for line, now, row in _records(path, plan, info, expected=expected):
            if any(row[k] <= 0 for k in sigma):
                info.setdefault("invalid_width_line", line)
            if row["height"] <= 0:
                info.setdefault("invalid_height_line", line)
            if state:
                if now != plan["restart"]["time"]:
                    info.setdefault("first_gap_line", line)
            else:
                if prev is not None and now <= prev:
                    info.setdefault("first_gap_line", line)
                if plan["window"][0] <= now <= plan["window"][1]:
                    if observed is not None:
                        _check_position(plan, info["coordinate_check"], observed, row, line, now)
                    if now != float(first + index * stride):
                        info.setdefault("first_gap_line", line)
                    index += 1
            prev = now
    except FileNotFoundError:
        issues.append(dict(code=absent))
        return None
    except ValueError as exc:
        issues.append(dict(code="invalid_" + role, reason=str(exc)))
        return None
    if (
        info["metadata"].get("action") != "OPES_METAD_" + role
        or "invalid_width_line" in info
        or "invalid_height_line" in info
        or (state and "counter" not in info["metadata"])
    ):
        issues.append(
            dict(
                code="invalid_" + role,
                reason="Verify the OPES action, positive widths and heights, and STATE counter.",
            )
        )
    if not info["rows"]:
        issues.append(dict(code=absent))
    if state:
        if "first_gap_line" in info:
            issues.append(dict(code="restart_gap", line=info["first_gap_line"]))
        if plan["restart"]["sha256"] != info["sha256"]:
            issues.append(dict(code="restart_digest_mismatch"))
    elif info["selected_rows"] != info["expected_rows"] or "first_gap_line" in info:
        issues.append(dict(code="kernel_grid_gap", line=info.get("first_gap_line")))
    elif not info["expected_rows"]:
        issues.append(dict(code="no_kernel_in_window"))
    if observed is not None and info["selected_rows"]:
        check = info["coordinate_check"]
        if not check["matched_rows"]:
            issues.append(dict(code="no_shared_kernel_time"))
        elif "first_mismatch" in check:
            issues.append(dict(code="kernel_coordinate_mismatch", **check["first_mismatch"]))
    return info


def bias_audit(plan, path, *, kernels=None, state=None):
    """Check an inclusive single-history window. Never run a simulation or infer its target."""
    _validate(plan)
    plan = deepcopy(plan)
    opes = plan["method"] == "OPES_METAD"
    if (not opes and kernels is not None) or ("restart" not in plan and state is not None):
        raise ValueError("Declare OPES_METAD for KERNELS and a restart for STATE.")
    issues = []
    table, terms, energies, observed = _observe(plan, path, issues)
    history = _history(plan, kernels, "kernels", issues, observed) if opes else None
    checkpoint = _history(plan, state, "state", issues) if "restart" in plan else None
    weights = None
    if "weights" in plan and not issues:
        cfg = plan["weights"]
        _, _, stats = _mass(energies, _R * cfg["temperature_K"])
        weights = dict(**cfg, **stats, rows=len(energies))
        if stats["max_weight_fraction"] > cfg["max_share"]:
            issues.append(dict(code="weight_concentration", share=stats["max_weight_fraction"]))
    return dict(
        kind="bias",
        tool_version=VERSION,
        schema_version=SCHEMA_VERSION,
        plan=plan,
        plan_sha256=_hash(dict(plan=plan, tool_version=VERSION)),
        status="review" if issues else "no_issues_detected",
        issues=issues,
        table=table,
        terms=terms,
        kernels=history,
        state=checkpoint,
        weights=weights,
        limitations=[
            "Coverage tests assume declared units, a fixed deposition schedule and one history.",
            "Kernel positions are checked only at shared timestamps with explicit coordinate tolerances. File lineage is unverified.",
            "A matching checkpoint binds saved bytes only. It cannot certify a successful restart.",
            "The exp(+V/RT) screen measures weight concentration. It gives no independent sample count.",
            "No inference about forces, quasi-stationarity, free energy or convergence.",
        ],
    )


def bias_rows(report):
    """Compact display for the shared report renderer."""
    plan = report["plan"]
    table = report["table"]
    yield "Bias audit", f"{report['status']} · {plan['method']}"
    yield (
        "Requested span",
        f"{plan['window']} {plan['time_unit']} · {table['selected_rows']} selected rows",
    )
    for entry in report["issues"]:
        yield (
            entry["code"],
            " · ".join(f"{k} {v}" for k, v in entry.items() if k != "code")
            or "Check the declared evidence.",
        )
    for name, term in report["terms"].items():
        yield (
            name,
            f"{term['min']:.8g} to {term['max']:.8g} {plan['energy_unit']} · largest magnitude at t={term['peak_time']} (line {term['peak_line']})",
        )
    if "max_abs_error" in table:
        yield (
            "Maximum sum error",
            f"{table['max_abs_error']:.8g} {plan['energy_unit']} · line {table['max_error_line']}",
        )
    if report["kernels"]:
        k = report["kernels"]
        yield "KERNELS", f"{k['selected_rows']} selected · {k['expected_rows']} expected"
        check = k.get("coordinate_check")
        if check is None:
            yield (
                "Kernel positions",
                "Not compared. Supply coordinate_tolerances and complete observations.",
            )
        else:
            yield (
                "Kernel positions",
                f"{check['matched_rows']} shared timestamps · maximum absolute errors {check['max_abs_error']}",
            )
    if report["state"]:
        yield "STATE", f"{report['state']['rows']} compressed rows · {report['state']['sha256']}"
    if report["weights"]:
        w = report["weights"]
        yield (
            "Weight concentration",
            f"Kish size {w['kish_ess']:.6g} · largest share {w['max_weight_fraction']:.4%}",
        )
    elif "weights" in plan:
        yield "Weight concentration", "Withheld due to incomplete or conflicting evidence."
