"""One-window equivalence, exact source positions and conservative append handling."""
import json

import mdoctor
import pytest
from mdoctor import advise, assess_cv, track
from mdoctor.cli import main
from mdoctor.summary import render_result


@pytest.fixture
def plan():
    return dict(
        version=1,
        target="Two-state contrast",
        coordinate="q",
        value_unit="nm",
        time_unit="ps",
        interval=1,
        period=None,
        estimator="classical",
        states={"A": [-2, -0.5], "B": [0.5, 2]},
        parents=["p"],
        development_parents=[],
        dwells=[1],
        strides=[2],
        phase_mode="all",
    )


def _body(clock=0):
    return "".join(f"{clock+i} {x} {i+2}\n" for i, x in enumerate([-1, 1, -1, -1, 1, -1]))


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "table"
    p.write_text("#! FIELDS time q v\n#! SET time_unit ps\n" + _body())
    return p


def test_exact_source_and_stable_agreement(plan, path):
    original = path.read_bytes()
    path.write_bytes(original.replace(b"1 1 3\n", b"# ignored\n1 1 3\n") + b"6 -1 ")
    report = track(plan, path, rows=6, also=["v"])
    assert report["channels"]["v"] == {"min": 2, "max": 7, "last": 7}
    assert report["snapshot"]["partial_bytes"] == 5
    h = report["assessment"]["histories"][0]
    assert h["sha256"] == report["snapshot"]["suffix_sha256"]
    assert h["baseline"]["support"]["round_trips"] == 2
    w = h["comparisons"][0]["witness"]
    point = w["round_trips"]["first_lost"][1]
    assert point["first_line"] == 4 and point["first_offset"] == point["last_offset"]
    assert path.read_bytes()[point["first_offset"] :].startswith(b"1 1 3\n")
    assert "Reconstructed window" in render_result(report, "text")
    assert advise(report)["selected"]["ref"] == "/assessment/first_change/evidence"
    path.write_bytes(original)
    stable = assess_cv(plan, [path])["histories"][0]
    assert h["baseline"] == stable["baseline"]
    assert h["stride_grids"] == stable["stride_grids"]
    assert h["comparisons"][0]["variant"] == stable["comparisons"][0]["variant"]


@pytest.mark.parametrize(
    "extra,expected",
    [
        ("", "unchanged"),
        ("6 1", "bytes_only"),
        ("6 1 1\n", "compared"),
        (_body(6), "compared"),
        (_body(6) + "12 1 2\n", "unseen_gap"),
        ("0 1 1\n", "clock_discontinuity"),
        ("7 1 1\n", "clock_discontinuity"),
        ("5 1 1\n", "clock_discontinuity"),
        ("#! FIELDS time q v\n" + _body(6), "clock_discontinuity"),
        ("broken\n", "incomplete_window"),
    ],
)
def test_sliding_append(plan, path, extra, expected):
    first = track(plan, path, rows=6)
    with path.open("a") as stream:
        stream.write(extra)
    second = track(plan, path, rows=6, previous=first)
    result = second["comparison"]
    if expected == "compared":
        assert result["status"] == "compared"
        assert result["overlap"] == (extra.count("\n") == 1)
        assert result["current_trips"] - result["prior_trips"] == result["trip_difference"]
    else:
        assert result["status"] == "withheld" and result["reason"] == expected


@pytest.mark.parametrize("change", ["replaced", "truncated", "rewritten"])
def test_rotated_source(plan, path, change):
    previous = track(plan, path, rows=4)
    if change == "replaced":
        new = path.with_suffix(".new")
        new.write_bytes(path.read_bytes())
        new.replace(path)
    elif change == "truncated":
        path.write_text("time q v\n" + _body()[:6])
    else:
        path.write_bytes(path.read_bytes().replace(b"1 1 3", b"1 1 9"))
    r = track(plan, path, rows=4, previous=previous)
    assert r["comparison"]["reason"] == change
    assert advise(r)["selected"]["action"] == "check_lineage"


@pytest.mark.parametrize("bad", ["metadata", "digest", "query", "plan", "window", "file"])
def test_bind_prior(plan, path, bad):
    first = track(plan, path, rows=6)
    kwargs = {"rows": 6, "previous": first}
    if bad == "metadata":
        path.write_bytes(path.read_bytes().replace(b"unit ps", b"unit fs"))
    if bad == "digest":
        first["assessment"]["status"] = "reproduced"
    if bad == "query":
        kwargs["also"] = ["v"]
    if bad == "plan":
        plan["dwells"] = [2]
    if bad == "window":
        kwargs["rows"] = 5
    if bad == "file":
        other = path.with_suffix(".other")
        other.write_bytes(path.read_bytes())
        path = other
    with pytest.raises(ValueError):
        track(plan, path, **kwargs)


def test_short_window_withheld(plan, path):
    r = track(plan, path, rows=7)
    assert r["status"] == "withheld" and r["assessment"] is None
    assert advise(r)["selected"]["action"] == "request_evidence"
    assert "Only 6 of 7" in render_result(r, "html")


def test_track_cli_series(tmp_path, plan, path, capsys):
    doc = tmp_path / "plan.json"
    doc.write_text(json.dumps(plan))
    cmd = ["track", str(doc), str(path), "--rows", "6", "--also", "v", "--format", "json"]
    assert main(cmd + ["--count", "2", "--every", "0.001"]) == 0
    a, b = map(json.loads, capsys.readouterr().out.splitlines())
    assert b["comparison"]["previous_sha256"] == a["report_sha256"]
    assert b["comparison"]["reason"] == "unchanged"
    record = tmp_path / "first.json"
    record.write_text(json.dumps(a))
    assert main(cmd + ["--previous", str(record)]) == 0
    assert json.loads(capsys.readouterr().out) == b
    with pytest.raises(SystemExit):
        main(cmd + ["--expect", "stale"])


def test_short_and_invalid_phases(plan, path):
    r = assess_cv({**plan, "strides": [5, 7]}, [path])
    five, seven = r["histories"][0]["stride_grids"]
    assert five["unresolved_phases"] == [1, 2, 3, 4] and five["resolved"] == 1
    assert seven["trip_range"] is None and seven["difference_range"] is None
    assert r["status"] == "insufficient_evidence"
    for patch in ({"strides": [16, 17]}, {"phase_mode": False}):
        with pytest.raises(ValueError):
            assess_cv({**plan, **patch}, [path])


def test_every_phase_exact_endpoint_and_count(plan, tmp_path):
    states = "AABBAABAAABBBABABAAABBBAAB"
    p = tmp_path / "q"
    p.write_text("time q\n" + "".join(f"{i} {1 if s=='B' else -1}\n" for i, s in enumerate(states)))
    r = assess_cv({**plan, "strides": [2, 3, 4, 5]}, [p])
    history = r["histories"][0]

    def trips(xs):
        return sum(x != y for x, y in zip(xs, xs[1:])) // 2

    for grid in history["stride_grids"]:
        stride = grid["stride"]
        pairs = [item for item in history["comparisons"] if item["variant"]["stride"] == stride]
        assert len(pairs) == stride
        targets = []
        for k, item in enumerate(pairs):
            sampled = states[k::stride]
            end = k + (len(sampled) - 1) * stride
            targets.append(trips(sampled))
            assert item["phase"] == item["excluded_head_rows"] == k
            assert item["excluded_tail_rows"] == len(states) - 1 - end
            assert item["trip_difference"] == trips(sampled) - trips(states[k : end + 1])
            for key in ("baseline", "variant"):
                s = item[key]["support"]
                assert [s["start"], s["end"]] == [k, end]
                assert [s["first_line"], s["last_line"]] == [k + 2, end + 2]
        assert grid["trip_range"] == [min(targets), max(targets)]


def test_lammps_time_step_header(tmp_path):
    path = tmp_path / "force.dat"
    path.write_text(
        "# Time-averaged data for fix sample\n# TimeStep c_f[1] c_f[2]\n0 1 2\n1 2 9\n2 1 3\n"
    )
    r = mdoctor.analyze_events(path, field="c_f[2]", threshold=8, stride=2)
    assert r["peak"] == {"line": 4, "step": 1, "value": 9}
    assert r["sampled_peak"]["value"] == 3
    live = mdoctor.monitor(path, field="c_f[2]", interval=1, rows=3, cv=True)
    assert live["max_value"] == 9 and live["cv"]["rows"] == 3
    stable = mdoctor.inspect_run(tmp_path, files={"force.dat": "table"})
    assert stable.status == "no_issues_detected" and stable.files[0].facts["rows"] == 3
    with pytest.raises(ValueError):
        mdoctor.analyze_cv(path, field="TimeStep", interval=1)


def test_assignment_cli(tmp_path, capsys):
    from prospective_pilot import make_pilot

    docs, raw = make_pilot()
    p = tmp_path / "study.json"
    p.write_text(json.dumps(docs["plan"]))
    table = tmp_path / "q"
    table.write_text(raw["case0"])
    assert main(["assignment", str(p), "manual0", str(table), "--format", "html"]) == 0
    html = capsys.readouterr().out
    assert "Verified input" in html and "manual0" not in html and "votes" not in html


def test_mixed_step_time_rejected(plan, path, tmp_path):
    other = tmp_path / "step"
    other.write_text("Step q\n0 1\n1 -1\n2 1\n")
    with pytest.raises(ValueError, match="mix step"):
        assess_cv({**plan, "parents": ["one", "two"]}, [path, other])


@pytest.mark.parametrize(
    "pre", ["#! SET periodic_q yes", "#! SET time_unit fs", "\ufeff#! SET time_unit fs"]
)
def test_leading_metadata_applies_to_live_and_stable(pre, path, plan):
    path.write_text(pre + "\n#! FIELDS time q v\n" + _body())
    with pytest.raises(ValueError):
        track(plan, path, rows=6)
    with pytest.raises(ValueError):
        assess_cv(plan, [path])


def test_window_missing_a_reset_outside_row_budget(plan, path):
    before = track(plan, path, rows=6)
    with path.open("a") as stream:
        stream.write(_body() + _body(6))
    after = track(plan, path, rows=6, previous=before)
    assert after["comparison"]["reason"] == "unseen_gap"
    assert "trip_difference" not in after["comparison"]


@pytest.mark.parametrize(
    "declaration,issue",
    [
        ("#! FIELDS time v q", "changed_header"),
        ("# time v q", "changed_header"),
        ("#! SET time_unit fs", "unexpected_metadata"),
    ],
)
def test_visible_schema_change_before_unseen_middle(plan, path, monkeypatch, declaration, issue):
    import mdoctor.watch as watch

    prefix = "#! FIELDS time q v\n0 -1 1\n"
    head = prefix + declaration + "\n"
    monkeypatch.setattr(watch, "_HEAD", len(head))
    monkeypatch.setattr(watch, "_TAIL", 80)
    path.write_text(head + "# padding\n" * 20 + _body(1))
    r = track(plan, path, rows=6)
    assert r["snapshot"]["middle_skipped"]
    assert r["assessment"] is None
    assert r["snapshot"]["issues"] == [dict(code=issue, count=1, offset=len(prefix))]
    with path.open("a") as f:
        f.write("#! FIELDS time q v\n" + _body(7))
    r = track(plan, path, rows=6)
    assert r["snapshot"]["status"] == "review"
    assert r["assessment"]["histories"][0]["baseline"]["support"]["start"] == 7


def test_large_clock_dwell_and_display(plan, path):
    plan.update(interval=0.005, dwells=[0.005, 0.00501])
    for base in [0, 15000, 100000]:
        path.write_text(
            "time q\n"
            + "".join(f"{base + i / 200:.3f} {x}\n" for i, x in enumerate((-1, -1, 1, 1, -1, -1)))
        )
        r = track(plan, path, rows=6)
        history = r["assessment"]["histories"][0]
        exact, above = history["comparisons"][:2]
        assert history["baseline"]["support"]["round_trips"] == 1
        assert exact["variant"]["support"]["round_trips"] == 1
        assert exact.get("witness") is None
        assert above["variant"]["support"]["round_trips"] == 0
        assert above["witness"]["round_trips"]["lost"] == 1
        for fmt in ("text", "html"):
            text = render_result(r, fmt)
            assert f"{base}.025" in text and f"{base}.005" in text


def test_single_row_has_zero_dwell_even_on_large_clock(plan, path):
    path.write_text("time q\n100000 -1\n100001 1\n100002 -1\n")
    plan.update(dwells=[1e-13])
    h = track(plan, path, rows=3)["assessment"]["histories"][0]
    assert h["comparisons"][0]["variant"]["support"]["round_trips"] == 0
    assert h["comparisons"][0]["witness"]["visits"]["lost"] == 3


def test_declaration_exactly_at_tail_cut(plan, path, monkeypatch):
    import mdoctor.watch as watch

    tail = "#! FIELDS time v q\n" + _body(1)
    monkeypatch.setattr(watch, "_HEAD", 64)
    monkeypatch.setattr(watch, "_TAIL", len(tail))
    path.write_text("#! FIELDS time q v\n0 -1 1\n" + "# padding\n" * 20 + tail)
    r = track(plan, path, rows=6)
    assert r["snapshot"]["issues"][0]["code"] == "ambiguous_declaration"
    assert r["assessment"] is None
