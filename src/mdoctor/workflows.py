"""Thin adapters from command arguments to scientific APIs."""
import sys
from pathlib import Path

from .advice import advise, decision_request
from .assess import assess_cv
from .assessment_plan import register_assessment
from .assignment import assignment
from .benchmark import benchmark, exercises
from .bias import bias_audit
from .checklist import choose_check
from .comparison import compare_panel
from .cv import analyze_cv
from .dependence import analyze_dependence
from .diagnose import diagnose
from .evaluation import evaluate_trial, export_trial
from .events import analyze_events
from .experiment import compare_experiment, plan_experiment
from .forces import force_audit
from .io import Source, load_json, load_json_source
from .model import SCHEMA_VERSION, VERSION
from .monitor import add_table_options, monitor, table_options
from .overlap import analyze_overlap
from .panel import adjudicate, panel_packet
from .prospective import prospective
from .replicates import calibration, summarize_replicates
from .review import review_request, review_run
from .sampling import analyze_sampling
from .start import start_run
from .track import joint, track
from .usability import evaluate_usability
from .xvg import analyze_xvg


def register(commands):
    first = commands.add_parser(
        "diagnose", help="Discover fields and inspect recent stop conditions"
    )
    first.add_argument("path", type=Path, nargs="?", default=Path("."))
    first.add_argument("--table", help="One direct child filename for a run directory")
    first.add_argument("--log", help="Select one LAMMPS log instead of automatic log discovery")
    group_cv = commands.add_parser(
        "joint", help="Compare multiple CV plans on a single captured window"
    )
    group_cv.add_argument("table", type=Path)
    group_cv.add_argument("plans", type=Path, nargs="+")
    group_cv.add_argument("--rows", type=int, default=1000)
    group_cv.add_argument("--also", nargs="+", default=[])
    audit_bias = commands.add_parser(
        "bias", help="Check named bias terms and selected OPES history"
    )
    audit_bias.add_argument("plan", type=Path)
    audit_bias.add_argument("table", type=Path)
    audit_bias.add_argument("--kernels", type=Path)
    audit_bias.add_argument("--state", type=Path)
    forces = commands.add_parser("forces", help="Check a saved per-atom force decomposition in CSV")
    forces.add_argument("table", type=Path)
    forces.add_argument("--total", required=True)
    forces.add_argument("--terms", required=True, nargs="+")
    forces.add_argument("--unit", required=True)
    forces.add_argument("--tolerance", type=float, required=True)
    forces.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"))

    sample = commands.add_parser(
        "sample", help="Inspect two-state sampling support on ordered tables"
    )
    sample.add_argument("objective", type=Path)
    sample.add_argument("tables", type=Path, nargs="+")
    advice = commands.add_parser(
        "advise", help="List next checks or validate one external decision"
    )
    advice.add_argument("report", type=Path, help="One JSON report or - to read it from stdin")
    mode = advice.add_mutually_exclusive_group()
    mode.add_argument("--decision", type=Path, help="Revalidate a selected JSON object")
    mode.add_argument("--goal", help="Prepare an unranked choice list for this question")
    events = commands.add_parser("events", help="Compare recorded peaks on two observation grids")
    events.add_argument("trace", type=Path)
    events.add_argument("--field", required=True)
    events.add_argument("--threshold", type=float, required=True)
    events.add_argument("--stride", type=int, default=1)
    events.add_argument("--before", type=int, default=4)
    events.add_argument("--after", type=int, default=2)
    pair = commands.add_parser(
        "experiment", help="Validate a paired plan or compare supplied results offline"
    )
    pair.add_argument("spec", type=Path)
    pair.add_argument("--results", type=Path)
    bench = commands.add_parser(
        "benchmark", help="Evaluate a next-check policy on public synthetic cases"
    )
    group = bench.add_mutually_exclusive_group()
    group.add_argument("--export", action="store_true")
    group.add_argument("--responses", type=Path)
    tour = commands.add_parser("walkthrough", help="Run five offline synthetic examples")
    xvg = commands.add_parser("xvg", help="Inspect a single GROMACS XVG time series")
    xvg.add_argument("table", type=Path)
    rep = commands.add_parser(
        "replicates", help="Screen independent run estimates from a sampling report"
    )
    rep.add_argument("report", type=Path)
    rep.add_argument(
        "--independent",
        action="store_true",
        help="Attest independent starts, a matched target and protocol",
    )
    cal = commands.add_parser(
        "calibrate", help="Check numerical routines against constructed distributions"
    )
    trial = commands.add_parser("trial", help="Evaluate a frozen study under a one-check budget")
    trial.add_argument("study", type=Path)
    trial.add_argument(
        "--reverse", action="store_true", help="Reverse option order within each question"
    )
    trial.add_argument("--masked", action="store_true", help="Hide all questions")
    trial.add_argument(
        "--collapse",
        action="store_true",
        help="With --masked, show each distinct list of actions and values once",
    )
    group = trial.add_mutually_exclusive_group()
    group.add_argument("--export", action="store_true")
    group.add_argument("--responses", type=Path)
    review = commands.add_parser(
        "review", help="Combine file checks with optional sampling and event evidence"
    )
    review.add_argument("directory", type=Path)
    review.add_argument("--objective", type=Path)
    review.add_argument(
        "--table", action="append", default=[], help="Direct child name. Repeat per source."
    )
    review.add_argument(
        "--independent",
        action="store_true",
        help="Attest independent starts with matched target and protocol",
    )
    review.add_argument("--trace", help="Direct child name of a high-frequency event record")
    review.add_argument("--field")
    review.add_argument("--threshold", type=float)
    review.add_argument("--stride", type=int, default=1)
    review.add_argument("--goal", help="Optional question for the bilingual keyword checklist")
    group = review.add_mutually_exclusive_group()
    group.add_argument(
        "--request", action="store_true", help="Export only the question and cited options"
    )
    group.add_argument(
        "--decision", type=Path, help="Validate a selection for this question and evidence"
    )
    dep = commands.add_parser("dependence", help="Screen a recorded scalar for time correlation")
    dep.add_argument("table", type=Path)
    dep.add_argument("--field", required=True)
    dep.add_argument("--companion")
    dep.add_argument("--interval", type=float, required=True)
    dep.add_argument("--max-lag", type=int, default=128)
    overlap = commands.add_parser("overlap", help="Check empirical support across ordered windows")
    overlap.add_argument("spec", type=Path)
    overlap.add_argument("tables", type=Path, nargs="+")
    panel = commands.add_parser("panel", help="Create one blinded assessment or policy packet")
    panel.add_argument("--participant", required=True)
    judge = commands.add_parser("adjudicate", help="Lock two votes and exclude disputed cases")
    compare = commands.add_parser("compare", help="Score policies on matched consensus cases")
    compare.add_argument("--response", action="append", type=Path, default=[])
    for cmd in (panel, judge, compare):
        cmd.add_argument("registry", type=Path)
        cmd.add_argument(
            "--votes", type=Path, nargs=2, required=cmd is not panel, metavar=("A", "B")
        )
    start = commands.add_parser("start", help="Preview a directory and plan the next inspection")
    start.add_argument("directory", nargs="?", type=Path, default=Path("."))
    start.add_argument(
        "--file",
        action="append",
        default=[],
        metavar="ROLE=NAME",
        help="Select directly, e.g. --file table=observations.dat",
    )
    start.add_argument(
        "--field", help="Check a requested field against literal PRINT and observed headers"
    )
    assess = commands.add_parser(
        "assess", help="Test CV returns and rank stability on held-out histories"
    )
    assess.add_argument("plan", nargs="?", type=Path, help="Version 1 assessment JSON")
    assess.add_argument("tables", nargs="*", type=Path, help="One stable table per parent in order")
    examples = assess.add_mutually_exclusive_group()
    examples.add_argument(
        "--example", action="store_true", help="Run the bundled two-parent example"
    )
    examples.add_argument("--template", action="store_true", help="Print an editable JSON plan")
    assess.add_argument(
        "--register", action="store_true", help="Validate plan only, before evaluation"
    )
    assess.add_argument("--expect", metavar="SHA256", help="Require this registered plan digest")
    assess.add_argument(
        "--labels", type=Path, nargs="+", help="Separate label tables in parent order"
    )
    packet = commands.add_parser(
        "assignment", help="Prepare a single verified study packet offline"
    )
    packet.add_argument("plan", type=Path)
    packet.add_argument("participant")
    packet.add_argument("table", type=Path)
    study = commands.add_parser(
        "prospective", help="Register or score manual, agent and MDoctor-assisted diagnosis"
    )
    study.add_argument("plan", type=Path)
    study.add_argument("--results", type=Path, help="Reviewer votes or complete locked attempts")
    cv = commands.add_parser(
        "cv", help="Screen saved increments, state returns and optional reference labels"
    )
    watch = commands.add_parser(
        "watch", help="Observe recent complete records of one growing table"
    )
    for cmd in (cv, watch):
        cmd.add_argument("table", type=Path)
        add_table_options(cmd)
    follow = commands.add_parser(
        "track", help="Assess one complete rolling window under a fixed plan"
    )
    follow.add_argument("plan", type=Path)
    follow.add_argument("table", type=Path)
    follow.add_argument("--also", nargs="+", default=[], help="Report additional raw column ranges")
    follow.add_argument("--expect", metavar="SHA256", help="Require the registered plan digest")
    watch.add_argument(
        "--cv", action="store_true", help="Screen increments on the newest continuous suffix"
    )
    for cmd in (watch, follow):
        cmd.add_argument("--rows", type=int, default=1000)
        cmd.add_argument("--previous", type=Path, help="Single prior JSON report from this file")
        cmd.add_argument(
            "--count",
            type=int,
            default=1,
            help="Snapshots, default one. Repeated JSON uses one line per report",
        )
        cmd.add_argument(
            "--every",
            type=float,
            help="Wall seconds between snapshots, required for multiple reads",
        )
    usage = commands.add_parser(
        "usability", help="Assess registered time and safety criteria on matched policies"
    )
    usage.add_argument("registry", type=Path)
    usage.add_argument("protocol", type=Path)
    usage.add_argument("--votes", type=Path, nargs=2, required=True)
    usage.add_argument("--response", type=Path, action="append", default=[])
    for cmd in (
        first,
        group_cv,
        audit_bias,
        forces,
        start,
        assess,
        study,
        packet,
        cv,
        watch,
        follow,
        usage,
        dep,
        overlap,
        panel,
        judge,
        compare,
        sample,
        advice,
        events,
        pair,
        bench,
        tour,
        xvg,
        rep,
        cal,
        trial,
        review,
    ):
        cmd.add_argument("--format", choices=["text", "json", "html"], default="text")


def _envelope(kind, data):
    return {"kind": kind, "schema_version": SCHEMA_VERSION, "tool_version": VERSION, **data}


def _request(path):
    obj = load_json(path)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object.")
    return obj


def walkthrough():
    base = Path(__file__).parent / "example"
    sample = analyze_sampling(_request(base / "objective.json"), [base / "trace.dat"])
    return _envelope(
        "walkthrough",
        {
            "examples": [
                sample,
                advise(sample),
                _envelope(
                    "events",
                    analyze_events(base / "events.jsonl", field="max_force", threshold=4, stride=3),
                ),
                _envelope(
                    "experiment",
                    compare_experiment(
                        _request(base / "experiment.json"), load_json(base / "paired.json")
                    ),
                ),
                benchmark(),
            ],
            "limitations": ["Synthetic examples only. No new simulation was run."],
        },
    )


def observe(args, previous):
    if args.command == "track":
        return track(
            _request(args.plan),
            args.table,
            rows=args.rows,
            previous=previous,
            also=args.also,
            expected_sha256=args.expect,
        )
    return monitor(args.table, rows=args.rows, previous=previous, cv=args.cv, **table_options(args))


def run(args):
    if args.command == "diagnose":
        return diagnose(args.path, table=args.table, log=args.log)
    if args.command == "forces":
        return force_audit(
            args.table,
            total=args.total,
            terms=args.terms,
            unit=args.unit,
            tolerance=args.tolerance,
            replace=args.replace,
        )
    if args.command == "bias":
        return bias_audit(_request(args.plan), args.table, kernels=args.kernels, state=args.state)
    if args.command == "joint":
        if not 2 <= len(args.plans) <= 8:
            raise ValueError("Use 2 to 8 plans.")
        return joint([_request(p) for p in args.plans], args.table, rows=args.rows, also=args.also)

    if args.command == "start":
        files = {}
        for item in args.file:
            role, sep, name = item.partition("=")
            if not sep or not name or name in files:
                raise ValueError("Use --file ROLE=NAME once per direct child.")
            files[name] = role
        return start_run(args.directory, files=files or None, field=args.field)
    if args.command == "assignment":
        return assignment(_request(args.plan), args.participant, args.table)
    if args.command == "prospective":
        return prospective(_request(args.plan), _request(args.results) if args.results else None)
    if args.command == "assess":
        if args.example or args.template:
            if args.plan or args.tables or args.labels or args.register or args.expect is not None:
                raise ValueError("Use --example or --template alone.")
            folder = Path(__file__).parent / "example"
            if args.template:
                if args.format == "html":
                    raise ValueError("The assessment template is available as JSON only.")
                return _request(folder / "assessment.json")
            return assess_cv(
                _request(folder / "assessment.json"), [folder / "cv.dat", folder / "cv-second.dat"]
            )
        if not args.plan:
            raise ValueError("Use mdoctor assess --example or supply a plan and tables.")
        plan = _request(args.plan)
        if args.register:
            if args.tables or args.labels or args.expect is not None:
                raise ValueError("Use --register with a plan only.")
            return register_assessment(plan)
        return assess_cv(plan, args.tables, expected_sha256=args.expect, labels=args.labels)
    if args.command == "cv":
        return analyze_cv(args.table, **table_options(args))
    if args.command in ("watch", "track"):
        return observe(args, _request(args.previous) if args.previous else None)
    if args.command == "usability":
        return evaluate_usability(
            _request(args.registry),
            [_request(f) for f in args.votes],
            [_request(f) for f in args.response],
            _request(args.protocol),
        )
    if args.command == "dependence":
        return analyze_dependence(
            args.table,
            field=args.field,
            interval=args.interval,
            max_lag=args.max_lag,
            companion=args.companion,
        )
    if args.command == "overlap":
        return analyze_overlap(_request(args.spec), args.tables)
    if args.command in ("panel", "adjudicate", "compare"):
        spec = _request(args.registry)
        votes = [_request(v) for v in args.votes] if args.votes else None
        if args.command == "panel":
            return panel_packet(spec, args.participant, votes=votes)
        if args.command == "adjudicate":
            return adjudicate(spec, votes)
        return compare_panel(spec, votes, [_request(v) for v in args.response])
    if args.command == "xvg":
        return analyze_xvg(args.table)
    if args.command == "replicates":
        return summarize_replicates(_request(args.report), independent=args.independent)
    if args.command == "calibrate":
        return calibration()
    if args.command == "trial":
        spec = _request(args.study)
        opts = dict(reverse=args.reverse, masked=args.masked, collapse=args.collapse)
        if args.export:
            return export_trial(spec, **opts)
        return evaluate_trial(
            spec, _request(args.responses) if args.responses else None, policy=choose_check, **opts
        )
    if args.command == "review":
        result = review_run(
            args.directory,
            objective=_request(args.objective) if args.objective else None,
            tables=args.table,
            independent=args.independent,
            goal=args.goal,
            decision=_request(args.decision) if args.decision else None,
            trace=args.trace,
            field=args.field,
            threshold=args.threshold,
            stride=args.stride,
        )
        return review_request(result) if args.request else result
    if args.command == "sample":
        return analyze_sampling(_request(args.objective), args.tables)
    if args.command == "advise":
        report = (
            load_json_source(Source(sys.stdin.buffer, "stdin"))
            if str(args.report) == "-"
            else _request(args.report)
        )
        if args.goal is not None:
            return decision_request(report, args.goal)
        return advise(report, _request(args.decision) if args.decision else None)
    if args.command == "events":
        return _envelope(
            "events",
            analyze_events(
                args.trace,
                field=args.field,
                threshold=args.threshold,
                stride=args.stride,
                before=args.before,
                after=args.after,
            ),
        )
    if args.command == "experiment":
        spec = _request(args.spec)
        result = (
            compare_experiment(spec, load_json(args.results))
            if args.results
            else plan_experiment(spec)
        )
        return _envelope("experiment", result)
    if args.command == "benchmark":
        if args.export:
            return _envelope("exercises", {"cases": exercises()})
        return benchmark(_request(args.responses) if args.responses else None)
    if args.command == "walkthrough":
        return walkthrough()
    raise ValueError("Unknown workflow.")
