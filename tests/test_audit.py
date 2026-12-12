"""Use only synthetic text fixtures. No engines, model or scheduler required."""
import json
import os
from hashlib import sha256

import pytest
from mdoctor import ADAPTERS, Adapter, inspect_run
from mdoctor.cli import main
from mdoctor.render import html_report, json_report

STATE = "#! FIELDS time x sigma_x height\n#! SET action OPES_METAD_state\n5 1 .1 2\n5 2 .1 2\n"
INPUT = "RESTART\nbias: OPES_METAD ARG=x STATE_RFILE=STATE.in\n"


def codes(report):
    return {f.code for scan in report.files for f in scan.findings}


def setup_case(root, **files):
    for name, content in files.items():
        (root / name).write_text(content)
    return inspect_run(root)


def test_no_hidden_reads_or_writes(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "COLVAR").write_text("garbage")
    (tmp_path / "in.lammps").write_text("shell touch sentinel\nread_restart first.bin\n")
    (tmp_path / "plumed.dat").write_text("opes: OPES_METAD RESTART=NO ARG=z\n")
    (tmp_path / "COLVAR").write_bytes(b"\xef\xbb\xbf#! FIELDS time z\r\n0 1.0\r\n")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    r = inspect_run(tmp_path)
    assert r.status == "no_issues_detected"
    assert not codes(r)
    assert [(x.name, x.sha256) for x in r.files] == [
        (n, sha256(v).hexdigest()) for n, v in sorted(before.items())
    ]
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert str(tmp_path) not in json_report(r)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("", "file.empty"),
        ("#! FIELDS time x\n5 1", "table.history_fields"),
        (STATE.replace("SET action", "SET description"), "table.history_action"),
        (STATE.replace("OPES_METAD_", "OPES_METAD_EXPLORE_"), "restart.method_mismatch"),
        (STATE.replace(" x ", " y ").replace("sigma_x", "sigma_y"), "restart.fields"),
        (STATE + "7 1\n", "table.width"),
        (STATE + "7 1 1 inf", "table.nonfinite"),
    ],
)
def test_history_must_be_structurally_compatible(tmp_path, content, expected):
    r = setup_case(tmp_path, **{"plumed.dat": INPUT, "STATE.in": content})
    assert expected in codes(r)
    assert r.status == "review"
    assert "restart.unverified" not in codes(r)


def test_reference_state_bytes_only(tmp_path):
    parent = tmp_path / "previous"
    parent.write_text(STATE)
    setup_case(tmp_path, **{"plumed.dat": INPUT, "STATE.in": STATE})
    r = inspect_run(tmp_path, parent_state=parent)
    assert codes(r) == {"restart.unverified", "restart.parent_equal"}
    assert r.files[-1].facts["identical_bytes"] is True
    assert r.files[1].facts["history_references"][0]["restoration"] == "unverified"
    parent.write_text(STATE + "\n")
    r = inspect_run(tmp_path, parent_state=parent)
    assert "restart.parent_differs" in codes(r)
    assert r.status == "review"


@pytest.mark.parametrize(
    ("declaration", "expected"),
    [
        (INPUT, "restart.history_unseen"),
        ("METAD RESTART=YES ARG=d FILE=HILLS", "restart.history_unseen"),
        ("RESTART\nOPES_METAD ARG=x WALKERS_MPI", "restart.walkers"),
        ("METAD GRID_RFILE=grid ARG=x", "restart.grid"),
        ("PRINT ARG=y FILE=COLVAR", "plumed.print_fields"),
        ("PRINT ARG=x FILE=other", "plumed.print_unseen"),
    ],
)
def test_unresolved_links(tmp_path, declaration, expected):
    r = setup_case(tmp_path, **{"plumed.dat": declaration, "COLVAR": "#! FIELDS time x\n1 3"})
    assert expected in codes(r)
    assert r.status == "review"


def test_approximate_bias_history(tmp_path):
    kernels = STATE.replace("METAD_state", "METAD_kernels").split("\n5", 1)[0]
    kernels = kernels.replace("height", "height logweight") + "\n5 1 .1 2 0\n"
    r = setup_case(tmp_path, **{"plumed.dat": "RESTART\nOPES_METAD ARG=x\n", "KERNELS": kernels})
    assert codes(r) == {"restart.kernels_only"}


def test_empty_folder_and_capture_only(tmp_path):
    assert inspect_run(tmp_path).status == "inconclusive"
    assert setup_case(tmp_path, **{"in.run": "units real"}).status == "inconclusive"


def test_explicit_files_and_custom_reader(tmp_path):
    (tmp_path / "temp.out").write_text("# step T\n0 300\n1 299")
    (tmp_path / "COLVAR").write_text("malformed")
    selected = inspect_run(tmp_path, files={"temp.out": "table"})
    assert len(selected.files) == 1 and selected.files[0].facts["rows"] == 2

    def count(scan, lines):
        scan.facts["rows"] = sum(1 for _ in lines)

    r = inspect_run(tmp_path, adapters=(*ADAPTERS, Adapter("custom", ("temp.out",), count)))
    assert r.files[1].facts["rows"] == 3
    assert r.status == "review"


@pytest.mark.parametrize("name", ["../outside", "/outside.dat", "a/run", "..", ".", ""])
def test_no_traversal(tmp_path, name):
    with pytest.raises(ValueError):
        inspect_run(tmp_path, files={name: "table"})


def test_links_fifo_binary_encoding_and_partial_scan(tmp_path):
    (tmp_path / "COLVAR").symlink_to(tmp_path / "sensitive")
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "STATE")
    (tmp_path / "COLVAR.1").write_bytes(b"\xff")
    (tmp_path / "COLVAR.2").write_bytes(b"\x00")
    (tmp_path / "COLVAR.3").write_bytes(b"x" * (2**20 + 1))
    r = inspect_run(tmp_path)
    assert codes(r) >= {"file.skipped", "file.encoding", "file.format"}
    assert all(not s.complete and s.sha256 is None for s in r.files)


def test_file_modified_during_scan(tmp_path):
    data = tmp_path / "test"
    data.write_text("0\n")

    def changed(scan, lines):
        list(lines)
        data.write_text("new contents")

    r = inspect_run(tmp_path, adapters=[Adapter("test", ("test",), changed)])
    assert "file.changed" in codes(r)
    assert not r.files[0].complete


def test_demo_cli_and_return_codes(tmp_path, capsys):
    assert main(["demo", "--format", "json"]) == 0
    obj = json.loads(capsys.readouterr().out)
    assert obj["schema_version"] == "1.0"
    assert obj["status"] == "review"
    assert main(["demo", "--strict"]) == 1
    assert "COLVAR:5" in capsys.readouterr().out
    assert main(["check", str(tmp_path), "--strict"]) == 1
    with pytest.raises(SystemExit) as exc:
        main(["check", str(tmp_path), "--file", "unknown=file"])
    assert exc.value.code == 2


def test_escape_user_controlled_html(tmp_path):
    name = "COLVAR.<script>"
    r = setup_case(tmp_path, **{name: "#! FIELDS time <img>\n1 3"})
    html = html_report(r)
    assert "<script>" not in html and "<img>" not in html
    assert "&lt;script&gt;" in html and "&lt;img&gt;" in html


@pytest.mark.parametrize(
    ("unit", "dt", "plumed_unit", "print_dt", "error"),
    [
        ("metal", 0.00025, "fs", 10, False),
        ("real", 0.25, "ps", 0.01, False),
        ("metal", 0.00025, "ps", 10, True),
        ("lj", 1, "fs", 10, None),
    ],
)
def test_mean_print_interval(tmp_path, unit, dt, plumed_unit, print_dt, error):
    files = {
        "in.run": f"units {unit}\ntimestep {dt}\nfix pl all plumed plumedfile plumed.dat",
        "plumed.dat": f"UNITS TIME={plumed_unit}\nPRINT ARG=d STRIDE=40 FILE=COLVAR",
        "COLVAR": f"#! FIELDS time d\n0 2\n{print_dt} 3\n{2*print_dt} 4",
    }
    report = setup_case(tmp_path, **files)
    assert ("clock.interval" in codes(report)) == bool(error)
    assert ("cadence" in report.files[0].facts) == (error is not None)
    files["in.run"] += "\ntimestep 0.5"
    assert "cadence" not in setup_case(tmp_path, **files).files[0].facts
