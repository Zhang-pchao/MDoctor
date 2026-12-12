"""Evidence, path scope and goal binding for the combined offline review."""

import json
from copy import deepcopy

import pytest
from mdoctor.review import review_request, review_run

SUPPORT = {
    "version": 1,
    "coordinate": "q",
    "time_unit": "ps",
    "interval": 1,
    "states": {"A": [0, 1], "B": [1, 2]},
}
SAMPLE = {"objective": SUPPORT, "tables": ["COLVAR"]}
EVENTS = {"trace": "peaks.dat", "field": "force", "threshold": 3, "stride": 2}
QUESTION = "Is there a round trip?"


@pytest.fixture
def run(tmp_path):
    (tmp_path / "COLVAR").write_text(
        "#! FIELDS time q\n" + "".join(f"{i} {i%2}\n" for i in range(8))
    )
    (tmp_path / "peaks.dat").write_text("step force\n0 1\n1 9\n2 2\n")
    return tmp_path


def test_clean_files_are_scoped_to_file_checks(run):
    review = review_run(run)
    assert review["kind"] == "review" and review["policy"] == "rules"
    assert set(review["evidence"]) == {"files"}
    assert review["evidence"]["files"]["status"] == "no_issues_detected"
    assert review["selected"]["action"] == "finish_check"
    assert review["next_check"]
    asked = review_run(run, goal="File integrity?")
    assert asked["policy"] == "checklist"
    assert all(c["action"] != "finish_check" for c in asked["choices"])


def test_combined_review_preserves_sources_and_cites_exact_values(run):
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    review = review_run(run, **SAMPLE, **EVENTS)
    assert before == {p.name: p.read_bytes() for p in run.iterdir()}
    evidence = review["evidence"]
    assert evidence["sampling"]["round_trips"] == 3
    assert evidence["events"]["peak"]["value"] == 9
    assert evidence["events"]["sampled_peak"]["value"] == 2
    assert review["selected"] in review["choices"]
    for c in review["choices"]:
        assert set(c) == {"review_sha256", "action", "ref", "value"}
        assert c["review_sha256"] == review["review_sha256"]
        assert c["action"] != "finish_check"
        value = review
        for token in c["ref"].split("/")[1:]:
            value = value[int(token)] if isinstance(value, list) else value[token]
        assert json.dumps(value) == json.dumps(c["value"])
    assert str(run) not in json.dumps(review, allow_nan=False)


def test_replicates_require_separate_independence_declaration(run):
    other = run / "second.dat"
    other.write_text("#! FIELDS time q\n" + "".join(f"{i} {1-i%2}\n" for i in range(8)))
    target = dict(
        SUPPORT,
        observable="delta_f",
        target_ensemble="NVT",
        sources=[{"run": "first"}, {"run": "second"}],
        weights=dict(
            method="unbiased",
            temperature_K=300,
            target_restraints="none",
            terms_complete=True,
            transient_excluded=True,
            blocks=2,
        ),
    )
    args = {"objective": target, "tables": ["COLVAR", "second.dat"]}
    implicit = review_run(run, **args)["evidence"]["replicates"]
    explicit = review_run(run, **args, independent=True)["evidence"]["replicates"]
    assert implicit["status"] == "withheld"
    assert explicit["median_kj_mol"] == 0
    assert explicit["median_interval"] is None


@pytest.mark.parametrize(
    "goal,action", [(QUESTION, "review_support"), ("输出间隔会漏掉尖峰吗？", "check_cadence")]
)
def test_goal_changes_the_check_for_same_evidence(run, goal, action):
    r = review_run(run, goal=goal, **SAMPLE, **EVENTS)
    assert r["policy"] == "checklist"
    assert r["selected"]["action"] == action


def test_external_choice_round_trip_and_limited_request(run):
    args = {"goal": QUESTION, **SAMPLE, **EVENTS}
    request = review_request(review_run(run, **args))
    assert {"selected", "evidence", "policy"}.isdisjoint(request)
    decision = json.loads(json.dumps(request["choices"][0]))
    accepted = review_run(run, **args, decision=decision)
    assert accepted["policy"] == "external" and accepted["selected"] == decision


def test_stale_question_or_changed_unselected_record_rejected(run):
    choice = review_run(run, goal=QUESTION, **SAMPLE, **EVENTS)["selected"]
    with pytest.raises(ValueError):
        review_run(run, **SAMPLE, **EVENTS, decision=choice)
    with pytest.raises(ValueError):
        review_run(run, goal="Any round trip?", **SAMPLE, **EVENTS, decision=choice)
    with (run / "peaks.dat").open("a") as trace:
        trace.write("3 0\n")
    with pytest.raises(ValueError):
        review_run(run, goal=QUESTION, **SAMPLE, **EVENTS, decision=choice)


@pytest.mark.parametrize(
    "patch",
    [
        {"extra": True},
        {"review_sha256": "0" * 64},
        {"action": "finish_check"},
        {"ref": "/unlisted"},
        {"value": 3.0},
    ],
)
def test_modified_external_choice_is_rejected(run, patch):
    args = {"goal": QUESTION, **SAMPLE}
    choice = deepcopy(review_run(run, **args)["selected"])
    assert choice["value"] == 3 and isinstance(choice["value"], int)
    choice.update(patch)
    with pytest.raises(ValueError):
        review_run(run, **args, decision=choice)


@pytest.mark.parametrize("goal", ["  ", "one\ntwo", "x" * 1025, 42])
def test_invalid_question(run, goal):
    with pytest.raises(ValueError):
        review_run(run, goal=goal)


@pytest.mark.parametrize(
    "options",
    [
        {"objective": SUPPORT},
        {"tables": ["COLVAR"]},
        {"objective": SUPPORT, "tables": ["COLVAR", "COLVAR"]},
        {"objective": SUPPORT, "tables": ["nested/COLVAR"]},
        {**EVENTS, "trace": "../peaks.dat"},
        {"trace": "peaks.dat", "field": "force"},
        {"threshold": 0},
    ],
)
def test_invalid_source_scope_and_incomplete_requests(run, options):
    with pytest.raises(ValueError):
        review_run(run, **options)


def test_selected_source_must_be_stable_between_passes(run, monkeypatch):
    from mdoctor import review

    original = review.analyze_sampling

    def changed(spec, paths):
        with (run / "COLVAR").open("a") as table:
            table.write("8 0\n")
        return original(spec, paths)

    monkeypatch.setattr(review, "analyze_sampling", changed)
    with pytest.raises(ValueError):
        review_run(run, **SAMPLE)
