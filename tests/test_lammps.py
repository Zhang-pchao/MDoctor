"""Isolated contracts for LAMMPS static declarations and log evidence."""

import json
from dataclasses import asdict

import pytest
from mdoctor.model import Scan
from mdoctor.readers.lammps import read_input, read_log


def _log(text: str) -> Scan:
    scan = Scan("log.lammps", "lammps_log")
    read_log(scan, enumerate(text.splitlines(), 1))
    json.dumps(asdict(scan), allow_nan=False)
    return scan


def _input(text: str) -> Scan:
    scan = Scan("in.run", "lammps_input")
    read_input(scan, enumerate(text.splitlines(), 1))
    return scan


def test_multiple_thermo_tables_allow_repeat_at_boundary():
    scan = _log(
        """LAMMPS (22 Jul 2025)
Step Temp c_max_bias v_E[1]
0 300 0.1 -1
10 320 0.2 -2
Loop time of 3.25 on 1 procs for 10 steps with 42 atoms
Step c_xyz[2] Temp
10 0.4 320
WARNING: Neighbor exclusions in use
20 0.5 270
Loop time of 3.25 on 1 procs for 10 steps with 42 atoms
Total wall time: 0:00:10"""
    )
    assert not scan.findings
    facts = scan.facts
    assert facts["thermo_blocks"] == facts["loop_summaries"] == 2
    assert facts["thermo_rows"] == 4
    assert facts["total_wall_time_seen"] is True
    assert facts["warning_lines"] == 1
    assert (facts["first_step"], facts["last_step"]) == (0, 20)
    assert (facts["temperature_min"], facts["temperature_max"]) == (270, 320)


def test_unfinished_later_table_independent_of_earlier_loop_and_wall_marker():
    scan = _log("Step Temp\n0 22\nLoop time of 4\nStep Temp\n0 22\nTotal wall time: 0:00:04")
    assert scan.facts["total_wall_time_seen"] is True
    assert [(item.code, item.line, item.severity) for item in scan.findings] == [
        ("lammps.open_thermo", 4, "warning"),
    ]


def test_nonfinite_malformed_order_lost_atoms_and_mpi_error():
    scan = _log(
        """Step Temp
10 297
WARNING: Lost atoms: original 9 current 8
11 nan
12 -inf
13 1e999
14
9 250
ERROR on proc 0: Example
ERROR: Another error"""
    )
    hits = {item.code: item for item in scan.findings}
    assert hits["lammps.lost_atoms"].line == 3
    assert hits["lammps.nonfinite"].severity == "error"
    assert hits["lammps.nonfinite"].count == 3
    assert hits["lammps.malformed_row"].line == 7
    assert hits["lammps.step_order"].line == 8
    assert hits["lammps.error"].line == 9
    assert hits["lammps.error"].count == 2
    assert scan.facts["thermo_rows"] == 2
    assert scan.facts["total_wall_time_seen"] is False


def test_clock_precision_and_alternate_column_order():
    scan = _log("Temp Step\n298 9007199254740992\n300 9007199254740993\nLoop time of 2")
    assert not scan.findings
    assert scan.facts["last_step"] == 9007199254740993


def test_no_assumptions_on_unsupported_format_or_empty_log():
    scan = _log("LAMMPS\nstep: 10\nvalues: [0, 2.0]")
    assert scan.facts["thermo_rows"] == 0
    assert scan.findings[0].code == "lammps.no_thermo"


def test_static_plumed_and_deepmd_declarations():
    scan = _input(
        """units metal
read_restart restart.*
pair_style deepmd model.pb
timestep 5e-4
# fix unused all plumed plumedfile old.dat
fix b all plumed outfile log.plumed &
  plumedfile "./free-energy.dat" # comment
fix c all plumed plumedfile new.dat
fix d all plumed plumedfile new.dat"""
    )
    assert not scan.findings
    assert scan.facts["units"] == "metal"
    assert scan.facts["timestep"] == 0.0005
    assert scan.facts["pair_styles"] == ["deepmd"]
    assert scan.facts["plumed_files"] == ["free-energy.dat", "new.dat"]
    assert scan.facts["read_restart"] is True


def test_unresolved_references_and_quoted_scripts_are_never_executed():
    scan = _input(
        '''include missing.inc
variable s string """
read_restart unrelated
"""
fix b all plumed plumedfile ${input}
timestep nan'''
    )
    assert not scan.facts["read_restart"]
    assert not scan.facts["plumed_files"]
    assert "timestep" not in scan.facts
    assert {item.code for item in scan.findings} == {
        "lammps.dynamic_plumed",
        "lammps.indirect",
        "lammps.multiline",
    }


@pytest.mark.parametrize(
    "text,code",
    [
        ("fix a all plumed plumedfile 'open", "lammps.quoting"),
        ("fix a all plumed &", "lammps.incomplete"),
        ("x" * 65537 + "&\nread_restart fake", "lammps.command_limit"),
    ],
)
def test_partial_commands(text, code):
    scan = _input(text)
    assert scan.findings[0].code == code
    assert not scan.facts["read_restart"]


@pytest.mark.parametrize("bad", ["*****", "broken", "1e-"])
def test_bad_first_column_does_not_hide_later_nonfinite_value(bad):
    scan = _log(f"Step Temp\n0 300\n{bad} 300\n1 NaN\nLoop time of 12")
    assert [(item.code, item.line) for item in scan.findings] == [
        ("lammps.malformed_row", 3),
        ("lammps.nonfinite", 4),
    ]
    assert scan.facts["thermo_rows"] == 1


def test_text_and_loop_summaries_end_thermo_rows():
    scan = _log("Step Temp\n0 300\nNeighbor list builds = 5\n1 NaN\nLoop time of 1\n2 NaN")
    assert not scan.findings
    assert scan.facts["thermo_rows"] == 1


def test_nonlocal_plumed_references_do_not_match_a_local_basename_or_leak_paths():
    scan = _input(
        """fix a all plumed plumedfile subdir/other.dat
fix b all plumed plumedfile /private/run/plumed.dat
fix c all plumed plumedfile ../other.dat
fix d all plumed plumedfile ./local.dat
pair_style /private/run/model.pb
pair_style lj/cut 5.0
pair_style hybrid/overlay
"""
    )
    assert scan.facts["plumed_files"] == ["local.dat"]
    assert scan.facts["pair_styles"] == ["lj/cut", "hybrid/overlay"]
    assert scan.findings[0].code == "lammps.dynamic_plumed"
    assert scan.findings[0].count == 3
    assert "/private" not in json.dumps(asdict(scan))
