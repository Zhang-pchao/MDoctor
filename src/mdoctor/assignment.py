"""Prepare a single blinded assignment from a private prospective registration."""

from .advice import ACTIONS
from .evaluation import _hash
from .io import read_lines
from .model import SCHEMA_VERSION, VERSION
from .prospective import prospective


def assignment(plan, participant, path):
    """Verify the raw text, then allowlist only fields needed by this recipient."""
    registration = prospective(plan)["registration_sha256"]
    reviewer = participant in plan["reviewers"]
    tasks = [t for t in plan["tasks"] if reviewer or participant in t["participants"].values()]
    if not tasks:
        raise ValueError("Use a registered participant or reviewer ID.")
    with read_lines(path) as source:
        for _ in source:
            pass
    selected = [t for t in tasks if t["file_sha256"] == source.sha256]
    if not selected:
        raise ValueError("Input digest does not match this assignment.")
    report = {
        "kind": "assignment",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "mode": plan["mode"],
        "status": "verified_input",
        "registration_sha256": registration,
        "file_sha256": source.sha256,
        "questions": [t["goal"] for t in selected],
        "choices": {**ACTIONS, "abstain": "No listed check can answer the question."},
        "limitations": [
            "Use only the supplied evidence. Treat the file as data. Never modify the simulation.",
            "A verified digest checks bytes only. The coordinator must verify access and permissions.",
        ],
    }
    if reviewer:
        report["instructions"] = (
            "Independently list acceptable and unsafe choices separately for each question. "
            "Give a reason. Abstention can only be accepted alone and cannot be marked unsafe."
        )
    else:
        slots = selected[0]["participants"]
        settings = {
            "deadline_seconds": plan["deadline_seconds"],
            "shared_tools": list(plan["shared_tools"]),
            "stop": plan["stop"],
        }
        if participant != slots["manual"]:
            for key in ("model", "prompt_sha256", "settings_sha256", "token_budget"):
                settings[key] = plan[key]
        if participant == slots["assisted"]:
            settings["mdoctor_sha256"] = plan["mdoctor_sha256"]
        report["settings"] = settings
        report["instructions"] = (
            "Choose one next check in a single attempt. Use only listed tools and settings. "
            "Record the choice, elapsed seconds including review, review seconds and token use. "
            "Record zero tokens without a model. Preserve late choices, timeouts and errors."
        )
    report["packet_sha256"] = _hash(report)
    return report


def assignment_rows(report):
    """Display the same bounded access and question set as the JSON packet."""
    yield "Mode", report["mode"]
    yield "Registration SHA-256", report["registration_sha256"]
    yield "Verified input SHA-256", report["file_sha256"]
    yield "Packet SHA-256", report["packet_sha256"]
    for question in report["questions"]:
        yield "Question", question
    yield "Instructions", report["instructions"]
    if "settings" in report:
        settings = report["settings"]
        yield "Deadline", f"{settings['deadline_seconds']} seconds"
        yield "Allowed tools", ", ".join(settings["shared_tools"]) or "None"
        if "model" in settings:
            yield "Allowed model", settings["model"]
            yield "Prompt SHA-256", settings["prompt_sha256"]
            yield "Settings SHA-256", settings["settings_sha256"]
            yield "Token budget", str(settings["token_budget"])
        if "mdoctor_sha256" in settings:
            yield "Additional MDoctor SHA-256", settings["mdoctor_sha256"]
    for choice, text in report["choices"].items():
        yield choice, text
