"""Cross-check saved-grid CV observations, optional labels and conservative failures."""
import hashlib
import json
from math import pi
from pathlib import Path

import pytest
from mdoctor import cv
from mdoctor.cv import analyze_cv
from mdoctor.model import SCHEMA_VERSION, VERSION
from mdoctor.sampling import analyze_sampling

STATES = {"A": [-2, -0.5], "B": [0.5, 2]}


def _table(tmp_path, body, header="time q"):
    path = tmp_path / "COLVAR"
    path.write_text(header + "\n" + body + "\n")
    return path


def _inspect(path, **kwargs):
    report = analyze_cv(path, field="q", interval=1, **kwargs)
    assert report == json.loads(json.dumps(report, allow_nan=False))
    return report


def test_packaged_example_and_sampling_consistency():
    path = Path(cv.__file__).parent / "example" / "cv.dat"
    r = _inspect(path, states=STATES, min_dwell=1, max_jump=1, reference="label")
    assert r["schema_version"] == SCHEMA_VERSION and r["tool_version"] == VERSION
    assert r["kind"] == "cv" and r["status"] == "review"
    assert r["name"] == "cv.dat" and r["bytes_read"] == path.stat().st_size
    assert r["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert r["rows"] == 8 and r["first_time"] == 0 and r["last_time"] == 7
    assert r["largest_jump"] == 1.5 and r["jump_count"] == 1
    assert r["largest_jump_line"] == r["first_jump_line"] == 7
    assert r["reference"]["auc"] == 1
    assert r["reference"]["counts"] == {"0": 4, "1": 2, "2": 2}
    support = r["support"]
    assert support["visits"] == {"A": 2, "B": 1}
    assert support["a_to_b"] == support["b_to_a"] == support["round_trips"] == 1
    obj = dict(version=1, interval=1, coordinate="q", time_unit="ps", states=STATES, min_dwell=1)
    expected = analyze_sampling(obj, [path])["sources"][0]["segments"][0]
    assert support == {key: expected[key] for key in support}
    held = _inspect(path, states=STATES, min_dwell=2)
    assert held["support"]["round_trips"] == 0 and held["status"] == "review"


@pytest.mark.parametrize("header", ["#! FIELDS time q", "# Step q", "step q", "time q"])
def test_increment_only(tmp_path, header):
    r = _inspect(_table(tmp_path, "0 1\n1 2\n# a comment\n2 -1\n3 2", header))
    assert r["largest_jump"] == 3 and r["largest_jump_line"] == 5
    assert r["status"] == "observed" and r["reasons"] == []
    assert r["states"] is r["support"] is r["reference"] is None
    assert r["jump_count"] is r["first_jump_line"] is None


def test_large_increments_and_bias(tmp_path):
    path = _table(tmp_path, "0 1 0\n1 3 4\n2 -1 0\n3 0 5", "time q o.bias")
    r = _inspect(path, max_jump=1)
    assert r["jump_count"] == 2 and r["first_jump_line"] == 3
    assert r["largest_jump"] == 4 and r["largest_jump_line"] == 4
    assert r["bias_columns_detected"]
    same = _inspect(path, max_jump=4)
    assert same["jump_count"] == 0 and same["first_jump_line"] is None


def test_stamp_and_aliases(tmp_path):
    seq = [179, -179, 178, -178, 182, -538]
    path = _table(tmp_path, "\n".join(f"{i} {x}" for i, x in enumerate(seq)))
    r = _inspect(path, period=360, max_jump=2)
    assert r["largest_jump"] == 4 and r["largest_jump_line"] == 5
    assert r["jump_count"] == 2 and r["first_jump_line"] == 4
    path = _table(tmp_path, "0 0\n1 360\n2 -720")
    assert _inspect(path, period=360)["status"] == "review"
    path = _table(tmp_path, "0 0\n1 180\n2 -360")
    assert _inspect(path, period=360, max_jump=180)["largest_jump"] == 180


def test_periodic_crossing_and_labels(tmp_path):
    path = _table(
        tmp_path,
        "#! SET min_q -180\n#! SET max_q 180\n"
        "0 179 0\n1 -179 0\n2 10 1\n3 -10 1\n4 170 2\n5 -172 0",
        "#! FIELDS time q label",
    )
    states = {"A": [170, -170], "B": [-10, 10]}
    r = _inspect(path, period=360, states=states, reference="label")
    assert r["support"]["round_trips"] == 1
    assert r["reference"]["auc"] is None
    assert "periodic" in r["reference"]["reason"]
    assert r["reference"]["by_state"] == {
        "0": {"A": 3, "B": 0, "other": 0},
        "1": {"A": 0, "B": 1, "other": 1},
        "2": {"A": 1, "B": 0, "other": 0},
    }
    assert _inspect(path, period=360, reference="label")["status"] == "review"


@pytest.mark.parametrize("factor", [0, 1, -1, 2.5])
def test_empirical_auc_all_pairs_with_ties(tmp_path, factor):
    zeros = [x * factor for x in (0, 0, 1, 3)]
    ones = [x * factor for x in (0, 2, 2, 2, 6)]
    rows = [(x, 0) for x in zeros] + [(x, 1) for x in ones] + [(500, 2)]
    path = _table(
        tmp_path, "\n".join(f"{i} {x} {y}" for i, (x, y) in enumerate(rows)), "time q label"
    )
    r = _inspect(path, reference="label")
    expected = sum((x > y) + 0.5 * (x == y) for x in ones for y in zeros) / (len(zeros) * len(ones))
    assert r["reference"]["auc"] == expected
    assert r["reference"]["by_state"] is None and r["support"] is None
    assert r["reference"]["counts"] == {"0": 4, "1": 5, "2": 1}


def test_single_class_or_perfect_reversal(tmp_path):
    path = _table(tmp_path, "0 -1 1\n1 1 1\n2 -1 2", "time q label")
    r = _inspect(path, states=STATES, reference="label")
    assert r["support"]["round_trips"] == 1 and r["reference"]["auc"] is None
    assert r["status"] == "review" and "both" in r["reference"]["reason"]
    path = _table(tmp_path, "0 -1 1\n1 1 0\n2 -1 1", "time q label")
    assert _inspect(path, reference="label")["reference"]["auc"] == 0


@pytest.mark.parametrize(
    "meta",
    [
        "min_q -pi\n#! SET max_q +pi",
        "period 2pi",
        "periodic_q yes",
        "period_q 6.283185",
        "periodic true",
        "min_q 0\n#! SET max_q 2pi",
    ],
)
def test_plumed_period_declared(tmp_path, meta):
    path = _table(tmp_path, "#! SET " + meta + "\n0 -3\n1 3", "#! FIELDS time q")
    with pytest.raises(ValueError, match="period"):
        _inspect(path)
    assert _inspect(path, period=2 * pi)["largest_jump"] == pytest.approx(2 * pi - 6)


@pytest.mark.parametrize(
    "meta",
    [
        "min_q -pi\n#! SET max_q 90",
        "max_q 180",
        "min_q nan",
        "period 2pi",
        "period 360 extra",
        "periodic_q no",
        "min_q -180\n#! SET min_q 0\n#! SET max_q 360",
        "period_q nonsense",
    ],
)
def test_conflicting_period(tmp_path, meta):
    path = _table(tmp_path, "#! SET " + meta + "\n0 -3\n1 3", "#! FIELDS time q")
    with pytest.raises(ValueError, match="period"):
        _inspect(path, period=360)


@pytest.mark.parametrize(
    "patch",
    [
        dict(field="q q"),
        dict(field="time"),
        dict(field="Step"),
        dict(interval=0),
        dict(interval=True),
        dict(interval=1.5),
        dict(period=False),
        dict(period=0),
        dict(reference="q"),
        dict(reference="absent"),
        dict(reference="step"),
        dict(max_jump=0),
        dict(max_jump=float("inf")),
        dict(max_jump=True),
        dict(max_jump=180.1, period=360),
        dict(min_dwell=1),
        dict(min_dwell=-1, states=STATES),
        dict(states={"A": [1, 2]}),
        dict(states={"A": [0, 2], "B": [1, 3]}),
        dict(states={"A": [170, -170], "B": [175, -160]}, period=360),
        dict(states={"A": [-1, 1], "B": [1, float("nan")]}),
    ],
)
def test_invalid_settings(tmp_path, patch):
    path = _table(tmp_path, "0 -1\n1 1")
    with pytest.raises(ValueError):
        analyze_cv(path, **{"field": "q", "interval": 1, **patch})


@pytest.mark.parametrize(
    "body",
    [
        "",
        "0 1 0",
        "0 1 0\n1 3 0.1",
        "0 1 0\n1 3 -1",
        "0 1 0\n1 3 3",
        "0 1 0\n1 NaN 1",
        "0 1 0\n1 0 inf",
        "0 1 0\n1 0",
        "0 1 0\n0 0 1",
        "0 1 0\n2 1 1",
        "1 2 0\n0 0 1",
        "1 2 0\ntime q label\n2 0 1",
        "1e99 2 0\n0 1 2",
    ],
)
def test_invalid_inputs(tmp_path, body):
    with pytest.raises(ValueError):
        _inspect(_table(tmp_path, body, "time q label"), reference="label")


def test_limits(tmp_path, monkeypatch):
    path = _table(tmp_path, "0 0\n1 1e20")
    with pytest.raises(ValueError, match="precision"):
        _inspect(path, period=360)
    monkeypatch.setattr(cv, "_MAX_ROWS", 1)
    with pytest.raises(ValueError, match="at most 1"):
        _inspect(path)
