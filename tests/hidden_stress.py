"""Audit occupancy intervals with a slow hidden mode and intentionally bad declarations.

Use an installed MDoctor or PYTHONPATH=src. Generated data are temporary.
The four conditions use synthetic observations. No MD is launched.
"""
import json
import math
import random
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory

from mdoctor.dependence import analyze_dependence
from mdoctor.model import VERSION
from mdoctor.replicates import summarize_replicates
from mdoctor.sampling import analyze_sampling

N = 512
STARTS = 6
GROUPS = 40
SEED = 901517
RT = 300 * 0.00831446261815324
P_A = (0.9, 0.5)
TRUTH = RT * math.log(0.7 / 0.3)
SCENARIOS = {
    "independent_fast": (0.5, False),
    "independent_moderate": (0.02, False),
    "independent_slow": (0.0001, False),
    "shared_slow_misdeclared": (0.0001, True),
}
OBJECTIVE = {
    "version": 1,
    "coordinate": "x",
    "time_unit": "step",
    "interval": 1,
    "states": {"A": [0, 1], "B": [1, 2]},
    "observable": "delta_f",
    "target_ensemble": "Stationary hidden binary process",
    "sources": [{"run": f"run-{i}"} for i in range(STARTS)],
    "weights": {
        "method": "unbiased",
        "temperature_K": 300,
        "target_restraints": "none",
        "terms_complete": True,
        "transient_excluded": True,
        "blocks": 2,
    },
    "blocks": 2,
}


def _series(path, seed, switch, shared_start):
    rng = random.Random(seed)
    h = rng.randrange(2)
    if shared_start is not None:
        h = shared_start
    a = 0
    first_mode = h
    constant = True
    lines = ["time x mode\n"]
    for i in range(N):
        constant &= h == first_mode
        x = int(rng.random() >= P_A[h])
        lines.append(f"{i} {x} {h}\n")
        a += x == 0
        h ^= int(rng.random() < switch)
    path.write_text("".join(lines), encoding="ascii")
    return (RT * math.log(a / (N - a)) if 0 < a < N else None), constant


def _ratio(count, total):
    return {"count": count, "total": total, "fraction": count / total if total else None}


def _scenario(root, switch, shared):
    files = [root / f"run-{i}.dat" for i in range(STARTS)]
    valid = issued = covered = frozen = local = misleading = flat = 0
    errors = []
    widths = []
    for group in range(GROUPS):
        initial = random.Random(SEED + group).randrange(2) if shared else None
        direct = []
        for i, path in enumerate(files):
            seed = SEED + GROUPS + STARTS * group + i
            expected, constant = _series(path, seed, switch, initial)
            direct.append(expected)
            report = analyze_dependence(path, field="x", companion="mode", interval=1)
            x, h = report["series"]
            if constant:
                assert h["status"] == "withheld" and h["lag1"] is None
            frozen += constant
            flat += x["effective_samples"] is not None and x["effective_samples"] >= N / 2
            misleading += (
                constant and x["effective_samples"] is not None and x["effective_samples"] >= N / 2
            )
        sample = analyze_sampling(OBJECTIVE, files)
        # Correctly declared shared groups must never produce replicate intervals.
        honest = summarize_replicates(sample, independent=not shared)
        if shared:
            assert honest["status"] == "withheld"
        valid += honest["status"] == "summarized"
        trial = summarize_replicates(sample, independent=True) if shared else honest
        eligible = []
        for src, expect in zip(sample["sources"], direct, strict=True):
            value = src["estimate"]["delta_f_kj_mol"]
            if value is not None:
                assert expect is not None and math.isclose(expect, value, abs_tol=1e-11)
                eligible.append(expect)
        local += len(eligible)
        if len(eligible) < STARTS:
            assert trial["status"] == "withheld"
            continue
        assert trial["status"] == "summarized"
        ci = trial["median_interval"]
        assert math.isclose(ci["lower"], min(eligible), abs_tol=1e-11)
        assert math.isclose(ci["upper"], max(eligible), abs_tol=1e-11)
        assert math.isclose(trial["median_kj_mol"], statistics.median(eligible), abs_tol=1e-11)
        issued += 1
        covered += ci["lower"] <= TRUTH <= ci["upper"]
        errors.append(abs(trial["median_kj_mol"] - TRUTH))
        widths.append(ci["upper"] - ci["lower"])
    runs = GROUPS * STARTS
    return {
        "switch_probability": switch,
        "shared_hidden_start": shared,
        "issued_under_correct_declaration": _ratio(valid, GROUPS),
        "local_pass": _ratio(local, runs),
        "constant_hidden_mode": _ratio(frozen, runs),
        "x_effective_at_least_half": _ratio(flat, runs),
        "constant_hidden_with_x_effective_at_least_half": _ratio(misleading, runs),
        "assuming_independence": {
            "issued": _ratio(issued, GROUPS),
            "withheld": _ratio(GROUPS - issued, GROUPS),
            "conditional_truth_coverage": _ratio(covered, issued),
            "issued_and_covered_all_groups": _ratio(covered, GROUPS),
            "issued_and_missed_all_groups": _ratio(issued - covered, GROUPS),
            "mean_width_kj_mol": statistics.fmean(widths) if widths else None,
            "mean_absolute_median_error_kj_mol": statistics.fmean(errors) if errors else None,
        },
    }


def main():
    with TemporaryDirectory() as temp:
        scenarios = {k: _scenario(Path(temp), p, shared) for k, (p, shared) in SCENARIOS.items()}
    report = {
        "tool_version": VERSION,
        "rows_per_run": N,
        "runs_per_group": STARTS,
        "groups_per_scenario": GROUPS,
        "spec": OBJECTIVE,
        "p_a_given_mode": P_A,
        "seed": SEED,
        "truth_kj_mol": TRUTH,
        "scenarios": scenarios,
        "limitations": [
            "Synthetic stationary marginal observations. Each hidden mode has probability one half.",
            "Streams are reused across conditions for pairing, not independent across scenarios.",
            "The challenge arm deliberately misdeclares shared starts as independent.",
            "A large effective sample estimate for x alone cannot exclude a frozen unobserved mode.",
            "Covered among issued intervals differs from the chance of obtaining a covering interval.",
            "The target here is analytical equilibrium truth, not the finite-run population median.",
        ],
    }
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
