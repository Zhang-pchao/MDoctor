"""Local syntax fixtures only. No PLUMED installation is required."""

import json

import pytest
from mdoctor.model import Scan
from mdoctor.readers.plumed import read_input


def parse(text: str) -> Scan:
    scan = Scan("plumed.dat", "plumed_input")
    lines = enumerate(text.splitlines(), 1)
    read_input(scan, lines)
    assert next(lines, None) is None
    return scan


def test_multiline_and_scope():
    scan = parse(
        """# ignored
UNITS LENGTH=A ENERGY=kcal/mol TIME=fs
RESTART
x: DISTANCE ATOMS=1,2
b: OPES_METAD ... # history
    ARG={x y} PACE=50 BARRIER=30 FILE=KERNELS
    STATE_RFILE=STATE STATE_WFILE=state.out
... OPES_METAD
u: UPPER_WALLS ARG=x AT=3 KAPPA=100
PRINT ARG=x,b.bias,u.bias FILE=./COLVAR STRIDE=10 RESTART=NO
ENDPLUMED
PRINT FILE=ignored
"""
    )
    f = scan.facts
    assert not scan.findings
    assert f["units"] == {"LENGTH": "A", "ENERGY": "kcal/mol", "TIME": "fs"}
    assert f["restart"] and f["restart_line"] == 3
    assert f["biases"] == [
        {
            "action": "OPES_METAD",
            "line": 5,
            "label": "b",
            "options": {
                "ARG": "x,y",
                "PACE": "50",
                "BARRIER": "30",
                "FILE": "KERNELS",
                "STATE_RFILE": "STATE",
                "STATE_WFILE": "state.out",
            },
        }
    ]
    assert f["walls"][0]["options"]["KAPPA"] == "100"
    assert len(f["prints"]) == 1
    assert f["prints"][0]["options"] == {
        "ARG": "x,b.bias,u.bias",
        "STRIDE": "10",
        "FILE": "COLVAR",
        "RESTART": "NO",
    }


@pytest.mark.parametrize("name", ["METAD", "PBMETAD", "OPES_METAD_EXPLORE"])
def test_local_override(name):
    scan = parse(f"RESTART NO\n{name} ...\n LABEL=b ARG={{s1, s2}} RESTART=YES WALKERS_MPI\n...")
    assert not scan.findings
    assert scan.facts["restart"] is False
    assert scan.facts["biases"] == [
        {
            "action": name,
            "label": "b",
            "line": 2,
            "options": {"ARG": "s1,s2", "RESTART": "YES", "WALKERS_MPI": "YES"},
        }
    ]


def test_no_external_reads_or_path_leaks():
    scan = parse(
        """INCLUDE FILE=/private/data
OPES_METAD STATE_RFILE=../private/state FILE=$DIR/KERNELS
PRINT ARG=a FILE=/private/results
"""
    )
    assert "private" not in json.dumps(scan.facts)
    assert scan.facts["biases"][0]["options"]["STATE_RFILE"] == "<unresolved>"
    assert [(i.code, i.line) for i in scan.findings] == [
        ("plumed.external", 1),
        ("plumed.partial", 2),
    ]


@pytest.mark.parametrize("end", ["", "... DISTANCE", "ARG=" + "x" * 66000 + "\n..."])
def test_incomplete_actions_are_not_linked(end):
    scan = parse("d: DISTANCE ATOMS=1,2\nOPES_METAD ...\nARG=d\n" + end)
    assert not scan.facts["biases"]
    assert [(f.code, f.line) for f in scan.findings] == [("plumed.partial", 2)]


def test_incomplete_and_duplicate_options():
    scan = parse("PRINT ARG=x FILE=one FILE=two STRIDE=")
    opts = scan.facts["prints"][0]["options"]
    assert opts["FILE"] == opts["STRIDE"] == "<unresolved>"
    assert scan.findings[0].count == 2


def test_bounded_inventory():
    scan = parse("PRINT ARG=a FILE=COLVAR\n" * 500)
    assert len(scan.facts["prints"]) == 128
    assert scan.findings[0].line == 129


def test_empty():
    assert parse("# only a comment").findings[0].code == "plumed.no_actions"


@pytest.mark.parametrize("name", [".", "..", "./..", "a/b", "{/absolute/path}", "$DIR/out"])
def test_nonlocal_references_are_unresolved(name):
    scan = parse(f"PRINT ARG=x FILE={name}")
    assert scan.facts["prints"][0]["options"]["FILE"] == "<unresolved>"
    assert scan.findings[0].code == "plumed.partial"


def test_long_print_arg_preserves_each_field_without_relaxing_other_bounds():
    fields = ",".join(f"field{i}.bias" for i in range(40))
    scan = parse(f"PRINT ARG={fields} STRIDE=10 FILE=COLVAR")
    assert not scan.findings
    assert scan.facts["prints"][0]["options"]["ARG"] == fields
    for invalid in (
        "ARG=" + "a" * 257,
        "ARG=a,,b",
        "ARG=" + ",".join(["q"] * 4097),
        "FILE=" + "a" * 257,
    ):
        assert parse(f"PRINT {invalid}").findings[0].code == "plumed.partial"
