"""Protocol validation and hand-computed parent-level comparison examples."""

import json
from copy import deepcopy
from importlib.resources import files

import pytest
from mdoctor.experiment import compare_experiment, plan_experiment


def _fixture(name):
    return json.loads(files("mdoctor").joinpath("example", name).read_text(encoding="utf-8"))


@pytest.fixture
def spec():
    return _fixture("experiment.json")


def _results(spec, gains):
    """Make matched synthetic rows from independent per-pair gains."""
    plan = plan_experiment(spec)
    values = [x for gain in gains for x in (0, gain)]
    return [
        {**run, "plan_sha256": plan["plan_sha256"], "value": x}
        for run, x in zip(plan["runs"], values, strict=True)
    ]


def test_packaged_example_and_order_invariance(spec):
    results = _fixture("paired.json")
    original = deepcopy((spec, results))
    plan = plan_experiment(spec)
    assert plan["status"] == "planned"
    assert not plan["execution_authorized"]
    assert plan["changed_factor"] == "pace_steps"
    assert len(plan["runs"]) == 12
    assert plan["total_steps"] == 12000
    compared = compare_experiment(spec, results)
    assert compared == compare_experiment(dict(reversed(spec.items())), results[::-1])
    assert (spec, results) == original
    assert compared["status"] == "improved"
    assert compared["median_gain"] == 3
    assert compared["median_interval"] == {"lower": 2, "upper": 4, "coverage": 62 / 64}
    assert compared["pair_count"] == compared["parent_count"] == 6
    json.dumps(compared, allow_nan=False)


def test_many_seeds_cannot_replace_independent_parents(spec):
    spec["parents"] = [{"id": "a", "seeds": [1, 2, 3, 4, 5]}, {"id": "b", "seeds": [6]}]
    compared = compare_experiment(spec, _results(spec, [6, 7, 8, 9, 10, -8]))
    assert compared["parent_mean_gains"] == {"a": 8.0, "b": -8.0}
    assert compared["median_gain"] == 0
    assert compared["pair_count"] == 6
    assert compared["parent_count"] == 2
    assert compared["median_interval"] is None
    assert compared["status"] == "unresolved"


def test_sign_interval_uses_exact_rank(spec):
    spec["parents"] = [{"id": str(n), "seeds": [n]} for n in range(1, 10)]
    spec["max_total_steps"] = 18000
    result = compare_experiment(spec, _results(spec, range(9)))
    # Two binomial tails of (1 + 9) / 512 each. The interval touches the threshold.
    assert result["median_interval"] == {"lower": 1, "upper": 7, "coverage": 492 / 512}
    assert result["status"] == "unresolved"


@pytest.mark.parametrize(
    "change,status",
    [(-3, "improved"), (-1, "unresolved"), (-0.5, "below_threshold"), (2, "regressed")],
)
def test_signed_direction_is_predeclared(spec, change, status):
    spec["metric"]["direction"] = "decrease"
    spec["bias_history"] = "none"
    spec["control"] = {"constraint": "old"}
    spec["intervention"] = {"constraint": "new"}
    result = compare_experiment(spec, _results(spec, [change] * 6))
    assert result["median_gain"] == -change
    assert result["status"] == status


@pytest.mark.parametrize(
    "key,value",
    [
        ("hypothesis", ""),
        ("hypothesis", "line\nbreak"),
        ("steps_per_arm", False),
        ("max_total_steps", 11999),
        ("max_total_steps", 2**53),
        ("bias_history", "carry"),
        ("parents", []),
        ("parents", [{"id": "p" * 129, "seeds": [1]}]),
        ("parents", [{"id": "a", "seeds": [1, 1]}]),
        ("parents", [{"id": "a", "seeds": []}]),
        ("parents", [{"id": "a", "seeds": [0]}]),
        ("parents", [{"id": "a", "seeds": [1]}, {"id": "a", "seeds": [2]}]),
        ("parents", [{"id": "a", "seeds": [1]}, {"id": "b", "seeds": [1]}]),
        ("parents", [{"id": "a", "seeds": [True]}]),
        ("parents", [{"id": "a", "seeds": [1.0]}]),
        ("control", {"timestep_fs": 1}),
        ("metric", {"name": "distance"}),
        ("bogus", "unknown"),
    ],
)
def test_bad_protocol(spec, key, value):
    spec[key] = value
    with pytest.raises(ValueError):
        plan_experiment(spec)


@pytest.mark.parametrize(
    "key,value",
    [
        ("name", None),
        ("unit", " "),
        ("direction", "best"),
        ("minimum_gain", -0.1),
        ("minimum_gain", float("nan")),
        ("minimum_gain", True),
    ],
)
def test_bad_metric(spec, key, value):
    spec["metric"][key] = value
    with pytest.raises(ValueError):
        plan_experiment(spec)


@pytest.mark.parametrize(
    "changes",
    [
        {"temperature_K": 280},
        {"pace_steps": 100},
        {"pace_steps": False},
        {"pace_steps": [1, 2]},
        {"pace_steps": float("inf")},
        {"pace_steps": "50"},
    ],
)
def test_single_factor_only(spec, changes):
    spec["intervention"].update(changes)
    with pytest.raises(ValueError):
        plan_experiment(spec)


def test_no_reserved_settings_or_carry_over(spec):
    for key in ("seed", "arm", "STATE_RFILE", "GRID_RFILE", "RESTART_FROM", "RESTART"):
        modified = deepcopy(spec)
        for arm in ("control", "intervention"):
            modified[arm][key] = "history.dat"
        with pytest.raises(ValueError):
            plan_experiment(modified)


@pytest.mark.parametrize(
    "key,value",
    [
        ("arm", "other"),
        ("seed", 999),
        ("seed", True),
        ("parent", "other"),
        ("parent", []),
        ("steps", 999),
        ("value", float("nan")),
        ("value", None),
        ("value", True),
        ("value", float("-inf")),
        ("metric", "post_hoc"),
    ],
)
def test_bad_result(spec, key, value):
    rows = _fixture("paired.json")
    rows[-1][key] = value
    with pytest.raises(ValueError):
        compare_experiment(spec, rows)


def test_missing_duplicates_and_post_hoc_changes(spec):
    rows = _fixture("paired.json")
    for invalid in (rows[:-1], rows + [rows[0]], rows[:-1] + [rows[0]]):
        with pytest.raises(ValueError):
            compare_experiment(spec, invalid)
    spec["metric"]["unit"] = "percent"
    with pytest.raises(ValueError, match="digest"):
        compare_experiment(spec, rows)


@pytest.mark.parametrize("control,intervention", [(0.3, 0.4), (0.2, 0.3)])
def test_exact_threshold_is_inconclusive(spec, control, intervention):
    spec["metric"]["minimum_gain"] = 0.1
    rows = _results(spec, [0] * 6)
    for r in rows:
        r["value"] = control if r["arm"] == "control" else intervention
    result = compare_experiment(spec, rows)
    assert result["median_gain"] == 0.1
    assert result["status"] == "unresolved"


def test_overflow_fails_closed(spec):
    rows = _fixture("paired.json")
    rows[0]["value"] = -1e308
    rows[1]["value"] = 1e308
    with pytest.raises(ValueError):
        compare_experiment(spec, rows)


def test_result_digest_changes_with_observed_metric(spec):
    rows = _fixture("paired.json")
    first = compare_experiment(spec, rows)
    rows[0]["value"] += 1
    second = compare_experiment(spec, rows)
    assert first["plan_sha256"] == second["plan_sha256"]
    assert first["results_sha256"] != second["results_sha256"]
