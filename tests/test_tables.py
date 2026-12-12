"""Content and clock behavior across MD and enhanced sampling formats."""
import json

import pytest
from mdoctor import Scan
from mdoctor.readers.tables import read_plumed_log, read_table


def parse(text, role="colvar"):
    scan = Scan("trace", role)
    read_table(scan, enumerate(text.splitlines(), 1))
    json.dumps(scan.facts, allow_nan=False)
    return scan


def test_restarts_are_preserved_across_headers():
    scan = parse("#! FIELDS time d\n0 1\n1 2\n#! FIELDS time d\n1 2\n1 2.5\n0 1\n1 4\n0 3")
    assert scan.facts["rows"] == 7
    assert scan.facts["headers"] == 2
    assert [(f.code, f.line, f.count) for f in scan.findings] == [
        ("table.duplicate", 5, 1),
        ("table.conflicting_time", 6, 1),
        ("table.clock_reset", 7, 2),
    ]


def test_deepmd_clock_has_integer_precision():
    scan = parse("# step max_devi_f\n9007199254740992 1\n9007199254740993 2", "model_devi")
    assert not scan.findings
    assert scan.facts["last_time"] == 9007199254740993


@pytest.mark.parametrize("name", ["nan", "-Inf", "+Infinity", "1e309"])
def test_nonfinite_never_leaks_into_statistics(name):
    scan = parse(f"#! FIELDS time a\n0 1\n1 {name}\n2 3")
    assert scan.findings[0].code == "table.nonfinite"
    assert scan.facts["rows"] == 2
    assert scan.facts["rejected_rows"] == 1


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("0 1", "table.missing_header"),
        ("#! FIELDS time c c", "table.invalid_fields"),
        ("#! FIELDS a b\n0 1", "table.no_clock"),
        ("#! FIELDS time a\n0 1\n#! FIELDS time b\n1 2", "table.schema_change"),
        ("#! FIELDS time a\n0 x", "table.nonnumeric"),
        ("#! FIELDS time a\n0 1\n1", "table.width"),
        ("#! FIELDS time a\n#! SET zed nan\n0 2", "table.nonfinite_metadata"),
    ],
)
def test_invalid_records(text, code):
    assert parse(text).findings[0].code == code


@pytest.mark.parametrize("role", ["state", "hills", "kernels"])
def test_multiple_kernels_at_one_time_are_legal(role):
    s = parse(
        f"#! FIELDS time x sigma_x height\n#! SET action OPES_METAD_{role}\n3 1 1 1\n3 2 1 1", role
    )
    assert s.facts["rows"] == 2
    assert not s.findings


def test_plumed_log_provides_action_without_quoting_log():
    s = Scan("plumed.log", "plumed_log")
    read_plumed_log(
        s,
        [
            (1, "PLUMED: running"),
            (2, "PLUMED: ERROR in input to action SOME_CV with label d: private details"),
        ],
    )
    assert s.findings[0].line == 2
    assert "SOME_CV" in s.findings[0].message
    assert "private" not in s.findings[0].message
