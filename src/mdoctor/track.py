"""Read-only assessment of one bounded, complete window of an append-only table."""
import math
from io import BytesIO

from .assess import _state, assess_cv
from .assessment_plan import register_assessment
from .evaluation import _hash
from .io import CLOCK_NAMES, Source
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _meets_dwell
from .watch import seal_watch, snapshot_table


def _channel_rows(data, fields):
    """Report additional numeric channels on precisely the same validated rows."""
    stream = BytesIO(data)
    header = stream.readline().decode().split()[2:]
    if any(name not in header for name in fields):
        raise ValueError("A requested companion field is absent from the captured header.")
    indices = {name: header.index(name) for name in fields}
    for number, raw in enumerate(stream, 2):
        if raw.lstrip().startswith(b"#"):
            continue
        parts = raw.split()
        yield number, float(parts[0]), {name: float(parts[i]) for name, i in indices.items()}


def _update_ranges(ranges, values):
    for key, x in values.items():
        row = ranges.setdefault(key, {"min": x, "max": x})
        row.update(min=min(row["min"], x), max=max(row["max"], x), last=x)


def _channels(data, fields):
    ranges = {}
    for _, _, values in _channel_rows(data, fields):
        _update_ranges(ranges, values)
    return ranges


def _locate(report, offsets, header_lines):
    """Add absolute source byte coordinates without pretending to know global line numbers."""
    for pair in report["histories"][0]["comparisons"]:
        detail = pair.get("witness")
        if detail is None:
            continue
        for kind in ("visits", "transitions", "round_trips"):
            for side in ("first_lost", "first_gained"):
                for span in detail[kind][side] or []:
                    for edge in ("first", "last"):
                        span[edge + "_offset"] = offsets[span[edge + "_line"] - header_lines - 1]


def _compare(previous, snap, offsets, assessment):
    if previous is None:
        return {"status": "baseline"}
    old = previous["snapshot"]
    result = {"status": "withheld", "previous_sha256": previous["report_sha256"]}
    if snap["progress"] == "bytes_only" and assessment is None:
        result["reason"] = "incomplete_window"
    elif snap["progress"] != "advanced":
        result["reason"] = snap["progress"]
    elif not assessment or not previous["assessment"]:
        result["reason"] = "incomplete_window"
    elif old["issues"] or snap["issues"]:
        result["reason"] = "record_issue"
    elif old["last_offset"] not in offsets and old["last_end"] != offsets[0]:
        result["reason"] = "unseen_gap"
    else:
        left = previous["assessment"]["histories"][0]["baseline"]["support"]
        right = assessment["histories"][0]["baseline"]["support"]
        if not math.isclose(
            left["end"] - left["start"], right["end"] - right["start"], rel_tol=1e-6
        ):
            result["reason"] = "unequal_duration"
        else:
            result.update(
                status="compared",
                overlap=old["last_offset"] in offsets,
                before=[left["start"], left["end"]],
                after=[right["start"], right["end"]],
                prior_trips=left["round_trips"],
                current_trips=right["round_trips"],
                trip_difference=right["round_trips"] - left["round_trips"],
            )
    return result


def _validate_window(plan, rows, also):
    if len(plan["parents"]) != 1 or "label_time_unit" in plan:
        raise ValueError("Track one table with one parent. Use embedded labels or omit reference.")
    if not isinstance(also, (list, tuple)) or len(also) > 12:
        raise ValueError("Use at most 12 additional columns.")
    for field in also:
        if _label(field, "column").split() != [field] or field in CLOCK_NAMES:
            raise ValueError("Choose non-clock companion columns.")
    if len(set(also)) != len(also):
        raise ValueError("Use unique companion columns.")
    if not isinstance(rows, int) or isinstance(rows, bool) or not 2 <= rows <= 100_000:
        raise ValueError("Select 2 to 100000 rows for a tracking window.")
    if rows < 2 * plan.get("blocks", 1) or (
        plan.get("phase_mode") != "all" and rows <= max(plan.get("strides", [1]))
    ):
        raise ValueError("Increase --rows for the requested blocks and stride grids.")


def _screen_window(plan, data, snap, offsets):
    result = assess_cv(plan, [Source(BytesIO(data), "window.dat")])
    h = result["histories"][0]
    if h["sha256"] != snap["suffix_sha256"] or h["baseline"]["rows"] != len(offsets):
        raise ValueError("Snapshot identity mismatch.")
    _locate(result, offsets, h["baseline"]["support"]["first_line"] - 1)
    return result


def track(plan, path, *, rows=1000, previous=None, also=(), expected_sha256=None):
    """One snapshot per call. An intact preceding report is needed for an append comparison."""
    registered = register_assessment(plan)
    plan = registered["plan"]
    if expected_sha256 is not None and expected_sha256 != registered["plan_sha256"]:
        raise ValueError("Tracking plan differs from registration.")
    _validate_window(plan, rows, also)
    if previous is not None:
        if (
            not isinstance(previous, dict)
            or previous.get("kind") != "track"
            or previous.get("plan_sha256") != registered["plan_sha256"]
            or previous.get("also") != list(also)
            or not isinstance(previous.get("snapshot"), dict)
            or previous.get("report_sha256")
            != _hash({k: v for k, v in previous.items() if k != "report_sha256"})
        ):
            raise ValueError("Use an intact tracking report with the same plan and fields.")
    offsets = []
    snap, data = snapshot_table(
        path,
        field=plan["coordinate"],
        interval=plan["interval"],
        rows=rows,
        previous=previous["snapshot"] if previous else None,
        offsets=offsets,
    )
    result, channels, reason = None, {}, None
    if len(offsets) != rows:
        reason = f"Only {len(offsets)} of {rows} consecutive complete rows available."
    else:
        result = _screen_window(plan, data, snap, offsets)
        if also:
            channels = _channels(data, also)
    comparison = _compare(previous, snap, offsets, result)
    return seal_watch(
        {
            "kind": "track",
            "schema_version": SCHEMA_VERSION,
            "tool_version": VERSION,
            "plan_sha256": registered["plan_sha256"],
            "also": list(also),
            "snapshot": snap,
            "assessment": result,
            "channels": channels,
            "status": "withheld" if reason else result["status"],
            "reason": reason,
            "comparison": comparison,
            "first_offset": offsets[0] if offsets else None,
            "limitations": [
                "Lines refer to the reconstructed window. Event offsets locate original row starts in bytes.",
                "Windows may overlap. A count difference is not a count of new trips or an independent repeat.",
                "Only sampled byte ranges and complete rows are checked. No scheduler, convergence or rate inference.",
            ],
        }
    )


class _ReturnCounter:
    """Count each return on the first saved row satisfying its final visit's dwell."""

    def __init__(self, plan):
        self.plan = plan
        self.current = self.committed = None
        self.changes = 0

    def observe(self, time, value):
        state = _state(value, self.plan["states"], self.plan["period"])
        if state != self.current:
            self.current, self.start = state, time
        if (
            state != "other"
            and state != self.committed
            and _meets_dwell(self.start, time, self.plan.get("min_dwell", 0))
        ):
            self.changes += int(self.committed is not None)
            self.committed = state
        return self.changes // 2


def _first_changed_visit(history):
    """Earliest ending unmatched visit, with ties broken in plan and loss/gain order."""
    candidates = []
    for i, pair in enumerate(history["comparisons"]):
        if "witness" not in pair:
            continue
        for side in ("first_lost", "first_gained"):
            spans = pair["witness"]["visits"][side]
            if spans:
                candidates.append(
                    dict(
                        comparison_index=i,
                        kind=pair["kind"],
                        event=side,
                        state=spans[0]["state"],
                        offset=spans[0]["last_offset"],
                    )
                )
    return min(candidates, key=lambda r: r["offset"], default=None)


def _joint_observations(data, offsets, assessments, also):
    """Stream captured bytes, retaining only ranges and first event records."""
    counters, changes, totals = {}, {}, {}
    for field, report in assessments.items():
        counters[field] = _ReturnCounter(report["plan"])
        history = report["histories"][0]
        changes[field] = _first_changed_visit(history)
        totals[field] = history["baseline"]["support"]["round_trips"]
    difference, ranges, running = None, {}, {}
    fields = dict.fromkeys([*assessments, *also])
    for offset, (line, t, values) in zip(offsets, _channel_rows(data, fields), strict=True):
        _update_ranges(ranges, values)
        running = {k: c.observe(t, values[k]) for k, c in counters.items()}
        if difference is None and len(set(running.values())) > 1:
            difference = dict(line=line, time=t, offset=offset, values=values, round_trips=running)
        for item in changes.values():
            if item and item["offset"] == offset:
                item.update(line=line, time=t, values=values)
    if running != totals or any(v and "values" not in v for v in changes.values()):
        raise ValueError("Joint event accounting disagrees with the captured window.")
    return dict(
        channels=ranges,
        round_trips=totals,
        divergent=len(set(totals.values())) > 1,
        first_difference=difference,
        first_changes=changes,
    )


def joint(plans, path, *, rows=1000, also=()):
    """Observe distinct coordinates together in one bounded, single-parent snapshot."""
    if not isinstance(plans, (list, tuple)) or not 2 <= len(plans) <= 8:
        raise ValueError("Supply 2 to 8 plans for a joint observation.")
    registered = [register_assessment(p) for p in plans]
    first = registered[0]["plan"]
    digests = {}
    for item in registered:
        plan = item["plan"]
        _validate_window(plan, rows, also)
        for key in ("parents", "time_unit", "interval", "estimator", "bead_index"):
            if plan.get(key) != first.get(key):
                raise ValueError(f"Joint plans must agree on {key}.")
        field = plan["coordinate"]
        if field in digests:
            raise ValueError("Use distinct coordinates for joint plans.")
        digests[field] = item["plan_sha256"]
    offsets = []
    snap, data = snapshot_table(
        path, field=first["coordinate"], interval=first["interval"], rows=rows, offsets=offsets
    )
    report = dict(
        kind="joint",
        schema_version=SCHEMA_VERSION,
        tool_version=VERSION,
        snapshot=snap,
        plan_sha256=digests,
        also=list(also),
        time_unit=first["time_unit"],
        first_offset=offsets[0] if offsets else None,
        assessments={},
        channels={},
        round_trips={},
        divergent=None,
        first_changes={},
        first_difference=None,
        status="withheld",
        reason=None,
        limitations=[
            "All screens use one reconstructed suffix. Only sampled ranges are checked.",
            "Offsets are original row starts in bytes. Line numbers are local to the window.",
            "These dependent, unweighted counts cannot establish chemical identity, kinetics or convergence.",
        ],
    )
    if len(offsets) != rows:
        report["reason"] = f"Only {len(offsets)} of {rows} consecutive complete rows available."
    else:
        for item in registered:
            plan = item["plan"]
            report["assessments"][plan["coordinate"]] = _screen_window(plan, data, snap, offsets)
        report.update(_joint_observations(data, offsets, report["assessments"], also))
        review = (
            snap["issues"] or report["first_difference"] or any(report["first_changes"].values())
        )
        report["status"] = "review" if review else "observed"
    return seal_watch(report)


def joint_rows(report):
    """Summarize baseline divergence separately from within-plan sensitivity."""
    snap = report["snapshot"]
    yield "Joint comparison", report["status"]
    yield "Source", f"{snap['name']} · {snap['suffix_rows']} complete consecutive rows"
    yield "Trailing bytes ignored", str(snap["partial_bytes"])
    for issue in snap["issues"]:
        yield issue["code"], f"First byte offset {issue['offset']} · {issue['count']} occurrence(s)"
    if report["reason"]:
        yield "Withheld", report["reason"]
        return
    unit = report["time_unit"]
    yield "Shared window", f"{snap['first_time']} to {snap['last_time']} {unit}"
    yield "Snapshot SHA-256", snap["suffix_sha256"]

    def record(event):
        values = ", ".join(f"{k}={x:.8g}" for k, x in event["values"].items())
        return f"{event['time']} {unit} · byte {event['offset']} · {values}"

    for k, assessment in report["assessments"].items():
        a = assessment["plan"]
        yield (
            k,
            (
                f"{report['round_trips'][k]} baseline round trips · {assessment['status']} · "
                f"states {a['states']} {a['value_unit']} · dwell {a.get('min_dwell',0)} {unit}"
            ),
        )
    yield "Different final counts", str(report["divergent"])
    difference = report["first_difference"]
    if difference:
        yield "First unequal running counts", f"{difference['round_trips']} · " + record(difference)
    for k, event in report["first_changes"].items():
        if event:
            label = event["event"].replace("_", " ")
            yield f"{k} · {label} visit ({event['kind']})", record(event)
    for key, row in report["channels"].items():
        yield key, f"Saved range {row['min']:.8g} to {row['max']:.8g} · latest {row['last']:.8g}"
