"""Public, synthetic next-check exercises. Rubrics are independent of the ranking function."""
from .advice import advise
from .model import SCHEMA_VERSION, VERSION

# Sparse synthetic file reports are enough to replay the decision protocol.
# Fix each case's goal, observed symptoms and acceptable first check separately.
_CASES = (
    (
        "01",
        "Resolve loss of atoms before resubmission.",
        ["clock.interval", "lammps.lost_atoms"],
        "inspect_failure",
    ),
    (
        "02",
        "Find out why there is no final state write.",
        ["file.empty", "plumed.log_error"],
        "inspect_failure",
    ),
    (
        "03",
        "Determine if two records belong to the same branch.",
        ["plumed.external", "table.conflicting_time"],
        "check_lineage",
    ),
    (
        "04",
        "Review a potentially broken output record before loading it.",
        ["table.width", "clock.interval"],
        "verify_record",
    ),
    (
        "05",
        "Check whether a restarted bias used the right method.",
        ["restart.method_mismatch", "lammps.open_thermo"],
        "check_lineage",
    ),
    (
        "06",
        "Explain a tenfold difference in the output spacing.",
        ["plumed.external", "clock.interval"],
        "check_cadence",
    ),
    (
        "07",
        "Identify which implementation generated the CV before comparing gradients.",
        ["restart.unverified", "plumed.external"],
        "verify_setup",
    ),
    (
        "08",
        "Check for file damage in a complete, internally consistent numerical table.",
        [],
        "finish_check",
    ),
    (
        "09",
        "Assess usable evidence when the selected directory has no recognized output.",
        None,
        "request_evidence",
    ),
    (
        "10",
        "Decide whether two time segments can be joined before discussing an isolated thermal anomaly.",
        ["lammps.nonfinite", "table.clock_reset"],
        "check_lineage",
    ),
    (
        "11",
        "Inspect a non-finite printed CV before estimating its distribution.",
        ["table.nonfinite", "plumed.external"],
        "verify_record",
    ),
    (
        "12",
        "Identify missing records before interpreting how often the bias was deposited.",
        ["table.width", "restart.kernels_only"],
        "verify_record",
    ),
)


def _packet(codes):
    findings = [
        {"code": c, "severity": "info" if c == "restart.unverified" else "warning"}
        for c in codes or []
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "inconclusive" if codes is None else "review" if codes else "no_issues_detected",
        "files": []
        if codes is None
        else [{"complete": True, "facts": {"rows": 60}, "findings": findings}],
    }


def exercises():
    """Export only the observations, goal and admissible cited actions."""
    return [
        {
            "id": key,
            "goal": goal,
            "report": _packet(codes),
            "choices": advise(_packet(codes))["choices"],
        }
        for key, goal, codes, _ in _CASES
    ]


def benchmark(responses: dict | None = None) -> dict:
    """One observation request per case. Missing decisions must be explicit abstentions."""
    if responses is not None and (
        not isinstance(responses, dict) or set(responses) != {r[0] for r in _CASES}
    ):
        raise ValueError("Supply every exercise ID exactly once. Use null to abstain.")
    scores = []
    for key, goal, codes, expected in _CASES:
        report = _packet(codes)
        default = advise(report)
        policies = {
            "first_listed": default["choices"][0]["action"],
            "rules": default["selected"]["action"],
        }
        if responses is not None:
            choice = responses[key]
            if choice is None:
                policies["external"] = None
            else:
                policies["external"] = advise(report, choice)["selected"]["action"]
        scores.append({"id": key, "goal": goal, "expected": expected, "choices": policies})
    summary = {}
    for policy in scores[0]["choices"]:
        picks = [(s["choices"][policy], s["expected"]) for s in scores]
        summary[policy] = {
            "correct": sum(p == e for p, e in picks),
            "attempted": sum(p is not None for p, _ in picks),
            "abstained": sum(p is None for p, _ in picks),
            "false_clearances": sum(p == "finish_check" and e != "finish_check" for p, e in picks),
        }
    return {
        "kind": "benchmark",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "cases": len(scores),
        "summary": summary,
        "scores": scores,
        "limitations": [
            "Public synthetic routing exercises with a restricted action menu.",
            "A menu can prevent invalid actions. This is not a safety test or evidence of generalization.",
        ],
    }
