"""Distribution boundaries and independent known-answer checks."""
from copy import deepcopy
import json

from diagnostic_study import rehearse
import pytest
from mdoctor.assignment import assignment, assignment_rows
from mdoctor.evaluation import _hash
from mdoctor.prospective import prospective


@pytest.fixture()
def pilot(tmp_path):
    folder = tmp_path / "rehearsal"
    rehearse(folder)
    plan = json.loads((folder / "plan.json").read_text())
    return plan, folder / "table1.dat"


def test_known_answers(tmp_path):
    folder = tmp_path / "new"
    report = rehearse(folder)
    assert report["human_evaluation"] == "pending"
    assert not (folder / "results.json").exists()
    assert not (folder / "votes.json").exists()
    assert len(list(folder.glob("packet-*.json"))) == 15
    expected = [
        {"returns": [1, 0], "phases": [[1, 0], [1, 1]], "auc": 1},
        {"returns": [2, 0], "phases": [[2, 2], [1, 0]], "auc": 1},
        {"returns": [2, 2], "phases": [[2, 2], [2, 2]], "auc": None},
    ]
    for row, truth in zip(report["comparisons"], expected, strict=True):
        assert row["direct"] == row["mdoctor"] == truth
    with pytest.raises(FileExistsError):
        rehearse(folder)


@pytest.mark.parametrize("who", ["p11", "p12", "p13", "r1", "r2"])
def test_scope_and_privacy(pilot, who):
    plan, path = pilot
    plan["prior"]["families"] = ["excluded-private-family"]
    packet = assignment(plan, who, path)
    assert packet["questions"] == [plan["tasks"][0]["goal"]]
    assert packet["registration_sha256"] == prospective(plan)["registration_sha256"]
    assert packet["file_sha256"] == plan["tasks"][0]["file_sha256"]
    assert packet["packet_sha256"] == _hash(
        {k: v for k, v in packet.items() if k != "packet_sha256"}
    )
    assert all(isinstance(x, str) for row in assignment_rows(packet) for x in row)
    text = json.dumps(packet)
    assert plan["tasks"][1]["goal"] not in text
    for hidden in (
        "table1.dat",
        "excluded-private-family",
        "family1",
        "parent1",
        "task1",
        '"p11"',
        '"p12"',
        '"p13"',
        '"r1"',
        '"r2"',
        '"manual"',
        '"agent"',
        '"assisted"',
        "votes",
        "max_added_risk",
        "min_gain_seconds",
    ):
        assert hidden not in text
    assert ("settings" in packet) == who.startswith("p")
    if who.startswith("p"):
        assert packet["settings"]["deadline_seconds"] == 120
        assert packet["settings"]["shared_tools"] == ["text reader"]
    for key in ("prompt_sha256", "settings_sha256", "model", "token_budget"):
        assert (key in packet.get("settings", {})) == (who in ("p12", "p13"))
    assert ("mdoctor_sha256" in packet.get("settings", {})) == (who == "p13")


@pytest.mark.parametrize("who", ["P11", "missing", "p21"])
def test_unknown_or_wrong_file(pilot, who):
    plan, path = pilot
    with pytest.raises(ValueError):
        assignment(plan, who, path)


def test_exact_input_bytes_and_symlinks(pilot):
    plan, path = pilot
    alias = path.with_name("alias")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        assignment(plan, "p11", alias)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    for who in ("p11", "r1"):
        with pytest.raises(ValueError, match="digest"):
            assignment(plan, who, path)


def test_same_input_distinct_questions(pilot):
    plan, path = pilot
    extra = deepcopy(plan["tasks"][0])
    extra.update(id="more", goal="Separate question")
    extra["participants"] = {"manual": "m4", "agent": "a4", "assisted": "h4"}
    plan["tasks"].append(extra)
    assert assignment(plan, "r2", path)["questions"] == [plan["tasks"][0]["goal"], extra["goal"]]
    assert assignment(plan, "m4", path)["questions"] == [extra["goal"]]
    assert assignment(plan, "p11", path)["questions"] == [plan["tasks"][0]["goal"]]


def test_registration_changes_hidden_metadata(pilot):
    plan, path = pilot
    original = assignment(plan, "p11", path)
    plan["model"] = "changed"
    new = assignment(plan, "p11", path)
    assert original["settings"] == new["settings"]
    for key in ("packet_sha256", "registration_sha256"):
        assert original[key] != new[key]
    plan["tasks"][1]["participants"]["agent"] = "p11"
    with pytest.raises(ValueError, match="distinct"):
        assignment(plan, "p11", path)
