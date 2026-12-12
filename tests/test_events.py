"""Event capture must not invent unobserved values or bridge a gap."""

import json
from hashlib import sha256

import pytest
from mdoctor.events import analyze_events, capture_events


def _write(tmp_path, text):
    path = tmp_path / "observations.txt"
    path.write_text(text, encoding="utf-8")
    return path


def _run(text, tmp_path):
    return analyze_events(_write(tmp_path, text), field="f", threshold=1)


def test_threshold_crossings_peak_and_sampling_are_distinct(tmp_path):
    data = [0, 2, 3, 1, 8, 8, 0, 1]
    text = "\n" + "".join(
        json.dumps({"step": i, "f": f, "other": 34}) + "\n" for i, f in enumerate(data, 3)
    )
    path = _write(tmp_path, text)
    out = analyze_events(str(path), field="f", threshold=2, stride=3, before=2, after=1)
    assert out["source"] == {
        "name": path.name,
        "sha256": sha256(text.encode()).hexdigest(),
        "bytes_read": len(text.encode()),
    }
    assert out["first_hit"] == {"step": 4, "value": 2, "line": 3}
    assert out["peak"] == {"step": 7, "value": 8, "line": 6}
    assert out["sampled_peak"] == {"step": 6, "value": 1, "line": 5}
    assert (out["rows"], out["sampled_rows"]) == (8, 3)
    assert (out["threshold_hits"], out["sampled_threshold_hits"]) == (4, 0)
    assert [r["step"] for r in out["window"]] == [5, 6, 7, 8]
    assert out["gaps"] == out["missing_steps"] == 0
    assert "cause" not in out and "diagnosis" not in out
    assert "cause" in " ".join(out["limitations"])
    json.dumps(out, allow_nan=False)


def test_rolling_window_is_a_snapshot_of_one_pass():
    def stream():
        row = {}
        for i in range(10000):
            row.update(step=i, f=-abs(40 - i))
            yield row

    out = capture_events(stream(), field="f", threshold=10, before=2, after=1)
    assert out["rows"] == 10000
    assert out["peak"] == out["sampled_peak"] == {"step": 40, "line": 41, "value": 0}
    assert [r["value"] for r in out["window"]] == [-2, -1, 0, -1]
    assert out["threshold_hits"] == 0 and out["first_hit"] is None


def test_step_grid_and_context_never_bridge_gaps(tmp_path):
    path = _write(tmp_path, "Step f\n10 1\n12 10\n13 8\n15 2\n")
    out = analyze_events(path, field="f", threshold=9, stride=3)
    assert out["gaps"] == 2 and out["missing_steps"] == 2
    assert out["first_gap"] == {"previous_step": 10, "step": 12, "line": 3}
    assert out["sampled_peak"]["step"] == 13
    assert [r["step"] for r in out["window"]] == [12, 13]


def test_plumed_explicit_steps_allow_consistent_repeated_headers(tmp_path):
    out = _run(
        "#! FIELDS time f step\n#! SET a 2\n0 -3 0.0000\n" "#! FIELDS time f step\n0.5 -1 1.00e0\n",
        tmp_path,
    )
    assert out["peak"] == {"step": 1, "line": 5, "value": -1}
    assert out["threshold_hits"] == 0


def test_zero_context_and_large_exact_clock(tmp_path):
    path = _write(tmp_path, "step f\n9007199254740992 10\n9007199254740993 11")
    out = analyze_events(path, field="f", threshold=10, before=0, after=0)
    assert out["peak"]["step"] == 9007199254740993
    assert out["window"] == [out["peak"]]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "#! FIELDS step f\n",
        "#! FIELDS time f\n1.1 3",
        "Step f f\n0 1 2",
        "step f\n0 1\n0 2",
        "step f\n1 1\n0 2",
        "step f\n0 nan",
        "step f\n0 -Infinity",
        "step f\n1.5 2",
        "step f\n0",
        "step f\n1e99999 3",
        "step f\nbogus 3",
        "step f\n-1 3",
        "#! FIELDS step f\n0 1\n#! FIELDS f step\n1 2",
        '{"step": 0, "f": NaN}',
        '{"step": 0, "f": 1e999}',
        '{"step": true, "f": 1}',
        '{"step": 1, "f": false}',
        '{"step": 1, "f": "2"}',
        '{"step": 1}',
        '{"step": 1, "f": 1, "f": 2}',
        '{"step": 1, "Step": 1, "f": 1}',
        '{"step": 1, "f": 1}\n{"step":',
        '{"step": 1, "f": 1}\n#! FIELDS step f',
    ],
)
def test_bad_sources_fail_without_partial_claims(tmp_path, text):
    with pytest.raises(ValueError):
        _run(text, tmp_path)


@pytest.mark.parametrize(
    "options",
    [
        {"field": "step"},
        {"field": ""},
        {"threshold": True},
        {"threshold": float("inf")},
        {"stride": 0},
        {"stride": False},
        {"before": -1},
        {"after": 1.5},
        {"before": 4096, "after": 1},
    ],
)
def test_invalid_parameters(options):
    with pytest.raises(ValueError):
        capture_events([{"step": 0, "f": 1}], **{"field": "f", "threshold": 2, **options})


def test_no_symlink_following(tmp_path):
    source = _write(tmp_path, "step f\n0 1\n")
    link = tmp_path / "linked.txt"
    link.symlink_to(source)
    with pytest.raises((ValueError, OSError)):
        analyze_events(link, field="f", threshold=1)


def test_stream_summary_agrees_with_independent_step_lookup():
    # Include ties and irregular sampling on a nonzero clock.
    records = [{"step": i, "x": (i * 3) % 11} for i in range(7, 98) if i % 8]
    values = {r["step"]: r["x"] for r in records}
    for stride in (1, 3, 7, 25, 100):
        result = capture_events(records, field="x", threshold=9, stride=stride)
        grid = [s for s in range(7, 98, stride) if s in values]
        expected_step = max(grid, key=values.get)
        assert result["sampled_peak"]["step"] == expected_step
        assert result["sampled_threshold_hits"] == sum(values[s] >= 9 for s in grid)
        assert result["missing_steps"] == 98 - 7 - len(records)
