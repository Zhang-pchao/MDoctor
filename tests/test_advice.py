"""Review support, typed references and compact question handoffs."""
import json
from importlib.resources import files

import pytest
from mdoctor.advice import advise, decision_request
from mdoctor.audit import inspect_run
from mdoctor.model import SCHEMA_VERSION
from mdoctor.sampling import analyze_sampling

EXAMPLE = files("mdoctor").joinpath("example")


def sample():
    cfg = json.loads(EXAMPLE.joinpath("objective.json").read_text())
    return analyze_sampling(cfg, [EXAMPLE.joinpath("trace.dat")])


def reference(report, ref):
    obj = report
    for item in ref.split("/")[1:]:
        obj = obj[int(item)] if isinstance(obj, list) else obj[item]
    return obj


def test_all_choices_cite_actual_evidence():
    for report in (sample(), inspect_run(EXAMPLE).to_dict()):
        menu = advise(report)
        assert menu["policy"] == "rules"
        for c in menu["choices"]:
            assert c["value"] == reference(report, c["ref"])
            assert advise(report, c)["policy"] == "external"


def test_no_return_priority_and_digest_changes():
    cfg = json.loads(EXAMPLE.joinpath("objective.json").read_text())
    report = analyze_sampling(dict(cfg, min_dwell=2), [EXAMPLE.joinpath("trace.dat")])
    selected = advise(report)["selected"]
    assert selected["action"] == "review_support" and selected["value"] == 0
    for val in (False, 0.0, "0"):
        with pytest.raises(ValueError):
            advise(report, dict(selected, value=val))
    report["sources"][0]["name"] = "changed"
    with pytest.raises(ValueError):
        advise(report, selected)


@pytest.mark.parametrize(
    "patch",
    [
        {"ref": "/forged"},
        {"value": "forged"},
        {"action": "finish_check"},
        {"report_sha256": "0" * 64},
        {"command": "start"},
    ],
)
def test_no_mutated_choices(patch):
    report = sample()
    default = advise(report)["selected"]
    assert default["action"] == "audit_weights"
    with pytest.raises(ValueError, match="Decision"):
        advise(report, dict(default, **patch))


def test_boundary_after_window_exit():
    report = sample()
    report["sources"][0]["boundaries"] = [{"kind": "window_exit"}, {"kind": "clock_reset"}]
    c = advise(report)["selected"]
    assert c["action"] == "check_lineage"
    assert reference(report, c["ref"]) == "clock_reset"


@pytest.mark.parametrize("trips", [False, None, "", 0.0, -1])
def test_incorrect_evidence_type(trips):
    report = sample()
    report["sources"][0]["segments"][0]["round_trips"] = trips
    with pytest.raises(ValueError):
        advise(report)


@pytest.mark.parametrize(
    "report",
    [
        {},
        None,
        {"schema_version": "obsolete"},
        {"schema_version": SCHEMA_VERSION, "kind": "sampling", "sources": []},
        {"schema_version": SCHEMA_VERSION, "files": [{}], "status": "review"},
        {"schema_version": SCHEMA_VERSION, "sampled_peak": {}},
    ],
)
def test_malformed_report(report):
    with pytest.raises(ValueError):
        advise(report)


@pytest.mark.parametrize("n", [False, True, 0, -1, "100", None])
def test_low_evidence_is_not_clean(n):
    report = {
        "schema_version": SCHEMA_VERSION,
        "files": [{"facts": {"rows": n}, "findings": [], "complete": True}],
        "status": "no_issues_detected",
    }
    assert advise(report)["selected"]["action"] == "request_evidence"


def test_question_omits_private_context_and_rank():
    report = sample()
    request = decision_request(report, "Do the blocks support a ratio?")
    assert "selected" not in request and "objective" not in request
    assert "trace.dat" not in json.dumps(request)
    for choice in request["choices"]:
        assert choice["action"] in request["checks"]
        assert advise(report, choice)["selected"] == choice


@pytest.mark.parametrize("goal", ["", " \t", "a\nb", "x" * 1025, None])
def test_goal_is_one_bounded_question(goal):
    with pytest.raises(ValueError):
        decision_request(sample(), goal)
