"""Bounded, read-only snapshots of a named time table that may be growing."""
import math
import os
import stat
from collections import deque
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from .evaluation import _hash
from .io import CLOCK_NAMES, MAX_LINE
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number

_HEAD = 64 << 10
_TAIL = 8 << 20
_CLOCKS = CLOCK_NAMES
_BYTE_CLOCKS = {name.encode() for name in CLOCK_NAMES}


def seal_watch(report):
    """Recompute the canonical content digest after enriching a snapshot."""
    report["report_sha256"] = _hash({k: v for k, v in report.items() if k != "report_sha256"})
    return report


def _prior(previous, query):
    if previous is None:
        return
    error = "Use an intact previous watch report for the same path, version, field, interval and row budget."
    if not isinstance(previous, dict) or any(
        type(previous.get(k)) is not type(v) or previous.get(k) != v for k, v in query.items()
    ):
        raise ValueError(error)
    old = previous.copy()
    if old.pop("report_sha256", None) != _hash(old):
        raise ValueError(error)
    size = old.get("size_bytes")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size < 2**63:
        raise ValueError(error)
    for k in ("source_id", "sample_sha256"):
        if not isinstance(old.get(k), str) or len(old[k]) != 64:
            raise ValueError(error)
    if "last_time" not in old or "last_offset" not in old or "last_end" not in old:
        raise ValueError(error)
    offset = old["last_offset"]
    if offset is None:
        if old["last_time"] is not None or old["last_end"] is not None:
            raise ValueError(error)
    elif isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset < size:
        raise ValueError(error)
    else:
        end = old["last_end"]
        if isinstance(end, bool) or not isinstance(end, int) or not offset < end <= size:
            raise ValueError(error)
        _number(old["last_time"], "previous clock")


def _sample(stream, size):
    """Capture the header and tail as of a fixed byte boundary."""

    def read(offset, n):
        stream.seek(offset)
        b = stream.read(n)
        if len(b) != n:
            raise ValueError("The file shrank during the read. Retry on a fresh snapshot.")
        if b"\0" in b:
            raise ValueError("Binary data in the selected range.")
        return b

    if size <= _HEAD + _TAIL:
        tail = read(0, size)
        head = tail[:_HEAD]
        digest = sha256(tail)
    else:
        head = read(0, _HEAD)
        tail = read(size - _TAIL, _TAIL)
        digest = sha256(head)
        digest.update(tail)
    return head, tail, digest.hexdigest()


def _capture(path, previous):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Select a regular file without symlinks.")
    identity = (info.st_dev, info.st_ino)
    source = _hash(identity)
    size = info.st_size
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as stream:

        def check(s):
            if (s.st_dev, s.st_ino) != identity or s.st_size < size or not stat.S_ISREG(s.st_mode):
                raise ValueError("File replaced or truncated during inspection. Retry.")
            if s.st_size == size and (s.st_mtime_ns, s.st_ctime_ns) != (
                info.st_mtime_ns,
                info.st_ctime_ns,
            ):
                raise ValueError("File modified during inspection. Retry.")

        check(os.fstat(stream.fileno()))
        head, tail, digest = _sample(stream, size)
        progress = "baseline"
        if previous is not None:
            old = previous["size_bytes"]
            if previous["source_id"] != source:
                progress = "replaced"
            elif size < old:
                progress = "truncated"
            else:
                anchor = digest if size == old else _sample(stream, old)[2]
                if previous["sample_sha256"] != anchor:
                    progress = "rewritten"
                else:
                    progress = "unchanged" if size == old else "bytes_only"
        if _sample(stream, size)[2] != digest:
            raise ValueError("Sampled bytes changed during inspection. Retry.")
        check(os.fstat(stream.fileno()))
        end = path.lstat()
        check(end)
    return head, tail, dict(
        size_bytes=size,
        source_id=source,
        sample_sha256=digest,
        middle_skipped=len(tail) != size,
        grew_during_read=end.st_size > size,
        progress=progress,
    )


def _header(text):
    if text.startswith(b"#!") and text.split(None, 2)[:2] == [b"#!", b"FIELDS"]:
        return text.split()[2:]
    plain = text.lstrip(b"# \t")
    if (plain.split(None, 1) or [b""])[0] in _BYTE_CLOCKS:
        return plain.split()
    return None


def _rows(head, tail, size, field, rows, issue):
    """Return the newest header block with original zero-based record offsets."""
    header = None
    metadata = bytearray()
    records = deque(maxlen=rows)
    start = size - len(tail)
    offset = 0
    # Read the first header separately when the observed byte ranges do not touch.
    for raw in BytesIO(head):
        if not raw.endswith(b"\n"):
            break
        text = raw.decode("utf-8-sig" if offset == 0 else "utf-8").strip().encode()
        names = _header(text)
        if names is not None:
            if header is not None:
                break
            header = names
            if (
                not names
                or len(names) > 4096
                or len(names) != len(set(names))
                or names[0].decode() not in _CLOCKS
                or field.encode() not in names
            ):
                issue("invalid_header", offset)
                return None, (), []
        elif text.split(None, 2)[:2] == [b"#!", b"SET"]:
            metadata.extend(raw.removeprefix(b"\xef\xbb\xbf") if offset == 0 else raw)
        elif text and not text.startswith(b"#"):
            break
        offset += len(raw)
    if header is None:
        issue("missing_header", 0)
        return None, (), []
    valid = True

    def scan(data, base, skip, *, collect):
        nonlocal valid
        stream = BytesIO(data)
        stream.seek(skip)
        offset = base + skip
        seen = bool(base)
        for raw in stream:
            pos = offset
            offset += len(raw)
            if not raw.endswith(b"\n"):
                break
            if len(raw) > MAX_LINE:
                raise ValueError(f"Record exceeds 1 MiB at byte {pos}.")
            text = raw.strip()
            if not text:
                continue
            names = _header(text)
            if names is not None:
                valid = names == header
                issue("repeated_header" if valid else "changed_header", pos)
                records.clear()
                metadata.clear()
                seen = False
            elif text.split(None, 2)[:2] == [b"#!", b"SET"]:
                if seen or len(metadata) + len(raw) > _HEAD:
                    valid = False
                    issue("unexpected_metadata", pos)
                else:
                    metadata.extend(raw)
            elif valid and not text.startswith(b"#"):
                seen = True
                if collect:
                    records.append((pos, raw))

    if start:
        if offset == len(head) or b"\n" not in head[offset:]:
            raise ValueError("Header section exceeds the snapshot budget.")
        # A visible declaration after the first row can invalidate the schema.
        # Never use numeric rows from the head to fill a disconnected tail.
        scan(head, 0, offset, collect=False)
        offset = tail.find(b"\n") + 1
        # The cut may be exactly on a schema change. Never trust a partial
        # declaration to establish a new schema, or skip a visible conflict.
        cut = tail[:offset].strip()
        if _header(cut) is not None or cut.split(None, 2)[:2] == [b"#!", b"SET"]:
            valid = False
            issue("ambiguous_declaration", start)
    scan(tail, start, offset, collect=True)
    prefix = b"#! FIELDS " + b" ".join(header) + b"\n" + metadata
    return prefix, header, records if valid else []


def snapshot_table(path, *, field, interval, rows=1000, previous=None, offsets=None):
    """Return a compact report and a table of recent contiguous valid records, if any."""
    path = Path(path)
    field = _label(field, "field")
    if field in _CLOCKS or field.split() != [field]:
        raise ValueError("Select one non-clock field.")
    if isinstance(rows, bool) or not isinstance(rows, int) or not 1 <= rows <= 100_000:
        raise ValueError("Select 1 to 100000 recent rows.")
    interval = _number(interval, "interval", positive=True)
    query = dict(
        kind="watch",
        schema_version=SCHEMA_VERSION,
        tool_version=VERSION,
        name=path.name,
        path_id=sha256(os.fsencode(path.absolute())).hexdigest(),
        field=field,
        interval=interval,
        requested_rows=rows,
    )
    _prior(previous, query)
    head, tail, meta = _capture(path, previous)
    partial = len(tail) - tail.rfind(b"\n") - 1
    if partial > MAX_LINE:
        raise ValueError("Unterminated record exceeds 1 MiB.")
    issues = {}

    old = previous["last_offset"] if previous else None
    broken = False

    def issue(code, offset):
        nonlocal broken
        if (
            old is not None
            and offset > old
            and code
            in (
                "repeated_header",
                "changed_header",
                "clock_reset",
                "duplicate_time",
                "interval_change",
            )
        ):
            broken = True
        issues.setdefault(code, dict(code=code, count=0, offset=offset))["count"] += 1

    prefix, header, records = _rows(head, tail, meta["size_bytes"], field, rows, issue)
    first = last = low = high = value = last_offset = last_end = None
    count = 0
    suffix = []
    column = header.index(field.encode()) if records else None
    for pos, raw in records:
        try:
            values = [float(v) for v in raw.split(None, len(header))]
        except ValueError:
            values = []
        if len(values) != len(header):
            issue("malformed_row", pos)
            suffix.clear()
            continue
        if not all(math.isfinite(x) and abs(x) < 1e100 for x in values) or abs(values[0]) >= 1e99:
            issue("invalid_value", pos)
            suffix.clear()
            continue
        now = values[0]
        prior_clock = last if suffix else None
        # A single newly completed row can be the entire requested window.
        if meta["progress"] == "bytes_only" and previous["last_end"] == pos:
            prior_clock = previous["last_time"]
        if prior_clock is not None:
            dt = now - prior_clock
            if dt <= 0 or not math.isclose(dt, interval, rel_tol=1e-6):
                issue(
                    "clock_reset" if dt < 0 else "duplicate_time" if dt == 0 else "interval_change",
                    pos,
                )
                suffix.clear()
        suffix.append(raw)
        value = values[column]
        last_offset = pos
        last_end = pos + len(raw)
        first = now if first is None else first
        last = now
        low = value if low is None else min(low, value)
        high = value if high is None else max(high, value)
        count += 1
    if meta["progress"] == "bytes_only" and last_offset is not None:
        if old is None or last_offset > old:
            meta["progress"] = (
                "clock_discontinuity"
                if broken or (old is not None and last <= previous["last_time"])
                else "advanced"
            )
    review = issues or meta["progress"] in (
        "replaced",
        "truncated",
        "rewritten",
        "clock_discontinuity",
    )
    status = "inconclusive" if not count else "review" if review else "no_issues_detected"
    data = prefix + b"".join(suffix) if suffix else None
    if offsets is not None and suffix:
        offsets.extend(pos for pos, _ in list(records)[-len(suffix) :])
    report = dict(
        **query,
        **meta,
        rows=count,
        partial_bytes=partial,
        first_time=first,
        last_time=last,
        last_offset=last_offset,
        last_end=last_end,
        last_value=value,
        min_value=low,
        max_value=high,
        suffix_rows=len(suffix),
        status=status,
        suffix_sha256=sha256(data).hexdigest() if data else None,
        issues=list(issues.values()),
        limitations=[
            "Only complete recent records are inspected. A final unterminated record is omitted.",
            "Progress compares bounded byte ranges and saved clocks. It cannot establish job health or liveness.",
            "The initial schema is assumed through unseen data. Use a stable full copy to verify history.",
            "No inference about equilibration, CV quality or convergence follows from this snapshot.",
        ],
    )
    return seal_watch(report), data


def watch_table(path, *, field, interval, rows=1000, previous=None):
    """Read a single snapshot without writing to the simulation or polling a scheduler."""
    return snapshot_table(path, field=field, interval=interval, rows=rows, previous=previous)[0]
