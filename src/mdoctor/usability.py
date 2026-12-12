"""Prospective timing and safety analysis for consensus-only panel cases."""
from copy import deepcopy
from math import comb, fsum
from statistics import mean

from .comparison import _cost, _pair, compare_panel
from .evaluation import _hash
from .model import SCHEMA_VERSION, VERSION
from .panel import _cases, _decode, _fields, _id, _make, _number, _review

_PREFIX = "usability-v1:"


def _validate(registry, protocol):
    cases = _cases(registry)
    _fields(protocol, "version baseline candidate deadline_seconds min_gain_seconds max_added_risk")
    if type(protocol["version"]) not in (int,) or protocol["version"] != 1:
        raise ValueError("Expected a version 1 usability protocol.")
    primary = (protocol["baseline"], protocol["candidate"])
    arms = set(registry["policies"]) - set(registry.get("masked_policies", []))
    if not all(_id(p) and p in arms for p in primary) or primary[0] == primary[1]:
        raise ValueError("Choose two distinct registered, unmasked primary policies.")
    deadline = protocol["deadline_seconds"]
    gain = protocol["min_gain_seconds"]
    risk = protocol["max_added_risk"]
    if not (_number(deadline) and _number(gain) and 0 < gain < deadline):
        raise ValueError("Specify a positive minimum time gain below the deadline.")
    if not _number(risk) or risk >= 1:
        raise ValueError("Specify a maximum added risk in [0, 1).")
    return cases, arms


def bind_usability(registry, protocol):
    """Bind a prespecified analysis to both reviewer and policy packets before voting."""
    _validate(registry, protocol)
    if registry["seed"].startswith(_PREFIX):
        raise ValueError("Use a fresh unbound registry before collecting votes.")
    bound = deepcopy(registry)
    bound["seed"] = _PREFIX + _hash(protocol) + ":" + _hash(registry["seed"])
    return bound


def _upper_risk(k, n):
    """Upper one-sided 97.5% Clopper-Pearson limit for a family-level event."""
    if k == n:
        return 1.0
    low, high = 0.0, 1.0
    coefficients = [comb(n, i) for i in range(k + 1)]
    for _ in range(60):
        p = (low + high) / 2
        tail = fsum(c * p**i * (1 - p) ** (n - i) for i, c in enumerate(coefficients))
        if tail > 0.025:
            low = p
        else:
            high = p
    return high


def _timed_response(registry, doc, cases, lock, deadline):
    """A null pick at the deadline denotes a confirmed timeout, never an abstention."""
    _fields(doc, "participant packet_sha256 role answers")
    if not isinstance(doc["answers"], dict):
        raise ValueError("Expected timed policy answers.")
    packet, link = _make(registry, doc["participant"], cases, "policy", lock)
    timeouts = []
    answers = doc["answers"].copy()
    for task in packet["tasks"]:
        key = task["id"]
        row = answers.get(key)
        if isinstance(row, dict) and "pick" in row and row["pick"] is None:
            if row.get("seconds") != deadline:
                raise ValueError(
                    "Record a timeout with null pick and seconds equal to the deadline."
                )
            # Pass a valid index through the shared validator, then restore the timeout.
            # This substitution is never used for scoring.
            answers[key] = {**row, "pick": 0}
            timeouts.extend(link[key])
    decoded = _decode(registry, {**doc, "answers": answers}, cases, "policy", lock)
    for key in timeouts:
        decoded[key]["pick"] = None
    return decoded


def _score(rows, truth, deadline):
    outcome = {}
    for key, row in rows.items():
        pick, seconds, review = row["pick"], row["seconds"], row["review_seconds"]
        if seconds is not None and review is not None and review > seconds:
            raise ValueError("Elapsed time must include human review time.")
        accepted = pick in truth[key]["accept"]
        unsafe = pick in truth[key]["unsafe"]
        false_finish = pick == "finish_check" and not accepted
        if pick is None:
            reason = "timeout"
        elif seconds is None:
            reason = "missing_time"
        elif seconds > deadline:
            reason = "late"
        elif not accepted:
            reason = "wrong"
        else:
            reason = "accepted_on_time"
        outcome[key] = {
            "pick": pick,
            "result": reason,
            "seconds": seconds,
            "penalized_seconds": seconds if reason == "accepted_on_time" else deadline,
            "unsafe": unsafe,
            "false_clearance": false_finish,
        }
    totals = {
        name: sum(x["result"] == code for x in outcome.values())
        for name, code in (
            ("accepted_on_time", "accepted_on_time"),
            ("wrong", "wrong"),
            ("timeouts", "timeout"),
            ("late", "late"),
            ("missing_time", "missing_time"),
        )
    }
    totals.update(
        abstained=sum(x["pick"] == "abstain" for x in outcome.values()),
        unsafe=sum(x["unsafe"] for x in outcome.values()),
        false_clearances=sum(x["false_clearance"] for x in outcome.values()),
        mean_penalized_seconds=mean(x["penalized_seconds"] for x in outcome.values()),
        missing_evidence_cases=sum("request_evidence" in truth[k]["accept"] for k in outcome),
        missing_evidence_seconds={
            k: x["seconds"]
            for k, x in outcome.items()
            if x["result"] == "accepted_on_time" and x["pick"] == "request_evidence"
        },
        cost=_cost(list(rows.values())),
        outcomes=outcome,
    )
    return totals


def _primary(summary, protocol, groups):
    base, candidate = [summary[protocol[key]]["outcomes"] for key in ("baseline", "candidate")]

    def harm(item):
        return item["unsafe"] or item["false_clearance"]

    new_harm = [
        name
        for name, keys in groups.items()
        if any(harm(candidate[k]) and not harm(base[k]) for k in keys)
    ]
    gain = _pair(
        {
            family: mean(
                base[k]["penalized_seconds"] - candidate[k]["penalized_seconds"] for k in keys
            )
            for family, keys in groups.items()
        }
    )
    return gain, new_harm, _upper_risk(len(new_harm), len(groups))


def evaluate_usability(registry, votes, responses, protocol):
    """Apply a fixed time budget and paired safety screen without changing any policy."""
    cases, arms = _validate(registry, protocol)
    if not registry["seed"].startswith(_PREFIX + _hash(protocol) + ":"):
        raise ValueError("Bind this protocol to a new registry before collecting votes.")
    if not isinstance(responses, (tuple, list)):
        raise ValueError("Supply a list of complete policy responses.")
    comparison = compare_panel(registry, votes)
    groups = comparison["family_cases"]
    assessments, conflicts, lock = _review(registry, cases, votes)
    eligible = {key: v for key, v in cases.items() if key not in conflicts}
    truth = assessments[registry["reviewers"][0]]
    summary = {}
    deadline = protocol["deadline_seconds"]
    for doc in responses:
        _fields(doc, "participant packet_sha256 role answers")
        policy = doc["participant"]
        if not _id(policy) or policy not in arms or policy in summary:
            raise ValueError(
                "Supply one response per unmasked policy. Score masked controls separately."
            )
        rows = _timed_response(registry, doc, eligible, lock, deadline)
        summary[policy] = _score(rows, truth, deadline)
    missing = sorted(arms - summary.keys())
    gain = added = risk = None
    status = "incomplete"
    if not missing:
        gain, added, risk = _primary(summary, protocol, groups)
        interval = gain["median_interval"]
        if registry["mode"] == "pilot":
            status = "pilot"
        elif (
            interval
            and interval["lower"] >= protocol["min_gain_seconds"]
            and risk <= protocol["max_added_risk"]
        ):
            status = "criteria_met"
        else:
            status = "review"
    return {
        "kind": "usability",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "status": status,
        **{
            k: comparison[k]
            for k in (
                "mode",
                "registry_sha256",
                "lock_sha256",
                "registered",
                "evaluation",
                "eligible",
                "conflicts",
                "families",
                "family_cases",
                "reviewer_seconds",
                "policies",
            )
        },
        "protocol": dict(protocol),
        "protocol_sha256": _hash(protocol),
        "missing_policies": missing,
        "masked_controls": registry.get("masked_policies", []),
        "summary": summary,
        "gain_seconds": gain,
        "new_harm_families": added,
        "added_risk_upper": risk,
        "limitations": [
            "One next check within a fixed deadline. Failed and late attempts cost the full deadline.",
            "Positive gain means the candidate used less penalized time. Intervals assume independent representative families.",
            "Added risk bounds a new unsafe pick or false clearance anywhere in a family. Late picks count for safety.",
            "The comparison concerns the evidence menu provided. Timing, independent users and data access are caller declarations.",
            "No automatic policy changes. Pilots cannot establish human benefit.",
        ],
    }
