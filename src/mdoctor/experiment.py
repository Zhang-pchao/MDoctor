"""Validate offline paired plans and compare independently sourced parent configurations."""

import hashlib
import json
import math
import statistics
from fractions import Fraction

_ARMS = ("control", "intervention")
_MAX_PARENTS = 1024
_MAX_PAIRS = 20000
_MAX_INTEGER = (1 << 53) - 1


def _canonical(data: dict | list) -> str:
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _fields(obj: dict, expected: str, label: str) -> None:
    if not isinstance(obj, dict) or obj.keys() != set(expected.split()):
        raise ValueError(f"{label} must contain exactly these fields: {expected}")


def _text(value: str, label: str) -> None:
    if not isinstance(value, str) or not value.isprintable() or value.strip() != value or not value:
        raise ValueError(f"{label} must be nonempty printable text without surrounding whitespace.")


def _positive_integer(value: int, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= _MAX_INTEGER:
        raise ValueError(f"{label} must be a positive, JSON-safe integer.")


def _number(value: float, label: str) -> None:
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) <= _MAX_INTEGER:
        return
    if not isinstance(value, float) or not math.isfinite(value):
        raise ValueError(f"{label} must be finite, with integers in the JSON safe range.")


def _factor(control: dict, intervention: dict) -> str:
    if not isinstance(control, dict) or not isinstance(intervention, dict):
        raise ValueError("Both arms require flat settings objects.")
    if control.keys() != intervention.keys():
        raise ValueError("Use the same setting names in both arms.")
    changed = []
    for key, value in control.items():
        _text(key, "Setting name")
        if key.lower() in {"arm", "seed", "parent", "steps", "steps_per_arm", "bias_history"}:
            raise ValueError("Arm identity, seed, exposure and history are fixed by the design.")
        if key.upper() in {"STATE_RFILE", "GRID_RFILE", "RESTART_FROM", "RESTART"}:
            raise ValueError(
                "Explicit bias restoration settings cannot be used with fresh history."
            )
        for item in (value, intervention[key]):
            if isinstance(item, str):
                _text(item, "Setting")
            elif not isinstance(item, bool):
                _number(item, "Setting")
        if any(
            isinstance(value, kind) != isinstance(intervention[key], kind) for kind in (bool, str)
        ):
            raise ValueError("A setting must keep its data type across arms.")
        if value != intervention[key]:
            changed.append(key)
    if len(changed) != 1:
        raise ValueError("Change exactly one setting between arms.")
    return changed[0]


def _pairs(parents: list[dict]) -> list[tuple[str, int]]:
    if not isinstance(parents, list) or not 1 <= len(parents) <= _MAX_PARENTS:
        raise ValueError(f"Provide between 1 and {_MAX_PARENTS} parent configurations.")
    configurations = set()
    streams = set()
    pairs = []
    for parent in parents:
        _fields(parent, "id seeds", "Parent")
        name, seeds = parent["id"], parent["seeds"]
        _text(name, "Parent id")
        if len(name) > 128:
            raise ValueError("Limit parent ids to 128 characters.")
        if name in configurations:
            raise ValueError("Duplicate parent configuration.")
        configurations.add(name)
        if not isinstance(seeds, list) or not seeds:
            raise ValueError("Each parent needs a nonempty list of paired seeds.")
        if len(pairs) + len(seeds) > _MAX_PAIRS:
            raise ValueError(f"At most {_MAX_PAIRS} pairs are supported.")
        for seed in seeds:
            _positive_integer(seed, "Seed")
            if seed in streams:
                raise ValueError("Use unique seeds across pairs. Only matched arms share a seed.")
            streams.add(seed)
            pairs.append((name, seed))
    return pairs


def plan_experiment(spec: dict) -> dict:
    """Return a proposal only. Never access the filesystem or start a simulation."""
    _fields(
        spec,
        "hypothesis control intervention bias_history parents steps_per_arm max_total_steps metric",
        "Plan",
    )
    _text(spec["hypothesis"], "Hypothesis")
    metric = spec["metric"]
    _fields(metric, "name unit direction minimum_gain", "Metric")
    for key in ("name", "unit"):
        _text(metric[key], f"Metric {key}")
    if metric["direction"] not in ("increase", "decrease"):
        raise ValueError("Metric direction must be increase or decrease.")
    _number(metric["minimum_gain"], "Minimum gain")
    if metric["minimum_gain"] < 0:
        raise ValueError("The minimum gain must be nonnegative.")
    if spec["bias_history"] not in ("none", "fresh"):
        raise ValueError("Carry-over is unsupported. Use fresh bias in both arms or none.")
    factor = _factor(spec["control"], spec["intervention"])
    pairs = _pairs(spec["parents"])
    steps = spec["steps_per_arm"]
    _positive_integer(steps, "Steps per arm")
    _positive_integer(spec["max_total_steps"], "Step budget")
    total = steps * len(pairs) * len(_ARMS)
    if total > spec["max_total_steps"]:
        raise ValueError("The paired plan exceeds the total step budget.")

    encoded = _canonical(spec)
    return {
        "status": "planned",
        "plan_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        "spec": json.loads(encoded),
        "changed_factor": factor,
        "total_steps": total,
        "runs": [
            {"parent": parent, "seed": seed, "arm": arm, "steps": steps}
            for parent, seed in pairs
            for arm in _ARMS
        ],
        "execution_authorized": False,
        "limitations": [
            "The plan checks declared settings only. Verify actual parameters and provenance.",
            "Step counts bound exposure. Hardware cost and physical duration can differ.",
        ],
    }


def _median_interval(gains: list[Fraction]) -> dict | None:
    """Exact order-statistic interval for a population median, at least 95% coverage."""
    n = len(gains)
    size = 1 << n
    tail = rank = 0
    for i in range(n // 2):
        proposed = tail + math.comb(n, i)
        if 40 * proposed > size:  # two tails together must have probability <= 1/20
            break
        tail = proposed
        rank += 1
    if not rank:
        return None
    ordered = sorted(gains)
    return {
        "lower": ordered[rank - 1],
        "upper": ordered[-rank],
        "coverage": 1 - 2 * tail / size,
    }


def _parent_gains(plan: dict, results: list[dict]) -> dict[str, Fraction]:
    if not isinstance(results, list) or len(results) != len(plan["runs"]):
        raise ValueError("Supply exactly one result for every planned arm.")
    spec = plan["spec"]
    expected = {(r["parent"], r["seed"], r["arm"]) for r in plan["runs"]}
    observed = {}
    for row in results:
        _fields(row, "plan_sha256 parent seed arm steps value", "Result")
        if row["plan_sha256"] != plan["plan_sha256"]:
            raise ValueError("Result does not match the declared protocol digest.")
        _text(row["parent"], "Parent id")
        _positive_integer(row["seed"], "Seed")
        _text(row["arm"], "Arm")
        _positive_integer(row["steps"], "Observed steps")
        if row["steps"] != spec["steps_per_arm"]:
            raise ValueError("Every arm must reach the declared exposure.")
        key = (row["parent"], row["seed"], row["arm"])
        if key not in expected or key in observed:
            raise ValueError("Unexpected or duplicate result identity.")
        _number(row["value"], "Observed metric")
        observed[key] = Fraction(str(row["value"]))

    sign = 1 if spec["metric"]["direction"] == "increase" else -1
    means = {}
    for parent in spec["parents"]:
        name = parent["id"]
        gains = []
        for seed in parent["seeds"]:
            control, intervention = (observed[name, seed, arm] for arm in _ARMS)
            gain = sign * (intervention - control)
            try:
                _number(float(gain), "Paired gain")
            except OverflowError as exc:
                raise ValueError("Rescale the observable before comparing extreme values.") from exc
            gains.append(gain)
        means[name] = statistics.mean(gains)
    return means


def compare_experiment(spec: dict, results: list[dict]) -> dict:
    """Score signed gains per seed, mean within parent, median across independent parents."""
    plan = plan_experiment(spec)
    means = _parent_gains(plan, results)
    ordered = sorted(results, key=lambda row: (row["parent"], row["seed"], row["arm"]))
    gains = list(means.values())
    median = statistics.median(gains)
    interval = _median_interval(gains)
    threshold = Fraction(str(plan["spec"]["metric"]["minimum_gain"]))
    status = "unresolved"
    if interval is not None:
        if interval["lower"] > threshold:
            status = "improved"
        elif interval["upper"] < 0:
            status = "regressed"
        elif interval["upper"] < threshold:
            status = "below_threshold"
        interval = {k: float(v) for k, v in interval.items()}
    return {
        **plan,
        "status": status,
        "results_sha256": hashlib.sha256(_canonical(ordered).encode("utf-8")).hexdigest(),
        "parent_count": len(gains),
        "pair_count": len(plan["runs"]) // 2,
        "parent_mean_gains": {k: float(v) for k, v in means.items()},
        "median_gain": float(median),
        "median_interval": interval,
        "limitations": [
            *plan["limitations"],
            "Interpret the interval only for independent parents from the target population.",
            "Fewer than six parents cannot resolve a two-sided 95% median interval.",
            "A result concerns only the named metric. It cannot certify convergence or mechanism.",
        ],
    }
