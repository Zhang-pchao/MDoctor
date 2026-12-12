"""Create synthetic timing fixtures. No people, models or real timings are involved."""
import argparse
import json
from importlib.resources import files
from pathlib import Path

from mdoctor.panel import panel_packet
from mdoctor.usability import bind_usability
from panel_pilot import LABELS, response

PROTOCOL = {
    "version": 1,
    "baseline": "first",
    "candidate": "alpha",
    "deadline_seconds": 120,
    "min_gain_seconds": 10,
    "max_added_risk": 0.05,
}


def scripted(packet):
    policy = packet["participant"]
    answers = {}
    for i, task in enumerate(packet["tasks"]):
        actions = [opt["action"] for opt in task["options"]]
        picks = {
            "first": 0,
            "alpha": actions.index(min(a for a in actions if a != "abstain")),
            "abstain": actions.index("abstain"),
        }
        # Test constants exercise deadline, late and timeout paths.
        seconds = 15 * (i + 1)
        row = dict(pick=picks[policy], seconds=seconds, tokens=None, review_seconds=None)
        if i == 0 and policy == "alpha":
            row.update(pick=None, seconds=PROTOCOL["deadline_seconds"])
        answers[task["id"]] = row
    return {**{k: packet[k] for k in ("packet_sha256", "participant", "role")}, "answers": answers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputdir", type=Path, metavar="OUTPUTDIR")
    output = parser.parse_args().outputdir
    path = files("mdoctor").joinpath("example", "panel.json")
    reg = json.loads(path.read_text(encoding="utf-8"))
    keys = {case["goal"]: case["id"] for case in reg["cases"]}
    if reg["mode"] != "pilot" or set(keys.values()) != LABELS.keys():
        parser.error("Expected the synthetic pilot fixture.")
    reg["policies"] = {
        "first": "Synthetic first displayed index, artificial timestamps",
        "alpha": "Synthetic alphabetical check, artificial timestamps and one timeout",
        "abstain": "Synthetic abstention, artificial timestamps",
    }
    reg["masked_policies"] = []
    registry = bind_usability(reg, PROTOCOL)
    votes = [response(panel_packet(registry, name), keys) for name in reg["reviewers"]]
    docs = {"registry": registry, "protocol": PROTOCOL}
    for vote in votes:
        docs[vote["participant"]] = vote
    for name in reg["policies"]:
        docs[name] = scripted(panel_packet(registry, name, votes=votes))
    output.mkdir(parents=True, exist_ok=True)
    paths = {output / (name + ".json"): doc for name, doc in docs.items()}
    if any(p.exists() for p in paths):
        parser.error("Use a new directory for this synthetic pilot.")
    for p, doc in paths.items():
        with p.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
