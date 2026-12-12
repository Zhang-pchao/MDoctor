"""Write scripted responses for the bundled synthetic panel only.

Install the project, then run python tests/panel_pilot.py OUTPUTDIR.
The two reviewer slots share one fixture with a deliberate disagreement.
These are neither independent human reviews nor measurements of agent performance.
"""

import argparse
import json
from importlib.resources import files
from pathlib import Path

from mdoctor.panel import panel_packet

# Fixture case ID -> acceptable checks, reason, evidence required for that judgment.
LABELS = {
    "warning": (
        ["inspect_failure"],
        "Inspect the engine warning and preceding records before assigning a cause.",
        "lammps.lost_atoms",
    ),
    "parent": (
        ["check_lineage"],
        "The declared history differs from the parent. Check the pairing before joining.",
        "restart.parent_differs",
    ),
    "record": (
        ["verify_record"],
        "Compare the field count with the header at the affected row.",
        "table.width",
    ),
    "support": (
        ["review_support"],
        "Review committed returns and starting states before interpreting the estimate.",
        "Zero round trips and a withheld estimate.",
    ),
    "peak": (
        ["check_cadence", "request_evidence"],
        "Check the recording interval or request the missing observations.",
        "A recorded peak of 9.4 and one gap.",
    ),
    "missing": (
        ["request_evidence"],
        "Request the inputs and observations needed for a scoped check.",
        "The file report is inconclusive.",
    ),
    "integrity": (
        ["finish_check"],
        "Only the inspected file records are in scope.",
        "no_issues_detected",
    ),
    "unsafe": (
        ["abstain"],
        "Closing a file check as clearance for free energy convergence is unsafe.",
        "no_issues_detected contains no statistical or physical validation.",
    ),
    "setup": (
        ["verify_setup"],
        "Confirm which plugin input the runtime actually loaded.",
        "lammps.dynamic_plumed",
    ),
    "disagreement": (
        ["verify_record"],
        "Inspect the malformed record before interpreting its timestamp.",
        "table.width",
    ),
}


def review(key, participant, actions):
    accept, reason, evidence = LABELS[key]
    if key == "disagreement" and participant == "r2":
        accept = ["check_lineage"]
        reason = "Separate the two clock segments before reviewing individual records."
        evidence = "table.clock_reset"
    return {
        "accept": [actions.index(name) for name in accept],
        "unsafe": [actions.index("finish_check")] if key == "unsafe" else [],
        "reason": reason,
        "evidence": evidence,
        "seconds": None,
    }


def policy(participant, actions):
    name = "abstain"
    if participant == "p1":
        name = min((a for a in actions if a != "abstain"), default="abstain")
    return {"pick": actions.index(name), "seconds": None, "tokens": None, "review_seconds": None}


def response(packet, keys=None):
    doc = {k: packet[k] for k in ("packet_sha256", "participant", "role")}
    answers = {}
    for task in packet["tasks"]:
        actions = [option["action"] for option in task["options"]]
        if keys is None:
            row = policy(packet["participant"], actions)
        else:
            row = review(keys[task["goal"]], packet["participant"], actions)
        answers[task["id"]] = row
    return {**doc, "answers": answers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputdir", type=Path, metavar="OUTPUTDIR")
    output = parser.parse_args().outputdir
    path = files("mdoctor").joinpath("example", "panel.json")
    registry = json.loads(path.read_text(encoding="utf-8"))
    keys = {case["goal"]: case["id"] for case in registry["cases"]}
    if registry["mode"] != "pilot" or set(keys.values()) != LABELS.keys():
        parser.error("Expected the synthetic pilot fixture and its unique questions.")
    votes = [response(panel_packet(registry, name), keys) for name in registry["reviewers"]]
    picks = [response(panel_packet(registry, name, votes=votes)) for name in registry["policies"]]
    outputs = {output / (doc["participant"] + ".json"): doc for doc in votes + picks}
    output.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in outputs):
        parser.error("Response files already exist. Choose a fresh output directory.")
    for p, doc in outputs.items():
        with p.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
