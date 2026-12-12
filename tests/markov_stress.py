"""Offline stress test on stationary two-state Markov chains, no MD simulation.

Run with the MDoctor checkout on PYTHONPATH. The synthetic trace files live
only inside an automatically removed temporary directory. Redirect stdout to save JSON.
"""
import hashlib
import json
import math
import platform
import random
import statistics
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from mdoctor import sampling
from mdoctor.model import VERSION
from mdoctor.replicates import summarize_replicates
from mdoctor.sampling import analyze_sampling

SEED = 834769
P_A = 0.7
N = 1024
RUNS = 6
GROUPS = 100
TEMPERATURE = 300
RT = 0.00831446261815324 * TEMPERATURE
DELTA_F = RT * math.log(P_A / (1 - P_A))
CONDITIONS = {"low": 0.05, "high": 0.92}
SPEC = {
    "version": 1,
    "coordinate": "x",
    "interval": 1,
    "time_unit": "step",
    "states": {"A": [0, 1], "B": [1, 2]},
    "observable": "delta_f",
    "target_ensemble": "Stationary synthetic binary process",
    "sources": [{"run": f"run-{i}"} for i in range(RUNS)],
    "blocks": 2,
    "weights": {
        "method": "unbiased",
        "temperature_K": TEMPERATURE,
        "blocks": 2,
        "target_restraints": "none",
        "terms_complete": True,
        "transient_excluded": True,
    },
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def proportion(count, total):
    """Wilson interval to show Monte Carlo precision, conditional when selected."""
    result = {"count": count, "total": total, "fraction": None, "wilson95": None}
    if total:
        z = 1.959963984540054
        p = count / total
        center = (p + z * z / (2 * total)) / (1 + z * z / total)
        span = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / (1 + z * z / total)
        result.update(fraction=p, wilson95=[max(0, center - span), min(1, center + span)])
    return result


def trajectory(seed, rho, path):
    # P(A | X_t) = (1-rho)*P_A + rho*indicator(X_t=A).
    # The equilibrium draw removes the need for warm-up. Every chain has its own stream.
    rng = random.Random(seed)
    is_a = rng.random() < P_A
    initial = "A" if is_a else "B"
    count_a = 0
    series = ["time x\n"]
    for t in range(N):
        count_a += is_a
        series.append(f"{t} {0 if is_a else 1}\n")
        is_a = rng.random() < (1 - rho) * P_A + rho * is_a
    path.write_text("".join(series), encoding="ascii")
    return initial, count_a


def mean(values):
    return statistics.fmean(values) if values else None


def evaluate(folder, condition, rho):
    local_pass = withheld = covers_truth = 0
    reasons = Counter()
    occupancy = {"A": [], "B": []}
    accepted = {"A": [], "B": []}
    widths, center_errors = [], []
    files = [folder / f"chain-{k}.dat" for k in range(RUNS)]
    archive = hashlib.sha256()
    for g in range(GROUPS):
        seeds = [SEED + (condition * GROUPS + g) * RUNS + j for j in range(RUNS)]
        starts = [trajectory(seed, rho, path) for seed, path in zip(seeds, files, strict=True)]
        report = analyze_sampling(SPEC, files)
        aggregate = summarize_replicates(report, independent=True)
        archive.update(bytes.fromhex(aggregate["report_sha256"]))
        independent = []
        for source, (initial, count) in zip(report["sources"], starts, strict=True):
            segment = source["segments"][0]
            assert segment["counts"] == {"A": count, "B": N - count, "other": 0}
            occupancy[initial].append(count / N - P_A)
            est = source["estimate"]
            if est["status"] == "estimated":
                local_pass += 1
                # Direct count ratio, independent of any estimator or block code.
                direct = RT * (math.log(count) - math.log(N - count))
                assert math.isclose(est["delta_f_kj_mol"], direct, abs_tol=1e-12)
                accepted[initial].append(direct - DELTA_F)
                independent.append(direct)
            else:
                assert est["status"] == "withheld"
                reasons.update(est["reasons"])
        if len(independent) < RUNS:
            assert aggregate["status"] == "withheld" and aggregate["median_interval"] is None
            withheld += 1
            continue
        assert aggregate["status"] == "summarized"
        ordered = sorted(independent)
        interval = aggregate["median_interval"]
        assert math.isclose(interval["lower"], ordered[0], abs_tol=1e-12)
        assert math.isclose(interval["upper"], ordered[-1], abs_tol=1e-12)
        assert interval["coverage"] == 62 / 64
        assert math.isclose(
            aggregate["median_kj_mol"], (ordered[2] + ordered[3]) / 2, abs_tol=1e-12
        )
        covers_truth += interval["lower"] <= DELTA_F <= interval["upper"]
        widths.append(interval["upper"] - interval["lower"])
        center_errors.append(aggregate["median_kj_mol"] - DELTA_F)
    return {
        "rho": rho,
        "transition_probabilities": {
            "AB": (1 - rho) * (1 - P_A),
            "BA": (1 - rho) * P_A,
        },
        "local_pass": proportion(local_pass, GROUPS * RUNS),
        "local_withheld_reasons": dict(reasons),
        "group_withheld": proportion(withheld, GROUPS),
        "conditional_truth_coverage": proportion(covers_truth, GROUPS - withheld),
        "accepted_group_mean_full_width_kj_mol": mean(widths),
        "accepted_group_mean_median_error_kj_mol": mean(center_errors),
        "by_initial_state": {
            state: {
                "local_pass": proportion(len(accepted[state]), len(occupancy[state])),
                "all_runs_mean_A_occupancy_error": mean(occupancy[state]),
                "theoretical_A_occupancy_error": (
                    ((state == "A") - P_A) * (1 - rho**N) / (N * (1 - rho))
                ),
                "accepted_local_mean_delta_f_error_kj_mol": mean(accepted[state]),
            }
            for state in ("A", "B")
        },
        "group_report_digest_chain_sha256": archive.hexdigest(),
    }


def main():
    package = Path(sampling.__file__).resolve().parent
    core = [
        "sampling.py",
        "statistics.py",
        "replicates.py",
        "experiment.py",
        "io.py",
        "model.py",
    ]
    identities = {name: digest(package / name) for name in core}
    with TemporaryDirectory() as work:
        conditions = {
            key: evaluate(Path(work), index, rho)
            for index, (key, rho) in enumerate(CONDITIONS.items())
        }
    assert identities == {name: digest(package / name) for name in core}
    result = {
        "version": VERSION,
        "python": platform.python_version(),
        "source_sha256": identities,
        "script_sha256": digest(Path(__file__)),
        "spec": SPEC,
        "stationary_A": P_A,
        "true_delta_f_kj_mol": DELTA_F,
        "groups_per_condition": GROUPS,
        "runs_per_group": RUNS,
        "rows_per_run": N,
        "seed_rule": f"{SEED} + (condition_index * {GROUPS} + group_index) * {RUNS} + run_index",
        "condition_order": list(CONDITIONS),
        "conditions": conditions,
        "limitations": [
            "Synthetic matched-length stationary Markov chains, no MD, forces or adaptive bias.",
            "Each initial state is drawn independently from equilibrium. Start strata are observational.",
            "Group interval coverage is conditional on all six passing the local data-dependent screen.",
            "The theoretical 62/64 bound concerns a population median of independent run estimates.",
            "The true population free-energy contrast need not equal that median, especially after selection.",
            "Start-specific occupancy errors use all chains. Delta F errors only use locally accepted chains.",
            "Wilson intervals quantify finite stress-test counts, not physical uncertainty of a trajectory.",
        ],
    }
    text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    print(text, end="")


if __name__ == "__main__":
    main()
