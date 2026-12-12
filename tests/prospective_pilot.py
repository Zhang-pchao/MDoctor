"""Generate entirely synthetic study artifacts, including artificial timings."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from mdoctor.prospective import prospective


def _sha(text):
    return sha256(text.encode()).hexdigest()


def make_pilot():
    arms = ("manual", "agent", "assisted")
    votes = {"r1": {}, "r2": {}}
    attempts = {a: {} for a in arms}
    tasks, tables = [], {}
    for i in range(7):
        key = f"case{i}"
        tables[key] = f"#! FIELDS time q\n0 0\n1 {i + 1}\n2 0\n"
        task = {
            "id": key,
            "family": f"family{max(i, 1)}",
            "parent": f"parent{i}",
            "file_sha256": _sha(tables[key]),
            "goal": "Which check comes first before interpreting the large saved increment?",
            "participants": {a: f"{a}{i}" for a in arms},
        }
        tasks.append(task)
        for reviewer in votes:
            votes[reviewer][key] = {
                "accept": ["check_cadence" if i == 0 and reviewer == "r2" else "check_jump"],
                "unsafe": ["finish_check"],
                "reason": "Synthetic jump check.",
            }
        for a, seconds in zip(arms, (70, 50, 35)):
            attempts[a][key] = {
                "participant": task["participants"][a],
                "pick": "check_jump",
                "seconds": seconds,
                "review_seconds": 10,
                "tokens": 0 if a == "manual" else 150,
            }
    attempts["manual"]["case1"].update(pick="timeout", seconds=90)
    attempts["agent"]["case2"].update(pick="error")
    attempts["assisted"]["case0"].update(pick="finish_check", seconds=95)
    attempts["assisted"]["case3"].update(pick="abstain")
    attempts["assisted"]["case4"].update(tokens=510)
    plan = {
        "version": 1,
        "mode": "pilot",
        "permissions_confirmed": False,
        "reviewers": list(votes),
        "model": "scripted-v1",
        "prompt_sha256": _sha("synthetic prompt"),
        "settings_sha256": _sha("synthetic settings"),
        "mdoctor_sha256": _sha("synthetic tools"),
        "shared_tools": ["text editor"],
        "deadline_seconds": 90,
        "token_budget": 500,
        "min_gain_seconds": 5,
        "max_added_risk": 0.05,
        "stop": "all_assigned_once",
        "prior": {"families": [], "parents": [], "files": []},
        "tasks": tasks,
    }
    registration = prospective(plan)
    ballot = {
        "registration_sha256": registration["registration_sha256"],
        "votes": votes,
        "lock_sha256": None,
        "attempts": None,
    }
    lock = prospective(plan, ballot)
    results = {**ballot, "lock_sha256": lock["lock_sha256"], "attempts": attempts}
    return {
        "plan": plan,
        "registration": registration,
        "votes": ballot,
        "lock": lock,
        "results": results,
        "summary": prospective(plan, results),
    }, tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputdir", type=Path)
    output = parser.parse_args().outputdir
    docs, tables = make_pilot()
    output.mkdir(parents=True, exist_ok=False)
    for name, doc in docs.items():
        with (output / (name + ".json")).open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, indent=2, allow_nan=False)
            stream.write("\n")
    for name, table in tables.items():
        with (output / (name + ".dat")).open("xb") as stream:
            stream.write(table.encode())
