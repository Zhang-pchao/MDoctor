"""Exercise watch snapshots against temporary local writers and deliberately bad records."""
import json
from hashlib import sha256

import pytest
from mdoctor import watch
from mdoctor.watch import seal_watch, snapshot_table, watch_table


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "COLVAR"
    path.write_bytes(b"#! FIELDS time q extra\n0 1 0\n1 2 0\n")
    return path


def read(path, **options):
    return watch_table(path, **{"field": "q", "interval": 1, **options})


def append(path, raw):
    with path.open("ab") as f:
        f.write(raw)


def codes(report):
    return [issue["code"] for issue in report["issues"]]


@pytest.mark.parametrize(
    "header", ["#! FIELDS time q", "# Step q", "step q", "\ufeff# time q", "  time q "]
)
def test_headers_and_digest(table, header):
    data = (header + "\r\n0 -4\r\n1 8\r\n2 3\r\n").encode()
    table.write_bytes(data)
    report, suffix = snapshot_table(table, field="q", interval=1, rows=2)
    assert report["rows"] == report["suffix_rows"] == 2
    assert (report["first_time"], report["last_time"]) == (1, 2)
    assert (report["min_value"], report["max_value"], report["last_value"]) == (3, 8, 3)
    assert report["progress"] == "baseline" and report["status"] == "no_issues_detected"
    assert report["sample_sha256"] == sha256(data).hexdigest()
    assert report["suffix_sha256"] == sha256(suffix).hexdigest()
    assert not report["middle_skipped"]
    assert suffix.endswith(b"1 8\r\n2 3\r\n")
    assert table.read_bytes() == data


def test_trailing_fragment_then_new_row(table):
    append(table, b"2 9 0")
    before = read(table)
    assert before["partial_bytes"] == 5
    assert before["last_time"] == 1
    assert read(table, previous=json.loads(json.dumps(before)))["progress"] == "unchanged"
    append(table, b"0")
    current = read(table, previous=before)
    assert current["progress"] == "bytes_only"
    append(table, b"\n")
    after = read(table, previous=current)
    assert after["progress"] == "advanced"
    assert after["last_value"] == 9 and after["partial_bytes"] == 0
    assert after["rows"] == 3


@pytest.mark.parametrize("change", ["replaced", "truncated", "rewritten"])
def test_incompatible_updates(table, change):
    before = read(table)
    if change == "replaced":
        table.rename(table.with_name("old"))
        table.write_bytes(table.with_name("old").read_bytes())
    elif change == "truncated":
        table.write_bytes(b"time q\n0 2\n")
    else:
        table.write_bytes(table.read_bytes().replace(b"0 1 0", b"0 2 0") + b"2 3 0\n")
    report = read(table, previous=before)
    assert report["progress"] == change
    assert report["status"] == "review"


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"# comment\n",
        b"#! FIELDS time q",
        b"1 2\n",
        b"#! FIELDS time other\n1 2\n",
        b"time q q\n1 1 1\n",
        b"#! FIELDS q time\n1 2\n",
    ],
)
def test_missing_or_invalid_header(table, bad):
    table.write_bytes(bad)
    result, data = snapshot_table(table, field="q", interval=1)
    assert result["status"] == "inconclusive" and result["rows"] == 0
    assert codes(result) in (["missing_header"], ["invalid_header"])
    assert data is None and result["suffix_sha256"] is None


@pytest.mark.parametrize(
    "bad,kind",
    [
        (b"2 NaN 1\n", "invalid_value"),
        (b"inf 2 1\n", "invalid_value"),
        (b"2 1 -inf\n", "invalid_value"),
        (b"2 3\n", "malformed_row"),
        (b"x 2 1\n", "malformed_row"),
        (b"2 3 4 5\n", "malformed_row"),
    ],
)
def test_malformed_row_is_a_boundary(table, bad, kind):
    offset = table.stat().st_size
    append(table, bad)
    report, data = snapshot_table(table, field="q", interval=1)
    assert report["issues"] == [dict(code=kind, count=1, offset=offset)]
    assert data is None and report["suffix_rows"] == 0 and report["rows"] == 2
    append(table, bad + b"3 1 1\n4 2 1\n")
    report, data = snapshot_table(table, field="q", interval=1)
    assert report["issues"][0]["count"] == 2
    assert report["suffix_rows"] == 2
    assert data == b"#! FIELDS time q extra\n3 1 1\n4 2 1\n"


@pytest.mark.parametrize(
    "t,code", [(0, "clock_reset"), (1, "duplicate_time"), (3, "interval_change")]
)
def test_clock_issues(table, t, code):
    before = read(table)
    append(table, f"{t} 0 1\n{t+1} 1 1\n".encode())
    result = read(table, previous=before)
    assert result["progress"] == "clock_discontinuity"
    assert codes(result) == [code]
    assert result["status"] == "review" and result["suffix_rows"] == 2


def test_metadata_and_repeat(table):
    append(table, b"#! FIELDS time q extra\n#! SET min_q -pi\n#! SET max_q pi\n2 0 0\n")
    result, suffix = snapshot_table(table, field="q", interval=1)
    assert result["rows"] == 1 and codes(result) == ["repeated_header"]
    assert suffix == b"#! FIELDS time q extra\n#! SET min_q -pi\n#! SET max_q pi\n2 0 0\n"
    append(table, b"#! FIELDS time extra q\n3 2 0\n")
    result, suffix = snapshot_table(table, field="q", interval=1)
    assert "changed_header" in codes(result) and suffix is None


def test_late_metadata(table):
    append(table, b"#! SET min_q -pi\n2 0 0\n")
    assert codes(read(table)) == ["unexpected_metadata"]
    assert read(table)["rows"] == 0


def test_boundaries_of_sampled_ranges(table, monkeypatch):
    monkeypatch.setattr(watch, "_HEAD", 64)
    monkeypatch.setattr(watch, "_TAIL", 36)
    data = b"#! FIELDS time q\n#! SET max_q 10\n" + b"".join(
        f"{i} 2\n".encode() for i in range(100)
    )
    table.write_bytes(data)
    before, suffix = snapshot_table(table, field="q", rows=4, interval=1)
    assert before["middle_skipped"]
    assert before["sample_sha256"] == sha256(data[:64] + data[-36:]).hexdigest()
    assert before["first_time"] == 96 and before["last_time"] == 99
    assert b"#! SET max_q 10\n" in suffix
    append(table, b"100 1\n")
    assert read(table, rows=4, previous=before)["progress"] == "advanced"
    table.write_bytes(data[:-5] + b"99 3\n100 3\n")
    assert read(table, rows=4, previous=before)["progress"] == "rewritten"


@pytest.mark.parametrize("change", ["append", "rewrite", "truncate", "rotate"])
def test_writes_during_capture(table, monkeypatch, change):
    initial = table.read_bytes()
    original = watch._sample

    def racing(stream, size):
        data = original(stream, size)
        monkeypatch.setattr(watch, "_sample", original)
        if change == "append":
            append(table, b"2 9 0\n")
        elif change == "rotate":
            table.rename(table.with_name("prior"))
            table.write_bytes(initial)
        elif change == "rewrite":
            table.write_bytes(initial.replace(b"0 1 0", b"0 8 0") + b"2 9 0\n")
        else:
            table.write_bytes(initial[:20])
        return data

    monkeypatch.setattr(watch, "_sample", racing)
    if change == "append":
        snap = read(table)
        assert snap["grew_during_read"]
        assert snap["size_bytes"] == len(initial) and snap["rows"] == 2
        assert read(table, previous=snap)["progress"] == "advanced"
    else:
        with pytest.raises(ValueError):
            read(table)


@pytest.mark.parametrize(
    "options",
    [
        {"rows": True},
        {"rows": 0},
        {"rows": 100001},
        {"interval": float("nan")},
        {"interval": False},
        {"interval": 0},
        {"field": "time"},
        {"field": "q extra"},
    ],
)
def test_query_bounds(table, options):
    with pytest.raises(ValueError):
        read(table, **options)


def test_nonregular_and_binary(table, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(table)
    for path in [link, tmp_path]:
        with pytest.raises(ValueError, match="regular file"):
            read(path)
    append(table, b"\0")
    with pytest.raises(ValueError, match="Binary"):
        read(table)


def test_bind_report(table):
    report = read(table)
    report["cv"] = {"detail": "changes digest"}
    with pytest.raises(ValueError):
        read(table, previous=report)
    seal_watch(report)
    assert read(table, previous=report)["progress"] == "unchanged"
    for opts in [{"interval": 2}, {"rows": 5}, {"field": "other"}]:
        with pytest.raises(ValueError, match="previous"):
            read(table, previous=report, **opts)
    with pytest.raises(ValueError, match="previous"):
        read(table.parent / "elsewhere", previous=report)
    for k, v in [
        ("size_bytes", 2**64),
        ("last_offset", "bad"),
        ("sample_sha256", None),
        ("source_id", False),
    ]:
        with pytest.raises(ValueError, match="previous"):
            read(table, previous=seal_watch({**report, k: v}))


def test_one_completed_row_across_snapshot_boundary(table):
    append(table, b"5 1")
    old = read(table, rows=1)
    append(table, b" 1\n")
    report = read(table, rows=1, previous=old)
    assert report["progress"] == "clock_discontinuity"
    assert report["rows"] == 1
    assert codes(report) == ["interval_change"]


def test_first_header_periodic_metadata(table):
    lines = b"#! FIELDS time q\n#! SET min_q -pi\n#! SET max_q pi\n"
    table.write_bytes(lines + b"0 -1\n1 0\n2 3\n3")
    result, data = snapshot_table(table, field="q", interval=1, rows=2)
    assert data == lines + b"1 0\n2 3\n"
    assert result["partial_bytes"] == 1
