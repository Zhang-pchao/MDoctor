"""Private, prospective assessments with two independent reviewer slots."""
import json
import re

from .advice import ACTIONS, advise
from .evaluation import _hash, _label
from .model import SCHEMA_VERSION, VERSION


def _fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError(f"Expected exactly these properties: {keys}.")


def _id(name):
    return isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name)


def _cases(reg):
    optional = " masked_policies" if isinstance(reg, dict) and "masked_policies" in reg else ""
    _fields(reg, "version mode reviewers policies seed cases" + optional)
    if (
        not isinstance(reg["version"], int)
        or isinstance(reg["version"], bool)
        or reg["version"] != 1
        or reg["mode"] not in ("pilot", "human")
    ):
        raise ValueError("Use a version 1 pilot or human panel.")
    reviewers, policies = reg["reviewers"], reg["policies"]
    if (
        not isinstance(reviewers, list)
        or len(reviewers) != 2
        or not isinstance(policies, dict)
        or not 1 <= len(policies) <= 12
    ):
        raise ValueError("Declare two reviewers and at least one comparison policy.")
    masked = reg.get("masked_policies", [])
    if (
        not isinstance(masked, list)
        or not all(_id(x) and x in policies for x in masked)
        or len(set(masked)) != len(masked)
    ):
        raise ValueError("Only distinct registered policy IDs can be masked.")
    ids = [*reviewers, *policies]
    if (
        not all(_id(x) for x in ids)
        or len(ids) != len(set(ids))
        or {"rules", "checklist"} & set(ids)
    ):
        raise ValueError("Use distinct reviewer and policy identifiers.")
    if not all(_label(v) for v in policies.values()) or not _label(reg["seed"]):
        raise ValueError("Declare policy versions and a private randomization seed.")
    if not isinstance(reg["cases"], list) or not 1 <= len(reg["cases"]) <= 250:
        raise ValueError("Register 1 to 250 cases.")
    result = {}
    families = {}
    for c in reg["cases"]:
        _fields(c, "id family parent source access split goal report")
        if (
            not _id(c["id"])
            or c["id"] in result
            or not all(_label(c[k]) for k in ("family", "parent", "source", "goal"))
        ):
            raise ValueError("Invalid case identity, provenance, or question.")
        if c["access"] not in ("synthetic", "public", "local") or c["split"] not in (
            "development",
            "evaluation",
        ):
            raise ValueError("Declare access and development/evaluation split.")
        evidence = advise(c["report"])
        family = c["family"].strip().casefold()
        unit = (family, c["split"])
        keys = [(field, c[field].strip().casefold()) for field in ("family", "parent", "source")]
        report = c["report"]
        sources = [report, report.get("source", {})]
        for field in ("files", "sources", "windows"):
            group = report.get(field, [])
            if not isinstance(group, list):
                raise ValueError("Invalid source records.")
            sources.extend(group)
        for s in sources:
            if not isinstance(s, dict):
                raise ValueError("Invalid source record.")
            if isinstance(s.get("sha256"), str) and s["sha256"]:
                keys.append(("digest", s["sha256"].casefold()))
        for key in keys:
            if families.setdefault(key, unit) != unit:
                raise ValueError("A family, parent, source or digest crosses evaluation units.")
        # The unit of evaluation is the next action, not the number of its citations.
        by_action = {}
        for item in evidence["choices"]:
            by_action.setdefault(item["action"], []).append(item)
        options = []
        for action, citations in by_action.items():
            notes = [
                c["ref"] + " = " + json.dumps(c["value"], ensure_ascii=False) for c in citations[1:]
            ]
            label = ACTIONS[action] + " Observed " + citations[0]["ref"]
            if notes:
                label += " (also " + ", ".join(notes) + ")"
            options.append({"action": action, "value": citations[0]["value"], "check": label})
        options.append(
            {
                "action": "abstain",
                "value": "insufficient",
                "check": "None of these checks can address the question.",
            }
        )
        result[c["id"]] = (c, evidence, options)
    held = {k: v for k, v in result.items() if v[0]["split"] == "evaluation"}
    if not held:
        raise ValueError("Register at least one evaluation case.")
    return held


def _make(reg, participant, cases, role, lock=None):
    if (
        not _id(participant)
        or participant not in reg["reviewers" if role == "reviewer" else "policies"]
    ):
        raise ValueError("Unknown participant or incorrect role.")
    digest = _hash(reg)

    def opaque(*parts):
        return _hash([reg["seed"], digest, role, participant, *parts])

    link = {}
    tasks = []
    collapsed = participant in reg.get("masked_policies", [])
    groups = {}
    for key, (c, _, options) in cases.items():
        signature = _hash(sorted(options, key=lambda x: x["action"])) if collapsed else key
        if signature in groups:
            link[groups[signature]].append(key)
            continue
        identifier = groups[signature] = opaque("id", signature)
        link[identifier] = [key]
        tasks.append(
            {
                "id": identifier,
                "goal": "Question hidden. Choose from the recorded evidence."
                if collapsed
                else c["goal"],
                "options": sorted(options, key=lambda x: opaque(key, x["action"])),
            }
        )
    tasks.sort(key=lambda t: opaque("order", t["id"]))
    packet = {
        "kind": "ballot",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "role": role,
        "participant": participant,
        "mode": reg["mode"],
        "tasks": tasks,
        "limitations": [
            "Only the declared use and access scope apply. Review all evidence before sharing."
        ],
    }
    packet["packet_sha256"] = _hash([digest, lock, packet])
    return packet, link


def _index(n, options):
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(options):
        raise ValueError("Invalid option index.")
    return options[n]["action"]


def _number(x):
    return type(x) in (int, float) and 0 <= x < 1e12


def _decode(reg, doc, cases, role, lock=None):
    _fields(doc, "participant packet_sha256 role answers")
    packet, link = _make(reg, doc["participant"], cases, role, lock)
    if doc["role"] != role or doc["packet_sha256"] != packet["packet_sha256"]:
        raise ValueError("Stale, cross-role or unbound response.")
    answers = doc["answers"]
    if not isinstance(answers, dict) or set(answers) != set(link):
        raise ValueError("Give one complete response per opaque task ID.")
    result = {}
    for t in packet["tasks"]:
        row = answers[t["id"]]
        opts = t["options"]
        if role == "reviewer":
            _fields(row, "accept unsafe reason evidence seconds")
            if not all(_label(row[k]) for k in ("reason", "evidence")):
                raise ValueError("Give a short rationale and required evidence.")
            if not all(isinstance(row[k], list) for k in ("accept", "unsafe")):
                raise ValueError("List acceptable and unsafe indices separately.")
            good, bad = ([_index(n, opts) for n in row[k]] for k in ("accept", "unsafe"))
            if (
                not good
                or len(set(good + bad)) != len(good + bad)
                or "abstain" in bad
                or ("abstain" in good and len(good) > 1)
            ):
                raise ValueError(
                    "Acceptable and unsafe options must be disjoint. Abstention must stand alone."
                )
            clean = {**row, "accept": sorted(good), "unsafe": sorted(bad)}
        else:
            _fields(row, "pick seconds tokens review_seconds")
            if row["tokens"] is not None and (
                not _number(row["tokens"]) or not isinstance(row["tokens"], int)
            ):
                raise ValueError("Token counts must be nonnegative integers or null.")
            if row["review_seconds"] is not None and not _number(row["review_seconds"]):
                raise ValueError("Invalid human review time.")
            clean = {**row, "pick": _index(row["pick"], opts)}
        if not _number(row["seconds"]) and not (row["seconds"] is None and reg["mode"] == "pilot"):
            raise ValueError("Supply elapsed seconds. Only pilots allow unknown time.")
        for key in link[t["id"]]:
            result[key] = clean
    return result


def _review(reg, cases, votes):
    if not isinstance(votes, (list, tuple)) or len(votes) != 2:
        raise ValueError("Collect two independent assessments before policy access.")
    entries = {}
    for vote in votes:
        result = _decode(reg, vote, cases, "reviewer")
        entries[vote["participant"]] = result
    if len(entries) != 2:
        raise ValueError("Two distinct registered reviewers are required.")
    a, b = (entries[k] for k in reg["reviewers"])
    conflicts = [k for k in cases if any(a[k][f] != b[k][f] for f in ("accept", "unsafe"))]
    return entries, conflicts, _hash([_hash(reg), entries])


def panel_packet(registry, participant, *, votes=None):
    """Return a blinded reviewer task or consensus-only policy task."""
    cases = _cases(registry)
    if votes is None:
        return _make(registry, participant, cases, "reviewer")[0]
    _, conflicts, lock = _review(registry, cases, votes)
    eligible = {k: v for k, v in cases.items() if k not in conflicts}
    if not eligible:
        raise ValueError("Every case is disputed. No policy task is eligible.")
    return _make(registry, participant, eligible, "policy", lock)[0]


def adjudicate(registry, votes):
    """Report exact agreement on action sets. Hold out every unresolved dispute."""
    cases = _cases(registry)
    entries, conflicts, lock = _review(registry, cases, votes)
    return {
        "kind": "adjudication",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "mode": registry["mode"],
        "registry_sha256": _hash(registry),
        "lock_sha256": lock,
        "registered": len(registry["cases"]),
        "evaluation": len(cases),
        "eligible": len(cases) - len(conflicts),
        "conflicts": conflicts,
        "assessments": entries,
        "limitations": [
            "Disputed cases remain outside scoring. Inspect both rationales and required evidence.",
            "Reviewer identities, independence and data clearance are declarations. Pilot votes cannot establish human agreement.",
        ],
    }
