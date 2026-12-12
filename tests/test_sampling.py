"""End-to-end state selection, continuity and weight checks on synthetic text tables."""

import json
import math
from hashlib import sha256

import pytest
from mdoctor.sampling import analyze_sampling

BASE = {
    "version": 1,
    "coordinate": "x",
    "interval": 1,
    "time_unit": "ps",
    "states": {"A": [0, 1], "B": [2, 3]},
}
MD = {
    "method": "unbiased",
    "temperature_K": 300,
    "target_restraints": "none",
    "terms_complete": True,
    "transient_excluded": True,
    "blocks": 2,
}
OPES = dict(
    MD,
    method="OPES_METAD",
    quasi_static=True,
    bias_column="b.bias",
    energy_unit="kJ/mol",
    bias_sign="added",
)
FREE = dict(BASE, observable="delta_f", target_ensemble="NVT", weights=MD)


def table(folder, values, *, name="trace", times=None, column=None):
    path = folder / name
    clock = range(len(values)) if times is None else times
    fields = "#! FIELDS time x" + (f" {column}" if column else "")
    rows = [f"{t} {x}" for t, x in zip(clock, values, strict=True)]
    path.write_text("\n".join([fields, *rows]) + "\n")
    return path


def source(path, config=BASE, **changes):
    out = analyze_sampling(dict(config, **changes), [path])
    json.dumps(out, allow_nan=False)
    return out["sources"][0]


def test_half_open_states_and_marked_transition_region(tmp_path):
    path = table(tmp_path, [-1, 0, 1, 2, 3])
    info = source(path)
    assert info["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert info["bytes_read"] == path.stat().st_size
    seg = info["segments"][0]
    assert seg["counts"] == {"A": 1, "B": 1, "other": 3}
    assert seg["visits"] == {"A": 1, "B": 1}
    assert (seg["a_to_b"], seg["b_to_a"], seg["round_trips"]) == (1, 0, 0)


def test_periodic_state_crosses_origin_and_excludes_upper_bound(tmp_path):
    values = [350, -1, 0, 9, 369, 10, 370, -340, 30, 349]
    info = source(table(tmp_path, values), period=360, states={"A": [350, 10], "B": [10, 30]})
    assert info["segments"][0]["counts"] == {"A": 5, "B": 3, "other": 2}


@pytest.mark.parametrize(
    "low,high,period",
    [
        ([0, 1], [0.5, 2], None),
        ([0, 1], [0, 1], None),
        ([1, 1], [2, 3], None),
        ([350, 10], [-5, 15], 360),
        ([350, 10], [11, 351], 360),
        ([0, 360], [40, 50], 360),
        ([1, 0], [3, 4], None),
    ],
)
def test_reject_overlap_and_ambiguous_width(tmp_path, low, high, period):
    with pytest.raises(ValueError):
        source(table(tmp_path, [1, 2]), period=period, states={"A": low, "B": high})


def test_minimum_dwell_distinguishes_visits_from_occupancy(tmp_path):
    path = table(tmp_path, [0, 0, 2, 0, 0, 1, 2, 2, 1, 0, 0])
    seg = source(path, min_dwell=1)["segments"][0]
    assert seg["counts"] == {"A": 6, "B": 3, "other": 2}
    assert seg["visits"] == {"A": 3, "B": 1}
    assert seg["observed_residence"] == {"A": 3, "B": 1, "other": 0}
    assert (seg["a_to_b"], seg["b_to_a"], seg["round_trips"]) == (1, 1, 1)
    assert source(path)["segments"][0]["round_trips"] == 2


def test_clock_conversion_half_open_window_and_blocks(tmp_path):
    path = table(tmp_path, [1, 0, 0, 2, 2, 0, 1], times=range(0, 7000, 1000))
    info = source(path, sources=[{"run": "one", "time_scale": 0.001}], start=1, stop=6, blocks=2)
    seg = info["segments"][0]
    assert (seg["start"], seg["end"], seg["first_line"], seg["last_line"]) == (1, 5, 3, 7)
    assert info["excluded"] == 2
    a, b = seg["blocks"]
    assert a["counts"] == {"A": 2, "B": 0, "other": 0}
    assert b["counts"] == {"A": 1, "B": 2, "other": 0}
    assert a["a_to_b"] == b["a_to_b"] == 0
    assert b["b_to_a"] == seg["a_to_b"] == seg["round_trips"] == 1


@pytest.mark.parametrize(
    "times,third,reason",
    [
        ([0, 1, 3, 4], 2, "interval_change"),
        ([0, 1, 0, 1], 2, "clock_reset"),
        ([0, 1, 1, 2], 0, "equal_coordinate"),
        ([0, 1, 1, 2], 2, "conflicting_coordinate"),
    ],
)
def test_breaks_preserve_rows_and_never_create_switches(tmp_path, times, third, reason):
    info = source(table(tmp_path, [0, 0, third, third], times=times), FREE)
    assert info["boundaries"] == [{"kind": reason, "line": 4}]
    assert len(info["segments"]) == 2
    assert sum(sum(s["counts"].values()) for s in info["segments"]) == 4
    assert all(s["a_to_b"] == 0 for s in info["segments"])
    assert info["estimate"]["status"] == "withheld"


def test_window_exit_and_reentry_never_join(tmp_path):
    path = table(tmp_path, [0, 0, 1, 2, 2], times=[0, 1, 20, 2, 3])
    info = source(path, stop=4)
    assert info["boundaries"] == [{"kind": "window_exit", "line": 4}]
    assert len(info["segments"]) == 2
    assert not any(s["a_to_b"] for s in info["segments"])


def test_repeated_header_keeps_segments_separate(tmp_path):
    path = table(tmp_path, [0, 2, 0, 2])
    path.write_text(path.read_text() + "#! FIELDS time x\n4 0\n5 2\n6 0\n7 2\n")
    info = source(path, FREE)
    assert [s["round_trips"] for s in info["segments"]] == [1, 1]
    assert info["boundaries"] == [{"kind": "repeated_header", "line": 6}]
    assert info["estimate"]["status"] == "withheld"


@pytest.mark.parametrize(
    "text",
    [
        "0 1",
        "time x x\n0 0 1",
        "time x\n0 1\nstep x\n1 1",
        "time x\n0 nan",
        "time x\n0",
        "time x\n0 inf",
        "time x\n0 1 3",
        "time y\n0 1",
    ],
)
def test_ambiguous_or_malformed_records_fail_closed(tmp_path, text):
    path = tmp_path / "records"
    path.write_text(text)
    with pytest.raises(ValueError):
        source(path)


def test_step_header_and_independent_replicates(tmp_path):
    a = table(tmp_path, [0, 2] * 4)
    b = tmp_path / "second"
    b.write_text("# Step x\n0 0\n1 0\n2 0\n")
    report = analyze_sampling(dict(FREE, sources=[{"run": "one"}, {"run": "two"}]), [a, b])
    assert report["runs_visiting"] == {"A": ["one", "two"], "B": ["one"]}
    assert report["comparisons"] == []
    assert [s["estimate"]["status"] for s in report["sources"]] == ["estimated", "withheld"]
    assert "estimate" not in report


def test_shared_bias_and_identical_content(tmp_path):
    a = table(tmp_path, [0, 2] * 4)
    spec = dict(
        FREE, sources=[{"run": "joint", "bias_group": "g", "walker": s} for s in ("a", "b")]
    )
    report = analyze_sampling(spec, [a, a])
    assert report["runs_visiting"] == {"A": ["joint"], "B": ["joint"]}
    assert [part["relation"] for part in report["comparisons"]] == ["identical_content"]
    assert all(s["estimate"]["delta_f_kj_mol"] is None for s in report["sources"])


@pytest.mark.parametrize(
    "first,second,relation",
    [
        ([0, 1], [1, 2], "boundary_disagreement"),
        ([0, 1], [0, 1], "overlap"),
        ([0, 1, 2, 0, 1], [2, 3], "boundary_disagreement"),
        ([5, 6], [0, 1], None),
    ],
)
def test_compare_same_branch_ranges_in_either_order(tmp_path, first, second, relation):
    a = table(tmp_path, [0] * len(first), times=first)
    b = table(tmp_path, [2] * len(second), times=second, name="second")
    spec = dict(BASE, sources=[{"run": "r"}] * 2)
    for paths in ([a, b], [b, a]):
        report = analyze_sampling(spec, paths)
        relations = [part["relation"] for part in report["comparisons"]]
        assert relations == ([relation] if relation else [])


def test_equal_boundary_and_distinct_branches(tmp_path):
    a = table(tmp_path, [0, 2])
    b = table(tmp_path, [2, 0], times=[1, 2], name="second")
    spec = dict(BASE, sources=[{"run": "r"}] * 2)
    assert analyze_sampling(spec, [a, b])["comparisons"][0]["relation"] == "same_boundary_value"
    spec["sources"] = [{"run": "r", "branch": s} for s in ("left", "right")]
    assert not analyze_sampling(spec, [a, b])["comparisons"]


def test_qualified_opes_round_trip_and_endpoint_window(tmp_path):
    rt = 0.00831446261815324 * 300
    path = table(tmp_path, ["0 0", f"2 {rt*math.log(2)}"] * 4 + ["1 1000"], column="b.bias")
    out = source(path, FREE, weights=OPES, stop=8, uncertainty_goal_kj_mol=0.1)
    assert out["excluded"] == 1 and out["segments"][0]["round_trips"] == 3
    est = out["estimate"]
    assert est["status"] == "estimated"
    assert est["delta_f_kj_mol"] == pytest.approx(-rt * math.log(2))
    assert est["states"]["A"]["kish_ess"] == 4


@pytest.mark.parametrize(
    "config,columns",
    [
        (MD, "b.bias"),
        (OPES, "b.rbias"),
        (OPES, "other"),
        (OPES, "b.bias w.bias"),
        (dict(OPES, target_restraints="retained"), "b.bias w.bias"),
        (OPES, "b.bias b.rbias"),
        (dict(OPES, bias_column="b.rct"), "b.rct"),
        (dict(OPES, method="OPES_METAD_EXPLORE"), "b.bias"),
    ],
)
def test_weight_assumption_conflicts_retain_counts(tmp_path, config, columns):
    zeros = " 0" * len(columns.split())
    path = table(tmp_path, [f"{x}{zeros}" for x in [0, 2] * 4], column=columns)
    out = source(path, FREE, weights=config)
    assert out["segments"][0]["counts"] == {"A": 4, "B": 4, "other": 0}
    assert out["estimate"]["status"] == "withheld"
    assert out["estimate"]["reasons"]
    assert out["estimate"]["delta_f_kj_mol"] is None


def test_raw_switches_do_not_certify_committed_returns(tmp_path):
    out = source(table(tmp_path, [0, 2] * 6), FREE, min_dwell=1)
    assert out["segments"][0]["round_trips"] == 0
    assert out["estimate"]["status"] == "withheld"


@pytest.mark.parametrize(
    "changes",
    [
        {"version": True},
        {"time_unit": ""},
        {"interval": 0},
        {"period": 0},
        {"min_dwell": -1},
        {"blocks": 0},
        {"start": 1, "stop": 1},
        {"sources": [{"run": "r", "walker": "w"}]},
        {"sources": [{"run": "r", "time_scale": -1}]},
        {"weights": OPES},
        {"observable": "delta_f"},
        {"uncertainty_goal_kj_mol": -1},
    ],
)
def test_reject_invalid_objectives(tmp_path, changes):
    with pytest.raises(ValueError):
        source(table(tmp_path, [0, 2] * 4), **changes)


def test_no_implicit_provider(tmp_path):
    info = source(table(tmp_path, [0, 2] * 4), observable="delta_f", target_ensemble="NVT")
    assert info["segments"][0]["round_trips"] == 3
    assert info["estimate"]["status"] == "withheld"


def test_many_boundaries_have_a_bounded_comparison(tmp_path):
    a = table(tmp_path, [0] * 101, times=[0] * 101)
    b = table(tmp_path, [2] * 101, times=[0] * 101, name="second")
    spec = dict(BASE, sources=[{"run": "r"}] * 2)
    report = analyze_sampling(spec, [a, b])
    assert report["comparisons"] == [{"sources": [0, 1], "relation": "too_many_boundaries"}]
