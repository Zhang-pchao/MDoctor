"""Text, strict JSON and self-contained HTML renderings of the same evidence."""
import json
from html import escape

from .model import Finding, Report, Scan

_EMPTY = "No supported files selected. Check the directory or specify --file ROLE=NAME."
_RANK = {"error": 0, "warning": 1, "info": 2}


def _summary(scan: Scan) -> str:
    f = scan.facts
    if not scan.complete:
        return "incomplete read"
    if "thermo_rows" in f:
        return f"{f['thermo_rows']} thermo rows · {f['loop_summaries']} loop summaries"
    if "rows" in f:
        summary = f"{f['rows']} valid rows · {f['rejected_rows']} rejected"
        if "clock" in f:
            summary += f" · {f['clock']} {f['first_time']} to {f['last_time']}"
        if "cadence" in f:
            item = f["cadence"]
            summary += f" · mean interval {item['mean_interval']:.8g} {item['unit']}"
        return summary
    if "biases" in f:
        return " · ".join(b["action"] for b in f["biases"]) or "PLUMED declarations"
    if "pair_styles" in f:
        return " · ".join(f["pair_styles"]) or "LAMMPS declarations"
    return f"{scan.bytes_read} bytes"


def _items(report: Report) -> list[tuple[str, Finding]]:
    items = []
    for scan in report.files:
        for issue in scan.findings:
            location = scan.name if issue.line is None else f"{scan.name}:{issue.line}"
            items.append((location, issue))
    return sorted(items, key=lambda item: _RANK[item[1].severity])


def text_report(report: Report) -> str:
    lines = [f"MDoctor {report.tool_version} | {report.status} | {len(report.files)} files"]
    if not report.files:
        lines.append(_EMPTY)
    for loc, item in _items(report):
        count = f" (x{item.count})" if item.count > 1 else ""
        lines += [
            f"[{item.severity}] {item.code}{count} | {loc}",
            f"  {item.message}",
            f"  Next: {item.action}",
        ]
    for scan in report.files:
        lines.append(f"  {scan.name} [{scan.role}] {_summary(scan)}")
    lines.extend(report.limitations)
    return "\n".join(lines)


def json_report(report: Report) -> str:
    return json.dumps(report.to_dict(), allow_nan=False, indent=2, sort_keys=True)


def html_report(report: Report) -> str:
    """Escape all file-derived strings, including field names, and disallow scripts."""
    blocks = [
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>MDoctor · File review</title><style>
body{{max-width:860px;margin:2rem auto;padding:0 1rem;color:#193541;background:#f4f7f6;
font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}}
h1{{margin:.2em 0}} h2{{font-size:1.1rem;margin-top:1.5rem}}
article,details{{padding:1rem;background:white;margin:.6rem 0;border-radius:.35rem}}
article{{border-left:4px solid #34727b}}.warning{{border-color:#b9631d}}.error{{border-color:#ae304c}}
summary{{cursor:pointer}}pre{{white-space:pre-wrap;font-size:.85rem}}
small{{color:#455c68}}p{{margin:.35rem 0}}code{{color:#245667}}
</style></head><body><small>MDoctor {escape(report.tool_version)} · {len(report.files)} files ·
{escape(report.scope)} selection</small>
<h1>{escape(report.status.replace('_', ' ').capitalize())}</h1>"""
    ]
    if not report.files:
        blocks.append(f"<p>{_EMPTY}</p>")
    for limit in report.limitations:
        blocks.append(f"<p>{escape(limit)}</p>")
    items = _items(report)
    if items:
        blocks.append("<h2>Findings and next checks</h2>")
    for loc, item in items:
        blocks.append(
            f"""<article class="{escape(item.severity)}"><small>
{escape(item.severity.upper())} · {escape(item.code)} · {item.count} occurrence(s)</small>
<p><b>{escape(item.message)}</b></p><code>{escape(loc)}</code>
<p>{escape(item.action)}</p></article>"""
        )
    if report.files:
        blocks.append("<h2>Source evidence</h2>")
    for scan in report.files:
        data = json.dumps(scan.facts, indent=2, allow_nan=False)
        blocks.append(
            f"""<details><summary><b>{escape(scan.name)}</b> · {escape(_summary(scan))}</summary>
<small>{escape(scan.role)} · {scan.bytes_read} bytes · SHA-256 {escape(scan.sha256 or 'unavailable')}</small>
<pre>{escape(data)}</pre></details>"""
        )
    blocks.append("</body></html>")
    return "\n".join(blocks)
