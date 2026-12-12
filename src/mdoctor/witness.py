"""Exact spans of changed committed events on matching saved windows."""
from bisect import bisect_left
from math import isfinite
from operator import attrgetter

from .sampling import Point, _meets_dwell, _number

_KINDS = ("visits", "transitions", "round_trips")


def _check_rows(dense, retained):
    """Check one shared source grid, allowing reassignment or subsampling."""
    i = 0
    previous = None
    for p in dense:
        if not isfinite(p.time) or p.state not in ("A", "B", "other"):
            raise ValueError("Use finite times and assigned states.")
        if previous and (p.time <= previous.time or p.line <= previous.line):
            raise ValueError("A witness cannot cross a reset or repeated source row.")
        previous = p
        if i == len(retained) or p.line != retained[i].line:
            continue
        q = retained[i]
        if p.time != q.time or p.value != q.value or q.state not in ("A", "B", "other"):
            raise ValueError("Witness grids must share the same source observations.")
        i += 1
    if i != len(retained):
        raise ValueError("Retain ordered original rows from a single source grid.")


def _events(points, dwell):
    """Sorted by ending line, event type and ordered visit spans."""
    first = 0
    last = outbound = None
    for i, p in enumerate(points):
        if i + 1 < len(points) and p.state == points[i + 1].state:
            continue
        start = points[first]
        first = i + 1
        if p.state == "other" or not _meets_dwell(start.time, p.time, dwell):
            continue
        visit = (start.line, p.line, p.state)
        yield p.line, 0, (visit,)
        if last and last[2] != p.state:
            leg = (last, visit)
            yield p.line, 1, leg
            if outbound is None:
                outbound = leg
            else:
                # A second B visit before returning to A gives two distinct middle spans.
                chain = outbound + ((visit,) if last == outbound[1] else leg)
                yield p.line, 2, chain
                outbound = None
        last = visit


def _details(points, spans):
    result = []
    for start, end, state in spans:
        i = bisect_left(points, start, key=attrgetter("line"))
        j = bisect_left(points, end, key=attrgetter("line"))
        result.append(
            {
                "state": state,
                "first_line": start,
                "last_line": end,
                "start": points[i].time,
                "end": points[j].time,
                "dwell": points[j].time - points[i].time,
                "previous": points[i - 1].state if i else None,
                "next": points[j + 1].state if j + 1 < len(points) else None,
            }
        )
    return result


def witness(
    before: list[Point], after: list[Point], before_dwell: float, after_dwell: float
) -> dict | None:
    """Merge exact event streams. Return at most six examples, with no per-row index."""
    for d in (before_dwell, after_dwell):
        if _number(d, "dwell") < 0:
            raise ValueError("Use nonnegative dwell times.")
    if (
        not before
        or not after
        or any(before[i].line != after[i].line or before[i].time != after[i].time for i in (0, -1))
    ):
        return None
    if len(before) >= len(after):
        _check_rows(before, after)
    else:
        _check_rows(after, before)
    sections = {k: dict(lost=0, gained=0, first_lost=None, first_gained=None) for k in _KINDS}
    left, right = _events(before, before_dwell), _events(after, after_dwell)
    a, b = next(left, None), next(right, None)
    changed = False
    while a is not None or b is not None:
        if a == b:
            a, b = next(left, None), next(right, None)
            continue
        if b is None or (a is not None and a < b):
            event, grid, side = a, before, "lost"
            a = next(left, None)
        else:
            event, grid, side = b, after, "gained"
            b = next(right, None)
        section = sections[_KINDS[event[1]]]
        if not section[side]:
            section["first_" + side] = _details(grid, event[2])
        section[side] += 1
        changed = True
    if not changed:
        return None
    return dict(before_dwell=before_dwell, after_dwell=after_dwell, **sections)


def _span(visit):
    i, j = visit["first_line"], visit["last_line"]
    return f"{visit['state']} L{i}" + (f"–{j}" if i != j else "")


def witness_text(w: dict) -> str:
    """Separate a local inspection hint from the exact change in trip count."""
    parts = []
    for side in ("lost", "gained"):
        visits = w["visits"]["first_" + side]
        if visits:
            v = visits[0]
            parts.append(
                f"First {side} visit {_span(v)} (t={v['start']} to {v['end']}, "
                f"dwell {v['dwell']:g}, neighbors {v['previous'] or 'edge'}/{v['next'] or 'edge'})"
            )
    trips = w["round_trips"]
    key, label = (
        ("round_trips", "trip")
        if trips["lost"] or trips["gained"]
        else ("transitions", "transition")
    )
    for side in ("lost", "gained"):
        chain = w[key]["first_" + side]
        if chain:
            parts.append(f"First {side} {label} " + " → ".join(map(_span, chain)))
    parts.append(f"Net trips {trips['gained'] - trips['lost']:+d}")
    return " · ".join(parts)
