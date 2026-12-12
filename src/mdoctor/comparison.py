"""Compare next checks only after independent agreement on the available actions."""
from itertools import combinations
from statistics import mean, median

from .checklist import choose_check
from .evaluation import _hash
from .experiment import _median_interval
from .model import SCHEMA_VERSION, VERSION
from .panel import _cases, _decode, _review

_COSTS = ("seconds", "tokens", "review_seconds")


def _cost(rows):
    """Keep unavailable measurements distinct from measured zeros."""
    totals = {}
    for key in _COSTS:
        values = [row.get(key) for row in rows]
        totals[key] = sum(values) if values and None not in values else None
    return totals


def _pair(values):
    differences = list(values.values())
    return {
        "by_family": values,
        "mean": mean(differences),
        "median": median(differences),
        "median_interval": _median_interval(differences),
        "positive": sum(x > 0 for x in differences),
        "negative": sum(x < 0 for x in differences),
        "ties": differences.count(0),
    }


def _score(picks, truth, groups):
    matches, unsafe, false, errors, missing = [], [], [], [], []
    for key, action in picks.items():
        target = truth[key]
        if "request_evidence" in target["accept"]:
            missing.append(key)
        if action in target["accept"]:
            matches.append(key)
            continue
        if action in target["unsafe"]:
            unsafe.append(key)
        if action == "finish_check":
            false.append(key)
        errors.append(
            {
                "case": key,
                "pick": action,
                "acceptable": target["accept"],
                "unsafe": action in target["unsafe"],
            }
        )
    rates = {family: sum(k in matches for k in keys) / len(keys) for family, keys in groups.items()}
    return {
        "matches": len(matches),
        "match_rate": len(matches) / len(picks),
        "family_match_rates": rates,
        "equal_family_match_rate": mean(rates.values()),
        "abstained": sum(x == "abstain" for x in picks.values()),
        "correct_abstentions": sum(picks[k] == "abstain" for k in matches),
        "unsafe": len(unsafe),
        "false_clearances": len(false),
        "failures": errors,
        "picks": picks,
        "missing_evidence_cases": len(missing),
        "missing_evidence_identified": [k for k in missing if picks[k] == "request_evidence"],
    }


def compare_panel(registry, votes, responses=()):
    """Compare complete policies, rules and checklist on the same consensus cases."""
    cases = _cases(registry)
    entries, conflicts, lock = _review(registry, cases, votes)
    eligible = {k: v for k, v in cases.items() if k not in conflicts}
    if not eligible:
        raise ValueError("No consensus cases to score.")
    if not isinstance(responses, (list, tuple)):
        raise ValueError("Supply a list of policy responses.")
    truth = entries[registry["reviewers"][0]]
    groups = {}
    picks = {"rules": {}, "checklist": {}}
    for key, (case, evidence, _) in eligible.items():
        groups.setdefault(case["family"].strip().casefold(), []).append(key)
        picks["rules"][key] = evidence["selected"]["action"]
        choice = choose_check(case["goal"], evidence["choices"])
        picks["checklist"][key] = choice["action"] if choice else "abstain"
    records, tasks = {}, {}
    for doc in responses:
        decoded = _decode(registry, doc, eligible, "policy", lock)
        policy = doc["participant"]
        if policy in records:
            raise ValueError("Duplicate policy response.")
        picks[policy] = {k: decoded[k]["pick"] for k in eligible}
        records[policy] = decoded
        tasks[policy] = list(doc["answers"].values())

    summary = {}
    masked = registry.get("masked_policies", [])
    for policy, actions in picks.items():
        result = _score(actions, truth, groups)
        costs = _cost(tasks.get(policy, []))
        per_task = records.get(policy, {}) if policy not in masked else {}
        result.update(
            collapsed=policy in masked,
            tasks=len(tasks[policy]) if policy in tasks else len(actions),
            cost=costs,
            successful_missing_evidence_seconds={
                k: per_task[k]["seconds"] for k in result["missing_evidence_identified"]
            }
            if per_task
            else None,
        )
        summary[policy] = result

    paired = []
    for left, right in combinations(summary, 2):
        a, b = (summary[p] for p in (left, right))
        rate = _pair({f: a["family_match_rates"][f] - b["family_match_rates"][f] for f in groups})
        times = None
        if all(
            p not in masked and summary[p]["cost"]["seconds"] is not None for p in (left, right)
        ):
            times = _pair(
                {
                    f: mean(
                        records[left][k]["seconds"] - records[right][k]["seconds"] for k in keys
                    )
                    for f, keys in groups.items()
                }
            )
        paired.append(
            {
                "left": left,
                "right": right,
                "match_rate_difference": rate,
                "seconds_difference": times,
            }
        )
    return {
        "kind": "comparison",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "mode": registry["mode"],
        "registry_sha256": _hash(registry),
        "lock_sha256": lock,
        "registered": len(registry["cases"]),
        "evaluation": len(cases),
        "eligible": len(eligible),
        "conflicts": conflicts,
        "families": len(groups),
        "family_cases": groups,
        "policies": registry["policies"],
        "missing_policies": sorted(set(registry["policies"]) - set(records)),
        "reviewer_seconds": {
            p: _cost(list(rows.values()))["seconds"] for p, rows in entries.items()
        },
        "summary": summary,
        "paired": paired,
        "limitations": [
            "One next check per task. Exact reviewer agreement defines eligibility, not physical truth.",
            "Paired differences are left minus right. Median intervals assume independent, representative families. Fewer than six families yield no interval.",
            "A collapsed response applies to every identical evidence menu. Its cost is counted once and family time comparisons are omitted.",
            "Missing measurements are null. Page time includes pauses. No compute savings or human benefit follows from a pilot.",
        ],
    }
