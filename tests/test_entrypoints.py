"""Cross-workflow checks for the operator and agent entry points."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import mdoctor
import pytest
from mdoctor.agent_server import Session
from mdoctor.cli import main

EX = Path(mdoctor.__file__).parent / "example"
CV = EX / "cv.dat"
OPTIONS = [
    "--interval",
    "1",
    "--field",
    "q",
    "--a",
    "-2",
    "-0.5",
    "--b",
    "0.5",
    "2",
    "--reference",
    "label",
]
STATES = {"A": [-2, -0.5], "B": [0.5, 2]}


def test_first_look(tmp_path):
    (tmp_path / "in.run").write_text(
        "units metal\npair_style deepmd/kk model.pb\nfix f all plumed plumedfile not_here.dat\n"
    )
    (tmp_path / "plumed.dat").write_text(
        "LOAD FILE=fake.so\nb: OPES_METAD ARG=x,y PACE=0\nPRINT ARG=x STRIDE=-1 FILE=COLVAR\n"
    )
    (tmp_path / "COLVAR").write_text("#! FIELDS time x\n0 1\n2 4\n4 9\n5 ")
    report = mdoctor.start_run(tmp_path, field="z")
    assert report["status"] == "review"
    codes = {f["code"] for f in report["findings"]}
    assert {
        "input.field",
        "input.cv_unrecorded",
        "input.cadence",
        "input.link",
        "plumed.external",
        "table.field",
    } <= codes
    assert report["inventory"][0]["spacing_hint"] == 2.0
    assert not any("unseen" in c for c in codes)
    assert mdoctor.advise(report)["selected"]["action"] == "verify_record"


def test_prelaunch(tmp_path):
    (tmp_path / "plumed.dat").write_text(
        "b: OPES_METAD ARG=q PACE=5\nPRINT ARG=q,b.bias STRIDE=2 FILE=COLVAR\n"
    )
    r = mdoctor.start_run(tmp_path, field="q")
    assert r["findings"] == [] and r["status"] == "inspected"
    assert mdoctor.advise(r)["selected"]["action"] == "verify_setup"
    assert "COLVAR" not in [f["name"] for f in r["inventory"]]


@pytest.mark.parametrize(
    "text,code",
    [
        ("PRINT ARG=* FILE=x", "input.dynamic_print"),
        ("q: DISTANCE ATOMS=1,2", "input.no_print"),
        ("b: METAD ARG=z PACE=1\nPRINT ARG=q", "input.cv_unrecorded"),
        ("PRINT ARG=q STRIDE=0", "input.cadence"),
    ],
)
def test_declarations(tmp_path, text, code):
    (tmp_path / "plugin").write_text(text + "\n")
    r = mdoctor.start_run(tmp_path, files={"plugin": "plumed_input"}, field="q")
    assert code in [f["code"] for f in r["findings"]]


@pytest.mark.parametrize(
    "body",
    ["", "\x00\n", "t q\n", "time q q\n", "time q\n1 nan\n", "time q\n0\n", "time q\n1 invalid\n"],
)
def test_no_header_inference(tmp_path, body):
    (tmp_path / "COLVAR").write_text(body)
    r = mdoctor.start_run(tmp_path)
    assert r["findings"][0]["code"] == "preview.unavailable"


def test_no_recursion_or_execution(tmp_path):
    nested = tmp_path / "other"
    nested.mkdir()
    (nested / "COLVAR").write_bytes(CV.read_bytes())
    assert mdoctor.start_run(tmp_path)["status"] == "inconclusive"
    (tmp_path / "COLVAR").symlink_to(nested / "COLVAR")
    (tmp_path / "input.xvg").write_bytes(b"\0")
    (tmp_path / "in.run").write_bytes(b"x" * (2**20 + 1))
    r = mdoctor.start_run(tmp_path)
    assert len(r["inventory"]) == 3
    assert len(r["findings"]) == 2
    assert r["inventory"][-1]["selection"] == "name_only"
    with pytest.raises(ValueError):
        Session(tmp_path / "COLVAR", field="q", interval=1)


def test_preview_multiple_tables(tmp_path):
    (tmp_path / "model_devi.out").write_text("# step max_force\n0 2\n1 3\n2 3\n")
    (tmp_path / "COLVAR").write_text("time q\n0 2\n1 2\n3 3\n")
    r = mdoctor.start_run(tmp_path, field="q")
    assert [i["code"] for i in r["findings"]] == ["table.cadence"]
    assert r["inventory"][1]["spacing_hint"] == 1
    assert r["inventory"][0]["spacing_hint"] is None


@pytest.mark.parametrize("files", [{}, {"../xx": "table"}, {"x": "other"}, {"": "table"}])
def test_no_arbitrary_input(tmp_path, files):
    with pytest.raises(ValueError):
        mdoctor.start_run(tmp_path, files=files)


def test_watch_combined(tmp_path):
    path = tmp_path / "data"
    path.write_bytes(CV.read_bytes())
    opts = dict(field="q", interval=1, reference="label", states=STATES)
    prior = mdoctor.monitor(path, **opts)
    assert prior["cv"]["support"]["round_trips"] == 1
    with path.open("ab") as f:
        f.write(b"0 1 1\n1 -1 0\n2 0")
    new = mdoctor.monitor(path, previous=prior, **opts)
    assert new["status"] == "review"
    assert new["cv"]["support"]["round_trips"] == 0
    assert new["suffix_rows"] == 2 and new["cv"]["sha256"] == new["suffix_sha256"]
    assert new["partial_bytes"] == 3
    assert mdoctor.advise(new)["selected"]["action"] == "check_lineage"
    new["cv"]["rows"] = 44
    with pytest.raises(ValueError):
        mdoctor.monitor(path, previous=new, **opts)


def test_dwell_grid(capsys):
    r = mdoctor.monitor(CV, field="q", interval=1, states=STATES, dwell_grid=[2, 1, 1, 0])["cv"]
    assert [v["round_trips"] for v in r["dwell_sensitivity"]] == [1, 1, 0]
    assert r["support"]["round_trips"] == 1 and r["status"] == "review"
    assert mdoctor.advise(r)["selected"]["ref"] == "/dwell_sensitivity/2/round_trips"
    assert main(["cv", str(CV), *OPTIONS, "--dwell-grid", "1", "2"]) == 0
    assert "Dwell 2" in capsys.readouterr().out


@pytest.mark.parametrize("grid", [[False], [], [0], [-1], [float("inf")], list(range(10))])
def test_invalid_dwell_grid(grid):
    with pytest.raises(ValueError):
        mdoctor.analyze_cv(CV, field="q", interval=1, states=STATES, dwell_grid=grid)


def test_too_few(tmp_path):
    p = tmp_path / "one"
    p.write_text("time q\n0 1\n1 ")
    r = mdoctor.monitor(p, field="q", interval=1, cv=True)
    assert r["cv"] is None and r["status"] == "inconclusive"
    assert mdoctor.advise(r)["selected"]["action"] == "request_evidence"


def test_short_menu_and_priorities(capsys):
    assert main([]) == 0
    assert "mdoctor start" in capsys.readouterr().out
    opts = dict(field="q", interval=1, rows=6, states=STATES)
    r = mdoctor.monitor(CV, **opts)
    assert mdoctor.advise(r)["selected"]["action"] == "review_support"
    r = mdoctor.monitor(CV, max_jump=1, **opts)
    assert mdoctor.advise(r)["selected"]["action"] == "check_jump"


def test_cli(capsys):
    for args in [
        ["start", str(EX), "--file", "table=cv.dat"],
        ["cv", str(CV), *OPTIONS],
        ["watch", str(CV), "--rows", "6", *OPTIONS],
    ]:
        for fmt in ["text", "html", "json"]:
            assert main([*args, "--format", fmt]) == 0
            out = capsys.readouterr().out
            assert out.strip()
            if fmt == "json":
                assert mdoctor.advise(json.loads(out))["choices"]
    assert main(["skill", "--path"]) == 0
    p = Path(capsys.readouterr().out.strip())
    assert (p / "agents/openai.yaml").is_file()
    assert main(["skill"]) == 0
    assert capsys.readouterr().out.strip() == (p / "SKILL.md").read_text().strip()


def test_repeated(capsys, monkeypatch):
    monkeypatch.setattr("mdoctor.cli.time.sleep", lambda x: None)
    assert (
        main(["watch", str(CV), *OPTIONS, "--count", "2", "--every", "1", "--format", "json"]) == 0
    )
    r = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert [x["progress"] for x in r] == ["baseline", "unchanged"]


@pytest.mark.parametrize(
    "args",
    [
        ["--every", "0"],
        ["--count", "-1"],
        ["--count", "2"],
        ["--count", "2", "--every", "nan"],
        ["--count", "2", "--every", "1", "--format", "html"],
        ["--b", "0", "1"],
    ],
)
def test_invalid_repeated(args):
    with pytest.raises(SystemExit):
        main(["watch", str(CV), "--interval", "1", "--field", "q", *args])


def test_stdin(monkeypatch, capsys):
    r = mdoctor.monitor(CV, field="q", interval=1, states=STATES, rows=6)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(r).encode())))
    assert main(["advise", "-", "--goal", "Which state returned?", "--format", "json"]) == 0
    choices = json.loads(capsys.readouterr().out)["choices"]
    assert any(x["value"] == 0 and x["action"] == "review_support" for x in choices)


def test_session(tmp_path):
    path = tmp_path / "obs.dat"
    path.write_bytes(CV.read_bytes())
    session = Session(path, field="q", interval=1, states=STATES)
    with pytest.raises(ValueError):
        session.choices("unknown", "What happened?")
    report = session.observe()
    assert "path_id" not in report and str(tmp_path) not in str(report)
    req = session.choices(report["report_sha256"], "Is there support?")
    key = req["menu_sha256"]
    for n in [False, -1, 99, 0.0]:
        with pytest.raises(ValueError):
            session.choose(key, n)
    assert session.choose(key, None)["abstained"]
    assert session.choose(key, 0)["selected"] == req["choices"][0]
    session.choices(report["report_sha256"], "Changed?")
    with pytest.raises(ValueError):
        session.choose(key, 0)
    path.unlink()
    with pytest.raises(ValueError):
        session.observe()
    with pytest.raises(ValueError):
        session.choices(report["report_sha256"], "Now?")


def test_pilot(tmp_path, capsys):
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("usability_pilot.py")), str(tmp_path)],
        check=True,
    )
    args = [
        "usability",
        str(tmp_path / "registry.json"),
        str(tmp_path / "protocol.json"),
        "--votes",
        str(tmp_path / "r1.json"),
        str(tmp_path / "r2.json"),
    ]
    for arm in ("alpha", "first", "abstain"):
        args.extend(["--response", str(tmp_path / (arm + ".json"))])
    for fmt in ("html", "text", "json"):
        assert main([*args, "--format", fmt]) == 0
        assert "pilot" in capsys.readouterr().out


@pytest.mark.parametrize(
    "options", [("demo",), ("assess", "--example"), ("walkthrough", "--format", "html")]
)
def test_redirected_reports_are_utf8_even_under_legacy_encodings(options):
    run = subprocess.run(
        [sys.executable, "-m", "mdoctor", *options],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        check=True,
    )
    text = run.stdout.decode("utf-8")
    assert any(ord(c) > 127 for c in text)
    if "html" in options:
        assert "utf-8" in text.lower()
