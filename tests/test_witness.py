"""Exact committed event witnesses on paired observations only."""
import json
from dataclasses import replace
from itertools import product

import pytest

from mdoctor.sampling import Point, _counts
from mdoctor.witness import witness, witness_text


def _rows(states):
    return [Point(i + 2, i, 1.0, "other" if s == "." else s, {}) for i, s in enumerate(states)]


def _net(section):
    return section["gained"] - section["lost"]


def test_first_visit_is_not_a_causal_explanation():
    points = _rows("A.AA.B.AA")
    w = witness(points, points, 0, 1)
    initial = w["visits"]["first_lost"][0]
    assert initial == dict(
        state="A",
        first_line=2,
        last_line=2,
        start=0,
        end=0,
        dwell=0,
        previous=None,
        next="other",
    )
    assert w["visits"]["lost"] == 2
    assert w["transitions"]["lost"] == 2
    assert w["transitions"]["gained"] == 0
    trip = w["round_trips"]["first_lost"]
    assert [v["first_line"] for v in trip] == [4, 7, 9]
    assert [v["dwell"] for v in trip] == [1, 0, 1]
    assert trip[1]["previous"] == trip[1]["next"] == "other"
    assert w["round_trips"]["first_gained"] is None
    text = witness_text(w)
    assert "First lost visit A L2" in text and "First lost trip A L4–5 → B L7 → A L9–10" in text
    assert "Net trips -1" in text


def test_cutoff_ties_and_reverse():
    p = _rows("AAABBAAA")
    assert witness(p, p, 0, 1) is None
    assert witness(p, p, 1, 1 + 1e-10) is None
    lost = witness(p, p, 1, 2)
    gained = witness(p, p, 2, 1)
    assert lost["visits"]["first_lost"] == gained["visits"]["first_gained"]
    assert lost["visits"]["first_lost"][0]["dwell"] == 1
    assert _net(lost["round_trips"]) == -1 and _net(gained["round_trips"]) == 1
    assert witness(p, p, 2, 2) is None


def test_repeated_middle_state_has_two_distinct_legs():
    p = _rows("AB.BA")
    w = witness(p, p, 0, 1)
    assert [v["first_line"] for v in w["round_trips"]["first_lost"]] == [2, 3, 5, 6]
    assert [v["state"] for v in w["transitions"]["first_lost"]] == ["A", "B"]


def test_shifted_boundary_can_replace_a_trip_without_changing_count():
    w = witness(_rows("AABAA"), _rows("ABBAA"), 0, 0)
    assert w["round_trips"]["lost"] == w["round_trips"]["gained"] == 1
    assert w["visits"]["first_lost"][0]["last_line"] == 3
    assert w["visits"]["first_gained"][0]["last_line"] == 2
    assert "Net trips +0" in witness_text(w)


def test_wrapped_half_open_intervals():
    from mdoctor.assess import _state

    values = [170, 180, -170, -10, 10, -175, 179]

    def angle_rows(low):
        states = dict(A=[170, -170], B=[low, 10])
        return [Point(i + 2, i, q, _state(q, states, 360), {}) for i, q in enumerate(values)]

    w = witness(angle_rows(-10), angle_rows(-9), 0, 0)
    trip = w["round_trips"]["first_lost"]
    assert [(v["first_line"], v["last_line"]) for v in trip] == [(2, 3), (5, 5), (7, 8)]
    assert w["visits"]["first_lost"][0]["state"] == "B"


@pytest.mark.parametrize("phase", [0, 1, 2])
def test_stride_can_create_apparent_dwell_on_matched_original_lines(phase):
    full = _rows("." * phase + "A..A..B..B..A..A")
    full = [replace(p, line=p.line * 2) for p in full]
    w = witness(full[phase:], full[phase::3], 1, 1)
    chain = w["round_trips"]["first_gained"]
    assert [v["first_line"] for v in chain] == [2 * (phase + i) for i in (2, 8, 14)]
    assert [v["dwell"] for v in chain] == [3, 3, 3]
    assert _net(w["round_trips"]) == 1


def test_unmatched_windows_and_invalid_source():
    p = _rows("ABABA")
    assert witness(p[:2], p[2:4], 0, 0) is None
    assert witness(p, p[:-1], 0, 0) is None
    assert witness([], [], 0, 0) is None
    assert _net(witness(p, p[::2], 0, 0)["round_trips"]) == -2
    reset = p[:2] + [replace(p[2], time=0)] + p[3:]
    with pytest.raises(ValueError, match="reset"):
        witness(reset, reset, 0, 1)
    with pytest.raises(ValueError, match="source"):
        witness(p, [p[0], replace(p[2], value=3.0), p[-1]], 0, 1)
    with pytest.raises(ValueError):
        witness(p, p, -1, 1)


def test_net_differences_match_all_short_traces():
    for sequence in product("AB.", repeat=5):
        p = _rows(sequence)
        before = _counts(p, 0)
        for q, d in ((p, 1), (p[::2], 0), (_rows(sequence[::-1]), 0)):
            after = _counts(q, d)
            w = witness(p, q, 0, d)

            def totals(s):
                return (sum(s["visits"].values()), s["a_to_b"] + s["b_to_a"], s["round_trips"])

            expected = [b - a for a, b in zip(totals(before), totals(after), strict=True)]
            assert expected == [
                _net(w[k]) if w else 0 for k in ("visits", "transitions", "round_trips")
            ]


def test_bounded_output_for_many_transitions():
    p = _rows("AB" * 2048 + "A")
    w = witness(p, p, 0, 1)
    assert w["round_trips"]["lost"] == 2048
    assert len(json.dumps(w, allow_nan=False)) < 2000
