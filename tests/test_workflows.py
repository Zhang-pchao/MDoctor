"""Exercise the actual parsers, output renderers and external evaluation protocol."""
import json
from importlib.resources import files

import pytest
from mdoctor.benchmark import benchmark, exercises
from mdoctor.cli import main
from mdoctor.io import load_json, parse_json
from mdoctor.model import VERSION

EX = files("mdoctor").joinpath("example")


def run(capsys, *cmd, fmt="json"):
    assert main([str(a) for a in cmd] + ["--format", fmt]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    return json.loads(captured.out) if fmt == "json" else captured.out


def put(folder, name, obj):
    path = folder / name
    path.write_text(json.dumps(obj))
    return path


def test_full_walkthrough(capsys):
    report = run(capsys, "walkthrough")
    assert report["tool_version"] == VERSION
    sample, advice, event, pair, bench = report["examples"]
    assert sample["sources"][0]["estimate"]["delta_f_kj_mol"] == -1
    assert advice["selected"]["action"] == "audit_weights"
    assert event["threshold_hits"] == 2 and event["sampled_threshold_hits"] == 0
    assert pair["median_gain"] == 3 and pair["execution_authorized"] is False
    assert bench["cases"] == 12
    html = run(capsys, "walkthrough", fmt="html")
    assert html.count("<details>") == 5 and "default-src 'none'" in html
    assert "Synthetic" in run(capsys, "walkthrough", fmt="text")


@pytest.mark.parametrize(
    "cmd",
    [
        ["sample", EX / "objective.json", EX / "trace.dat"],
        [
            "events",
            EX / "events.jsonl",
            "--field",
            "max_force",
            "--threshold",
            "4",
            "--stride",
            "3",
        ],
        ["experiment", EX / "experiment.json"],
        ["experiment", EX / "experiment.json", "--results", EX / "paired.json"],
        ["benchmark"],
        ["benchmark", "--export"],
    ],
)
def test_all_modes(capsys, cmd):
    assert run(capsys, *cmd)["kind"]
    assert "MDoctor" in run(capsys, *cmd, fmt="text")
    assert "<details>" in run(capsys, *cmd, fmt="html")


def test_m1_to_external_and_escape(capsys, tmp_path):
    report = put(tmp_path, "demo", run(capsys, "demo"))
    menu = run(capsys, "advise", report, "--goal", "Can I join <script>this</script>?")
    decision = put(tmp_path, "decision", menu["choices"][0])
    assert run(capsys, "advise", report, "--decision", decision)["policy"] == "external"
    html = run(capsys, "advise", report, "--goal", menu["goal"], fmt="html")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "Evidence" in run(capsys, "advise", report, fmt="text")


def test_events_to_advice(capsys, tmp_path):
    report = run(capsys, "events", EX / "events.jsonl", "--field", "max_force", "--threshold", "4")
    selected = run(capsys, "advise", put(tmp_path, "events", report))["selected"]
    assert selected["action"] == "check_cadence" and selected["value"] == 9


@pytest.mark.parametrize(
    "text", ['{"x":2,"x":3}', "NaN", "1e987", "[NaN]", "[" * 2000 + "]" * 2000]
)
def test_strict_json(text):
    with pytest.raises(ValueError):
        parse_json(text)


def test_consistent_depth_limit():
    assert isinstance(parse_json("[" * 64 + "]" * 64), list)
    with pytest.raises(ValueError, match="64 levels"):
        parse_json('{"key":' * 65 + "null" + "}" * 65)


def test_explicit_input_protection(tmp_path):
    target = put(tmp_path, "data", {})
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        load_json(link)
    target.write_text(" " * 1048577)
    with pytest.raises(ValueError):
        load_json(target)


@pytest.mark.parametrize("value", [None, [], {}, {"schema_version": "bogus"}])
def test_invalid_request_is_usage_error(value, tmp_path, capsys):
    path = put(tmp_path, "bad", value)
    with pytest.raises(SystemExit) as raised:
        main(["advise", str(path)])
    assert raised.value.code == 2
    assert "Traceback" not in capsys.readouterr().err


def test_export_and_rescore(capsys, tmp_path):
    cases = run(capsys, "benchmark", "--export")["cases"]
    assert len(cases) == 12 and all("expected" not in c and "selected" not in c for c in cases)
    answers = {c["id"]: c["choices"][0] for c in cases}
    score = run(capsys, "benchmark", "--responses", put(tmp_path, "response", answers))["summary"]
    assert score["external"] == score["first_listed"]
    assert score["first_listed"]["correct"] == 6 and score["rules"]["correct"] == 9
    assert score["external"]["attempted"] == 12


def test_abstention_and_invalid_responses():
    menu = exercises()
    answers = {c["id"]: None for c in menu}
    scores = benchmark(answers)["summary"]["external"]
    assert scores == {"correct": 0, "attempted": 0, "abstained": 12, "false_clearances": 0}
    with pytest.raises(ValueError):
        benchmark({})
    with pytest.raises(ValueError):
        benchmark(dict(answers, extra=None))
    answers[menu[0]["id"]] = menu[1]["choices"][0]
    with pytest.raises(ValueError):
        benchmark(answers)
