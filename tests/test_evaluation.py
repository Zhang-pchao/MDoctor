from copy import deepcopy

import pytest
from mdoctor.benchmark import _packet
from mdoctor.evaluation import evaluate_trial, export_trial


def study():
    raw = _packet([])
    return {
        "version": 1,
        "cases": [
            {
                "id": str(i),
                "family": "same",
                "goal": "Check my table" if i else "Predict the rate",
                "report": raw,
                "expected": "finish_check" if i else None,
                "rationale": "hidden key",
            }
            for i in range(2)
        ],
    }


def reply():
    return dict(
        packet_sha256=export_trial(study())["packet_sha256"],
        answers={"0": None, "1": 0},
        cost=dict(wall_seconds=2.5, tokens=None, review_seconds=None),
    )


def test_private_fields_and_false_clearance():
    export = export_trial(study())
    assert "hidden key" not in str(export) and "expected" not in str(export)
    r = evaluate_trial(study(), reply())
    assert r["families"] == 1 and r["cases"] == 2
    assert r["summary"]["rules"]["false_clearances"] == 1
    assert r["summary"]["external"]["matches"] == 2
    assert r["summary"]["external"]["correct_abstentions"] == 1
    assert r["cost"]["tokens"] is None


@pytest.mark.parametrize("changed", ["reverse", "masked"])
def test_layouts_are_bound(changed):
    with pytest.raises(ValueError):
        evaluate_trial(study(), reply(), **{changed: True})


@pytest.mark.parametrize("bad", [True, False, -1, 1, "0", [], {}, 0.0])
def test_exact_indices(bad):
    r = reply()
    r["answers"]["0"] = bad
    with pytest.raises(ValueError):
        evaluate_trial(study(), r)


@pytest.mark.parametrize(
    "k,v",
    [("tokens", 1.5), ("tokens", False), ("review_seconds", -1), ("wall_seconds", float("inf"))],
)
def test_costs(k, v):
    r = reply()
    r["cost"][k] = v
    with pytest.raises(ValueError):
        evaluate_trial(study(), r)


def test_tampered_study():
    s = study()
    s["cases"][0]["rationale"] = "updated"
    with pytest.raises(ValueError):
        evaluate_trial(s, reply())
    s["cases"].append(deepcopy(s["cases"][0]))
    with pytest.raises(ValueError):
        export_trial(s)


def test_answer_existence_and_abstentions():
    s = study()
    s["cases"][0]["expected"] = "check_lineage"
    with pytest.raises(ValueError):
        export_trial(s)
    r = reply()
    del r["answers"]["0"]
    with pytest.raises(ValueError):
        evaluate_trial(study(), r)
