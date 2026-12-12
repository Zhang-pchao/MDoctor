"""Hand-counted overlap references and ambiguous source refusals."""

import json
from copy import deepcopy
from hashlib import sha256
from importlib.resources import files

import pytest
from mdoctor.model import SCHEMA_VERSION, VERSION
from mdoctor.overlap import analyze_overlap

EXAMPLE = files("mdoctor") / "example"


@pytest.fixture
def spec():
    config = json.loads((EXAMPLE / "windows.json").read_text())
    config["windows"] = config["windows"][:2]
    return config


def tables(folder, *observations):
    paths = []
    for i, values in enumerate(observations):
        path = folder / f"{i}.dat"
        path.write_text("time q\n" + "".join(f"{step} {x}\n" for step, x in enumerate(values)))
        paths.append(path)
    return paths


def test_packaged_examples_and_sensitivity():
    config = json.loads((EXAMPLE / "windows.json").read_text())
    paths = [EXAMPLE / f"window-{i}.dat" for i in range(1, 4)]
    before = deepcopy(config)
    out = analyze_overlap(config, paths)
    assert config == before
    json.dumps(out, allow_nan=False)
    assert (out["kind"], out["schema_version"], out["tool_version"]) == (
        "overlap",
        SCHEMA_VERSION,
        VERSION,
    )
    assert out["status"] == "review"
    assert [w["counts"] for w in out["windows"]] == [[2, 2, 0, 0], [0, 3, 1, 0], [0, 0, 1, 3]]
    assert [p["overlap"] for p in out["pairs"]] == [0.5, 0, 0.25]
    assert out["weak_neighbors"] == [{"left": "middle", "right": "right", "overlap": 0.25}]
    assert out["components"] == [["left", "middle"], ["right"]]
    assert [level["threshold"] for level in out["sensitivity"]] == [0.15, 0.3, 0.45]
    assert [level["connected"] for level in out["sensitivity"]] == [True, False, False]
    for path, w in zip(paths, out["windows"], strict=True):
        data = path.read_bytes()
        assert w["sha256"] == sha256(data).hexdigest() and w["bytes_read"] == len(data)
        assert w["name"] == path.name


def test_unequal_counts_exact_threshold_and_closed_upper_endpoint(tmp_path, spec):
    paths = tables(tmp_path, [0, 1, 1, 4], [0, 3])
    # (1/4,1/2,0,1/4) and (1/2,0,0,1/2) share 1/2 of their mass.
    out = analyze_overlap(dict(spec, threshold=0.5), paths)
    assert out["edges"] == [0, 1, 2, 3, 4]
    assert out["windows"][0]["counts"] == [1, 2, 0, 1]
    assert out["neighbors"][0]["overlap"] == out["pairs"][0]["overlap"] == 0.5
    assert out["status"] == "no_issues_detected" and out["connected"]
    assert not out["sensitivity"][-1]["connected"]


def test_nonadjacent_edges_can_bridge_a_weak_neighbor(tmp_path):
    spec = json.loads((EXAMPLE / "windows.json").read_text())
    paths = tables(tmp_path, [0.1, 0.2], [3, 3], [0.3, 3.2])
    out = analyze_overlap(spec, paths)
    assert out["connected"] and out["weak_neighbors"] == [out["neighbors"][0]]
    assert out["status"] == "review"
    assert out["components"] == [["left", "middle", "right"]]


def test_zero_and_one_are_attainable(tmp_path, spec):
    spec["threshold"] = 1.0
    same = analyze_overlap(spec, tables(tmp_path, [0.1, 1.1], [1.2, 0.2]))
    assert same["pairs"][0]["overlap"] == 1 and same["connected"]
    assert len(same["sensitivity"]) == 2
    unrelated = analyze_overlap(spec, tables(tmp_path, [0.1, 1.1], [2.2, 3.2]))
    assert unrelated["pairs"][0]["overlap"] == 0 and not unrelated["connected"]


def test_decimal_edges_round_once(tmp_path, spec):
    spec.update(range=[0, 2], bins=20)
    out = analyze_overlap(spec, tables(tmp_path, [0.29999999999999993, 0.3], [0.31, 2]))
    assert out["edges"][3] == 0.3
    assert out["windows"][0]["counts"][2:4] == [1, 1]
    assert out["neighbors"][0]["overlap"] == 0.5


def test_xvg_window_and_named_table_same_units(tmp_path, spec):
    a = tmp_path / "a.xvg"
    a.write_text('@ xaxis label "Time (ps)"\n@ yaxis label "q (nm)"\n0 0\n1 1\n')
    b = tmp_path / "b.dat"
    b.write_text("#! FIELDS time d q\n0 3 1\n1 3 3\n")
    assert analyze_overlap(spec, [a, b])["pairs"][0]["overlap"] == 0.5
    for key, value in (("time_unit", "fs"), ("value_unit", "pm"), ("coordinate", "d")):
        with pytest.raises(ValueError, match="XVG"):
            analyze_overlap(dict(spec, **{key: value}), [a, b])


def test_step_header(tmp_path, spec):
    paths = tables(tmp_path, [0, 1], [1, 2])
    for p in paths:
        p.write_text(p.read_text().replace("time q", "# Step q"))
    out = analyze_overlap(dict(spec, time_unit="step"), paths)
    assert out["connected"]
    with pytest.raises(ValueError):
        analyze_overlap(spec, paths)


@pytest.mark.parametrize(
    "override",
    [
        {"period": 360},
        {"version": True},
        {"version": 1.0},
        {"unknown": 1},
        {"range": [1, 1]},
        {"range": [1, 0]},
        {"range": [0, float("inf")]},
        {"bins": True},
        {"bins": 2.0},
        {"bins": 1},
        {"bins": 2049},
        {"threshold": 0},
        {"threshold": 1.01},
        {"threshold": float("nan")},
        {"time_unit": ""},
        {"value_unit": "  "},
        {"coordinate": "time"},
        {"interval": False},
        {"interval": 0},
        {"windows": []},
        {"windows": [{"id": "a", "center": 0}, {"id": "a", "center": 1}]},
        {"windows": [{"id": "a", "center": 1}, {"id": "b", "center": 1}]},
        {"windows": [{"id": "a", "center": 2}, {"id": "b", "center": 1}]},
        {"windows": [{"id": "a", "center": 0}, {"id": "b", "center": 5}]},
    ],
)
def test_invalid_spec(tmp_path, spec, override):
    with pytest.raises(ValueError):
        analyze_overlap(dict(spec, **override), tables(tmp_path, [0, 1], [1, 2]))


def test_period_declaration_required(tmp_path, spec):
    del spec["period"]
    with pytest.raises(ValueError):
        analyze_overlap(spec, tables(tmp_path, [0, 1], [1, 2]))


@pytest.mark.parametrize(
    "body",
    [
        "",
        "time q\n",
        "time q\n0 0\n",
        "time q\n0 1\n0 2\n",
        "time q\n1 1\n0 2\n",
        "time q\n0 0\n2 1\n",
        "time q\n0 0\n1 1\n3 2\n",
        "time q\n0 0\n1 5\n",
        "time q\n0 -1e-9\n1 1\n",
        "time q\n0 0\n1 1\n#! FIELDS time q\n2 2\n",
        "#! FIELDS time q q\n0 1 1\n1 1 1\n",
        "time other\n0 0\n1 1\n",
        "time q\n0 0\n1 nan\n",
        "time q\n0 0\n1 1 1\n",
        "0 1\n1 2\n",
        "time q\n0 1\n1 invalid\n",
        "time q\n#! SET min_q -pi\n0 1\n1 2\n",
        "time q\n#! SET value_unit pm\n0 1\n1 2\n",
        "time q\n#! SET time_unit fs\n0 1\n1 2\n",
    ],
)
def test_bad_or_ambiguous_window(tmp_path, spec, body):
    a, b = tables(tmp_path, [0, 1], [1, 2])
    b.write_text(body)
    with pytest.raises(ValueError):
        analyze_overlap(spec, [a, b])


def test_duplicate_inputs_and_copies(tmp_path, spec):
    a, b = tables(tmp_path, [0, 1], [0, 1])
    for other in (a, b):
        with pytest.raises(ValueError, match="Duplicate"):
            analyze_overlap(spec, [a, other])


def test_refuse_collapsed_grid_edges(tmp_path, spec):
    lo, hi = 1.0, 1.0000000000000002
    spec.update(range=[lo, hi], windows=[{"id": "a", "center": lo}, {"id": "b", "center": hi}])
    with pytest.raises(ValueError, match="edges"):
        analyze_overlap(spec, tables(tmp_path, [lo, hi], [hi, lo]))


def test_periodic_angles_wrap_at_seam_and_multiple_turns(tmp_path, spec):
    spec.update(
        period=360,
        range=[-180, 180],
        value_unit="degrees",
        windows=[{"id": "seam", "center": -180}, {"id": "opposite", "center": 0}],
    )
    paths = tables(tmp_path, [-180, 180, 187, -181, 540, -901, 810], [0, 90])
    out = analyze_overlap(spec, paths)
    assert out["windows"][0]["counts"] == [4, 0, 0, 3]
    assert out["windows"][0]["wrapped_rows"] == 6
    assert out["windows"][1]["wrapped_rows"] == 0
    assert out["neighbors"] == out["pairs"]
    assert out["neighbors"][0]["overlap"] == 3 / 7
    with pytest.raises(ValueError, match="outside"):
        analyze_overlap(dict(spec, period=None), paths)


def test_periodic_closing_neighbor_matters_even_when_connected(tmp_path):
    spec = json.loads((EXAMPLE / "windows.json").read_text())
    spec.update(period=4, threshold=0.2)
    paths = tables(tmp_path, [0, 0, 1, 1], [1, 1, 1, 2], [2, 3, 3, 3])
    out = analyze_overlap(spec, paths)
    assert len(out["neighbors"]) == len(out["pairs"]) == 3
    assert out["weak_neighbors"] == [{"left": "right", "right": "left", "overlap": 0}]
    assert out["neighbors"][-1] == out["weak_neighbors"][0]
    assert out["connected"] and out["status"] == "review"
    assert [len(s["weak_neighbors"]) for s in out["sensitivity"]] == [1, 1, 2]


def test_periodic_decimal_edges_and_shifted_origin(tmp_path, spec):
    spec.update(
        period=0.4,
        range=[0.1, 0.5],
        windows=[{"id": "a", "center": 0.1}, {"id": "b", "center": 0.2}],
    )
    out = analyze_overlap(spec, tables(tmp_path, [0.5, -0.2, 1.1, -0.4], [0.1, 0.2]))
    assert out["windows"][0]["counts"] == [1, 1, 1, 1]
    assert out["windows"][0]["wrapped_rows"] == 4


@pytest.mark.parametrize("period", [4.000000000000001, True, 0, -4, "4", float("inf")])
def test_invalid_period_refused(tmp_path, spec, period):
    with pytest.raises(ValueError, match="period"):
        analyze_overlap(dict(spec, period=period), tables(tmp_path, [0, 1], [2, 3]))


def test_ambiguous_center_or_insufficient_wrapping_precision_refused(tmp_path, spec):
    spec.update(period=4)
    paths = tables(tmp_path, [1e27, 1], [2, 3])
    with pytest.raises(ValueError, match="precision"):
        analyze_overlap(spec, paths)
    spec["windows"][-1]["center"] = 4
    with pytest.raises(ValueError, match="centers"):
        analyze_overlap(spec, paths)


def test_periodic_plumed_metadata_is_checked(tmp_path, spec):
    from math import pi

    spec.update(period=2 * pi, range=[-pi, pi], value_unit="rad")
    a, b = tables(tmp_path, [0, 1], [2, 3])
    a.write_text("#! FIELDS time q\n#! SET min_q -pi\n#! SET max_q pi\n0 0\n1 1\n")
    assert analyze_overlap(spec, [a, b])["windows"][0]["wrapped_rows"] == 0
    for field in (
        "period invalid",
        "period 360",
        "periodic_q false",
        "min_q -3",
        "max_q 4",
        "periodic",
    ):
        b.write_text(f"#! FIELDS time q\n#! SET {field}\n0 2\n1 3\n")
        with pytest.raises(ValueError, match="periodic metadata"):
            analyze_overlap(spec, [a, b])


def test_explicit_clock_tolerance_with_legacy_xvg(tmp_path, spec):
    spec.update(
        period=360, range=[-180, 180], value_unit="degrees", coordinate="Angle", interval=0.2
    )
    a, b = tmp_path / "a.xvg", tmp_path / "b.xvg"
    header = '#@ xaxis label "Time (ps)"\n#@ yaxis label "Angle (degrees)"\n#@TYPE xy\n'
    a.write_text(header + "0 171\n0.2 179\n0.40001 187\n")
    b.write_text(header + "0 172\n0.2 170\n0.4 185\n")
    with pytest.raises(ValueError, match="clock"):
        analyze_overlap(spec, [a, b])
    spec.update(clock_atol=0.000011)
    out = analyze_overlap(spec, [a, b])
    assert out["clock_atol"] == 0.000011
    assert out["windows"][0]["max_interval_error"] == pytest.approx(0.00001)
    assert [w["relaxed_intervals"] for w in out["windows"]] == [1, 0]
    assert [w["wrapped_rows"] for w in out["windows"]] == [1, 1]
    b.write_text(header + "0 172\n0.2 170\n0.60001 185\n")
    with pytest.raises(ValueError, match="clock"):
        analyze_overlap(spec, [a, b])


@pytest.mark.parametrize("tol", [True, float("nan"), -0.0001, 0.010001])
def test_invalid_clock_tolerance(tmp_path, spec, tol):
    with pytest.raises(ValueError, match="clock_atol"):
        analyze_overlap(dict(spec, clock_atol=tol), tables(tmp_path, [0, 1], [2, 3]))


def test_step_clock_forbids_nonzero_tolerance(tmp_path, spec):
    with pytest.raises(ValueError, match="clock_atol"):
        analyze_overlap(
            dict(spec, time_unit="step", clock_atol=0.001), tables(tmp_path, [0, 1], [2, 3])
        )
