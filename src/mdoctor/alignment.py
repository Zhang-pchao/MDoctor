"""Align one stable coordinate and optional external labels without resampling."""
from fractions import Fraction
from math import isclose, ulp
from pathlib import Path

from .assessment_plan import _STEP_UNITS
from .cv import _regular_rows
from .xvg import read_xvg


def _xvg(plan, path, info, flags):
    meta, rows = read_xvg(path)
    for key in ("coordinate", "time_unit", "value_unit"):
        if meta[key] != plan[key]:
            raise ValueError(f"Match the XVG {key} exactly. No conversion is performed.")
    info.update(
        {
            k: meta[k]
            for k in ("name", "sha256", "bytes_read", "coordinate", "time_unit", "value_unit")
        }
    )
    info["clock"] = "time"
    if plan["coordinate"].endswith((".bias", ".rbias")):
        flags.add("bias_columns")
    previous = None
    for line, t, q in rows:
        if previous is not None and not isclose(t - previous, plan["interval"], rel_tol=1e-6):
            raise ValueError(f"Irregular XVG clock or wrong saved interval at line {line}.")
        if plan["period"] is not None and ulp(q) > plan["period"] / 1024:
            raise ValueError(f"Insufficient precision for periodic wrapping at XVG line {line}.")
        yield line, t, q, {}
        previous = t


def _check_axis(clock, unit, t):
    if (clock == "step") != (unit in _STEP_UNITS):
        raise ValueError("Match each label_grid unit to its time or step column.")
    if clock == "step" and (not t.is_integer() or abs(t) >= 2**53):
        raise ValueError("Use exactly representable integer step indices below 2**53.")


def _join(rows, labels, info, source, unit, grid):
    """Keep every original row and consume one label at each registered index."""
    count = total = 0
    scale = Fraction(str(grid["scale"])) if grid else None
    for line, t, q, embedded in rows:
        if embedded:
            raise ValueError("Ambiguous labels. A declared field occurs in both input tables.")
        index = total
        total += 1
        if grid:
            _check_axis(info["clock"], unit, t)
            if index % grid["stride"] != grid["phase"]:
                yield line, t, q, {}
                continue
        label = next(labels, None)
        if label is None:
            raise ValueError(f"Missing external label for coordinate line {line}.")
        number, when, _, data = label
        if grid:
            _check_axis(source["clock"], source["time_unit"], when)
            # Compare exact ratios of the shortest round-trip clock strings.
            matches = Fraction(str(when)) * scale == Fraction(str(t))
        else:
            if info["clock"] != source["clock"]:
                raise ValueError("Match clock types. A step index cannot be joined to a time axis.")
            matches = when == t
        if not matches:
            raise ValueError(
                f"Clock mismatch at coordinate line {line} and label line {number}. "
                "Align the two snapshots exactly before assessment."
            )
        if not count:
            source["first_line"] = number
        count += 1
        source["last_line"] = number
        yield line, t, q, data
    extra = next(labels, None)
    if extra is not None:
        raise ValueError(f"Extra external label at line {extra[0]}. Match the declared grid.")
    for table, declared in ((info, unit), (source, source["time_unit"])):
        if table.get("declared_time_unit", declared) != declared:
            raise ValueError("Conflicting time_unit metadata. Check the input units.")
    source["rows"] = count
    if grid:
        source.update(
            grid=grid,
            matched_rows=count,
            omitted_coordinate_rows=total - count,
            omitted_label_rows=0,
        )


def aligned_points(plan, path, label_path=None):
    """For a validated plan, return rows, metadata and flags. Consume to EOF before use."""
    info, flags = {}, set()
    xvg = Path(path).suffix.lower() == ".xvg"
    field = plan.get("reference", {}).get("field")
    extras = [r["field"] for r in plan.get("alternative_labels", [])]
    if label_path is None:
        if "label_time_unit" in plan or (xvg and field is not None):
            raise ValueError("Supply a separate label table with --labels and label_time_unit.")
        if xvg:
            return _xvg(plan, path, info, flags), info, flags
        rows = _regular_rows(
            path,
            plan["coordinate"],
            plan["interval"],
            plan["period"],
            field,
            info,
            flags,
            extra_labels=extras,
            clock_info=info,
        )
        return rows, info, flags

    grid = plan.get("label_grid")
    if field is None or (not grid and plan.get("label_time_unit") != plan["time_unit"]):
        raise ValueError("External labels need a reference and label_time_unit matching time_unit.")
    if Path(path).samefile(label_path):
        raise ValueError("Use a distinct external label table, separate from the coordinate.")
    fields = [field, *extras]
    if xvg:
        rows = _xvg(plan, path, info, flags)
    else:
        # Collect any embedded label fields so we can reject ambiguous sources.
        rows = _regular_rows(
            path,
            plan["coordinate"],
            plan["interval"],
            plan["period"],
            None,
            info,
            flags,
            extra_labels=fields,
            clock_info=info,
        )
    source = {"time_unit": plan["label_time_unit"], "fields": fields}
    info["label_source"] = source

    interval = plan["interval"]
    if grid:
        interval = interval * grid["stride"] / grid["scale"]

    # Use the primary label as both the mandatory column and first checked label.
    def labels():
        try:
            yield from _regular_rows(
                label_path,
                field,
                interval,
                None,
                field,
                source,
                set(),
                extra_labels=extras,
                clock_info=source,
            )
        except ValueError as exc:
            raise ValueError(f"External labels {fields}: {exc}") from exc

    return _join(rows, labels(), info, source, plan["time_unit"], grid), info, flags
