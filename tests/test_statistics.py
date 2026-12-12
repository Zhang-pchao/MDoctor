"""Hand-derived checks for finite, narrowly scoped occupancy ratios."""

import json
import math

import pytest
from mdoctor.statistics import assess_weights

MD = dict(
    method="unbiased",
    temperature_K=300,
    target_restraints="none",
    transient_excluded=True,
    terms_complete=True,
    blocks=2,
)
OPES = dict(
    MD,
    method="OPES_METAD",
    bias_sign="added",
    energy_unit="kJ/mol",
    bias_column="sampling.bias",
    quasi_static=True,
)
RT = 300 * 8.31446261815324 / 1000


def rows(seq, energies=None):
    return [
        (s, {} if energies is None else {"sampling.bias": energies[i]}) for i, s in enumerate(seq)
    ]


def test_unbiased_population_ratio_counts_other_separately():
    one = rows(["A", "other", "B", "A"] * 2)
    out = assess_weights(MD, [one])
    assert out["status"] == "estimated"
    assert out["delta_f_kj_mol"] == pytest.approx(RT * math.log(2))
    assert out["states"]["A"] == {"rows": 4, "kish_ess": 4, "max_weight_fraction": 0.25}
    assert out["states"]["other"]["rows"] == 2
    assert out["block_range_kj_mol"] == 0
    assert out["time_dependence"]["observed_switches"] == {"AB": 2, "BA": 2}


@pytest.mark.parametrize(
    "unit,factor", [("kJ/mol", 1), ("kcal/mol", 4.184), ("eV", 96.48533212331002)]
)
def test_known_added_bias_sign_and_kish(unit, factor):
    # A has weights [1,1,1,1]. B has [1,3,1,3], a total mass twice as large.
    data = rows("ABAB" * 2, [0, 0, 0, RT * math.log(3) / factor] * 2)
    out = assess_weights(dict(OPES, energy_unit=unit), [data])
    assert out["delta_f_kj_mol"] == pytest.approx(-RT * math.log(2))
    assert out["states"]["B"]["kish_ess"] == pytest.approx(64 / 20)
    assert out["states"]["B"]["max_weight_fraction"] == pytest.approx(3 / 8)
    assert out["time_dependence"]["indicator_lag1"]["A"] == -1


def test_large_offset_invariance():
    data = rows("AAB" * 2, [1e300] * 6)
    out = assess_weights(OPES, [data])
    assert out["delta_f_kj_mol"] == pytest.approx(RT * math.log(2))


@pytest.mark.parametrize(
    "changes",
    [
        {"temperature_K": True},
        {"temperature_K": 1e-322},
        {"temperature_K": 0},
        {"temperature_K": 10**500},
        {"temperature_K": math.inf},
        {"blocks": 1},
        {"blocks": False},
        {"blocks": 65},
        {"blocks": 2.5},
        {"terms_complete": 1},
        {"transient_excluded": False},
        {"target_restraints": "removed"},
        {"method": "METAD"},
        {"method": "OPES_METAD_EXPLORE"},
        {"bias_column": "opes.rct"},
        {"bias_column": "V"},
        {"offset": "opes.rct"},
        {"bias_sign": "subtracted"},
        {"bias_column": "opes.bias-opes.rct"},
        {"energy_unit": "kJ"},
        {"energy_unit": []},
        {"quasi_static": False},
        {"bias_column": None},
    ],
)
def test_unsupported_assumptions_leave_descriptive_evidence(changes):
    out = assess_weights(dict(OPES, **changes), [rows("AB" * 6, [0] * 12)])
    assert out["status"] == "withheld" and out["delta_f_kj_mol"] is None
    assert out["reasons"] and out["states"]["A"]["rows"] == 6
    json.dumps(out, allow_nan=False)


@pytest.mark.parametrize("key", sorted(set(OPES) - {"blocks"}))
def test_missing_declarations(key):
    config = OPES.copy()
    del config[key]
    assert assess_weights(config, [rows("AB" * 6, [0] * 12)])["status"] == "withheld"


@pytest.mark.parametrize("bad", [math.nan, math.inf, None, "12", True, 10**500])
def test_incomplete_column(bad):
    data = rows("AB" * 5, [0] * 9 + [bad])
    result = assess_weights(OPES, [data])
    assert result["delta_f_kj_mol"] is None and result["reasons"]
    assert result["states"]["B"]["rows"] == 5
    json.dumps(result, allow_nan=False)


def test_missing_column_in_other_state():
    data = rows("AB" * 5, [0] * 10) + [("other", {})]
    assert assess_weights(OPES, [data])["status"] == "withheld"


def test_concentration_and_numeric_limits():
    for v in (1000, 1.7e308):
        result = assess_weights(OPES, [rows("AB" * 6, [v] + [-v] * 11)])
        assert result["delta_f_kj_mol"] is None
        assert result["reasons"]
        json.dumps(result, allow_nan=False)
    assert assess_weights(OPES, [rows("AB" * 6, [1000] + [0] * 11)])["states"]["A"]["kish_ess"] == 1


def test_block_disagreement():
    result = assess_weights(MD, [rows("AAABBABBBB")])
    assert result["block_range_kj_mol"] == pytest.approx(RT * math.log(6))
    assert result["delta_f_kj_mol"] is None


@pytest.mark.parametrize(
    "series", [[], [[]], [rows("AA")], [rows("AABB")], [rows("AABBAAAA")], [rows("AB"), rows("BA")]]
)
def test_missing_support(series):
    out = assess_weights(MD, series)
    assert out["status"] == "withheld" and out["reasons"]


def test_never_bridge_gaps():
    out = assess_weights(MD, [rows("AA"), rows("BB")])
    evidence = out["time_dependence"]
    assert evidence["adjacent_pairs"] == 2
    assert evidence["observed_switches"] == {"AB": 0, "BA": 0}
    assert out["delta_f_kj_mol"] is None


def test_default_block_count():
    config = MD.copy()
    del config["blocks"]
    out = assess_weights(config, [rows("AB" * 4)])
    assert len(out["blocks"]) == 4
    assert out["status"] == "estimated"
