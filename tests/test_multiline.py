"""Tests for the standard LAMMPS multi header and labelled thermo fields."""

import json
from dataclasses import asdict

import pytest
from mdoctor.model import Scan
from mdoctor.readers.lammps import read_log

_BODY = """TotEng = -4 KinEng= 1 Temp = 282
PotEng = -5 E_bond = 1 E_angle = 2
E_dihed = 3 E_impro = 4 E_vdwl = 5
E_coul = 6 E_long = -1.2e+01 Press = -7"""
_END = "\nLoop time of 0.2 on 1 procs for 2 steps with 5 atoms"


def _row(step=0, body=_BODY, cpu="0"):
    return f"------------ Step {step} ----- CPU = {cpu} (sec) -------------\n{body}"


def _scan(text):
    scan = Scan("log.lammps", "lammps_log")
    read_log(scan, enumerate(text.splitlines(), 1))
    json.dumps(asdict(scan), allow_nan=False)
    return scan


def _codes(scan):
    return {finding.code for finding in scan.findings if finding.severity != "info"}


def test_multi_with_shake_diagnostics_and_temperature_extrema():
    rows = [
        "thermo_style multi",
        _row(),
        "SHAKE stats (type/ave/delta/count) on step 100",
        "Bond: 6 0.997 1.058e-06 6",
        _row(100, _BODY.replace("282", "260.5"), "1.4e+00"),
        _row(200, _BODY.replace("282", "305.25")),
        _END,
        "Total wall time: 0:00:01",
    ]
    result = _scan("\n".join(rows))
    assert not result.findings
    facts = result.facts
    assert facts["thermo_blocks"] == facts["loop_summaries"] == 1
    assert facts["thermo_rows"] == facts["multi_rows"] == 3
    assert facts["total_wall_time_seen"] is True
    assert (facts["first_step"], facts["last_step"]) == (0, 200)
    assert (facts["temperature_min"], facts["temperature_max"]) == (260.5, 305.25)


@pytest.mark.parametrize(
    "body",
    [
        "",
        _BODY.splitlines()[0],
        _BODY.rsplit("=", 1)[0] + "=",
        _BODY.replace("Temp", "KinEng"),
        _BODY.replace("E_long", "Custom"),
        _BODY.replace("282", "*****"),
        _BODY + "\nTemp=289",
        _BODY + "\nStep=0",
        _BODY + "\nVolume = 5 Volume = 5",
    ],
)
def test_missing_duplicate_unexpected_or_truncated_fields_never_count(body):
    result = _scan(_row(0) + "\n" + _row(10, body) + _END)
    assert _codes(result) and result.facts["thermo_rows"] == 1
    assert result.facts["last_step"] == 0


@pytest.mark.parametrize("bad", ["nan", "-Inf", "1e999"])
def test_nonfinite_in_header_and_non_temperature_column(bad):
    result = _scan(
        "\n".join([_row(cpu=bad), _row(1, _BODY.replace("1.2e+01", bad.lstrip("-"))), _row(2)])
        + _END
    )
    hit = next(f for f in result.findings if f.code == "lammps.nonfinite")
    assert (hit.severity, hit.line, hit.count) == ("error", 1, 2)
    assert result.facts["multi_rows"] == 1
    assert result.facts["first_step"] == result.facts["last_step"] == 2


@pytest.mark.parametrize(
    "header",
    [
        "------------ Step",
        "----- Step xyz ----- CPU = 1 (sec) ---",
        "----- Step 5 ----- CPU = ***** (sec) ---",
        "----- Step 5 ----- CPU = 1.0",
    ],
)
def test_malformed_later_header_keeps_earlier_and_later_evidence(header):
    result = _scan("\n".join([_row(), header, _BODY, _row(2)]) + _END)
    assert _codes(result)
    assert result.facts["multi_rows"] == 2


def test_optional_volume_must_be_consistent_within_one_run():
    body = _BODY + "\nVolume = 1000"
    good = _scan(_row(0, body) + "\n" + _row(1, body) + _END)
    assert not good.findings and good.facts["multi_rows"] == 2
    missing = _scan(_row(0, body) + "\n" + _row(1) + _END)
    assert _codes(missing) and missing.facts["multi_rows"] == 1


def test_step_repetition_and_reset_inside_multi_loop():
    scan = _scan("\n".join([_row(50), _row(50), _row(0)]) + _END)
    issue = next(f for f in scan.findings if f.code == "lammps.step_order")
    assert issue.count == 2 and issue.line == 6


def test_same_boundary_allowed_but_decreasing_between_completed_runs_reviewed():
    repeated = _scan(_row(50) + _END + "\n" + _row(50) + _END)
    assert not repeated.findings and repeated.facts["thermo_blocks"] == 2
    reset = _scan(_row(50) + _END + "\n" + _row(0) + _END)
    assert "lammps.step_order" in _codes(reset)


def test_appended_session_does_not_hide_unfinished_run():
    result = _scan(_row() + "\nLAMMPS (22 Jul 2025)\n" + _row(1) + _END)
    assert "lammps.open_thermo" in _codes(result)
    assert result.facts["thermo_blocks"] == 2


def test_mixed_modes_warnings_and_final_unclosed_table():
    text = "Step Temp\n0 299\n1 300" + _END + "\n"
    text += _row(1, _BODY.replace("PotEng", "WARNING: Neighbor exclusions in use\nPotEng"))
    result = _scan(text + "\nTotal wall time: 0:00:01")
    assert _codes(result) == {"lammps.open_thermo"}
    assert result.facts["thermo_blocks"] == 2 and result.facts["warning_lines"] == 1
    assert result.facts["thermo_rows"] == 3 and result.facts["multi_rows"] == 1


def test_partial_final_multi_record_at_eof_and_engine_error():
    result = _scan(_row(1) + "\n" + _row(2, "Temp = 287\nERROR on proc 2: failure"))
    assert {"lammps.open_thermo", "lammps.error"} <= _codes(result)
    assert len(_codes(result)) >= 3 and result.facts["thermo_rows"] == 1
