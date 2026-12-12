"""Compact scientific summaries, with full evidence in JSON or expandable HTML."""
import json
from html import escape

from .assessment_summary import assessment_rows
from .assignment import assignment_rows
from .bias import bias_rows
from .diagnose import diagnose_rows
from .forces import force_rows
from .model import VERSION
from .prospective import prospective_lines
from .track import joint_rows

_TITLES = {
    "diagnose": "Simulation evidence",
    "joint": "Joint CV observation",
    "forces": "Force component audit",
    "bias": "Bias history audit",
    "assignment": "Individual study packet",
    "assessment_plan": "CV assessment plan",
    "assessment": "CV robustness",
    "prospective": "Three-arm evaluation",
    "start": "First inspection",
    "cv": "Collective variable screen",
    "watch": "Recent saved observations",
    "track": "Rolling assessment",
    "usability": "Time and safety assessment",
    "ballot": "Offline review",
    "adjudication": "Independent assessments",
    "comparison": "Matched next checks",
    "overlap": "Window overlap",
    "dependence": "Serial dependence",
    "sampling": "Two-state sampling",
    "advice": "Next check",
    "events": "Event replay",
    "request": "External decision request",
    "experiment": "Paired experiment",
    "benchmark": "Decision benchmark",
    "exercises": "Decision exercises",
    "walkthrough": "Synthetic walkthrough",
    "xvg": "GROMACS time series",
    "replicates": "Independent run estimates",
    "calibration": "Known-answer checks",
    "trial_request": "Study questions",
    "trial": "Decision study",
    "review": "Run review",
}


def _rows(data):
    kind = data["kind"]
    if kind == "diagnose":
        yield from diagnose_rows(data)
    elif kind == "joint":
        yield from joint_rows(data)
    elif kind == "forces":
        yield from force_rows(data)
    elif kind == "bias":
        yield from bias_rows(data)
    elif kind == "assignment":
        yield from assignment_rows(data)
    elif kind in ("assessment_plan", "assessment"):
        yield from assessment_rows(data)
    elif kind == "prospective":
        for line in prospective_lines(data):
            yield "Study", line
    elif kind == "start":
        yield "Preview", f"{data['status']} · {len(data['inventory'])} recognized files"
        for item in data["inventory"]:
            yield item["role"], item["name"]
            info = item.get("declarations", {})
            if info.get("pair_styles"):
                yield "Declared pair styles", ", ".join(info["pair_styles"])
            if info.get("actions"):
                yield "Declared actions", ", ".join(info["actions"])
            for entry in info.get("prints", []):
                opts = entry["options"]
                yield (
                    "Requested output",
                    f"{opts.get('FILE','default')} · STRIDE {opts.get('STRIDE','default')} · {opts.get('ARG','unspecified')}",
                )
            if "fields" in item:
                yield (
                    "Observed header",
                    ", ".join(item["fields"][:32]) + (" …" if len(item["fields"]) > 32 else ""),
                )
                hint = item["spacing_hint"]
                yield (
                    "Spacing hint",
                    f"{hint:.10g} in recorded clock units" if hint else "unavailable",
                )
            if item.get("selection") == "name_only":
                yield "Scope", "Name only. File contents not checked."
        for f in data["findings"]:
            name = f["name"] + (f" line {f['line']}" if f["line"] else "")
            yield f["code"], name + " · " + f["message"]
        for route in data["routes"]:
            yield "Next", route
    elif kind == "track":
        snap = data["snapshot"]
        yield "Source", f"{snap['name']} · {snap['progress']} · {snap['status']}"
        yield (
            "Complete suffix",
            f"{snap['suffix_rows']} rows · {snap['partial_bytes']} trailing bytes ignored",
        )
        for item in snap["issues"]:
            yield (
                item["code"],
                f"First byte offset {item['offset']} · {item['count']} occurrence(s)",
            )
        comp = data["comparison"]
        if comp["status"] == "compared":
            yield (
                "Window comparison",
                (
                    f"{comp['before']} → {comp['after']} · "
                    f"round trips {comp['prior_trips']} → {comp['current_trips']} · overlap {comp['overlap']}"
                ),
            )
        else:
            yield (
                "Window comparison",
                comp["status"] + (" · " + comp["reason"] if "reason" in comp else ""),
            )
        for key, row in data["channels"].items():
            yield key, f"Observed {row['min']:.8g} to {row['max']:.8g} · latest {row['last']:.8g}"
        if data["assessment"]:
            yield "Line scope", "Reconstructed window only. Use JSON offsets for the original file."
            yield from assessment_rows(data["assessment"])
            for limit in data["assessment"]["limitations"]:
                yield "Scope", limit
        else:
            yield "Withheld", data["reason"]
    elif kind == "watch":
        yield "Source", f"{data['name']} · {data['field']} · {data['status']}"
        yield "Progress", data["progress"]
        yield (
            "Complete valid rows",
            f"{data['rows']} · last continuous segment {data['suffix_rows']}",
        )
        if data["rows"]:
            yield "Last observation", f"{data['last_value']:.10g} at {data['last_time']}"
            yield "Saved range", f"{data['min_value']:.10g} to {data['max_value']:.10g}"
        if data["partial_bytes"]:
            yield "Unfinished record", f"{data['partial_bytes']} bytes ignored at end"
        if data["middle_skipped"]:
            yield "Scope", "Unseen middle. Verify the header on a stable full copy."
        for item in data["issues"]:
            yield (
                item["code"],
                f"{item['count']} occurrence(s) · first byte offset {item['offset']}",
            )
        if "cv" in data:
            yield "CV scope", data["cv_scope"]
            if data["cv"]:
                yield from _rows(data["cv"])
                for note in data["cv"]["limitations"]:
                    yield "Scope", note
            else:
                yield "CV withheld", data["cv_reason"]
    elif kind == "cv":
        yield "Coordinate", f"{data['field']} · {data['rows']} rows · {data['status']}"
        yield (
            "Observed time",
            f"{data['first_time']} to {data['last_time']} · spacing {data['interval']:.10g}",
        )
        yield "Largest increment", f"{data['largest_jump']:.8g} at line {data['largest_jump_line']}"
        if data["jump_count"] is not None:
            yield "Above threshold", f"{data['jump_count']} above {data['max_jump']:g}"
        if data["support"]:
            s = data["support"]
            bounds = data["states"]
            yield (
                "State definition",
                " · ".join(f"{k} [{bounds[k][0]}, {bounds[k][1]})" for k in ("A", "B"))
                + (" · period " + str(data["period"]) if data["period"] else ""),
            )
            yield "Required dwell", f"{data['min_dwell']:g} in saved clock units"
            for row in data.get("dwell_sensitivity", []):
                yield (
                    f"Dwell {row['min_dwell']:g}",
                    f"A → B {row['a_to_b']} · B → A {row['b_to_a']} · round trips {row['round_trips']}",
                )
            yield "State counts", " · ".join(f"{k} {v}" for k, v in s["counts"].items())
            yield (
                "Committed transitions",
                f"A → B {s['a_to_b']} · B → A {s['b_to_a']} · round trips {s['round_trips']}",
            )
        else:
            yield "State returns", "Define independent physical intervals with --a and --b."
        r = data["reference"]
        if r:
            yield "Label counts", " · ".join(f"{k} {v}" for k, v in r["counts"].items())
            yield "Directed AUC", r["reason"] or f"{r['auc']:.6g} · empirical ranking only"
            if r["by_state"]:
                for k, counts in r["by_state"].items():
                    yield "Reference " + k, " · ".join(f"{name} {v}" for name, v in counts.items())
        else:
            yield (
                "State discrimination",
                "No independent reference labels. Separation remains untested.",
            )
        for reason in data["reasons"]:
            yield "Review", reason
    elif kind == "usability":
        yield "Assessment", data["mode"] + " · " + data["status"]
        yield (
            "Eligible",
            f"{data['eligible']} of {data['evaluation']} · {data['families']} families",
        )
        yield "Deadline", f"{data['protocol']['deadline_seconds']} seconds"
        if data["missing_policies"]:
            yield "Missing policies", ", ".join(data["missing_policies"])
        for name, s in data["summary"].items():
            yield (
                name,
                f"{s['accepted_on_time']} accepted on time · {s['wrong']} wrong · {s['late']} late · {s['timeouts']} timeouts · {s['missing_time']} missing times",
            )
            yield (
                "Cost and safety",
                f"{s['mean_penalized_seconds']:.3g} s penalized mean · {s['unsafe']} unsafe · {s['false_clearances']} false clearances",
            )
        if data["gain_seconds"] is not None:
            g = data["gain_seconds"]
            yield "Median gain", f"{g['median']:.3g} seconds per family"
            ci = g["median_interval"]
            yield (
                "Median interval",
                f"[{ci['lower']:.3g}, {ci['upper']:.3g}] seconds" if ci else "Unavailable",
            )
            yield "Added risk upper bound", f"{data['added_risk_upper']:.2%}"
    elif kind == "ballot":
        yield "Participant", f"{data['mode']} · {data['role']} · {data['participant']}"
        yield (
            "Tasks",
            f"{len(data['tasks'])} · use --format html to answer or --format json for a policy",
        )
        yield "Packet SHA256", data["packet_sha256"]
    elif kind in ("adjudication", "comparison"):
        yield "Mode", data["mode"]
        yield (
            "Cases",
            f"{data['registered']} registered · {data['evaluation']} evaluation · {data['eligible']} agreed",
        )
        yield "Disputes", ", ".join(data["conflicts"]) or "None"
        yield "Lock SHA256", data["lock_sha256"]
        if kind == "comparison":
            yield "Families", str(data["families"])
            yield "Pending policies", ", ".join(data["missing_policies"]) or "None"
            for name, s in data["summary"].items():
                yield (
                    name,
                    f"{s['matches']} matched · {s['unsafe']} unsafe · {s['false_clearances']} false clearances · {s['abstained']} abstentions",
                )
                yield (
                    "Exposure",
                    f"{s['tasks']} tasks · equal-family match {s['equal_family_match_rate']:.1%}",
                )
                if s["cost"]["seconds"] is not None:
                    yield "Recorded elapsed time", f"{s['cost']['seconds']:.2f} s"
                if s["failures"]:
                    yield "Missed", ", ".join(x["case"] for x in s["failures"])
            for pair in data["paired"]:
                d = pair["match_rate_difference"]
                ci = d["median_interval"]
                band = f"[{ci['lower']:+.1%}, {ci['upper']:+.1%}]" if ci else "interval unavailable"
                yield (
                    pair["left"] + " − " + pair["right"],
                    f"Median family difference {d['median']:+.1%} · {band}",
                )
    elif kind == "dependence":
        yield (
            "Source",
            f"{data['name']} · {data['rows']} observations · spacing {data['interval']:g}",
        )
        yield "Status", data["status"]
        for s in data["series"]:
            yield (
                s["field"],
                s["reason"]
                or f"g {s['statistical_inefficiency']:.6g} · effective samples {s['effective_samples']:.6g} · cutoff lag {s['cutoff_lag']}",
            )
            yield "Block means", " · ".join(f"{x:.6g}" for x in s["block_means"])
    elif kind == "overlap":
        yield "Status", data["status"]
        yield (
            "Coordinate",
            f"{data['coordinate']} ({data['value_unit']}) · {len(data['windows'])} windows · {data['bins']} bins",
        )
        yield "Threshold", f"{data['threshold']:g} · {len(data['components'])} component(s)"
        yield "Period", str(data["period"]) if data["period"] else "Nonperiodic"
        for p in data["weak_neighbors"]:
            yield "Weak neighbors", f"{p['left']} ↔ {p['right']} · {p['overlap']:.6g}"
        for s in data["sensitivity"]:
            yield (
                f"At {s['threshold']:g}",
                f"{len(s['components'])} component(s) · {len(s['weak_neighbors'])} weak neighbors",
            )
        yield (
            "Input checks",
            f"{sum(w['wrapped_rows'] for w in data['windows'])} wrapped rows · {sum(w['relaxed_intervals'] for w in data['windows'])} intervals using clock tolerance",
        )
    elif kind == "review":
        ev = data["evidence"]
        if data["goal"]:
            yield "Question", data["goal"]
        yield "File status", ev["files"]["status"]
        yield "Next check", data["next_check"]
        c = data["selected"]
        yield "Decision", data["policy"] + " · " + (c["action"] if c else "abstained")
        if c:
            yield "Evidence", f"{c['ref']} = {c['value']}"
        for file in ev["files"]["files"]:
            codes = [f["code"] for f in file["findings"] if f["severity"] != "info"]
            if codes:
                yield file["name"], ", ".join(codes)
        for name in ("sampling", "replicates", "events"):
            if name in ev:
                yield _TITLES[ev[name]["kind"]], ""
                yield from _rows(ev[name])
                for limit in ev[name]["limitations"]:
                    yield "Scope", limit
    elif kind == "xvg":
        yield "Source", data["name"]
        yield "Status", data["status"]
        yield "Series", f"{data['coordinate']} ({data['value_unit']}) · {data['rows']} saved rows"
        yield "Time", f"{data['first_time']} to {data['last_time']} {data['time_unit']}"
        yield (
            "Interval",
            f"{data['interval']:.8g} {data['time_unit']} · {data['irregular_intervals']} irregular",
        )
        yield "Saved-row mean", f"{data['mean_value']:.10g} {data['value_unit']}"
        yield "Range", f"{data['min_value']:.10g} to {data['max_value']:.10g}"
    elif kind == "replicates":
        yield "Status", f"{data['status']} · {data['source_count']} sources"
        for reason in data["reasons"]:
            yield "Review", reason
        if data["median_kj_mol"] is not None:
            yield "Run median", f"{data['median_kj_mol']:.7g} kJ/mol"
        ci = data["median_interval"]
        if ci:
            yield (
                "Median interval",
                f"[{ci['lower']:.7g}, {ci['upper']:.7g}] kJ/mol · coverage {ci['coverage']:.3%}",
            )
            if data["within_goal"] is not None:
                yield "Within requested width", str(data["within_goal"])
    elif kind == "calibration":
        yield "Status", data["status"]
        for c in data["cases"]:
            yield (
                c["name"],
                f"{'pass' if c['passed'] else 'fail'} · expected {c['expected']} · observed {c['observed']}",
            )
    elif kind == "trial":
        yield "Study", f"{data['cases']} cases across {data['families']} families"
        yield (
            "Layout",
            f"Masked {data['masked']} · Reversed {data['reverse']} · {data['questions_shown']} tasks",
        )
        for policy, s in data["summary"].items():
            yield (
                policy,
                f"{s['matches']} matched · {s['abstained']} abstentions · {s['false_clearances']} false clearances",
            )
            if s["missed_ids"]:
                yield "Missed", ", ".join(s["missed_ids"])
    elif kind == "sampling":
        spec = data["objective"]
        yield "Observation", f"{spec['coordinate']} · time in {spec['time_unit']}"
        for s in data["sources"]:
            yield (
                "Source",
                f"{s['name']} · {s['membership']['run']} · {len(s['segments'])} segment(s)",
            )
            if "value_unit" in s:
                yield "Value unit", s["value_unit"]
            for i, part in enumerate(s["segments"][:10], 1):
                n = part["counts"]
                yield f"Segment {i}", f"A {n['A']} · B {n['B']} · other {n['other']}"
                yield (
                    "Committed transitions",
                    f"A → B {part['a_to_b']} · B → A {part['b_to_a']} · round trips {part['round_trips']}",
                )
            if len(s["segments"]) > 10:
                yield "More segments", "See the full JSON evidence."
            if s["boundaries"]:
                yield "First boundary", str(s["boundaries"][0])
            if "estimate" in s:
                est = s["estimate"]
                if est["status"] == "withheld":
                    yield "ΔF withheld", " ".join(est["reasons"])
                else:
                    yield (
                        "F(B) − F(A)",
                        f"{est['delta_f_kj_mol']:.6g} kJ/mol · conditional estimate",
                    )
                    yield (
                        "Kish weight size",
                        " · ".join(f"{k} {est['states'][k]['kish_ess']:.4g}" for k in ("A", "B")),
                    )
        if data["comparisons"]:
            yield (
                "Cross-file checks",
                ", ".join(sorted({r["relation"] for r in data["comparisons"]})),
            )
    elif kind == "request":
        yield "Question", data["goal"]
        yield "Task", data["instruction"]
        for c in data["choices"]:
            yield c["action"], f"{c['ref']} = {c['value']}"
        yield "Handoff", "Use --format json for the exact choices."
    elif kind == "advice":
        choice = data["selected"]
        yield "Policy", data["policy"]
        yield choice["action"], data["next_check"]
        yield "Evidence", f"{choice['ref']} = {choice['value']}"
    elif kind == "events":
        yield "Field", data["field"]
        for label, key in (("Full trace", "peak"), (f"Stride {data['stride']}", "sampled_peak")):
            p = data[key]
            yield label, f"{p['value']:.8g} at step {p['step']}"
        yield (
            "Threshold hits",
            f"{data['threshold_hits']} full · {data['sampled_threshold_hits']} sampled",
        )
        yield "Step gaps", str(data["gaps"])
    elif kind == "experiment":
        yield "Changed factor", data["changed_factor"]
        yield "Planned exposure", f"{data['total_steps']} steps · no execution"
        yield "Status", data["status"]
        if "median_gain" in data:
            yield (
                "Median gain",
                f"{data['median_gain']:.6g} {data['spec']['metric']['unit']} · {data['parent_count']} parents",
            )
            ci = data["median_interval"]
            if ci:
                yield (
                    "Median interval",
                    f"[{ci['lower']:.6g}, {ci['upper']:.6g}] · coverage {ci['coverage']:.2%}",
                )
    elif kind == "benchmark":
        for policy, s in data["summary"].items():
            yield (
                policy,
                f"{s['correct']} of {data['cases']} matched · {s['abstained']} abstentions",
            )
    else:
        yield "Exercises", f"{len(data['cases'])} · use --format json for structured choices"


def render_result(data, fmt):
    if fmt == "json":
        return json.dumps(data, allow_nan=False, indent=2, sort_keys=True)
    if data["kind"] == "ballot" and fmt == "html":
        from .ballot import render_ballot

        return render_ballot(data)
    title = _TITLES[data["kind"]]
    items = data.get("examples", [data])
    if fmt == "text":
        lines = [f"MDoctor {VERSION} | {title}"]
        if len(items) > 1:
            lines.extend(data["limitations"])
        for d in items:
            if len(items) > 1:
                lines.append("\n" + _TITLES[d["kind"]])
            lines.extend(f"  {k}: {v}" for k, v in _rows(d))
            lines.extend(d.get("limitations", []))
        return "\n".join(lines)
    page = [
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>MDoctor · {title}</title><style>
body{{font:16px/1.52 system-ui,sans-serif;background:#f1f5f4;color:#102f39;margin:2em auto;max-width:850px;padding:0 16px;overflow-wrap:anywhere}}
h1,h2{{margin:.3em 0}}h2{{font-size:1.22em}}small,summary{{color:#00645c;font-weight:600}}
article{{background:white;padding:1.2rem 1.4rem;margin:1.2rem 0;border:1px solid #d2dfde;border-radius:9px}}
div{{display:grid;grid-template-columns:32% 1fr;gap:14px;border-top:1px solid #e1ebea;padding:.52rem 0}}
p{{color:#435962;font-size:.92em;margin:.55rem 0}}
summary{{cursor:pointer}}pre{{white-space:pre-wrap;font-size:.81em}}
@media(max-width:520px){{div{{display:block}}b{{display:block}}}}
</style></head><body><small>MDoctor · v{VERSION} · Offline analysis</small><h1>{title}</h1>"""
    ]
    if len(items) > 1:
        page.extend(f"<p>{escape(limit)}</p>" for limit in data["limitations"])
    for d in items:
        page.append(f"<article><h2>{_TITLES[d['kind']]}</h2>")
        page.extend(f"<div><b>{escape(k)}</b><span>{escape(v)}</span></div>" for k, v in _rows(d))
        page.extend(f"<p>{escape(limit)}</p>" for limit in d.get("limitations", []))
        page.append(
            "<details><summary>Inspect JSON evidence</summary><pre>"
            + escape(json.dumps(d, allow_nan=False, indent=2, sort_keys=True))
            + "</pre></details></article>"
        )
    return "\n".join(page + ["</body></html>"])
