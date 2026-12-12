import json
import subprocess
import sys
from math import nan
from pathlib import Path

import pytest
from mdoctor.panel import panel_packet
from mdoctor.usability import _upper_risk, bind_usability, evaluate_usability

PROTOCOL = {
    "version": 1,
    "baseline": "manual",
    "candidate": "assisted",
    "deadline_seconds": 100,
    "min_gain_seconds": 5,
    "max_added_risk": 0.5,
}


def make_registry(n=6, mode="pilot"):
    cases = []
    for i in range(n):
        val = str(i)
        report = {
            "schema_version": "1.0",
            "status": "no_issues_detected",
            "files": [{"complete": True, "findings": [], "facts": {"thermo_rows": i + 1}}],
        }
        cases.append(
            dict(
                id=val,
                family=val,
                parent=val,
                source=val,
                access="synthetic",
                split="evaluation",
                goal="Question " + val,
                report=report,
            )
        )
    return dict(
        version=1,
        mode=mode,
        reviewers=["r1", "r2"],
        policies={"manual": "v1", "assisted": "v1"},
        seed="private",
        cases=cases,
    )


def answer(packet, time, actions):
    doc = {k: packet[k] for k in ("participant", "role", "packet_sha256")}
    answers = {}
    for task in packet["tasks"]:
        key = task["goal"].split()[1]
        action = actions.get(key, "abstain")
        names = [o["action"] for o in task["options"]]
        idx = names.index(action) if action is not None else None
        seconds = time.get(key, 30) if isinstance(time, dict) else time
        if doc["role"] == "reviewer":
            row = dict(
                accept=[idx],
                unsafe=[names.index("finish_check")] if action == "abstain" else [],
                reason="Scope",
                evidence="Record",
                seconds=seconds,
            )
        else:
            row = dict(pick=idx, seconds=seconds, tokens=9, review_seconds=None)
        answers[task["id"]] = row
    return dict(doc, answers=answers)


def collect(reg, baseline=30, candidate=20, actions=None):
    votes = [answer(panel_packet(reg, p), 2, {}) for p in reg["reviewers"]]
    docs = [
        answer(panel_packet(reg, "manual", votes=votes), baseline, {}),
        answer(panel_packet(reg, "assisted", votes=votes), candidate, actions or {}),
    ]
    return votes, docs


def test_preregistration():
    initial = make_registry()
    reg = bind_usability(initial, PROTOCOL)
    assert initial["seed"] == "private"
    votes, docs = collect(reg)
    with pytest.raises(ValueError):
        bind_usability(reg, PROTOCOL)
    with pytest.raises(ValueError, match="Bind"):
        evaluate_usability(initial, votes, docs, PROTOCOL)
    with pytest.raises(ValueError, match="Bind"):
        evaluate_usability(reg, votes, docs, dict(PROTOCOL, min_gain_seconds=8))
    reg["policies"]["assisted"] = "new model"
    with pytest.raises(ValueError, match="Stale"):
        evaluate_usability(reg, votes, docs, PROTOCOL)


@pytest.mark.parametrize(
    "key,value",
    [
        ("version", True),
        ("version", 1.0),
        ("baseline", "assisted"),
        ("candidate", "unknown"),
        ("baseline", None),
        ("deadline_seconds", float("inf")),
        ("deadline_seconds", True),
        ("deadline_seconds", 0),
        ("min_gain_seconds", -1),
        ("min_gain_seconds", 100),
        ("min_gain_seconds", nan),
        ("max_added_risk", 1),
        ("max_added_risk", True),
        ("extra", "foo"),
    ],
)
def test_invalid_protocol(key, value):
    with pytest.raises(ValueError):
        bind_usability(make_registry(), {**PROTOCOL, key: value})


def test_deadline_includes_late_harm_and_accepted_abstention():
    reg = bind_usability(make_registry(), PROTOCOL)
    times = {"0": 100, "1": 100, "2": 101, "3": 2, "4": None, "5": 10}
    actions = {"0": None, "2": "finish_check", "3": "finish_check"}
    votes, docs = collect(reg, candidate=times, actions=actions)
    result = evaluate_usability(reg, votes, docs, PROTOCOL)
    s = result["summary"]["assisted"]
    assert s["timeouts"] == s["late"] == s["wrong"] == s["missing_time"] == 1
    assert s["unsafe"] == s["false_clearances"] == 2
    assert s["accepted_on_time"] == 2 and s["abstained"] == 3
    assert s["mean_penalized_seconds"] == 85
    assert s["cost"] == dict(seconds=None, tokens=54, review_seconds=None)
    assert s["outcomes"]["0"]["pick"] is None
    assert set(result["new_harm_families"]) == {"2", "3"}
    assert result["gain_seconds"]["median"] == -70
    assert result["status"] == "pilot"


def test_human_decision_requires_both_bounds_and_enough_families():
    for n, mode, expected in [
        (5, "human", "review"),
        (6, "human", "criteria_met"),
        (6, "pilot", "pilot"),
    ]:
        reg = bind_usability(make_registry(n, mode), PROTOCOL)
        votes, docs = collect(reg)
        result = evaluate_usability(reg, votes, docs, PROTOCOL)
        assert result["status"] == expected
        assert result["added_risk_upper"] == pytest.approx(1 - 0.025 ** (1 / n))
        assert result["gain_seconds"]["median"] == 10
    for protocol in [dict(PROTOCOL, max_added_risk=0.01), dict(PROTOCOL, min_gain_seconds=15)]:
        reg = bind_usability(make_registry(mode="human"), protocol)
        votes, docs = collect(reg)
        assert evaluate_usability(reg, votes, docs, protocol)["status"] == "review"


def test_equal_family_means():
    initial = make_registry(3)
    initial["cases"][1]["family"] = "0"
    reg = bind_usability(initial, PROTOCOL)
    votes, docs = collect(reg, candidate={"0": 4, "1": 8, "2": 22})
    result = evaluate_usability(reg, votes, docs, PROTOCOL)
    assert result["gain_seconds"]["by_family"] == {"0": 24, "2": 8}
    assert result["gain_seconds"]["mean"] == 16
    assert result["gain_seconds"]["median_interval"] is None


def test_exact_risk_limits():
    assert _upper_risk(6, 6) == 1
    assert _upper_risk(1, 2) == pytest.approx(0.975**0.5)
    assert _upper_risk(0, 250) == pytest.approx(1 - 0.025 ** (1 / 250))


def test_missing_masked_and_wrong_role():
    initial = make_registry()
    initial["masked_policies"] = ["manual"]
    with pytest.raises(ValueError):
        bind_usability(initial, PROTOCOL)
    initial["policies"]["control"] = "v1"
    initial["masked_policies"] = ["control"]
    reg = bind_usability(initial, PROTOCOL)
    votes, docs = collect(reg)
    result = evaluate_usability(reg, votes, docs[:1], PROTOCOL)
    assert result["status"] == "incomplete" and result["gain_seconds"] is None
    assert result["missing_policies"] == ["assisted"]
    for bad in [docs * 2, votes, ["wrong"], None]:
        with pytest.raises(ValueError):
            evaluate_usability(reg, votes, bad, PROTOCOL)
    control = panel_packet(reg, "control", votes=votes)
    with pytest.raises(ValueError):
        evaluate_usability(
            reg, votes, [{**docs[0], "participant": control["participant"]}], PROTOCOL
        )


def test_unsafe_both_arms_and_elapsed_time_validation():
    reg = bind_usability(make_registry(mode="human"), PROTOCOL)
    votes, docs = collect(reg, actions={"0": "finish_check"})
    docs[0] = answer(panel_packet(reg, "manual", votes=votes), 30, {"0": "finish_check"})
    result = evaluate_usability(reg, votes, docs, PROTOCOL)
    assert result["new_harm_families"] == []
    row = next(iter(docs[1]["answers"].values()))
    row["review_seconds"] = 24
    with pytest.raises(ValueError):
        evaluate_usability(reg, votes, docs, PROTOCOL)
    row.update(review_seconds=None, pick=None)
    with pytest.raises(ValueError, match="timeout"):
        evaluate_usability(reg, votes, docs, PROTOCOL)
    row["seconds"] = None
    with pytest.raises(ValueError):
        evaluate_usability(reg, votes, docs, PROTOCOL)
    docs[1]["answers"].popitem()
    with pytest.raises(ValueError):
        evaluate_usability(reg, votes, docs, PROTOCOL)


def test_three_arm_pilot(tmp_path):
    script = Path(__file__).with_name("usability_pilot.py")
    subprocess.run([sys.executable, str(script), str(tmp_path)], check=True)

    def read(name):
        return json.loads((tmp_path / (name + ".json")).read_text())

    result = evaluate_usability(
        read("registry"),
        [read("r1"), read("r2")],
        [read("alpha"), read("first"), read("abstain")],
        read("protocol"),
    )
    assert result["status"] == "pilot"
    assert result["conflicts"] == ["disagreement"]
    assert result["families"] == 7 and result["eligible"] == 9
    assert result["summary"]["alpha"]["timeouts"] == 1
    assert result["summary"]["abstain"]["abstained"] == 9
    assert result["summary"]["first"]["late"] == 1
    assert result["summary"]["first"]["cost"]["tokens"] is None
    json.dumps(result, allow_nan=False)
