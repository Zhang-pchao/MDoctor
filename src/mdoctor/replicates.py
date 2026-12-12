"""Independent-run summaries for two-state sampling reports and known-answer checks."""

import hashlib
import json
import math
import re
from fractions import Fraction
from itertools import product
from statistics import median

from .experiment import _median_interval
from .model import SCHEMA_VERSION, VERSION
from .sampling import _validate
from .statistics import _R, _conditions, assess_weights


def _check_evidence(estimate: dict, counts: dict, weights: dict) -> None:
    """Catch stale or incomplete evidence in serialized reports marked estimated."""
    if estimate["rt_kj_mol"] != _R * weights["temperature_K"]:
        raise ValueError("Local RT differs from the declared temperature.")
    for state in ("A", "B", "other"):
        rows = estimate["states"][state]["rows"]
        if rows != counts[state] or rows < 0:
            raise ValueError("Local state counts differ from the sampling segment.")
        if state != "other" and (
            rows < 2 or not 0 < estimate["states"][state]["max_weight_fraction"] <= 0.5
        ):
            raise ValueError("Missing or inconsistent state support.")
    blocks = estimate["blocks"]
    if len(blocks) != weights.get("blocks", 4) or any(
        type(b["delta_f_kj_mol"]) not in (int, float) or not math.isfinite(b["delta_f_kj_mol"])
        for b in blocks
    ):
        raise ValueError("Missing local block evidence.")
    values = [b["delta_f_kj_mol"] for b in blocks]
    # A ratio of total positive masses is bounded by the component ratios.
    delta = estimate["delta_f_kj_mol"]
    if not min(values) <= delta <= max(values) and not any(
        math.isclose(delta, x, rel_tol=1e-12, abs_tol=1e-10) for x in (min(values), max(values))
    ):
        raise ValueError("Local estimate outside the range of block ratios.")
    if weights.get("method") == "unbiased":
        direct = estimate["rt_kj_mol"] * math.log(counts["A"] / counts["B"])
        if not math.isclose(delta, direct, abs_tol=1e-10, rel_tol=1e-12):
            raise ValueError("Unbiased estimate disagrees with the state counts.")
    if max(values) - min(values) > estimate["rt_kj_mol"]:
        raise ValueError("Inconsistent local block range.")


def _screen(report: dict, independent: bool) -> dict:
    if report["kind"] != "sampling" or report["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Use a supported MDoctor sampling report.")
    objective = report["objective"]
    sources = report["sources"]
    if not isinstance(sources, list) or not isinstance(report["comparisons"], list):
        raise ValueError("Invalid source or comparison list.")
    declarations = _validate(objective, len(sources))
    reasons = []
    if not independent:
        reasons.append("Explicitly confirm independent starts and a matched target and protocol.")
    if len(sources) < 2:
        reasons.append("A replicate comparison requires at least two runs.")
    if objective.get("observable") != "delta_f" or not objective.get("weights"):
        reasons.append("Request delta_f with explicit weights and a common target ensemble.")
    else:
        reasons.extend(_conditions(objective["weights"]))
    if report["comparisons"]:
        reasons.append("Resolve duplicate, overlapping or ambiguous sources before comparison.")

    runs, hashes, lengths = set(), set(), set()
    values = []
    for i, (source, desc) in enumerate(zip(sources, declarations, strict=True)):
        if source["membership"] != desc:
            raise ValueError("Source membership differs from the objective.")
        run = desc["run"]
        digest = source["sha256"]
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Missing or invalid source digest.")
        if run.strip() in runs:
            reasons.append(f"Source {i + 1} repeats a run identifier.")
        if digest in hashes:
            reasons.append(f"Source {i + 1} repeats a file digest.")
        if {"bias_group", "walker", "branch"} & desc.keys():
            reasons.append(f"Source {i + 1} declares a walker, shared bias or branch.")
        runs.add(run.strip())
        hashes.add(digest)

        segments = source["segments"]
        if len(segments) != 1 or any(b["kind"] != "window_exit" for b in source["boundaries"]):
            reasons.append(f"Source {i + 1} has a discontinuity or unresolved boundary.")
        else:
            segment = segments[0]
            if segment["round_trips"] < 1:
                reasons.append(f"Source {i + 1} lacks a committed round trip.")
            lengths.add(sum(segment["counts"].values()))
        estimate = source.get("estimate", {})
        value = estimate.get("delta_f_kj_mol")
        if estimate.get("status") != "estimated" or estimate.get("reasons") != []:
            reasons.append(f"Source {i + 1} lacks an eligible local estimate. Review its evidence.")
            values.append(None)
        elif type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError("Expected a finite local estimate.")
        else:
            if len(segments) == 1:
                _check_evidence(estimate, segments[0]["counts"], objective["weights"])
            values.append(value)
    if len(lengths) > 1:
        reasons.append("Compare equal observation counts under the same sampling protocol.")
    digest = hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    )
    return {
        "kind": "replicates",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "report_sha256": digest.hexdigest(),
        "independent_declared": independent,
        "source_count": len(sources),
        "estimates_kj_mol": values,
        "reasons": reasons,
        "status": "withheld",
        "median_kj_mol": None,
        "median_interval": None,
        "radius_kj_mol": None,
        "uncertainty_goal_kj_mol": objective.get("uncertainty_goal_kj_mol"),
        "within_goal": None,
        "limitations": [
            "Each eligible run contributes one estimate of F_B - F_A. No frames are pooled.",
            "The interval assumes independent, identically distributed run estimates.",
            "The interval concerns their population median. Common systematic error can persist.",
            "Reported width cannot certify accuracy, equilibrium or convergence.",
        ],
    }


def summarize_replicates(report: dict, *, independent: bool = False) -> dict:
    """Require complete eligible evidence before summarizing independent run estimates."""
    if not isinstance(report, dict) or not isinstance(independent, bool):
        raise ValueError("Expected a sampling report and a boolean independence declaration.")
    try:
        out = _screen(report, independent)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError):
        raise ValueError("Malformed sampling report.") from None
    if out["reasons"]:
        return out
    estimates = [Fraction(str(v)) for v in out["estimates_kj_mol"]]
    center = median(estimates)
    out["median_kj_mol"] = float(center)
    interval = _median_interval(estimates)
    if interval is None:
        out["status"] = "descriptive"
        out["reasons"].append(
            "At least six independent runs are needed for a bounded 95% interval."
        )
        return out
    radius = max(center - interval["lower"], interval["upper"] - center)
    out["status"] = "summarized"
    out["median_interval"] = {k: float(v) for k, v in interval.items()}
    try:
        out["radius_kj_mol"] = float(radius)
    except OverflowError as exc:
        raise ValueError("Interval radius outside the supported numeric range.") from exc
    goal = out["uncertainty_goal_kj_mol"]
    if goal is not None:
        out["within_goal"] = radius <= Fraction(str(goal))
    return out


def calibration() -> dict:
    """Deterministic analytical controls for local estimates and median interval arithmetic."""
    config = {
        "method": "unbiased",
        "temperature_K": 300,
        "target_restraints": "none",
        "terms_complete": True,
        "transient_excluded": True,
        "blocks": 4,
    }
    rt = 0.00831446261815324 * 300
    cases = []
    for name, seq in (
        ("frequent_returns", "AAAB" * 128),
        ("long_residence_start_A", ("A" * 96 + "B" * 32) * 4),
        ("long_residence_start_B", ("B" * 32 + "A" * 96) * 4),
        ("one_way_control", "A" * 384 + "B" * 128),
    ):
        local = assess_weights(config, [[(s, {}) for s in seq]])
        observed = local["delta_f_kj_mol"]
        expected = None if name == "one_way_control" else rt * math.log(3)
        if expected is None:
            passed = observed is None and local["status"] == "withheld"
        else:
            passed = observed is not None and math.isclose(observed, expected, rel_tol=1e-12)
        cases.append(
            {
                "name": name,
                "expected": expected,
                "observed": observed,
                "passed": passed,
                "unit": "kJ/mol",
                "switches": sum(local["time_dependence"]["observed_switches"].values()),
                "lag1": local["time_dependence"]["indicator_lag1"]["A"],
            }
        )

    # One four-row cycle has target masses A = 1+1 and B = 1+3.
    opes = dict(
        config,
        method="OPES_METAD",
        bias_column="v.bias",
        quasi_static=True,
        energy_unit="kJ/mol",
        bias_sign="added",
    )
    rows = [(s, {"v.bias": v}) for s, v in zip("ABAB", [0, 0, 0, rt * math.log(3)])]
    observed = assess_weights(opes, [rows * 8])["delta_f_kj_mol"]
    expected = -rt * math.log(2)
    cases.append(
        {
            "name": "known_bias_ratio",
            "unit": "kJ/mol",
            "expected": expected,
            "observed": observed,
            "passed": observed is not None and math.isclose(observed, expected, rel_tol=1e-12),
        }
    )

    # With six independent fair signs, only the two all-equal signs miss zero.
    trials = [_median_interval(list(signs)) for signs in product((-1, 1), repeat=6)]
    covered = sum(i is not None and i["lower"] <= 0 <= i["upper"] for i in trials)
    cases.append(
        {
            "name": "six_run_sign_coverage",
            "unit": "fraction",
            "expected": 62 / 64,
            "observed": covered / 64,
            "passed": covered == 62 and all(i and i["coverage"] == 62 / 64 for i in trials),
        }
    )
    return {
        "kind": "calibration",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "status": "passed" if all(c["passed"] for c in cases) else "failed",
        "cases": cases,
        "limitations": [
            "These are deterministic arithmetic and withholding checks on synthetic arrays.",
            "They do not establish convergence or interval coverage for a molecular system.",
        ],
    }
