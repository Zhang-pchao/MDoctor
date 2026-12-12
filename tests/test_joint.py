"""Same-window comparisons with independent cumulative references and source offsets."""

from hashlib import sha256
from importlib import import_module
from itertools import groupby

import pytest

from mdoctor.track import joint, joint_rows, track


def plan(field, **kwargs):
    return (
        dict(
            version=1,
            target="Synthetic recrossings",
            coordinate=field,
            value_unit="nm",
            time_unit="ps",
            interval=1,
            period=None,
            estimator="classical",
            states={"A": [-2, -0.5], "B": [0.5, 2]},
            parents=["source"],
            development_parents=[],
        )
        | kwargs
    )


def table(tmp_path, fast="AABABABA", slow="AAAAAAAA"):
    file = tmp_path / "table"
    values = {"A": -1, "B": 1, ".": 0}
    body = "".join(
        f"{k} {values[x]} {values[y]} {k*10}\n"
        for k, (x, y) in enumerate(zip(fast, slow, strict=True))
    )
    file.write_text("#! FIELDS time x y bias\n#! SET time_unit ps\n" + body)
    return file


def test_one_read_with_different_counts_and_exact_offsets(tmp_path, monkeypatch):
    module = import_module("mdoctor.track")
    path = table(tmp_path)
    path.write_bytes(path.read_bytes().replace(b"\n1 -1", b"\n# discarded comment\n1 -1") + b"8 1 ")
    original = path.read_bytes()
    captures, screens = [], []
    snapshot, assess = module.snapshot_table, module.assess_cv

    def capture_once(*args, **kwargs):
        captures.append(None)
        return snapshot(*args, **kwargs)

    def append_after_screen(*args, **kwargs):
        result = assess(*args, **kwargs)
        screens.append(result)
        if len(screens) == 1:
            with path.open("ab") as f:
                f.write(b"1 80\n9 -1 -1 90\n")
        return result

    monkeypatch.setattr(module, "snapshot_table", capture_once)
    monkeypatch.setattr(module, "assess_cv", append_after_screen)
    plans = [plan("x", dwells=[1]), plan("y")]
    r = joint(plans, path, rows=8, also=["bias"])
    assert len(captures) == 1 and len(screens) == 2
    expected = sha256(original.replace(b"# discarded comment\n", b"")[:-4]).hexdigest()
    assert r["snapshot"]["partial_bytes"] == 4 and r["snapshot"]["suffix_sha256"] == expected
    assert r["first_offset"] == original.index(b"0 -1 -1 0")
    for field, screen in r["assessments"].items():
        assert screen["plan_sha256"] == r["plan_sha256"][field]
        history = screen["histories"][0]
        assert history["sha256"] == expected
        assert history["baseline"]["support"]["end"] == 7
    assert r["status"] == "review" and r["divergent"]
    assert r["round_trips"] == {"x": 3, "y": 0}
    assert r["channels"]["bias"] == dict(min=0, max=70, last=70)
    change = r["first_changes"]["x"]
    assert change["time"] == 2 and change["event"] == "first_lost"
    assert change["offset"] == original.index(b"2 1 -1 20")
    assert change["values"] == {"x": 1, "y": -1, "bias": 20}
    assert r["first_changes"]["y"] is None
    difference = r["first_difference"]
    assert difference == dict(
        time=3,
        line=6,
        values={"x": -1, "y": -1, "bias": 30},
        round_trips={"x": 1, "y": 0},
        offset=original.index(b"3 -1 -1 30"),
    )
    text = dict(joint_rows(r))
    assert "bias=30" in text["First unequal running counts"]
    assert "bias=20" in text["x · first lost visit (dwell)"]


def count(states, dwell):
    runs = [s for s, g in groupby(states) if s != "." and len(list(g)) > dwell]
    switches = sum(x != y for x, y in zip(runs, runs[1:]))
    return switches // 2


@pytest.mark.parametrize("dwell", [0, 1, 2, 3])
def test_prefix_counts_with_intermediate_states(tmp_path, dwell):
    x = "AA.BBB.A.AAAABBB..AAA"
    y = "AA....BBBB....AAAA..A"
    path = table(tmp_path, x, y)
    plans = [plan(k, min_dwell=dwell) for k in "xy"]
    r = joint(plans, path, rows=len(x))
    assert r["round_trips"] == {"x": count(x, dwell), "y": count(y, dwell)}
    first = next(
        (t for t in range(len(x)) if count(x[: t + 1], dwell) != count(y[: t + 1], dwell)), None
    )
    if first is None:
        assert r["first_difference"] is None
    else:
        assert r["first_difference"]["time"] == first
    for spec in plans:
        single = track(spec, path, rows=len(x))
        assert r["assessments"][spec["coordinate"]] == single["assessment"]


def test_same_final_counts_different_return_times(tmp_path):
    r = joint([plan("x"), plan("y")], table(tmp_path, "ABAA", "AABA"), rows=4)
    assert not r["divergent"]
    assert r["first_difference"]["time"] == 2
    assert r["status"] == "review"


def test_periodic_and_linear_fields_agree(tmp_path):
    path = tmp_path / "angle"
    path.write_text("time angle y\n0 359 -1\n1 180 1\n2 1 -1\n")
    a = plan("angle", period=360, value_unit="deg", states={"A": [350, 10], "B": [160, 200]})
    r = joint([a, plan("y")], path, rows=3)
    assert r["status"] == "observed" and not r["divergent"]
    assert r["first_difference"] is None
    assert r["round_trips"] == {"angle": 1, "y": 1}


@pytest.mark.parametrize("append", ["0 1 1 1\n", "8 0 nan 0\n", "8 0 1 nan\n", "8 ? 1 0\n"])
def test_withhold_all_on_discontinuity(tmp_path, append):
    path = table(tmp_path)
    with path.open("a") as f:
        f.write(append)
    r = joint([plan("x"), plan("y")], path, rows=8)
    assert r["status"] == "withheld" and r["assessments"] == {}
    assert r["divergent"] is None and r["snapshot"]["issues"]
    assert "Withheld" in dict(joint_rows(r))


@pytest.mark.parametrize(
    "patch",
    [
        dict(time_unit="fs"),
        dict(interval=2),
        dict(parents=["p"]),
        dict(coordinate="x"),
        dict(parents=["a", "b"]),
        dict(estimator="centroid"),
    ],
)
def test_conflicting_plans_fail_before_read(tmp_path, patch):
    with pytest.raises(ValueError):
        joint([plan("x"), plan("y") | patch], tmp_path / "absent", rows=8)


@pytest.mark.parametrize("args", [None, [], [plan("x")], [plan(str(i)) for i in range(9)]])
def test_limit_plan_count(tmp_path, args):
    with pytest.raises(ValueError, match="2 to 8"):
        joint(args, tmp_path / "absent")


def test_unresolved_fields_and_metadata(tmp_path):
    path = table(tmp_path)
    with pytest.raises(ValueError, match="companion"):
        joint([plan("x"), plan("y")], path, rows=8, also=["z"])
    with pytest.raises(ValueError, match="coordinate"):
        joint([plan("x"), plan("missing")], path, rows=8)
    with pytest.raises(ValueError, match="time_unit"):
        joint([plan("x", time_unit="fs"), plan("y", time_unit="fs")], path, rows=8)
    with pytest.raises(ValueError, match="bead_index"):
        joint(
            [plan("x", estimator="bead", bead_index=1), plan("y", estimator="bead", bead_index=2)],
            path,
            rows=8,
        )


@pytest.mark.parametrize("clock,dt", [("Step", 0.5), ("time", 1)])
def test_integral_step_axis_only(tmp_path, clock, dt):
    file = tmp_path / "obs"
    file.write_text(f"{clock} x y\n0 -1 1\n{dt} 1 1\n{2 * dt} -1 1\n")
    with pytest.raises(ValueError, match="step"):
        joint([plan(x, time_unit="step", interval=dt) for x in "xy"], file, rows=3)
