"""MDoctor CLI. Write only to stdout. Never open a report path inside a run."""
import argparse
import json
import math
import sys
import time
from pathlib import Path

from . import workflows
from .audit import ADAPTERS, inspect_run
from .model import VERSION
from .render import html_report, json_report, text_report
from .summary import render_result

_RENDER = {"text": text_report, "json": json_report, "html": html_report}


def _watch_series(args):
    if args.count < 1 or not args.every or not math.isfinite(args.every) or args.every <= 0:
        raise ValueError("Use a positive --count and a positive finite --every in wall seconds.")
    if args.format == "html":
        raise ValueError("Use text or JSON Lines for repeated observations.")
    previous = workflows.run(args)
    for i in range(args.count):
        if i:
            time.sleep(args.every)
            previous = workflows.observe(args, previous)
        content = (
            json.dumps(previous, allow_nan=False, sort_keys=True)
            if args.format == "json"
            else render_result(previous, "text")
        )
        _print(content, args.format)
        sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    if not (sys.argv[1:] if argv is None else argv):
        print(
            f"""MDoctor {VERSION} | Read-only molecular simulation diagnostics

  Try a worked example          mdoctor demo
  First look at a run           mdoctor diagnose RUN
  Compare multiple CVs          mdoctor joint RUN/COLVAR PLAN1 PLAN2 --rows 1000
  Before launching              mdoctor start RUN
  While the output grows        mdoctor watch RUN/COLVAR --field X --interval DT
  Follow one assessment plan    mdoctor track PLAN RUN/COLVAR --rows 1000
  Check a saved CV              mdoctor cv RUN/COLVAR --field X --interval DT
  Test CV assumptions           mdoctor assess --example
  Review a stable directory     mdoctor review RUN
  Give an agent guidance        mdoctor skill

Replace RUN, X and DT with the directory, column and saved spacing.
Use --format html for a single report or --format json for automation.
Use mdoctor --help for all commands. No run files were read."""
        )
        return 0
    parser = argparse.ArgumentParser(
        prog="mdoctor", description="Inspect MD and enhanced sampling text files offline."
    )
    parser.add_argument("--version", action="version", version=f"MDoctor {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Inspect one run directory, without recursion")
    check.add_argument("directory", type=Path)
    check.add_argument(
        "--file",
        action="append",
        metavar="ROLE=NAME",
        default=[],
        help="Replace discovery. Repeat for each file. Roles: "
        + ", ".join(a.role for a in ADAPTERS),
    )
    check.add_argument(
        "--parent-state",
        type=Path,
        help="Compare one explicit prior OPES STATE with an unambiguous STATE_RFILE",
    )
    demo = commands.add_parser("demo", help="Inspect bundled synthetic restart excerpts")
    for command in (check, demo):
        command.add_argument("--format", choices=_RENDER, default="text")
        command.add_argument(
            "--strict",
            action="store_true",
            help="Exit 1 on review or inconclusive results (default: 0 for a completed inspection)",
        )
    skill = commands.add_parser("skill", help="Show the packaged optional agent guide")
    skill.add_argument(
        "--path", action="store_true", help="Print the directory containing SKILL.md"
    )
    workflows.register(commands)
    args = parser.parse_args(argv)
    if args.command == "skill":
        folder = Path(__file__).parent / "skills" / "mdoctor"
        _print(
            str(folder) if args.path else (folder / "SKILL.md").read_text(encoding="utf-8"), "text"
        )
        return 0
    if args.command not in ("check", "demo"):
        try:
            if args.command in ("watch", "track"):
                if args.count != 1:
                    return _watch_series(args)
                if args.every is not None:
                    raise ValueError("Supply --count above one with --every.")
            result = workflows.run(args)
            if args.command == "assess" and args.template:
                args.format = "json"
            content = render_result(result, args.format)
        except (OSError, ValueError, OverflowError) as exc:
            parser.error(str(exc))
        _print(content, args.format)
        return int(args.command == "calibrate" and result["status"] != "passed")
    files = {}
    if args.command == "demo":
        directory = Path(__file__).parent / "example"
    else:
        directory = args.directory
        for selection in args.file:
            role, sep, name = selection.partition("=")
            if not role or not sep or not name or name in files:
                parser.error("Expected one ROLE=NAME per file, without duplicate names.")
            files[name] = role
    try:
        report = inspect_run(
            directory, files=files or None, parent_state=getattr(args, "parent_state", None)
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    content = _RENDER[args.format](report)
    _print(content, args.format)
    return int(args.strict and report.status != "no_issues_detected")


def _print(content: str, fmt: str):
    if fmt == "text":
        # A filename is untrusted even when reading a local simulation.
        content = "".join(c if c.isprintable() or c == "\n" else ascii(c)[1:-1] for c in content)
    # Redirected reports must match the UTF-8 declaration even on legacy
    # shells. Respect in-memory streams used by callers and test runners.
    output = content + "\n"
    if sys.stdout is sys.__stdout__ and hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(output.encode("utf-8", errors="backslashreplace"))
    else:
        sys.stdout.write(output)
