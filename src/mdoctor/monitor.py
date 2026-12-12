"""Combine a bounded observation with diagnostics on its latest valid segment."""
from io import BytesIO

from .cv import analyze_cv
from .io import Source
from .watch import seal_watch, snapshot_table


def monitor(
    path,
    *,
    field,
    interval,
    rows=1000,
    previous=None,
    cv=False,
    states=None,
    period=None,
    reference=None,
    max_jump=None,
    min_dwell=0.0,
    dwell_grid=None,
):
    """The source is never opened for writing. Derived CV line numbers refer to the suffix."""
    report, data = snapshot_table(
        path, field=field, interval=interval, rows=rows, previous=previous
    )
    if not (
        cv
        or states is not None
        or reference is not None
        or period is not None
        or max_jump is not None
        or dwell_grid is not None
        or min_dwell
    ):
        return report
    report["cv"] = None
    report[
        "cv_scope"
    ] = "CV line numbers refer to a reconstructed continuous suffix with its own header."
    if data is None or report["suffix_rows"] < 2:
        report["cv_reason"] = "Need at least two consecutive complete rows in the latest segment."
        if report["status"] == "no_issues_detected":
            report["status"] = "inconclusive"
    else:
        summary = analyze_cv(
            Source(BytesIO(data), "suffix.dat"),
            field=field,
            interval=interval,
            states=states,
            period=period,
            reference=reference,
            max_jump=max_jump,
            min_dwell=min_dwell,
            dwell_grid=dwell_grid,
        )
        if summary["sha256"] != report["suffix_sha256"] or summary["rows"] != report["suffix_rows"]:
            raise ValueError("Inconsistent snapshot. Retry on a stable table.")
        if summary["status"] == "review":
            report["status"] = "review"
        report["cv"] = summary
    return seal_watch(report)


def add_table_options(parser):
    parser.add_argument("--field", required=True)
    parser.add_argument(
        "--interval",
        type=float,
        required=True,
        help="Expected spacing between saved records in file clock units",
    )
    parser.add_argument("--a", nargs=2, metavar=("LOW", "HIGH"), type=float)
    parser.add_argument("--b", nargs=2, metavar=("LOW", "HIGH"), type=float)
    parser.add_argument("--period", type=float)
    parser.add_argument(
        "--reference", help="Independent 0/1 annotation column (2 means unassigned)"
    )
    parser.add_argument("--max-jump", type=float)
    parser.add_argument("--min-dwell", type=float, default=0)
    parser.add_argument(
        "--dwell-grid",
        type=float,
        nargs="+",
        help="Compare 1 to 8 other minimum dwells on this segment",
    )


def table_options(args):
    if (args.a is None) != (args.b is None):
        raise ValueError("Specify both --a and --b.")
    return dict(
        field=args.field,
        interval=args.interval,
        states={"A": args.a, "B": args.b} if args.a else None,
        period=args.period,
        reference=args.reference,
        max_jump=args.max_jump,
        min_dwell=args.min_dwell,
        dwell_grid=args.dwell_grid,
    )
