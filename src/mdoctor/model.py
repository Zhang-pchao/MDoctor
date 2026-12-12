"""Evidence returned by all MDoctor readers. Codes are stable within a schema version."""
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Lines = Iterable[tuple[int, str]]
Severity = Literal["error", "warning", "info"]
VERSION = "0.8.1"
SCHEMA_VERSION = "1.0"


@dataclass
class Finding:
    code: str
    severity: Severity
    message: str
    action: str
    line: int | None = None
    count: int = 1


@dataclass
class Scan:
    """Single-file observations. Line numbers in findings are one-based."""

    name: str
    role: str
    facts: dict[str, Any] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    bytes_read: int = 0
    sha256: str | None = None
    complete: bool = False

    def add(
        self, code: str, severity: Severity, message: str, action: str, line: int | None = None
    ) -> None:
        """Keep the first location and occurrence count, even on very large inputs."""
        for finding in self.findings:
            if finding.code == code:
                finding.count += 1
                return
        self.findings.append(Finding(code, severity, message, action, line))


@dataclass
class Report:
    """Status describes observed file checks only."""

    files: list[Scan]
    scope: str
    tool_version: str = VERSION
    schema_version: str = SCHEMA_VERSION
    limitations: tuple[str, ...] = (
        "Only the listed text files and supported records were checked.",
        "No proof of exact restart, statistical convergence, or physical correctness.",
    )

    @property
    def status(self) -> str:
        levels = {finding.severity for scan in self.files for finding in scan.findings}
        if not self.files or not any(s.complete for s in self.files):
            return "inconclusive"
        if levels & {"error", "warning"}:
            return "review"
        if not any(s.facts.get("rows") or s.facts.get("thermo_rows") for s in self.files):
            return "inconclusive"
        return "no_issues_detected"

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, **asdict(self)}
