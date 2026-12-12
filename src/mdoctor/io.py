"""Strict readers for explicit evidence files and versioned JSON requests."""
import json
import math
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO

MAX_LINE = 1 << 20
STEP_NAMES = frozenset({"step", "Step", "TimeStep"})
CLOCK_NAMES = STEP_NAMES | {"time"}


class Source:
    """One-pass line stream. A digest is available only after EOF."""

    def __init__(self, stream: BinaryIO, name: str):
        self.name = name
        self.bytes_read = 0
        self.sha256: str | None = None
        self._stream = stream

    def __iter__(self) -> Iterator[tuple[int, str]]:
        digest = sha256()
        line = 0
        while raw := self._stream.readline(MAX_LINE + 1):
            line += 1
            if len(raw) > MAX_LINE or b"\x00" in raw:
                raise ValueError(f"Binary or overlong record at line {line}")
            digest.update(raw)
            self.bytes_read += len(raw)
            yield line, raw.decode("utf-8-sig" if line == 1 else "utf-8").rstrip("\r\n")
        self.sha256 = digest.hexdigest()


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def read_lines(path: str | Path) -> Iterator[Source]:
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Select a regular file without symlinks.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if _identity(info) != _identity(os.fstat(fd)):
            raise ValueError("Source changed before reading.")
        source = Source(stream, path.name)
        yield source
        if source.sha256 is None or _identity(info) != _identity(path.lstat()):
            raise ValueError("Incomplete or unstable source. Retry on a stable snapshot.")


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON property.")
    return obj


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number.")
    return number


def _check_nesting(value, depth=0):
    # CPython decoders differ in their native recursion limit.
    if not isinstance(value, (list, dict)):
        return
    if depth >= 64:
        raise ValueError("JSON nesting exceeds 64 levels.")
    for item in value.values() if isinstance(value, dict) else value:
        _check_nesting(item, depth + 1)


def parse_json(text: str):
    try:
        result = json.loads(
            text, object_pairs_hook=_unique, parse_constant=_finite, parse_float=_finite
        )
        _check_nesting(result)
        return result
    except RecursionError as exc:
        raise ValueError("JSON nesting too deep.") from exc


def load_json_source(source: Source):
    parts = []
    for _, line in source:
        if source.bytes_read > 8 * 1024 * 1024:
            raise ValueError("JSON document exceeds 8 MiB.")
        parts.append(line)
    return parse_json("\n".join(parts))


def load_json(path: str | Path):
    with read_lines(path) as source:
        return load_json_source(source)
