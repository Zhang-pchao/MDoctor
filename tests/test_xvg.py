"""GROMACS-style synthetic exports for the strict, single-series reader."""

import json
from hashlib import sha256

import pytest
from mdoctor.model import SCHEMA_VERSION, VERSION
from mdoctor.xvg import analyze_xvg, read_xvg

TIME = '@ xaxis label "Time (ps)"\n'
DISTANCE = '@ yaxis label "Distance (nm)"\n'
DATA = "0 0.4\n1 0.6\n2 0.8\n"


def write_table(tmp_path, body):
    path = tmp_path / "trace.xvg"
    path.write_text(body, encoding="utf-8")
    return path


def test_gmx_energy_with_legend_metadata_and_line_numbers(tmp_path):
    text = """\
# generated locally
@    title "GROMACS Energies"
@    xaxis  label "Time (ps)"
@    yaxis  label "(kJ/mol)"
@TYPE xy
@ view 0.15, 0.15, 0.75, 0.85
@ legend on
@ legend box on
@ legend loctype view
@ legend 0.78, 0.8
@ legend length 2
@ s0 legend "Potential"
        0.000000    -1.25e+02
# comment

        2.000000    -1.20E2
        4.000000    -115.0
"""
    path = write_table(tmp_path, text)
    meta, rows = read_xvg(path)
    assert rows == [(13, 0.0, -125), (16, 2, -120), (17, 4, -115)]
    assert meta == analyze_xvg(path)
    assert (meta["schema_version"], meta["tool_version"]) == (SCHEMA_VERSION, VERSION)
    assert meta["kind"] == "xvg"
    assert meta["name"] == "trace.xvg" and meta["rows"] == 3
    assert meta["sha256"] == sha256(text.encode()).hexdigest()
    assert meta["bytes_read"] == len(text.encode())
    assert (meta["coordinate"], meta["value_unit"], meta["time_unit"]) == (
        "Potential",
        "kJ/mol",
        "ps",
    )
    assert (meta["min_value"], meta["mean_value"], meta["max_value"]) == (-125, -120, -115)
    assert (meta["first_time"], meta["last_time"], meta["interval"]) == (0, 4, 2)
    assert meta["regular"] is True and meta["irregular_intervals"] == 0
    assert meta["status"] == "no_issues_detected"
    assert "generated locally" not in json.dumps(meta, allow_nan=False)


@pytest.mark.parametrize(
    "label,name,unit",
    [
        (DISTANCE, "Distance", "nm"),
        ('@ yaxis label "K"\n@ legend string 0 "Temperature"\n@TYPE nxy\n', "Temperature", "K"),
        ('@ s0 legend "Angle [deg]"\n', "Angle", "deg"),
        ('@ yaxis label "(nm)"\n@ s0 legend "1"\n', "1", "nm"),
        ('@ yaxis label "Energy (kJ/mol)"\n@ s0 legend "Sum (kJ/mol)"\n', "Sum", "kJ/mol"),
        ('@ yaxis label "Coordinate"\n@ s0 legend "q (dimensionless)"\n', "q", "dimensionless"),
        ('@ yaxis label "Potential (kJ mol⁻¹)"\n', "Potential", "kJ/mol"),
        ('@ yaxis label "Density (kg/m\\S3\\N)"\n', "Density", "kg/m^3"),
        ('@ yaxis label "Energy [kJ mol\\S-1\\N]"\n', "Energy", "kJ/mol"),
    ],
)
def test_supported_labels(tmp_path, label, name, unit):
    meta = analyze_xvg(write_table(tmp_path, TIME + label + DATA))
    assert meta["coordinate"] == name
    assert meta["value_unit"] == unit


@pytest.mark.parametrize(
    "time,expected",
    [("ps", "ps"), ("us", "us"), ("µs", "us"), ("ns", "ns"), (r"\xm\f{}s", "us"), ("fs", "fs")],
)
def test_time_labels_preserve_raw_numbers(tmp_path, time, expected):
    path = write_table(tmp_path, f'\ufeff@ XAXIS LABEL "Time [{time}]"\n' + DISTANCE + DATA)
    meta, rows = read_xvg(path)
    assert meta["time_unit"] == expected
    assert [r[1] for r in rows] == [0, 1, 2]


def test_irregular_spacing_retained_in_file_order(tmp_path):
    meta, rows = read_xvg(write_table(tmp_path, TIME + DISTANCE + "0 .0\n2 1.\n3 +2.\n4 3\n7 4\n"))
    assert meta["regular"] is False and meta["status"] == "review"
    assert (meta["interval"], meta["irregular_intervals"], meta["first_irregular_line"]) == (
        1,
        2,
        4,
    )
    assert [r[1] for r in rows] == [0, 2, 3, 4, 7]
    assert meta["mean_value"] == 2.0


def test_two_rows_do_not_establish_regularity(tmp_path):
    meta = analyze_xvg(write_table(tmp_path, TIME + DISTANCE + "-0.25 1\n0 3\n"))
    assert meta["interval"] == 0.25
    assert meta["regular"] is None and meta["status"] == "inconclusive"


def test_rounding_on_regular_clock(tmp_path):
    body = TIME + DISTANCE + "0 1\n.1 1\n.2 1\n.3 1\n"
    assert analyze_xvg(write_table(tmp_path, body))["regular"] is True


@pytest.mark.parametrize(
    "header",
    [
        "",
        TIME,
        DISTANCE,
        TIME + TIME + DISTANCE,
        TIME + DISTANCE + DISTANCE,
        '@ xaxis label "Time"\n' + DISTANCE,
        '@ xaxis label "Frame (ps)"\n' + DISTANCE,
        '@ xaxis label "Time (step)"\n' + DISTANCE,
        TIME + '@ yaxis label "Distance"\n',
        TIME + '@ yaxis label "(K)"\n',
        TIME + '@ yaxis label "Ambiguous (nm), (K)"\n@ s0 legend "d"\n',
        TIME + '@ yaxis label "Blank ()"\n',
        TIME + '@ yaxis label "Distance (ungrounded)"\n',
        TIME + DISTANCE + '@ s0 legend "x (pm)"\n',
        TIME + DISTANCE + '@ s1 legend "second"\n',
        TIME + DISTANCE + '@ legend string 1 "other"\n',
        TIME + DISTANCE + '@ s0 legend "x"\n@ legend string 0 "x"\n',
        TIME + DISTANCE + '@ s0 legend "incomplete\n',
        TIME + DISTANCE + "@TYPE xydy\n",
        TIME + DISTANCE + "@TYPE xy\n@TYPE xy\n",
        TIME + DISTANCE + "@ target G1.S0\n",
    ],
)
def test_reject_missing_or_ambiguous_metadata(tmp_path, header):
    with pytest.raises(ValueError):
        analyze_xvg(write_table(tmp_path, header + DATA))


@pytest.mark.parametrize(
    "body",
    [
        "",
        "0 1\n",
        DATA + "&\n",
        DATA + "&\n" + DATA,
        DATA + TIME + DATA,
        DATA + "2 1\n",
        DATA + "-1 5\n",
        DATA + "3 4 5\n",
        DATA + "3\n",
        DATA + "3 1_000\n",
        DATA + "3 nan\n",
        DATA + "inf 3\n",
        DATA + "3 1e400\n",
        DATA + "3 1e101\n",
        DATA + "1e99 3\n",
        DATA + "3 \x00\n",
        DATA + "3 abc\n",
    ],
)
def test_reject_data_ambiguity(tmp_path, body):
    with pytest.raises(ValueError):
        analyze_xvg(write_table(tmp_path, TIME + DISTANCE + body))


def test_refuse_symlink_and_excess_rows(tmp_path, monkeypatch):
    path = write_table(tmp_path, TIME + DISTANCE + DATA)
    link = tmp_path / "indirect.xvg"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        read_xvg(link)
    monkeypatch.setattr("mdoctor.xvg._MAX_ROWS", 2)
    with pytest.raises(ValueError, match="row limit"):
        read_xvg(path)


def test_legacy_hash_directives_degrees_and_rounding(tmp_path):
    header = (
        '# legacy export\n#@ title "Mean angle"\n#@ xaxis label "Time (ps)"\n'
        '#@ yaxis label "Angle (degrees)"\n#@TYPE xy\n'
    )
    text = header + "0.00000 171.0\n0.20000 187.0\n0.40001 188.0\n"
    meta, rows = read_xvg(write_table(tmp_path, text))
    assert rows == [(6, 0, 171), (7, 0.2, 187), (8, 0.40001, 188)]
    assert (meta["coordinate"], meta["time_unit"], meta["value_unit"]) == ("Angle", "ps", "degrees")
    assert meta["sha256"] == sha256(text.encode()).hexdigest()
    assert meta["irregular_intervals"] == 1 and meta["status"] == "review"


@pytest.mark.parametrize("extra", ["#" + TIME, "#@TYPE xydy\n", '#@ s1 legend "other"\n'])
def test_hash_directives_follow_same_ambiguity_rules(tmp_path, extra):
    with pytest.raises(ValueError):
        read_xvg(write_table(tmp_path, TIME + DISTANCE + extra + DATA))
    with pytest.raises(ValueError, match="after data"):
        read_xvg(write_table(tmp_path, TIME + DISTANCE + DATA + extra))
