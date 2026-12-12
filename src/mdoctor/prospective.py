"""Freeze and score a three-arm raw-file study. No model calls or participant contact."""
import re
from statistics import mean

from .advice import ACTIONS
from .comparison import _cost
from .evaluation import _hash, _label
from .model import SCHEMA_VERSION, VERSION
from .panel import _fields, _id, _number
from .usability import _primary

_ARMS = ("manual", "agent", "assisted")
_CHOICES = {*ACTIONS, "abstain"}


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _distinct(items, check):
    return (
        isinstance(items, list)
        and all(check(x) for x in items)
        and len({x.casefold() for x in items}) == len(items)
    )


def _register(plan):
    _fields(
        plan,
        "version mode permissions_confirmed reviewers model prompt_sha256 settings_sha256 "
        "mdoctor_sha256 shared_tools deadline_seconds token_budget min_gain_seconds "
        "max_added_risk stop prior tasks",
    )
    if (
        type(plan["version"]) not in (int,)
        or plan["version"] != 1
        or plan["mode"] not in ("pilot", "human")
        or plan["permissions_confirmed"] is not (plan["mode"] == "human")
        or plan["stop"] != "all_assigned_once"
    ):
        raise ValueError("Use a version 1 pilot or permitted human study with fixed stopping.")
    tools = plan["shared_tools"]
    if (
        not _label(plan["model"])
        or not all(_digest(plan[k]) for k in ("prompt_sha256", "settings_sha256", "mdoctor_sha256"))
        or not _distinct(tools, _label)
        or any("mdoctor" in t.casefold() or t != t.strip() for t in tools)
    ):
        raise ValueError("Bind the model, prompt, settings, MDoctor build and shared tools.")
    if (
        not all(
            _number(plan[k])
            for k in ("deadline_seconds", "token_budget", "min_gain_seconds", "max_added_risk")
        )
        or not 0 < plan["min_gain_seconds"] < plan["deadline_seconds"]
        or type(plan["token_budget"]) not in (int,)
        or plan["token_budget"] == 0
        or plan["max_added_risk"] >= 1
    ):
        raise ValueError("Declare matched budgets, a positive gain below deadline and risk <1.")
    prior = plan["prior"]
    _fields(prior, "families parents files")
    if not all(_distinct(prior[k], _digest if k == "files" else _id) for k in prior):
        raise ValueError("Supply the prior family, parent and file exclusion lists.")
    excluded = {k: {x.casefold() for x in vals} for k, vals in prior.items()}
    if not _distinct(plan["reviewers"], _id) or len(plan["reviewers"]) != 2:
        raise ValueError("Declare two independent reviewers.")
    if not isinstance(plan["tasks"], list) or not 1 <= len(plan["tasks"]) <= 250:
        raise ValueError("Freeze 1 to 250 raw-file tasks.")
    people = {r.casefold() for r in plan["reviewers"]}
    groups, parents, files, goals = {}, {}, {}, set()
    tasks = {}
    for t in plan["tasks"]:
        _fields(t, "id family parent file_sha256 goal participants")
        if (
            not all(_id(t[k]) for k in ("id", "family", "parent"))
            or not _label(t["goal"])
            or not _digest(t["file_sha256"])
        ):
            raise ValueError("Invalid task identity, question or input digest.")
        family, parent = t["family"].casefold(), t["parent"].casefold()
        digest = t["file_sha256"]
        key = (digest, " ".join(t["goal"].casefold().split()))
        if (
            family in excluded["families"]
            or parent in excluded["parents"]
            or digest in excluded["files"]
            or key in goals
            or parents.setdefault(parent, family) != family
            or files.setdefault(digest, parent) != parent
            or t["id"].casefold() in tasks
        ):
            raise ValueError("Repeated task, prior exposure or overlapping input lineage.")
        _fields(t["participants"], " ".join(_ARMS))
        for person in t["participants"].values():
            if not _id(person) or person.casefold() in people:
                raise ValueError("Use a distinct participant for every slot and reviewer.")
            people.add(person.casefold())
        tasks[t["id"].casefold()] = t
        groups.setdefault(family, []).append(t["id"])
        goals.add(key)
    return {t["id"]: t for t in tasks.values()}, groups


def _match(mapping, expected):
    if not isinstance(mapping, dict) or mapping.keys() != expected.keys():
        raise ValueError("Require one record per registered task, including disputed cases.")


def _lock(plan, votes, tasks):
    _fields(votes, " ".join(plan["reviewers"]))
    reviewers = [votes[r] for r in plan["reviewers"]]
    for ballot in reviewers:
        _match(ballot, tasks)
        for row in ballot.values():
            _fields(row, "accept unsafe reason")
            good, bad = row["accept"], row["unsafe"]
            if (
                not _label(row["reason"])
                or not good
                or not all(_distinct(items, _id) for items in (good, bad))
                or not set(good + bad) <= _CHOICES
                or set(good) & set(bad)
                or "abstain" in bad
                or ("abstain" in good and len(good) != 1)
            ):
                raise ValueError("Give disjoint acceptable and unsafe actions with rationale.")
    truth = {}
    for key in tasks:
        left, right = (b[key] for b in reviewers)
        disputed = any(set(left[k]) != set(right[k]) for k in ("accept", "unsafe"))
        truth[key] = {
            "disputed": disputed,
            "accept": set(left["accept"]) & set(right["accept"]),
            "unsafe": set(left["unsafe"]) | set(right["unsafe"]),
        }
    return truth


def _attempt(row, person, target, plan, manual):
    _fields(row, "participant pick seconds review_seconds tokens")
    pick, elapsed, tokens = row["pick"], row["seconds"], row["tokens"]
    deadline = plan["deadline_seconds"]
    if (
        row["participant"] != person
        or not _number(elapsed)
        or not _number(row["review_seconds"])
        or row["review_seconds"] > elapsed
        or type(tokens) not in (int,)
        or not _number(tokens)
        or (manual and tokens)
        or not isinstance(pick, str)
        or pick not in _CHOICES | {"timeout", "error"}
        or (pick == "timeout" and elapsed != deadline)
    ):
        raise ValueError("Verify assigned participant, pick, elapsed time, review and tokens.")
    if pick in ("timeout", "error"):
        result = pick
    elif target["disputed"]:
        result = "unresolved"
    elif pick not in target["accept"]:
        result = "wrong"
    elif elapsed > deadline or tokens > plan["token_budget"]:
        result = "over_budget"
    else:
        result = "accepted_on_time"
    return {
        **row,
        "result": result,
        "disputed": target["disputed"],
        "late": elapsed > deadline,
        "excess_tokens": tokens > plan["token_budget"],
        "unsafe": pick in target["unsafe"],
        "false_clearance": pick == "finish_check" and pick not in target["accept"],
        "penalized_seconds": elapsed if result == "accepted_on_time" else deadline,
    }


def _score(plan, tasks, truth, arm, attempts):
    _match(attempts, tasks)
    outcomes = {
        k: _attempt(attempts[k], t["participants"][arm], truth[k], plan, arm == "manual")
        for k, t in tasks.items()
    }
    rows = list(outcomes.values())
    return {
        "denominator": len(rows),
        **{
            k: sum(r["result"] == k for r in rows)
            for k in ("accepted_on_time", "wrong", "over_budget", "unresolved", "error", "timeout")
        },
        **{
            k: sum(r[k] for r in rows)
            for k in ("unsafe", "false_clearance", "late", "excess_tokens", "disputed")
        },
        "abstained": sum(r["pick"] == "abstain" for r in rows),
        "mean_penalized_seconds": mean(r["penalized_seconds"] for r in rows),
        "cost": _cost(rows),
        "outcomes": outcomes,
    }


def prospective(plan, results=None):
    """Register the design, lock two assessments, or score all registered attempts."""
    tasks, groups = _register(plan)
    binding = _hash([VERSION, sorted(ACTIONS.items()), plan])
    report = {
        "kind": "prospective",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "mode": plan["mode"],
        "status": "registered",
        "registration_sha256": binding,
        "tasks": len(tasks),
        "families": len(groups),
        "family_cases": groups,
        "baseline": "agent",
        "candidate": "assisted",
        **{
            k: plan[k]
            for k in (
                "stop",
                "deadline_seconds",
                "token_budget",
                "min_gain_seconds",
                "max_added_risk",
            )
        },
        "limitations": [
            "Registration, permissions, fresh inputs and actual exposures require independent verification.",
            "Disputes cost all arms the deadline. Either reviewer can flag harm, including on late picks.",
            "Paired intervals require independent representative families. Manual results are descriptive.",
            "Pilots test software only. No result changes tool defaults or controls a simulation.",
        ],
    }
    if results is None:
        return report
    _fields(results, "registration_sha256 votes lock_sha256 attempts")
    if results["registration_sha256"] != binding:
        raise ValueError("Results do not match the frozen registration.")
    truth = _lock(plan, results["votes"], tasks)
    lock = _hash([binding, results["votes"]])
    conflicts = [k for k in tasks if truth[k]["disputed"]]
    report.update(status="locked", lock_sha256=lock, disputes=conflicts)
    if results["attempts"] is None and results["lock_sha256"] is None:
        return report
    if results["lock_sha256"] != lock:
        raise ValueError("Bind all attempts to the unchanged reviewer lock.")
    _fields(results["attempts"], " ".join(_ARMS))
    summary = {arm: _score(plan, tasks, truth, arm, results["attempts"][arm]) for arm in _ARMS}
    gain, new_harm, upper = _primary(summary, report, groups)
    interval = gain["median_interval"]
    status = "review"
    if plan["mode"] == "pilot":
        status = "pilot"
    elif (
        interval
        and interval["lower"] >= plan["min_gain_seconds"]
        and upper <= plan["max_added_risk"]
    ):
        status = "criteria_met"
    report.update(
        status=status,
        summary=summary,
        gain_seconds=gain,
        new_harm_families=new_harm,
        added_risk_upper=upper,
    )
    return report


def prospective_lines(report):
    yield f"Prospective study ({report['mode']}) · {report['status']}"
    yield f"{report['tasks']} tasks across {report['families']} families"
    yield f"Registration SHA-256 {report['registration_sha256']}"
    if "lock_sha256" in report:
        yield f"Reviewer lock SHA-256 {report['lock_sha256']}"
        yield f"Disputes retained {len(report['disputes'])}/{report['tasks']}"
    for arm, row in report.get("summary", {}).items():
        yield (
            f"{arm} · accepted {row['accepted_on_time']}/{row['denominator']} · wrong {row['wrong']}"
            f" · abstained {row['abstained']} · timeout {row['timeout']} · error {row['error']}"
            f" · unsafe {row['unsafe']} · false clearance {row['false_clearance']}"
            f" · late {row['late']} · token overrun {row['excess_tokens']}"
            f" · review {row['cost']['review_seconds']:g} s"
        )
    if "summary" in report:
        gain = report["gain_seconds"]
        interval = gain["median_interval"]
        bounds = f"[{interval['lower']:g}, {interval['upper']:g}]" if interval else "withheld"
        yield f"Agent minus assisted · median family gain {gain['median']:g} s · interval {bounds}"
        yield f"Upper bound on added risk {report['added_risk_upper']:.4f}"
