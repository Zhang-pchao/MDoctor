"""One-to-one CV and label alignment with explicit clocks and units."""
import json
from hashlib import sha256

import pytest
from mdoctor.alignment import aligned_points
from mdoctor.cli import main

XVG = '@ xaxis label "Time (ps)"\n@ yaxis label "q (nm)"\n0 -1\n# gap in lines\n1 1\n2 -1\n'
LABELS = "#! FIELDS time label alt\n0 0 1\n1 1 0\n# comment\n2 2 2\n"


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def plan():
    return {
        "version": 1,
        "target": "Synthetic saved states",
        "coordinate": "q",
        "time_unit": "ps",
        "value_unit": "nm",
        "estimator": "classical",
        "interval": 1,
        "period": None,
        "states": {"A": [-2, 0], "B": [0, 2]},
        "parents": ["test"],
        "development_parents": [],
        "label_time_unit": "ps",
        "reference": {
            "field": "label",
            "provenance": "synthetic",
            "independent": True,
            "direction": "higher",
            "min_auc": 0.9,
            "min_per_class": 1,
            "max_unassigned": 0.5,
        },
        "alternative_labels": [{"field": "alt", "provenance": "reversed", "independent": True}],
    }


def read(plan, path, labels=None):
    rows, info, flags = aligned_points(plan, path, labels)
    return list(rows), info, flags


def test_external_xvg_cli(tmp_path, plan, capsys):
    args = [write(tmp_path, "plan.json", json.dumps(plan)), write(tmp_path, "trace.xvg", XVG)]
    labels = write(tmp_path, "labels.dat", LABELS)
    assert main(["assess", *map(str, args), "--labels", str(labels), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    (history,) = report["histories"]
    assert history["sha256"] == sha256(XVG.encode()).hexdigest()
    assert history["label_source"] == {
        "name": "labels.dat",
        "sha256": sha256(LABELS.encode()).hexdigest(),
        "clock": "time",
        "time_unit": "ps",
        "fields": ["label", "alt"],
        "first_line": 2,
        "last_line": 5,
        "rows": 3,
        "bytes_read": len(LABELS),
    }
    baseline = history["baseline"]
    assert (baseline["support"]["first_line"], baseline["support"]["last_line"]) == (3, 6)
    assert baseline["reference"]["auc"] == 1
    assert history["comparisons"][0]["variant"]["reference"]["auc"] == 0


def test_colvar_with_separate_labels(tmp_path, plan):
    path = write(tmp_path, "COLVAR", "#! FIELDS time q opes.bias\n0 -1 4\n1 1 4\n2 -1 1\n")
    labels = write(tmp_path, "ref", "#! SET time_unit ps\n" + LABELS)
    rows, info, flags = read(plan, path, labels)
    assert "bias_columns" in flags
    assert rows[1] == (3, 1, 1, {"label": 1, "alt": 0})
    assert info["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert info["label_source"]["first_line"] == 3


def test_xvg_no_reference(tmp_path, plan):
    for key in ["reference", "alternative_labels", "label_time_unit"]:
        del plan[key]
    rows, info, flags = read(plan, write(tmp_path, "trace.XVG", XVG))
    assert rows == [(3, 0, -1, {}), (5, 1, 1, {}), (6, 2, -1, {})]
    assert not flags and info["value_unit"] == "nm" and "label_source" not in info


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (LABELS.replace("1 1 0", "1.00000001 1 0"), "mismatch"),
        (LABELS.replace("1 1 0", "0 1 0"), "reset"),
        (LABELS.replace("time", "Step"), "clock types"),
        (LABELS.replace("2 2 2", ""), "Missing external"),
        (LABELS + "3 1 1\n", "Extra external"),
        (LABELS.replace("label alt", "label label"), "ambiguous"),
        (LABELS.replace("1 1 0", "1 0 3"), "alt"),
        (LABELS.replace("1 1 0", "1 3 0"), "label"),
        (LABELS.replace("alt", "q2"), "alt"),
        (LABELS.replace("1 1 0", "#! FIELDS time label alt\n1 1 0"), "Repeated"),
        ("#! SET time_unit fs\n" + LABELS, "time_unit"),
    ],
)
def test_reject_misaligned_labels(tmp_path, plan, data, reason):
    with pytest.raises(ValueError, match=reason):
        read(plan, write(tmp_path, "q.xvg", XVG), write(tmp_path, "label", data))


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"coordinate": "Q"}, "coordinate"),
        ({"value_unit": "pm"}, "value_unit"),
        ({"time_unit": "fs", "label_time_unit": "fs"}, "time_unit"),
        ({"interval": 0.5}, "interval"),
        ({"label_time_unit": "fs"}, "label_time_unit"),
        ({"period": 1e-16}, "precision"),
    ],
)
def test_reject_bad_units_or_grid(tmp_path, plan, patch, reason):
    with pytest.raises(ValueError, match=reason):
        read({**plan, **patch}, write(tmp_path, "q.xvg", XVG), write(tmp_path, "label", LABELS))


def test_ambiguous_or_missing_label_source(tmp_path, plan):
    cv = write(tmp_path, "q", "time q alt\n0 -1 1\n1 1 0\n2 -1 2\n")
    labels = write(tmp_path, "label", LABELS)
    with pytest.raises(ValueError, match="Ambiguous labels"):
        read(plan, cv, labels)
    with pytest.raises(ValueError, match="--labels"):
        read(plan, cv)
    del plan["label_time_unit"]
    with pytest.raises(ValueError, match="--labels"):
        read(plan, write(tmp_path, "q.xvg", XVG))
    with pytest.raises(ValueError, match="label_time_unit"):
        read(plan, cv, labels)


def test_reject_mutated_labels_during_read(tmp_path, plan):
    labels = write(tmp_path, "label", LABELS)
    rows, _, _ = aligned_points(plan, write(tmp_path, "q.xvg", XVG), labels)
    next(rows)
    with labels.open("a") as stream:
        stream.write("# source grew\n")
    with pytest.raises(ValueError, match="unstable"):
        list(rows)


def test_external_file_must_be_distinct(tmp_path, plan):
    source = write(tmp_path, "q", "time q label alt\n0 -1 0 1\n1 1 1 0\n2 -1 2 2\n")
    alias = tmp_path / "alias"
    alias.hardlink_to(source)
    for path in (source, alias):
        with pytest.raises(ValueError, match="distinct"):
            read(plan, source, path)


def test_xvg_limits_and_monotonicity(tmp_path, plan, monkeypatch):
    import mdoctor.xvg as xvg

    labels = write(tmp_path, "label", LABELS)
    for data, reason in [
        ("0 2\n", "two XVG"),
        ("0 2\n0 3\n", "strictly increase"),
        ("0 2\n1e100 3\n", "out-of-range"),
    ]:
        with pytest.raises(ValueError, match=reason):
            read(plan, write(tmp_path, "q.xvg", XVG.split("0 -1")[0] + data), labels)
    assert xvg._MAX_ROWS == 500_000
    monkeypatch.setattr(xvg, "_MAX_ROWS", 2)
    with pytest.raises(ValueError, match="row limit"):
        read(plan, write(tmp_path, "q.xvg", XVG), labels)


def test_inline_table_unit_and_clock(tmp_path, plan):
    from mdoctor import assess_cv

    del plan["label_time_unit"]
    body = "time q label alt\n0 -1 0 1\n1 1 1 0\n2 -1 2 2\n"
    path = write(tmp_path, "q", "#! SET time_unit ps\n" + body)
    (history,) = assess_cv(plan, [path])["histories"]
    assert (history["clock"], history["declared_time_unit"]) == ("time", "ps")
    assert "label_source" not in history
    with pytest.raises(ValueError, match="time_unit"):
        assess_cv(plan, [write(tmp_path, "other", "#! SET time_unit fs\n" + body)])


@pytest.mark.parametrize("unit", ["fs", "ms"])
def test_inconsistent_units_across_snapshot_sources(tmp_path, plan, unit):
    labels = write(tmp_path, "labels", LABELS)
    cv = write(tmp_path, "q", f"#! SET time_unit {unit}\ntime q\n0 0\n1 1\n2 0\n")
    with pytest.raises(ValueError, match="time_unit"):
        read(plan, cv, labels)


def test_step_pair_cannot_silently_claim_physical_time(tmp_path, plan):
    from mdoctor import assess_cv, track

    cv = write(tmp_path, "q", "# TimeStep q\n0 -1\n1 1\n2 -1\n")
    labels = write(tmp_path, "labels", LABELS.replace("time", "Step"))
    with pytest.raises(ValueError, match="step units"):
        assess_cv(plan, [cv], labels=[labels])
    step_plan = dict(plan, time_unit="steps", label_time_unit="steps")
    report = assess_cv(step_plan, [cv], labels=[labels])
    assert report["histories"][0]["clock"] == "step"
    for key in ("label_time_unit", "reference", "alternative_labels"):
        del plan[key]
    with pytest.raises(ValueError, match="step units"):
        track(plan, cv, rows=3)
    assert track({**plan, "time_unit": "step"}, cv, rows=3)["assessment"]
