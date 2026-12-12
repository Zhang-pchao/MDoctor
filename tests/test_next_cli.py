"""Packaged user workflows and score integrity."""
import json
from importlib.resources import files

import pytest
from mdoctor.cli import main
from mdoctor.evaluation import evaluate_trial, export_trial

EX = files("mdoctor").joinpath("example")
DATA = EX.joinpath("study.json")


def execute(cap, *args, fmt="json"):
    assert main([str(x) for x in args] + ["--format", fmt]) == 0
    captured = cap.readouterr()
    assert not captured.err
    return json.loads(captured.out) if fmt == "json" else captured.out


@pytest.mark.parametrize(
    "cmd",
    [
        ("trial", DATA),
        ("trial", DATA, "--export", "--masked", "--collapse"),
        ("review", EX, "--goal", "Check for a restart problem", "--request"),
        (
            "review",
            EX,
            "--objective",
            EX / "objective.json",
            "--table",
            "trace.dat",
            "--trace",
            "events.jsonl",
            "--field",
            "max_force",
            "--threshold",
            "4",
            "--stride",
            "3",
        ),
        ("calibrate",),
    ],
)
def test_portable_commands(cmd, capsys):
    assert execute(capsys, *cmd)["kind"]
    assert "MDoctor" in execute(capsys, *cmd, fmt="text")
    assert "<details>" in execute(capsys, *cmd, fmt="html")


def test_xvg_and_replicate_cli(capsys, tmp_path):
    p = tmp_path / "x.xvg"
    p.write_text(
        '@ xaxis label "Time (ps)"\n@ yaxis label "Distance (nm)"\n0 0.3\n0.4 0.6\n0.8 0.3\n'
    )
    assert execute(capsys, "xvg", p)["rows"] == 3
    assert "Saved-row mean" in execute(capsys, "xvg", p, fmt="text")
    assert "Distance" in execute(capsys, "xvg", p, fmt="html")
    s = execute(capsys, "sample", EX / "objective.json", EX / "trace.dat")
    file = tmp_path / "sampling.json"
    file.write_text(json.dumps(s))
    assert execute(capsys, "replicates", file, "--independent")["status"] == "withheld"
    assert "withheld" in execute(capsys, "replicates", file, fmt="html")


def test_cross_question_response_rejected(tmp_path, capsys):
    q = execute(capsys, "review", EX, "--goal", "restart?", "--request")
    selection = tmp_path / "choice.json"
    selection.write_text(json.dumps(q["choices"][0]))
    assert (
        execute(capsys, "review", EX, "--goal", "restart?", "--decision", selection)["policy"]
        == "external"
    )
    with pytest.raises(SystemExit) as error:
        main(["review", str(EX), "--goal", "a different goal", "--decision", str(selection)])
    assert error.value.code == 2


def test_opaque_masked_repetition_control():
    study = json.loads(DATA.read_text())
    with pytest.raises(ValueError):
        export_trial(study, collapse=True)
    packet = export_trial(study, collapse=True, masked=True)
    assert len(packet["cases"]) == 1
    t = packet["cases"][0]
    assert t["goal"] is None and t["id"] not in {"run", "restart", "rate"}
    assert all(set(c) == {"action", "value"} for c in t["choices"])
    answer = {
        "packet_sha256": packet["packet_sha256"],
        "answers": {t["id"]: 0},
        "cost": dict(tokens=None, review_seconds=None, wall_seconds=None),
    }
    result = evaluate_trial(study, answer, masked=True, collapse=True)
    assert result["questions_shown"] == 1
    assert result["cases"] == 3 and result["summary"]["external"]["matches"] == 1
    assert len({r["actions"]["external"] for r in result["scores"]}) == 1
    with pytest.raises(ValueError):
        evaluate_trial(study, answer, masked=True, collapse=False)


def test_simple_question_aware_baseline(capsys):
    results = execute(capsys, "trial", DATA)["summary"]
    assert results["checklist"]["matches"] == 3
    assert results["checklist"]["correct_abstentions"] == 1
