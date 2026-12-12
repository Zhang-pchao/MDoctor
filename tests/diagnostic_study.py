"""Offline rehearsal with matched arithmetic. No votes, agents, people or timings."""
import argparse
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path

from mdoctor import cv
from mdoctor.assignment import assignment
from mdoctor.io import Source
from mdoctor.prospective import prospective

PROMPT = (
    "For linear q sampled every 1 ps, use A [-2,-0.5) and B [0.5,2). "
    "Count returns at dwell 0 and 1 ps. For dwell 0 compare both stride-2 phases "
    "with endpoint-matched dense slices. Can label 1 outrank 0 (2 means unassigned)? "
)
# Synthetic q codes m, x and p stand for -1, 0 and +1 respectively.
CASES = [
    ("mmxpxmm", "0021200", "Would requiring some residence remove the only return?"),
    ("mxpxmxpxmx", "0212021202", "Would the recording phase affect the presence of returns?"),
    ("mmppmmppmm", "0000200002", "Can we establish discrimination when q often returns?"),
]


def _encode(q, labels):
    values = {"m": -1, "p": 1, "x": 0}
    return (
        "#! FIELDS time q label\n"
        + "".join(f"{i} {values[v]} {z}\n" for i, (v, z) in enumerate(zip(q, labels, strict=True)))
    ).encode()


def raw_solver(data):
    """Direct pair enumeration and run compression on the integer fixture."""
    rows = [tuple(map(int, line.split())) for line in data.splitlines()[1:]]

    def count(records, dwell=0):
        visits = []
        for value, run in groupby(records, key=lambda row: row[1]):
            times = [row[0] for row in run]
            if value and times[-1] - times[0] >= dwell:
                visits.append(value)
        alternating = [v for v, _ in groupby(visits)]
        return max(0, (len(alternating) - 1) // 2)

    zeros = [x for _, x, k in rows if k == 0]
    ones = [x for _, x, k in rows if k == 1]
    ranks = [(y > x) + 0.5 * (x == y) for x in zeros for y in ones]
    phases = []
    for phase in range(2):
        sample = [r for r in rows if r[0] % 2 == phase]
        dense = [r for r in rows if sample[0][0] <= r[0] <= sample[-1][0]]
        phases.append([count(dense), count(sample)])
    return {
        "returns": [count(rows), count(rows, 1)],
        "phases": phases,
        "auc": sum(ranks) / len(ranks) if ranks else None,
    }


def core_solver(data):
    """Replay exactly the same questions through the installed CV reader."""
    header, *rows = data.splitlines(keepends=True)

    def screen(sample, interval=1):
        return cv.analyze_cv(
            Source(BytesIO(header + b"".join(sample)), "sample.dat"),
            field="q",
            states={"A": [-2, -0.5], "B": [0.5, 2]},
            interval=interval,
            reference="label",
            dwell_grid=[1],
        )

    report = screen(rows)
    phases = []
    for offset in range(2):
        sparse = rows[offset::2]
        dense = rows[offset : offset + 2 * len(sparse) - 1]
        phases.append(
            [
                screen(dense)["support"]["round_trips"],
                screen(sparse, 2)["support"]["round_trips"],
            ]
        )
    return {
        "returns": [r["round_trips"] for r in report["dwell_sensitivity"]],
        "phases": phases,
        "auc": report["reference"]["auc"],
    }


def _save(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, allow_nan=False, sort_keys=True)
        output.write("\n")


def rehearse(destination):
    destination.mkdir(parents=True, exist_ok=False)
    tasks = []
    for i, (q, labels, question) in enumerate(CASES, 1):
        data = _encode(q, labels)
        with (destination / f"table{i}.dat").open("xb") as stream:
            stream.write(data)
        tasks.append(
            {
                "id": f"task{i}",
                "family": f"family{i}",
                "parent": f"parent{i}",
                "file_sha256": sha256(data).hexdigest(),
                "goal": PROMPT + question,
                "participants": {"manual": f"p{i}1", "agent": f"p{i}2", "assisted": f"p{i}3"},
            }
        )
    plan = {
        "version": 1,
        "mode": "pilot",
        "permissions_confirmed": False,
        "reviewers": ["r1", "r2"],
        "model": "no-model-rehearsal",
        "prompt_sha256": sha256(PROMPT.encode()).hexdigest(),
        "settings_sha256": sha256(b"no inference").hexdigest(),
        "mdoctor_sha256": sha256(Path(cv.__file__).read_bytes()).hexdigest(),
        "shared_tools": ["text reader"],
        "deadline_seconds": 120,
        "token_budget": 800,
        "min_gain_seconds": 10,
        "max_added_risk": 0.05,
        "stop": "all_assigned_once",
        "prior": {"families": [], "parents": [], "files": []},
        "tasks": tasks,
    }
    registration = prospective(plan)
    _save(destination / "plan.json", plan)
    _save(destination / "registration.json", registration)
    comparisons = []
    for i, task in enumerate(tasks, 1):
        path = destination / f"table{i}.dat"
        for who in [*plan["reviewers"], *task["participants"].values()]:
            _save(destination / f"packet-{i}-{who}.json", assignment(plan, who, path))
        raw = path.read_bytes()
        digest = sha256(raw).hexdigest()
        if digest != task["file_sha256"]:
            raise ValueError("The registered fixture changed.")
        direct, core = raw_solver(raw), core_solver(raw)
        if direct != core:
            raise AssertionError((task["id"], direct, core))
        comparisons.append({"file_sha256": digest, "direct": direct, "mdoctor": core})
    report = {
        "kind": "arithmetic_rehearsal",
        "registration_sha256": registration["registration_sha256"],
        "comparisons": comparisons,
        "human_evaluation": "pending",
        "limitations": [
            "Synthetic numerical checks only. No votes, measured times or model calls."
        ],
    }
    _save(destination / "comparison.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputdir", type=Path)
    rehearse(parser.parse_args().outputdir)
