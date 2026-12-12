"""Prespecified, per-parent contrasts and conservative decision boundaries."""
import json
from hashlib import sha256
from pathlib import Path

import pytest

import mdoctor
from mdoctor import advise, assess_cv, register_assessment
from mdoctor.cli import main
from mdoctor.io import load_json
from mdoctor.summary import render_result

EX = Path(mdoctor.__file__).parent / "example"
FILES = [EX / "cv.dat", EX / "cv-second.dat"]


@pytest.fixture
def plan():
    return load_json(EX / "assessment.json")


@pytest.fixture
def basic(plan):
    return {k: v for k, v in plan.items() if k not in ("variants", "blocks", "dwells", "strides")}


def _write(path, values):
    path.write_text(
        "time q label alt\n"
        + "".join(f"{i} {v} {int(v > 0)} {int(v <= 0)}\n" for i, v in enumerate(values))
    )
    return path


def test_registration_is_bound(plan):
    registered = register_assessment(plan)
    digest = registered["plan_sha256"]
    assert register_assessment(dict(reversed(list(plan.items()))))["plan_sha256"] == digest
    assert assess_cv(plan, FILES, expected_sha256=digest)["plan_sha256"] == digest
    plan["states"]["A"][0] = -3
    assert registered["plan"]["states"]["A"][0] == -2
    with pytest.raises(ValueError, match="digest"):
        assess_cv(plan, ["does-not-exist"] * 2, expected_sha256=digest)


@pytest.mark.parametrize(
    "patch",
    [
        {"unknown": 1},
        {"time_unit": ""},
        {"coordinate": "time"},
        {"target": "\n"},
        {"estimator": "bead"},
        {"estimator": "bead", "bead_index": True},
        {"bead_index": 0},
        {"estimator": "averaged"},
        {"period": 0},
        {"min_dwell": -1},
        {"version": True},
        {"parents": ["a", "A"]},
        {"parents": [" b"]},
        {"development_parents": ["TEST-2"]},
        {"parents": []},
        {"parents": ["a"] * 17},
        {"interval": 0},
        {"blocks": 1},
        {"blocks": 1.5},
        {"dwells": [0]},
        {"dwells": [1, 1.0]},
        {"dwells": [True]},
        {"strides": [1]},
        {"strides": [False]},
        {"strides": []},
        {"strides": [2.0]},
        {"variants": [{"A": [0, 2], "B": [1, 3]}]},
        {"variants": [{"A": [-2, -0.5], "B": [0.5, 2]}]},
        {"reference": None},
        {"period": 360},
        {"alternative_labels": [None]},
    ],
)
def test_invalid_plans(plan, patch):
    with pytest.raises(ValueError):
        register_assessment({**plan, **patch})


@pytest.mark.parametrize(
    "key,value",
    [
        ("provenance", ""),
        ("field", "q"),
        ("independent", 1),
        ("independent", False),
        ("direction", "best"),
        ("min_auc", 0.5),
        ("max_unassigned", 1),
        ("min_per_class", 0),
    ],
)
def test_reject_label_leakage_and_missing_criteria(plan, key, value):
    plan["reference"][key] = value
    with pytest.raises(ValueError):
        register_assessment(plan)


def test_only_one_pass_per_table(plan, monkeypatch):
    import mdoctor.sampling as sampling

    visited = []
    original = sampling.read_lines

    def read(path):
        visited.append(path)
        return original(path)

    monkeypatch.setattr(sampling, "read_lines", read)
    report = assess_cv(plan, FILES)
    assert visited == FILES
    assert report["status"] == "sensitive"
    assert report["first_change"]["ref"] == "/histories/0/comparisons/0"
    assert report["first_count_change"]["trip_difference"] == -1
    for h, path in zip(report["histories"], FILES):
        assert h["sha256"] == sha256(path.read_bytes()).hexdigest()
        assert h["baseline"]["reference"]["auc"] == 1
        stride, block = h["comparisons"][-2:]
        assert stride["excluded_tail_rows"] == 1
        assert stride["baseline"]["support"]["end"] == stride["variant"]["support"]["end"] == 6
        assert block["baseline"]["support"]["last_line"] < block["variant"]["support"]["first_line"]
        assert block["variant"]["support"]["round_trips"] == 0
    selected = advise(report)["selected"]
    assert selected["ref"] == "/first_change/evidence" and selected["action"] == "review_support"
    assert "boundary" in selected["value"]
    assert advise(report, selected)["policy"] == "external"
    report["histories"][0]["parent"] = "changed"
    with pytest.raises(ValueError, match="Decision"):
        advise(report, selected)


@pytest.mark.parametrize("estimator", ["classical", "bead", "centroid", "bead_mean", "other"])
def test_scoped_reproduction(basic, estimator):
    basic["estimator"] = estimator
    if estimator == "bead":
        basic["bead_index"] = 0
    r = assess_cv(basic, FILES)
    assert r["status"] == "reproduced" and not r["reasons"]
    assert r["first_change"] is None
    assert r["plan"]["estimator"] == estimator
    assert json.loads(render_result(r, "json")) == r


def test_without_independent_evidence(plan):
    plan.pop("reference")
    result = assess_cv(plan, FILES)
    assert result["status"] == "insufficient_evidence"
    assert result["first_change"]["kind"] == "boundary"
    assert result["histories"][0]["baseline"]["reference"] is None
    with pytest.raises(ValueError, match="one table"):
        assess_cv(plan, FILES[:1])


@pytest.mark.parametrize("key,value", [("min_per_class", 3), ("max_unassigned", 0.2)])
def test_class_support_gate(basic, key, value):
    basic["reference"][key] = value
    result = assess_cv(basic, FILES)
    assert result["status"] == "insufficient_evidence"
    ref = result["histories"][0]["baseline"]["reference"]
    assert ref["auc"] == 1 and ref["meets_rank"] is None and not ref["class_support"]


def test_label_alternative_changes_direction(tmp_path, basic):
    data = [_write(tmp_path / str(i), [-v, v, -v]) for i, v in enumerate([1, 1.1])]
    alt = {"field": "alt", "provenance": "Second annotation", "independent": True}
    basic["alternative_labels"] = [alt]
    r = assess_cv(basic, data)
    assert r["status"] == "sensitive"
    assert r["first_change"]["changed"] == ["meets_rank"]
    assert r["histories"][1]["comparisons"][0]["variant"]["reference"]["auc"] == 0
    alt["field"] = "missing"
    with pytest.raises(ValueError, match="missing"):
        assess_cv(basic, data)
    alt["field"] = "label"
    with pytest.raises(ValueError, match="distinct"):
        register_assessment(basic)


def test_exact_lower_threshold(basic, tmp_path):
    basic["reference"].update(direction="lower", min_auc=9 / 11)
    tables = []
    for i, v in enumerate([1, 1.2]):
        p = tmp_path / str(i)
        rows = [(v, 0), (-v, 0), (0, 1), (-v, 0)] + [(v, 0)] * 8
        p.write_text("time q label\n" + "".join(f"{k} {x} {y}\n" for k, (x, y) in enumerate(rows)))
        tables.append(p)
    r = assess_cv(basic, tables)
    ref = r["histories"][0]["baseline"]["reference"]
    assert ref["auc"] == 2 / 11
    assert ref["directional_auc"] == 9 / 11 and ref["meets_rank"]
    assert r["status"] == "reproduced"


def test_unequal_windows_cannot_attribute_sensitivity(basic, tmp_path):
    paths = [_write(tmp_path / str(i), [-x, x, -x, x, -x]) for i, x in enumerate((1, 1.1))]
    r = assess_cv(dict(basic, blocks=2), paths)
    c = r["histories"][0]["comparisons"][0]
    assert c["changed"] == ["return_observed"] and c["trip_difference"] is None
    assert not c["equal_duration"] and r["status"] == "insufficient_evidence"
    assert r["first_change"] is None
    assert r["first_scope_change"]["ref"] == "/histories/0/comparisons/0/baseline"
    assert "unequal spans" in render_result(r, "text")


@pytest.mark.parametrize("reverse", [True, False])
def test_complete_prefix_is_suspect(basic, tmp_path, reverse):
    paths = [_write(tmp_path / "short", [-1, 1, -1]), _write(tmp_path / "long", [-1, 1, -1, 1, -1])]
    r = assess_cv(basic, paths[::-1] if reverse else paths)
    assert not r["equal_parent_durations"] and r["status"] == "insufficient_evidence"
    assert r["histories"][1]["possible_shared_prefix"] == ["test-1"]


@pytest.mark.parametrize("change", [{"blocks": 5}, {"strides": [8]}])
def test_too_short(plan, change):
    with pytest.raises(ValueError, match="rows"):
        assess_cv({**plan, **change}, FILES)


def test_copy_with_new_clock_is_not_an_independent_repeat(tmp_path, basic):
    a = _write(tmp_path / "one", [-1, 1, -1])
    b = tmp_path / "two"
    b.write_text("time q label\n10 -1.0 1\n11 1.0 0\n12 -1.0 1\n")
    with pytest.raises(ValueError, match="Duplicate coordinate"):
        assess_cv(basic, [a, b])


def test_cli_entrypoints(capsys, tmp_path):
    doc = str(EX / "assessment.json")
    assert main(["assess", "--template"]) == 0
    assert json.loads(capsys.readouterr().out) == load_json(doc)
    assert main(["assess", doc, "--register", "--format", "json"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["status"] == "registered"
    assert (
        main(
            ["assess", doc, *map(str, FILES), "--expect", record["plan_sha256"], "--format", "json"]
        )
        == 0
    )
    full = json.loads(capsys.readouterr().out)
    assert main(["assess", "--example", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == full
    full["plan"]["target"] = "<script>alert(1)</script>"
    html = render_result(full, "html")
    assert "&lt;script&gt;" in html and "<script>" not in html
    for args in (
        [],
        [doc, "--register", "extra"],
        ["--example", doc],
        [doc, "--register", "--expect", "bad"],
    ):
        with pytest.raises(SystemExit) as exc:
            main(["assess", *args])
        assert exc.value.code == 2


def test_prospective_cli(capsys, tmp_path):
    from prospective_pilot import make_pilot

    docs, _ = make_pilot()
    for name in ("plan", "votes", "results"):
        (tmp_path / name).write_text(json.dumps(docs[name]))
    cmd = ["prospective", str(tmp_path / "plan")]
    for file, status in [(None, "registered"), ("votes", "locked"), ("results", "pilot")]:
        extra = ["--results", str(tmp_path / file)] if file else []
        assert main([*cmd, *extra, "--format", "json"]) == 0
        assert json.loads(capsys.readouterr().out)["status"] == status
    assert main([*cmd, *extra, "--format", "html"]) == 0
    assert "Disputes retained 1/7" in capsys.readouterr().out


def test_arithmetic_controls():
    from assess_replay import replay

    r = replay()
    assert r["status"] == "passed"
    assert r["controls"]["periodic"]["status"] == "insufficient_evidence"
    assert r["controls"]["trapped"]["status"] == "insufficient_evidence"
