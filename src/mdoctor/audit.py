"""Directory selection, streaming IO and reader registration."""
from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path

from .checks import check_links, compare_parent_state
from .model import Lines, Report, Scan
from .readers import lammps, plumed, tables

MAX_LINE = 1 << 20
MAX_FILES = 256


@dataclass(frozen=True)
class Adapter:
    role: str
    patterns: tuple[str, ...]
    read: Callable[[Scan, Lines], None]


ADAPTERS = (
    Adapter("lammps_input", ("in.lammps", "in.run", "in.lmp"), lammps.read_input),
    Adapter("lammps_log", ("log.lammps", "log.lammps.[0-9]*"), lammps.read_log),
    Adapter("plumed_input", ("plumed.dat", "plumed.in", "plumed.plumed"), plumed.read_input),
    Adapter("plumed_log", ("plumed.log",), tables.read_plumed_log),
    Adapter("colvar", ("COLVAR", "COLVAR.*", "COLVAR_[0-9]*"), tables.read_table),
    Adapter("kernels", ("KERNELS", "KERNELS.*"), tables.read_table),
    Adapter("state", ("STATE", "STATE.*"), tables.read_table),
    Adapter("hills", ("HILLS", "HILLS.*"), tables.read_table),
    Adapter("model_devi", ("model_devi.out",), tables.read_table),
    Adapter("table", (), tables.read_table),
)


def _scan(path: Path, adapter: Adapter) -> Scan:
    scan = Scan(path.name, adapter.role)
    digest = sha256()

    def lines(stream) -> Lines:
        line = 0
        while raw := stream.readline(MAX_LINE + 1):
            line += 1
            scan.bytes_read += len(raw)
            digest.update(raw)
            if len(raw) > MAX_LINE or b"\x00" in raw:
                scan.add(
                    "file.format",
                    "error",
                    "Binary input or line longer than 1 MiB.",
                    "Select an uncompressed text file with supported line lengths.",
                    line,
                )
                return
            try:
                yield line, raw.decode("utf-8-sig" if line == 1 else "utf-8").rstrip("\r\n")
            except UnicodeDecodeError:
                scan.add(
                    "file.encoding",
                    "error",
                    "Expected UTF-8 text.",
                    "Check for compression or a different text encoding.",
                    line,
                )
                return
        scan.complete = True

    def identity(st: os.stat_result) -> tuple[int, ...]:
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode):
            scan.add(
                "file.skipped",
                "warning",
                "Symlink or non-regular file was skipped.",
                "Select a regular file in the intended directory.",
            )
            return scan
        # Avoid following a link or blocking on a FIFO swapped in after lstat.
        fd = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        with os.fdopen(fd, "rb") as stream:
            if identity(before) != identity(os.fstat(fd)):
                raise OSError("file changed before reading")
            adapter.read(scan, lines(stream))
            if scan.complete:
                scan.sha256 = digest.hexdigest()
            if not scan.complete and not scan.findings:
                scan.add(
                    "file.partial",
                    "warning",
                    "Reader stopped before reaching the end.",
                    "Check reader coverage before interpreting the output.",
                )
            if not scan.bytes_read:
                scan.add(
                    "file.empty",
                    "warning",
                    "Selected file has zero bytes.",
                    "Check write frequency, flush and producer status.",
                )
            if identity(before) != identity(path.lstat()):
                scan.complete = False
                scan.add(
                    "file.changed",
                    "warning",
                    "File changed during inspection.",
                    "Repeat on a stable snapshot before comparing results.",
                )
    except OSError:
        scan.complete = False
        scan.add(
            "file.io",
            "error",
            "File could not be read consistently.",
            "Check the selected filename, permissions and concurrent writers.",
        )
    return scan


def inspect_run(
    directory: str | Path,
    *,
    files: Mapping[str, str] | None = None,
    parent_state: str | Path | None = None,
    adapters: Iterable[Adapter] = ADAPTERS,
    checks: Iterable[Callable[[list[Scan]], None]] = (check_links,),
) -> Report:
    """Inspect one directory. A filename-to-role mapping replaces name discovery."""
    root = Path(directory)
    if not root.is_dir():
        raise ValueError("Choose an existing run directory.")
    registry: dict[str, Adapter] = {}
    for reader in adapters:
        if reader.role in registry:
            raise ValueError(f"Duplicate reader role: {reader.role}")
        registry[reader.role] = reader
    selected: dict[str, Adapter] = {}
    if files is not None:
        for name, role in files.items():
            if not name or name in {".", ".."} or Path(name).name != name or "\x00" in name:
                raise ValueError("Use direct child filenames only.")
            if role not in registry:
                raise ValueError(f"Unknown file role: {role}")
            selected[name] = registry[role]
    else:
        for child in root.iterdir():
            matches = [
                a for a in registry.values() if any(fnmatchcase(child.name, p) for p in a.patterns)
            ]
            if len(matches) > 1:
                raise ValueError("Ambiguous file roles. Supply an explicit selection.")
            if matches:
                selected[child.name] = matches[0]
                if len(selected) > MAX_FILES:
                    raise ValueError("Over 256 matching names. Supply an explicit selection.")
    scans = [_scan(root / name, selected[name]) for name in sorted(selected)]
    for check in checks:
        check(scans)
    if parent_state is not None:
        parent = _scan(Path(parent_state), Adapter("parent_state", (), tables.read_table))
        parent.name = "parent/" + parent.name
        compare_parent_state(scans, parent)
        scans.append(parent)
    return Report(scans, "explicit" if files is not None else "discovered")
