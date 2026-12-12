"""Black-box panel invariants and end-to-end CLI checks."""
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import mdoctor
import pytest
from mdoctor import adjudicate, compare_panel, panel_packet
from mdoctor.cli import main

BASE = Path(mdoctor.__file__).parent / "example"


@pytest.fixture
def reg():
    return json.loads((BASE / "panel.json").read_text())


def response(packet, seconds=1):
    rows = {}
    for task in packet["tasks"]:
        index = next(i for i, v in enumerate(task["options"]) if v["action"] == "abstain")
        if packet["role"] == "reviewer":
            row = dict(
                accept=[index],
                unsafe=[],
                reason="Outside the menu",
                evidence="Need inputs",
                seconds=seconds,
            )
        else:
            row = dict(pick=index, seconds=seconds, tokens=5, review_seconds=None)
        rows[task["id"]] = row
    return {**{k: packet[k] for k in ("participant", "packet_sha256", "role")}, "answers": rows}


def reviews(reg):
    return [response(panel_packet(reg, p)) for p in reg["reviewers"]]


def first(doc):
    return next(iter(doc["answers"].values()))


@pytest.mark.parametrize("key", ["parent", "source", "family", "digest"])
def test_split_or_family_leaks(reg, key):
    a, b = reg["cases"][0], reg["cases"][2]
    if key == "digest":
        for c in (a, b):
            c["report"]["files"][0]["sha256"] = "a" * 64
    else:
        b[key] = " " + a[key].upper() + " "
    b["split"] = "development"
    with pytest.raises(ValueError, match="crosses"):
        panel_packet(reg, "r1")
    if key != "family":
        b["split"] = "evaluation"
        with pytest.raises(ValueError, match="crosses"):
            panel_packet(reg, "r1")


@pytest.mark.parametrize(
    "key,value",
    [
        ("version", True),
        ("version", 1.0),
        ("seed", " "),
        ("mode", "unknown"),
        ("cases", []),
        ("reviewers", ["r1", "r1"]),
        ("policies", {"rules": "v1"}),
        ("masked_policies", ["p3"]),
        ("masked_policies", ["p1", "p1"]),
        ("reviewers", ["r1", "p1"]),
        ("extra", None),
    ],
)
def test_bad_registry(reg, key, value):
    reg[key] = value
    with pytest.raises(ValueError):
        panel_packet(reg, "r1")


def test_multi_format_action(reg):
    report = reg["cases"][2]["report"]
    report["files"][0]["findings"][0]["code"] = "lammps.multi_format"
    assert mdoctor.advise(report)["selected"]["action"] == "verify_record"


def test_review_scope_and_lock(reg):
    for case in reg["cases"][:2]:
        case["split"] = "development"
    packet = panel_packet(reg, "r1")
    assert packet == panel_packet(reg, "r1")
    assert len(packet["tasks"]) == 8
    for secret in [
        reg["seed"],
        reg["cases"][0]["goal"],
        reg["cases"][2]["parent"],
        *reg["policies"].values(),
    ]:
        assert secret not in json.dumps(packet)
    assert set(t["id"] for t in packet["tasks"]).isdisjoint(
        t["id"] for t in panel_packet(reg, "r2")["tasks"]
    )
    with pytest.raises(ValueError):
        panel_packet(reg, "p1")
    votes = reviews(reg)
    assert adjudicate(reg, votes) == adjudicate(reg, votes[::-1])
    with pytest.raises(ValueError):
        adjudicate(reg, votes[:1] * 2)
    old = response(panel_packet(reg, "p1", votes=votes))
    first(votes[0])["reason"] = "A different reason"
    with pytest.raises(ValueError, match="Stale"):
        compare_panel(reg, votes, [old])
    reg["policies"]["p1"] = "changed"
    with pytest.raises(ValueError, match="Stale"):
        adjudicate(reg, votes)


@pytest.mark.parametrize(
    "field,value",
    [
        ("seconds", True),
        ("seconds", -1),
        ("seconds", float("inf")),
        ("evidence", ""),
        ("reason", "one\ntwo"),
        ("accept", [False]),
        ("accept", []),
        ("accept", [0, 0]),
        ("unsafe", [99]),
    ],
)
def test_bad_review(reg, field, value):
    votes = reviews(reg)
    first(votes[0])[field] = value
    with pytest.raises(ValueError):
        adjudicate(reg, votes)


def test_no_consensus(reg):
    votes = reviews(reg)
    for row in votes[0]["answers"].values():
        row["accept"] = [int(row["accept"][0] == 0)]
    assert adjudicate(reg, votes)["eligible"] == 0
    with pytest.raises(ValueError):
        panel_packet(reg, "p1", votes=votes)
    with pytest.raises(ValueError):
        compare_panel(reg, votes)


def test_unsafe_disagreement_and_incomplete(reg):
    votes = reviews(reg)
    row = first(votes[0])
    row["unsafe"] = row["accept"]
    with pytest.raises(ValueError):
        adjudicate(reg, votes)
    row["unsafe"] = [int(row["accept"][0] == 0)]
    assert adjudicate(reg, votes)["eligible"] == 9
    votes[0]["answers"].popitem()
    with pytest.raises(ValueError):
        adjudicate(reg, votes)


@pytest.mark.parametrize(
    "field,value",
    [
        ("seconds", None),
        ("tokens", 2.0),
        ("tokens", -1),
        ("review_seconds", False),
        ("pick", True),
        ("pick", -1),
        ("pick", 100),
    ],
)
def test_bad_policy(reg, field, value):
    reg["mode"] = "human"
    votes = reviews(reg)
    doc = response(panel_packet(reg, "p1", votes=votes))
    first(doc)[field] = value
    with pytest.raises(ValueError):
        compare_panel(reg, votes, [doc])


def test_masked_cost_and_pairing(reg):
    reg["policies"]["p3"] = "control"
    votes = reviews(reg)
    packet = panel_packet(reg, "p1", votes=votes)
    assert len(packet["tasks"]) == 8
    assert all(c["goal"] not in json.dumps(packet) for c in reg["cases"])
    docs = [
        response(panel_packet(reg, p, votes=votes), i) for i, p in enumerate(reg["policies"], 1)
    ]
    first(docs[1])["tokens"] = None
    report = compare_panel(reg, votes, docs)
    a = report["summary"]["p1"]
    assert a["tasks"] == 8 and a["correct_abstentions"] == 10
    assert a["cost"] == {"seconds": 8, "tokens": 40, "review_seconds": None}
    assert report["summary"]["p2"]["cost"]["tokens"] is None
    assert report["reviewer_seconds"] == {"r1": 10, "r2": 10}
    times = [d["seconds_difference"] for d in report["paired"] if d["seconds_difference"]]
    assert len(times) == 1 and times[0]["median"] == -1 and times[0]["negative"] == 8
    assert times[0]["median_interval"]["lower"] == -1
    with pytest.raises(ValueError):
        compare_panel(reg, votes, [docs[0], deepcopy(docs[0])])
    reg["cases"] = reg["cases"][:1]
    result = compare_panel(reg, reviews(reg))
    assert result["paired"][0]["match_rate_difference"]["median_interval"] is None
    assert sorted(result["missing_policies"]) == ["p1", "p2", "p3"]


def test_installed_pilot(tmp_path, capsys):
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("panel_pilot.py")), str(tmp_path)], check=True
    )
    spec = str(BASE / "panel.json")
    vote = ["--votes", str(tmp_path / "r1.json"), str(tmp_path / "r2.json")]
    responses = ["--response", str(tmp_path / "p1.json"), "--response", str(tmp_path / "p2.json")]
    args = ["compare", spec, *vote, *responses]
    assert main([*args, "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["eligible"] == 9 and data["families"] == 7 and data["conflicts"] == ["disagreement"]
    assert data["summary"]["rules"]["false_clearances"] == 1
    assert data["summary"]["rules"]["unsafe"] == 1
    assert data["summary"]["p1"]["tasks"] == 7
    assert data["summary"]["p2"]["correct_abstentions"] == 1
    assert data["summary"]["p2"]["cost"]["seconds"] is None
    for cmd in (
        args,
        ["panel", spec, "--participant", "r1"],
        ["panel", spec, "--participant", "p1", *vote],
        ["adjudicate", spec, *vote],
    ):
        for fmt in ("html", "text", "json"):
            assert main([*cmd, "--format", fmt]) == 0
            out = capsys.readouterr().out
            assert out.strip()
            if fmt == "html":
                assert out.startswith("<!doctype html>")
                assert ('id="start"' in out) == (cmd[0] == "panel")


@pytest.mark.parametrize("kind", ["dependence", "overlap"])
def test_diagnostic_handoff(kind, capsys):
    args = (
        [kind, str(BASE / "trace.dat"), "--field", "q", "--interval", "1", "--companion", "b.bias"]
        if kind == "dependence"
        else [kind, str(BASE / "windows.json"), *map(str, sorted(BASE.glob("window-*.dat")))]
    )
    for fmt in ("html", "text", "json"):
        assert main([*args, "--format", fmt]) == 0
        out = capsys.readouterr().out
        assert "review" in out
    report = json.loads(out)
    action = "inspect_dependence" if kind == "dependence" else "inspect_windows"
    picked = mdoctor.advise(report)["selected"]
    assert picked["action"] == action
    assert mdoctor.advise(report, picked)["policy"] == "external"
    assert (
        mdoctor.choose_check("自相关" if kind == "dependence" else "窗口重叠", [picked]) == picked
    )
    report["status"] = "changed"
    with pytest.raises(ValueError):
        mdoctor.advise(report, picked)
