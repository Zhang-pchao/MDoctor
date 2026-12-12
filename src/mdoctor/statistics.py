"""Screen two-state occupancy ratios under explicit equilibrium assumptions.

The caller supplies regular, transient-trimmed stretches, checks history and
dwell-qualified transitions, and retains state labels before any dwell filter.
"""

import math
import re

_R = 0.00831446261815324  # kJ mol^-1 K^-1
_TO_KJ_MOL = {"kJ/mol": 1.0, "kcal/mol": 4.184, "eV": 96.48533212331002}
_COMMON = {
    "method",
    "temperature_K",
    "target_restraints",
    "terms_complete",
    "transient_excluded",
    "blocks",
}
_OPES = {"quasi_static", "bias_column", "bias_sign", "energy_unit"}
_Row = tuple[str, dict[str, float]]


def _number(x: object) -> bool:
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


def _conditions(config: dict) -> list[str]:
    method = config.get("method")
    if method not in ("unbiased", "OPES_METAD"):
        return ["Only unbiased and explicitly quasi-static OPES_METAD are supported."]
    reasons = []
    if config.keys() - _COMMON - (_OPES if method == "OPES_METAD" else set()):
        reasons.append("Unsupported weight options or additional bias terms were supplied.")
    temperature = config.get("temperature_K")
    if not _number(temperature) or temperature <= 0 or _R * temperature == 0:
        reasons.append("Declare a finite positive temperature_K with representable RT.")
    blocks = config.get("blocks", 4)
    if not isinstance(blocks, int) or not 2 <= blocks <= 64:
        reasons.append("Select an integer number of blocks from 2 to 64.")
    if config.get("target_restraints") not in ("none", "retained"):
        reasons.append("Explicitly declare absent or retained restraints. Removal is unsupported.")
    if config.get("terms_complete") is not True:
        reasons.append("Confirm all bias terms and the target ensemble.")
    if config.get("transient_excluded") is not True:
        reasons.append("Select a post-transient window before weighting.")
    if method == "OPES_METAD":
        column = config.get("bias_column")
        if not isinstance(column, str) or not re.fullmatch(r"[\w-]+\.bias", column):
            reasons.append("Select one OPES_METAD label.bias column. Never subtract rct.")
        if config.get("quasi_static") is not True:
            reasons.append("A quasi-static OPES_METAD bias must be independently justified.")
        if config.get("bias_sign") != "added":
            reasons.append("Confirm the recorded bias energy is added to the potential.")
        if config.get("energy_unit") not in tuple(_TO_KJ_MOL):
            reasons.append("Specify kJ/mol, kcal/mol or eV for the added energy.")
    return reasons


def _dynamics(series: list[list[_Row]]) -> dict:
    """Count within-stretch crossings and adjacent indicator pairs, including 'other'."""
    transitions = {"AB": 0, "BA": 0}
    count = 0
    # Three sufficient statistics for each state's lag-one Pearson correlation.
    pairs = {"A": [0, 0, 0], "B": [0, 0, 0]}
    for rows in series:
        prior = last_basin = None
        for state, _ in rows:
            if prior is not None:
                count += 1
                for key, totals in pairs.items():
                    totals[0] += prior == key
                    totals[1] += state == key
                    totals[2] += prior == state == key
            prior = state
            if state in ("A", "B"):
                if last_basin and last_basin != state:
                    transitions[last_basin + state] += 1
                last_basin = state

    corr = {}
    for key, (x, y, xy) in pairs.items():
        norm = math.sqrt(x * (count - x) * y * (count - y))
        corr[key] = (count * xy - x * y) / norm if norm else None
    return {"observed_switches": transitions, "adjacent_pairs": count, "indicator_lag1": corr}


def _mass(energies: list[float], rt: float) -> tuple[float, float, dict]:
    """Keep the energy offset separate so even huge common shifts cancel."""
    if not energies:
        return 0.0, 0.0, {"kish_ess": None, "max_weight_fraction": None}
    peak = max(energies)
    scaled = [math.exp((v - peak) / rt) for v in energies]
    total = math.fsum(scaled)
    kish = total * total / math.fsum(w * w for w in scaled)
    return peak, total, {"kish_ess": kish, "max_weight_fraction": 1.0 / total}


def _ratio(rows: list[_Row], config: dict, rt: float) -> tuple[float | None, dict]:
    column = config.get("bias_column")
    scale = _TO_KJ_MOL.get(config.get("energy_unit"), 1.0)
    energies = {"A": [], "B": []}
    for state, data in rows:
        value = data.get(column) if column else 0.0
        if not _number(value) or not math.isfinite(value * scale):
            raise ValueError("The selected bias is missing or non-finite in the selected window.")
        if state in energies:
            energies[state].append(value * scale)
    a, wa, stats_a = _mass(energies["A"], rt)
    b, wb, stats_b = _mass(energies["B"], rt)
    delta = (a - b) + rt * math.log(wa / wb) if wa and wb else None
    if delta is not None and not math.isfinite(delta):
        raise ValueError("The free-energy difference exceeds the numeric range.")
    return delta, {"A": stats_a, "B": stats_b}


def assess_weights(config: dict, series: list[list[tuple[str, dict[str, float]]]]) -> dict:
    """Return diagnostic evidence and optionally an occupancy estimate of F_B − F_A."""
    reasons = _conditions(config) if isinstance(config, dict) else ["Specify weight options."]
    states = {s: {"rows": 0} for s in ("A", "B", "other")}
    dynamics = _dynamics(series)
    result = {
        "status": "withheld",
        "reasons": reasons,
        "delta_f_kj_mol": None,
        "states": states,
        "blocks": [],
        "block_range_kj_mol": None,
        "time_dependence": dynamics,
    }
    for rows in series:
        for state, _ in rows:
            if state not in states:
                reasons.append("Only A, B and other state labels are supported.")
                return result
            states[state]["rows"] += 1
    if len(series) != 1 or not series[0]:
        reasons.append("Select one nonempty stretch. Gaps and histories cannot be pooled.")
    if reasons:
        return result
    rows = series[0]
    rt = _R * config["temperature_K"]
    blocks = config.get("blocks", 4)
    result["rt_kj_mol"] = rt
    if not all(dynamics["observed_switches"].values()):
        reasons.append("No observed switch in both directions within the selected stretch.")
    try:
        delta, mass = _ratio(rows, config, rt)
        for state, stats in mass.items():
            states[state].update(stats)
            if (stats["max_weight_fraction"] or 0) > 0.5:
                reasons.append(f"One frame contributes more than half of state {state}'s weight.")
        values = []
        for i in range(blocks):
            start = i * len(rows) // blocks
            stop = (i + 1) * len(rows) // blocks
            value, _ = _ratio(rows[start:stop], config, rt)
            result["blocks"].append({"start": start, "stop": stop, "delta_f_kj_mol": value})
            if value is not None:
                values.append(value)
    except ValueError as error:
        reasons.append(str(error))
        return result
    if len(values) < blocks:
        reasons.append("Each time block needs observed support in both states.")
    else:
        spread = max(values) - min(values)
        if math.isfinite(spread):
            result["block_range_kj_mol"] = spread
        if spread > rt:
            reasons.append("Block differences span more than RT. Check time dependence.")
    if not reasons and delta is not None:
        result.update(status="estimated", delta_f_kj_mol=delta)
    return result
