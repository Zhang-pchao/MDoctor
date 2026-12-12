"""Cross-reader checks on saved observations."""
import pytest
from mdoctor.sampling import analyze_sampling

S = dict(
    version=1,
    coordinate="Potential",
    time_unit="ps",
    interval=0.2,
    states={"A": [-5, -1], "B": [0, 3]},
)


def series(tmp_path, name="a.xvg", unit="kJ/mol"):
    path = tmp_path / name
    path.write_text(
        f'@ xaxis label "Time (ps)"\n@ yaxis label "({unit})"\n@ s0 legend "Potential"\n0 -2\n0.2 2\n0.4 -3\n0.8 2\n'
    )
    return path


def test_original_xvg_lines_and_units(tmp_path):
    report = analyze_sampling(S, [series(tmp_path)])
    s = report["sources"][0]
    assert s["value_unit"] == "kJ/mol" and report["round_trips"] == 1
    assert s["segments"][0]["first_line"] == 4
    assert s["boundaries"] == [{"line": 7, "kind": "interval_change"}]


@pytest.mark.parametrize(
    "override",
    [dict(coordinate="q"), dict(time_unit="ns"), dict(sources=[dict(run="r", time_scale=1000)])],
)
def test_metadata_must_match(tmp_path, override):
    with pytest.raises(ValueError, match="XVG"):
        analyze_sampling(dict(S, **override), [series(tmp_path)])


def test_different_value_units_block_analysis(tmp_path):
    with pytest.raises(ValueError, match="units"):
        analyze_sampling(
            dict(S, sources=[dict(run="1"), dict(run="2")]),
            [series(tmp_path), series(tmp_path, "b.xvg", "eV")],
        )


def test_xvg_never_supplies_a_second_bias_column(tmp_path):
    p = series(tmp_path)
    cfg = dict(
        S, observable="delta_f", target_ensemble="canonical", weights={"method": "OPES_METAD"}
    )
    assert analyze_sampling(cfg, [p])["sources"][0]["estimate"]["status"] == "withheld"
