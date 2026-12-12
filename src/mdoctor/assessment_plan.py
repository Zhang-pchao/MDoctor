"""A frozen, engine-independent declaration of saved-grid CV checks."""
import hashlib
import json
from math import ulp

from .cv import _columns
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number, _validate

_REQUIRED = {
    "version",
    "target",
    "coordinate",
    "value_unit",
    "time_unit",
    "estimator",
    "interval",
    "period",
    "states",
    "parents",
    "development_parents",
}
_OPTIONAL = {
    "bead_index",
    "min_dwell",
    "variants",
    "dwells",
    "strides",
    "blocks",
    "reference",
    "alternative_labels",
    "label_time_unit",
    "label_grid",
    "phase_mode",
}


def _integer(x, key, lo, hi):
    if not isinstance(x, int) or isinstance(x, bool) or not lo <= x <= hi:
        raise ValueError(f"Expected an integer {key} in [{lo}, {hi}].")


def _choices(plan, key, limit=8):
    items = plan.get(key, [])
    if not isinstance(items, list) or len(items) > limit or (key in plan and not items):
        raise ValueError(f"Supply 1 to {limit} choices for {key}, or omit it.")
    for i, item in enumerate(items):
        if item in items[:i]:
            raise ValueError(f"Duplicate {key} choice.")
    return items


def _validate_labels(plan):
    q = plan["coordinate"]
    _columns(q, None)
    if "reference" not in plan:
        if "alternative_labels" in plan:
            raise ValueError("Supply a primary reference before alternative labels.")
        return
    ref = plan["reference"]
    keys = {"field", "provenance", "independent", "min_per_class", "max_unassigned"}
    if plan["period"] is None:
        keys |= {"direction", "min_auc"}
    if not isinstance(ref, dict) or set(ref) != keys:
        raise ValueError(f"Expected reference keys {sorted(keys)}.")
    _integer(ref["min_per_class"], "min_per_class", 1, 500_000)
    if not 0 <= _number(ref["max_unassigned"], "max_unassigned") < 1:
        raise ValueError("Use 0 <= max_unassigned < 1.")
    if plan["period"] is None:
        if (
            ref["direction"] not in ("higher", "lower")
            or not 0.5 < _number(ref["min_auc"], "min_auc") <= 1
        ):
            raise ValueError("Specify higher or lower and a directional min_auc in (0.5, 1].")
    names = set()
    for label in [ref, *_choices(plan, "alternative_labels", 3)]:
        if label is not ref and (
            not isinstance(label, dict) or set(label) != {"field", "provenance", "independent"}
        ):
            raise ValueError("Each alternative needs field, provenance and independent.")
        _label(label["provenance"], "independent label provenance")
        field = _label(label["field"], "reference field")
        _columns(q, field)
        if label["independent"] is not True or field in names:
            raise ValueError("Use distinct, independently assigned label fields.")
        names.add(field)


_TIME_EXPONENTS = {"fs": -15, "ps": -12, "ns": -9, "us": -6, "ms": -3, "s": 0}
_STEP_UNITS = {"step", "steps"}


def _validate_grid(plan):
    grid = plan["label_grid"]
    if not isinstance(grid, dict) or set(grid) != {"stride", "phase", "scale", "provenance"}:
        raise ValueError("Supply stride, phase, scale and provenance in label_grid.")
    _integer(grid["stride"], "label stride", 1, 500_000)
    _integer(grid["phase"], "label phase", 0, grid["stride"] - 1)
    _label(grid["provenance"], "clock conversion provenance")
    scale = _number(grid["scale"], "label scale", positive=True)
    unit = _label(plan.get("label_time_unit"), "label_time_unit")
    target = plan["time_unit"]
    units = _TIME_EXPONENTS.keys() | _STEP_UNITS
    if "reference" not in plan or unit not in units or target not in units:
        raise ValueError(
            "A label grid requires reference labels and explicit supported clock units."
        )
    if unit in _STEP_UNITS and target in _STEP_UNITS and scale != 1:
        raise ValueError("Use scale 1 between step axes.")
    if unit in _TIME_EXPONENTS and target in _TIME_EXPONENTS:
        expected = 10 ** (_TIME_EXPONENTS[unit] - _TIME_EXPONENTS[target])
        if grid["scale"] != expected:
            raise ValueError("Label scale conflicts with the declared time units.")
    _number(plan["interval"] * grid["stride"] / scale, "label interval", positive=True)


def _validate_plan(plan):
    if (
        not isinstance(plan, dict)
        or not _REQUIRED <= plan.keys()
        or plan.keys() - _REQUIRED - _OPTIONAL
    ):
        raise ValueError(
            "Supply the exact version 1 assessment fields. See mdoctor assess --example."
        )
    for key in ("target", "value_unit", "time_unit"):
        _label(plan[key], key)
    if plan["estimator"] not in ("classical", "centroid", "bead", "bead_mean", "other"):
        raise ValueError("Specify classical, centroid, bead, bead_mean or other.")
    if plan["estimator"] == "bead":
        _integer(plan.get("bead_index"), "zero-based bead_index", 0, 1_000_000)
    elif "bead_index" in plan:
        raise ValueError("Use bead_index only for a single bead.")
    seen = set()
    for key, lo, hi in (("parents", 1, 16), ("development_parents", 0, 1024)):
        group = plan[key]
        if not isinstance(group, list) or not lo <= len(group) <= hi:
            raise ValueError(f"Supply {lo} to {hi} IDs in {key}.")
        for item in group:
            name = _label(item, "parent ID")
            if name != name.strip() or name.casefold() in seen:
                raise ValueError("Use unique, disjoint evaluation and development parent IDs.")
            seen.add(name.casefold())
    base = {k: plan[k] for k in ("version", "coordinate", "time_unit", "period", "interval")}
    dwell = plan.get("min_dwell", 0)
    for states in [plan["states"], *_choices(plan, "variants")]:
        _validate(dict(base, states=states, min_dwell=dwell), 1)
        if plan["period"] and any(
            ulp(x) > plan["period"] / 1024 for pair in states.values() for x in pair
        ):
            raise ValueError("Insufficient precision for periodic state bounds.")
    if plan["states"] in plan.get("variants", []):
        raise ValueError("Choose state variants different from baseline.")
    for value in _choices(plan, "dwells"):
        if _number(value, "dwell") < 0 or value == dwell:
            raise ValueError("Choose nonnegative dwells different from baseline.")
    for value in _choices(plan, "strides"):
        _integer(value, "stride multiplier", 2, 500_000)
    if "blocks" in plan:
        _integer(plan["blocks"], "blocks", 2, 16)
    if "phase_mode" in plan:
        if "strides" not in plan or plan["phase_mode"] not in ("first", "all"):
            raise ValueError("Use phase_mode first or all with explicit strides.")
        if plan["phase_mode"] == "all" and sum(plan["strides"]) > 32:
            raise ValueError("Select at most 32 phases across all stride grids.")
    if "label_grid" in plan:
        _validate_grid(plan)
    elif "label_time_unit" in plan and (
        "reference" not in plan or plan["label_time_unit"] != plan["time_unit"]
    ):
        raise ValueError("External labels require a reference and matching label_time_unit.")
    _validate_labels(plan)


def register_assessment(plan: dict) -> dict:
    """Check and bind all choices before reviewing any evaluation table."""
    _validate_plan(plan)
    payload = json.dumps(
        {"plan": plan, "tool_version": VERSION},
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "kind": "assessment_plan",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "plan_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "plan": json.loads(payload)["plan"],
        "status": "registered",
        "limitations": [
            "No tables inspected. Archive this digest before evaluation. It cannot prove timing or independence."
        ],
    }
