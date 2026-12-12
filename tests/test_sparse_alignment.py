"""Sparse structural labels stay separate from the full coordinate observation grid."""
import json
from hashlib import sha256

import pytest
from mdoctor import assess_cv
from mdoctor.assessment_plan import register_assessment
from mdoctor.cli import main
from mdoctor.summary import render_result


@pytest.fixture
def plan():
    return {
        "version": 1,
        "target": "Check sparse observations",
        "coordinate": "q",
        "time_unit": "ps",
        "value_unit": "nm",
        "estimator": "classical",
        "interval": 0.005,
        "period": None,
        "states": {"A": [-2, 0], "B": [0, 2]},
        "parents": ["p"],
        "development_parents": [],
        "label_time_unit": "step",
        "label_grid": dict(stride=2, phase=1, scale=0.0005, provenance="Saved integrator step"),
        "reference": dict(
            field="label",
            provenance="Test structural assignments",
            independent=True,
            direction="higher",
            min_auc=0.95,
            min_per_class=1,
            max_unassigned=0.3,
        ),
    }


def files(tmp_path):
    cv, labels = tmp_path / "COLVAR", tmp_path / "classes"
    # Coordinate rows 1, 3, 5 are positive, negative and positive respectively.
    cv.write_text(
        "#! FIELDS time q\n#! SET time_unit ps\n"
        "0 -1\n0.005 1\n0.010 -1\n0.015 -1\n0.020 1\n0.025 1\n0.030 -1\n"
    )
    labels.write_text(
        "#! FIELDS Step label alt\n#! SET time_unit step\n10 1 0\n# gap\n30 0 1\n50 2 2\n"
    )
    return cv, labels


def test_sparse_full_returns_class_denominator_and_phase(plan, tmp_path):
    cv, labels = files(tmp_path)
    plan.update(
        alternative_labels=[dict(field="alt", provenance="Another test", independent=True)],
        strides=[2],
        phase_mode="all",
        blocks=2,
    )
    r = assess_cv(plan, [cv], labels=[labels])
    assert r["status"] == "insufficient_evidence"
    h = r["histories"][0]
    source = h["label_source"]
    assert source["grid"] == plan["label_grid"]
    assert source["sha256"] == sha256(labels.read_bytes()).hexdigest()
    assert source["first_line"] == 3 and source["last_line"] == 6
    assert source["matched_rows"] == source["rows"] == 3
    assert source["omitted_coordinate_rows"] == 4
    assert source["omitted_label_rows"] == 0
    b = h["baseline"]
    assert b["rows"] == 7 and b["support"]["round_trips"] == 2
    ref = b["reference"]
    assert ref["auc"] == 1 and ref["unassigned_fraction"] == 1 / 3
    assert ref["class_support"] is False and ref["meets_rank"] is None
    assert ref["counts"] == {"0": 1, "1": 1, "2": 1}
    even, odd, block, alt = (p["variant"]["reference"] for p in h["comparisons"])
    assert even["matched_rows"] == 0 and even["unassigned_fraction"] is None
    assert even["directional_auc"] is None and even["class_support"] is False
    assert "No external labels" in even["reason"]
    assert odd["matched_rows"] == 3 and odd["omitted_coordinate_rows"] == 0
    assert block["matched_rows"] == 2 and alt["auc"] == 0
    assert render_result(r, "html")


def test_sparse_xvg_physical_units_and_binding(plan, tmp_path, capsys):
    _, labels = files(tmp_path)
    plan["label_time_unit"] = "fs"
    plan["label_grid"]["scale"] = 0.001
    plan["label_grid"]["phase"] = 0
    plan["label_grid"]["stride"] = 1
    plan["interval"] = 0.1
    # 700 * 0.001 rounds to 0.7000000000000001 in binary floating point.
    q = tmp_path / "test.xvg"
    q.write_text('@ xaxis label "Time (ps)"\n@ yaxis label "q (nm)"\n0.5 -1\n0.6 1\n0.7 -1\n')
    labels.write_text("time label\n500 0\n600 1\n700 0\n")
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan))
    digest = register_assessment(plan)["plan_sha256"]
    assert (
        main(
            [
                "assess",
                str(p),
                str(q),
                "--labels",
                str(labels),
                "--format",
                "json",
                "--expect",
                digest,
            ]
        )
        == 0
    )
    h = json.loads(capsys.readouterr().out)["histories"][0]
    assert h["label_source"]["matched_rows"] == 3
    assert h["baseline"]["reference"]["directional_auc"] == 1
    plan["label_grid"]["provenance"] = "Changed"
    with pytest.raises(ValueError, match="registered"):
        assess_cv(plan, [q], labels=[labels], expected_sha256=digest)


@pytest.mark.parametrize(
    "before,after,reason",
    [
        ("10 1 0", "20 1 0", "mismatch"),
        ("30 0 1", "10 0 1", "reset"),
        ("50 2 2", "", "Missing external"),
        ("50 2 2", "50 2 2\n70 1 0", "Extra external"),
        ("50 2 2", "50.0000001 2 2", "integer step"),
        ("30 0 1", "30 3 1", "reference column"),
        ("Step", "time", "unit"),
        ("time_unit step", "time_unit fs", "metadata"),
    ],
)
def test_sparse_reject_changed_table(plan, tmp_path, before, after, reason):
    cv, labels = files(tmp_path)
    labels.write_text(labels.read_text().replace(before, after))
    with pytest.raises(ValueError, match=reason):
        assess_cv(plan, [cv], labels=[labels])


def test_uniform_label_shift_and_conflicting_clock(plan, tmp_path):
    cv, labels = files(tmp_path)
    labels.write_text("Step label\n0 1\n20 0\n40 2\n")
    with pytest.raises(ValueError, match="mismatch"):
        assess_cv(plan, [cv], labels=[labels])
    plan["label_grid"]["phase"] = 0
    with pytest.raises(ValueError, match="Missing external"):
        assess_cv(plan, [cv], labels=[labels])
    cv.write_text(cv.read_text().replace("time q", "Step q"))
    with pytest.raises(ValueError, match="unit"):
        assess_cv(plan, [cv], labels=[labels])


@pytest.mark.parametrize(
    "patch",
    [
        {"phase": 2},
        {"phase": -1},
        {"phase": False},
        {"stride": 0},
        {"stride": 1.5},
        {"stride": True},
        {"scale": 0},
        {"scale": -1},
        {"scale": float("inf")},
        {"scale": False},
        {"provenance": " "},
        {"offset": 1},
    ],
)
def test_strict_grid_schema(plan, patch):
    plan["label_grid"].update(patch)
    with pytest.raises(ValueError):
        register_assessment(plan)


@pytest.mark.parametrize("unit", ["ps", "fs", "unknown", "units", "s", None])
def test_missing_or_inconsistent_conversion(plan, unit):
    if unit is None:
        del plan["label_time_unit"]
    else:
        plan["label_time_unit"] = unit
    with pytest.raises(ValueError):
        register_assessment(plan)


def test_step_axis_both_directions(plan, tmp_path):
    cv, labels = files(tmp_path)
    cv.write_text("step q\n0 0\n10 1\n20 1\n30 -1\n40 -1\n50 1\n")
    plan.update(time_unit="step", interval=10)
    with pytest.raises(ValueError, match="scale 1"):
        assess_cv(plan, [cv], labels=[labels])
    plan["label_grid"]["scale"] = 1
    assert (
        assess_cv(plan, [cv], labels=[labels])["histories"][0]["baseline"]["reference"]["auc"] == 1
    )
    labels.write_text("time label\n0.005 1\n0.015 0\n0.025 2\n")
    plan["label_time_unit"] = "ps"
    plan["label_grid"]["scale"] = 2000
    assert (
        assess_cv(plan, [cv], labels=[labels])["histories"][0]["baseline"]["reference"]["auc"] == 1
    )


def test_no_pooled_sparse_rank(plan, tmp_path):
    cv, labels = files(tmp_path)
    labels.write_text("Step label\n10 0\n30 0\n50 0\n")
    other, classes = tmp_path / "q2", tmp_path / "labels2"
    other.write_text(cv.read_text().replace("-1", "-0.1"))
    classes.write_text("Step label\n10 1\n30 1\n50 1\n")
    plan["parents"] = ["one", "two"]
    r = assess_cv(plan, [cv, other], labels=[labels, classes])
    assert r["status"] == "insufficient_evidence"
    for h in r["histories"]:
        assert h["baseline"]["reference"]["directional_auc"] is None
