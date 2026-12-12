"""Independent checks using named files, analytical occupancies and parent-level ranks."""

import json
import math
from copy import deepcopy

import pytest
from mdoctor.model import SCHEMA_VERSION, VERSION
from mdoctor.replicates import calibration, summarize_replicates
from mdoctor.sampling import analyze_sampling

RT = 0.00831446261815324 * 300


def _report(tmp_path, a_counts=(2, 3, 4, 5, 6, 7), *, opes=False, short=False, **changes):
    # Two ten-observation blocks with identical analytical A/B occupancy in each file.
    objective = {
        "version": 1,
        "coordinate": "x",
        "states": {"A": [-1, 0], "B": [0, 1]},
        "time_unit": "ps",
        "interval": 1,
        "observable": "delta_f",
        "target_ensemble": "NVT",
        "sources": [{"run": f"r{i}"} for i in range(len(a_counts))],
        "weights": {
            "method": "unbiased",
            "temperature_K": 300,
            "blocks": 2,
            "terms_complete": True,
            "target_restraints": "none",
            "transient_excluded": True,
        },
    }
    if opes:
        objective["weights"].update(
            method="OPES_METAD",
            quasi_static=True,
            bias_sign="added",
            bias_column="q.bias",
            energy_unit="kJ/mol",
        )
    objective.update(changes)
    files = []
    for i, n in enumerate(a_counts):
        path = tmp_path / f"run-{i}.dat"
        states = ("A" * n + "B" * (10 - n)) * (4 if short and i else 2)
        rows = []
        for k, state in enumerate(states):
            x = (1 if state == "B" else -1) / (i + 2)
            bias = RT * math.log(2) if state == "B" else 0
            rows.append(f"{k} {x}" + (f" {bias}" if opes else ""))
        header = "time x q.bias" if opes else "time x"
        path.write_text("\n".join([header, *rows]) + "\n")
        files.append(path)
    return analyze_sampling(objective, files)


@pytest.mark.parametrize("opes", [True, False])
def test_reject_stale_delta(tmp_path, opes):
    report = _report(tmp_path, opes=opes)
    report["sources"][0]["estimate"]["delta_f_kj_mol"] = 99
    with pytest.raises(ValueError, match="block ratios"):
        summarize_replicates(report, independent=True)


def test_no_aggregation_by_default(tmp_path):
    report = _report(tmp_path)
    original = deepcopy(report)
    out = summarize_replicates(report)
    assert out["status"] == "withheld" and out["reasons"]
    assert out["median_kj_mol"] is out["within_goal"] is None
    assert out["source_count"] == len(out["estimates_kj_mol"]) == 6
    assert report == original
    with pytest.raises(ValueError):
        summarize_replicates(report, independent=1)


@pytest.mark.parametrize("opes", [False, True])
def test_independent_runs_match_analytical_ratios_and_larger_radius(tmp_path, opes):
    # The asymmetric interval's half width is smaller than its farther endpoint distance.
    counts = (1, 4, 5, 5, 6, 6)
    report = _report(tmp_path, counts, opes=opes, uncertainty_goal_kj_mol=4)
    out = summarize_replicates(json.loads(json.dumps(report)), independent=True)
    expected = [RT * math.log(n / ((10 - n) * (2 if opes else 1))) for n in counts]
    assert out["status"] == "summarized"
    assert out["schema_version"] == SCHEMA_VERSION and out["tool_version"] == VERSION
    assert out["estimates_kj_mol"] == pytest.approx(expected)
    assert out["median_interval"] == pytest.approx(
        {"lower": expected[0], "upper": expected[-1], "coverage": 62 / 64}
    )
    assert out["median_kj_mol"] == pytest.approx(expected[2])
    assert out["radius_kj_mol"] == pytest.approx(RT * math.log(9))
    assert (expected[-1] - expected[0]) / 2 < 4 < out["radius_kj_mol"]
    assert out["within_goal"] is False
    json.dumps(out, allow_nan=False)


def test_nine_parent_order_statistic_and_ties(tmp_path):
    counts = (1, 4, 4, 4, 4, 4, 4, 5, 9)
    report = _report(tmp_path, counts, uncertainty_goal_kj_mol=2)
    out = summarize_replicates(report, independent=True)
    assert out["within_goal"] is True
    assert out["median_interval"] == pytest.approx(
        {"lower": RT * math.log(4 / 6), "upper": 0.0, "coverage": 492 / 512}
    )
    assert out["median_kj_mol"] == pytest.approx(RT * math.log(4 / 6))


def test_no_requested_goal_remains_unknown(tmp_path):
    out = summarize_replicates(_report(tmp_path), independent=True)
    assert out["median_interval"] and out["within_goal"] is None


def test_small_sample_does_not_use_blocks_as_independent_replicates(tmp_path):
    report = _report(tmp_path, [4, 5, 6], uncertainty_goal_kj_mol=10)
    out = summarize_replicates(report, independent=True)
    assert out["status"] == "descriptive" and out["median_kj_mol"] == 0
    assert out["median_interval"] is out["within_goal"] is None
    single = summarize_replicates(_report(tmp_path, [4]), independent=True)
    assert single["status"] == "withheld"


def test_one_withheld_source_blocks_the_entire_summary(tmp_path):
    report = _report(tmp_path, [2, 3, 4, 5, 6, 7, 10])
    out = summarize_replicates(report, independent=True)
    assert out["status"] == "withheld"
    assert out["estimates_kj_mol"][-1] is None and out["median_interval"] is None
    assert any("Source 7" in reason for reason in out["reasons"])


@pytest.mark.parametrize(
    "descriptor",
    [
        {"run": "r1"},
        {"run": "r0", "branch": "child"},
        {"run": "r0", "bias_group": "shared", "walker": "1"},
    ],
)
def test_declared_lineage_blocks_pooling(tmp_path, descriptor):
    members = [descriptor, *({"run": f"r{i}"} for i in range(1, 6))]
    out = summarize_replicates(_report(tmp_path, sources=members), independent=True)
    assert out["status"] == "withheld"
    assert out["median_kj_mol"] is None


@pytest.mark.parametrize("conflict", ["overlap", "digest", "break", "different_count"])
def test_each_lineage_signal_is_sufficient_to_withhold(tmp_path, conflict):
    report = _report(tmp_path, short=conflict == "different_count")
    if conflict == "digest":
        report["sources"][0]["sha256"] = report["sources"][1]["sha256"]
    elif conflict == "overlap":
        report["comparisons"] = [{"sources": [0, 1], "relation": "overlap"}]
    elif conflict == "break":
        report["sources"][0]["boundaries"].append({"kind": "clock_reset", "line": 12})
    out = summarize_replicates(report, independent=True)
    assert out["status"] == "withheld" and out["reasons"]
    assert out["median_kj_mol"] is out["within_goal"] is None


@pytest.mark.parametrize("mutation", ["schema", "membership", "nan", "missing", "hash", "bool"])
def test_invalid_report_rejected(tmp_path, mutation):
    report = _report(tmp_path)
    source = report["sources"][0]
    if mutation == "schema":
        report["schema_version"] = "unknown"
    elif mutation == "membership":
        source["membership"] = {"run": "replacement"}
    elif mutation == "missing":
        del source["segments"]
    elif mutation == "hash":
        source["sha256"] = ""
    else:
        source["estimate"]["delta_f_kj_mol"] = True if mutation == "bool" else math.nan
    with pytest.raises(ValueError):
        summarize_replicates(report, independent=True)


def test_calibration_known_answers_and_temporal_dependence():
    result = calibration()
    assert result["status"] == "passed"
    assert result["tool_version"] == VERSION and result["schema_version"] == SCHEMA_VERSION
    rows = {case["name"]: case for case in result["cases"]}
    fast = rows["frequent_returns"]
    for start in ("A", "B"):
        case = rows[f"long_residence_start_{start}"]
        assert case["observed"] == fast["observed"] == pytest.approx(2.740311241792433)
        assert case["switches"] == 7 and fast["switches"] == 255
        assert case["lag1"] > 0.95 and fast["lag1"] < 0
    assert rows["known_bias_ratio"]["observed"] == pytest.approx(-1.728943896493194)
    assert rows["one_way_control"]["observed"] is None
    assert rows["six_run_sign_coverage"]["observed"] == 0.96875
    assert json.loads(json.dumps(result, allow_nan=False)) == calibration()


@pytest.mark.parametrize("fault", ["stale_temperature", "empty_block", "mass", "count"])
def test_estimated_label_cannot_cancel_conflicting_local_evidence(tmp_path, fault):
    report = _report(tmp_path)
    estimate = report["sources"][0]["estimate"]
    if fault == "stale_temperature":
        report["objective"]["weights"]["temperature_K"] += 10
    elif fault == "empty_block":
        estimate["blocks"][0]["delta_f_kj_mol"] = None
    elif fault == "mass":
        estimate["states"]["B"]["max_weight_fraction"] = 0.9
    else:
        estimate["states"]["A"]["rows"] += 1
    with pytest.raises(ValueError):
        summarize_replicates(report, independent=True)
