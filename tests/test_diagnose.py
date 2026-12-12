"""Recover explicit stop events, retain the last thermo row and avoid silent choices."""
import json

import pytest
from mdoctor import advise, diagnose, inspect_run
from mdoctor.cli import main

EVENT = "Fix halt condition for fix-id guard met on step 220 with value 3.4e+1"
LOG = f"Step Temp\n200 300\n{EVENT}\n220 301\nLoop time of 1\nquit 1\nWARNING: allocated PlumedMain instances\n"
TABLE = "#! FIELDS time x y\n0 1 -1\n0.5 2 0\n1 3 1\n1.5 2"


def test_event_not_lost_at_thermo_boundary(tmp_path):
    log = tmp_path / "log.lammps"
    log.write_text(LOG)
    report = inspect_run(tmp_path)
    scan = report.files[0]
    assert report.status == "review" and scan.facts["thermo_rows"] == 2
    assert scan.facts["last_step"] == 220 and scan.facts["warning_lines"] == 1
    assert scan.facts["first_halt"] == dict(fix="guard", line=3, step=220, value=34)
    assert scan.findings[0].line == 3 and scan.findings[0].code == "lammps.halt"
    assert advise(report.to_dict())["selected"]["action"] == "inspect_failure"
    r = diagnose(log)
    assert r["logs"][0]["quit"]["code"] == 1
    assert r["logs"][0]["plugin_warning_offset"] > r["logs"][0]["halt"]["offset"]
    assert advise(r)["selected"]["value"] == 220


def test_mixed_declarations_and_ambiguous_candidates(tmp_path, capsys):
    (tmp_path / "screen.log").write_text(LOG)
    (tmp_path / "in.run").write_text("fix guard all halt 20 v_max > 30 error soft message yes\n")
    (tmp_path / "plumed.dat").write_text(
        "UNITS TIME=ps\nw: UPPER_WALLS ARG=x KAPPA=2 STRIDE=4\nPRINT FILE=COLVAR ARG=x,y STRIDE=10\n"
    )
    (tmp_path / "COLVAR").write_text(TABLE)
    (tmp_path / "extra.dat").write_text("time q\n0 1\n")
    original = {p: p.read_bytes() for p in tmp_path.iterdir()}
    r = diagnose(tmp_path)
    assert r["table"] is None and r["candidates"] == ["COLVAR", "extra.dat"]
    assert r["guards"][0]["every"] == "20" and r["guards"][0]["threshold"] == "30"
    assert r["intermittent_restraints"][0]["label"] == "w"
    cmd = ["diagnose", str(tmp_path), "--table", "COLVAR"]
    assert main(cmd + ["--format", "json"]) == 0
    p = json.loads(capsys.readouterr().out)["table"]
    assert p["time_unit"] == "ps" and p["spacing_hint"] == 0.5
    assert main(cmd + ["--format", "html"]) == 0
    html = capsys.readouterr().out
    assert "after the observed halt" in html and "step 220" in html
    assert original == {p: p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize("name", ["../test", "/tmp/table", "sub/hidden", ".", "..", ""])
def test_table_is_direct_child(tmp_path, name):
    with pytest.raises(ValueError):
        diagnose(tmp_path, table=name)


@pytest.mark.parametrize(
    "clock,meta,unit",
    [
        ("time", "", "unknown"),
        ("time", "#! SET time_unit fs\n", "fs"),
        ("time", "#! SET time_unit ps\n#! SET time_unit fs\n", "unknown"),
        ("Step", "", "step"),
        ("TimeStep", "#! SET time_unit ns\n", "unknown"),
    ],
)
def test_clock(tmp_path, clock, meta, unit):
    p = tmp_path / "simple.txt"
    p.write_text(meta + f"# {clock} x\n0 1\n1 1\n2 1\n")
    for path in (p, tmp_path):
        t = diagnose(path)["table"]
        assert (t["time_unit"] or "unknown") == unit and t["spacing_hint"] == 1


def test_tail_is_bounded_and_partial_line_omitted(tmp_path):
    p = tmp_path / "log.lammps"
    p.write_text((EVENT + "\n") + "# filler\n" * 8000 + EVENT)
    assert "halt" not in diagnose(p)["logs"][0]
    with p.open("a") as f:
        f.write("\n")
    r = diagnose(p)["logs"][0]
    assert r["start"] > 0 and r["halt_count"] == 1
    assert p.read_bytes()[r["halt"]["offset"] :].decode() == EVENT + "\n"


def test_symlinks_and_irregular_rows(tmp_path):
    p = tmp_path / "COLVAR"
    p.write_text(TABLE.replace("0.5 ", "0.7 "))
    assert diagnose(p)["table"]["spacing_hint"] is None
    link = tmp_path / "link"
    link.symlink_to(p)
    assert diagnose(tmp_path, table="link")["table"] is None
    with pytest.raises(ValueError):
        diagnose(link)


@pytest.mark.parametrize("code,review", [(1, True), (0, False), (-2, True)])
def test_literal_quit_is_evidence_without_exit_inference(tmp_path, code, review):
    log = tmp_path / "log.lammps"
    log.write_text(f"Step Temp\n100 300\nLoop time of 1\nquit {code}\nquit 0\n")
    result = diagnose(log)
    assert ("first_nonzero_quit" in result["logs"][0]) is review
    assert any(f["code"] == "lammps.quit" for f in result["findings"]) is review
    assert (inspect_run(tmp_path).status == "review") is review


def test_reject_fractional_step_hint(tmp_path):
    file = tmp_path / "observations"
    file.write_text("Step x\n0 2\n0.5 3\n1 4\n")
    assert diagnose(file)["table"] is None


def test_explicit_custom_log_replaces_automatic_logs(tmp_path, capsys):
    (tmp_path / "engine.out").write_text(LOG)
    (tmp_path / "log.lammps").write_text("ERROR: unrelated older job\n")
    (tmp_path / "observations.dat").write_text(TABLE)
    args = ["diagnose", str(tmp_path), "--log", "engine.out", "--table", "observations.dat"]
    assert main(args + ["--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [s["name"] for s in report["logs"]] == ["engine.out"]
    assert report["logs"][0]["halt"]["step"] == 220
    assert report["table"]["name"] == "observations.dat"
    assert all(item["code"] != "lammps.error" for item in report["findings"])


@pytest.mark.parametrize("name", ["", ".", "..", "/log", "../other", "dir/log", "x\0y"])
def test_explicit_log_stays_in_directory(tmp_path, name):
    with pytest.raises(ValueError, match="--log"):
        diagnose(tmp_path, log=name)


def test_custom_sole_log_and_unreadable_selection(tmp_path):
    (tmp_path / "output").write_text(LOG)
    result = diagnose(tmp_path, log="output")
    assert result["status"] == "review"
    assert not any(f["code"] == "table.selection" for f in result["findings"])
    with pytest.raises(ValueError, match="distinct"):
        diagnose(tmp_path, log="output", table="output")
    (tmp_path / "copy").symlink_to(tmp_path / "output")
    for name in ("copy", "missing"):
        report = diagnose(tmp_path, log=name)
        assert report["logs"] == []
        assert report["findings"][0]["code"] == "log.unavailable"
