"""Read a conservative subset of PLUMED declarations without executing any actions."""

import re
from collections.abc import Iterator

from ..model import Lines, Scan

_GROUPS = {
    "biases": {"OPES_METAD", "OPES_METAD_EXPLORE", "METAD", "PBMETAD"},
    "walls": {"LOWER_WALLS", "UPPER_WALLS", "RESTRAINT"},
    "prints": {"PRINT"},
}
_OPTIONS = frozenset(
    "LABEL ARG FILE STATE_RFILE STATE_WFILE STATE_WSTRIDE GRID_RFILE GRID_WFILE "
    "STRIDE PACE RESTART WALKERS_MPI WALKERS_N WALKERS_ID BARRIER SIGMA TEMP "
    "BIASFACTOR HEIGHT EXTRA_BIAS AT KAPPA EXP LENGTH ENERGY TIME MASS CHARGE NATURAL".split()
)
_HEAD = re.compile(r"(?:(?P<label>[\w.-]{1,128}):\s*)?(?P<action>[A-Za-z]\w{0,95})(?:\s+|$)")
_MAX_CHARS = 65536
_MAX_RECORDS = 128


def _partial(scan: Scan, line: int) -> None:
    scan.add(
        "plumed.partial",
        "warning",
        "A PLUMED declaration could not be resolved.",
        "Check the original input and runtime log for the effective settings.",
        line,
    )


def _statements(scan: Scan, lines: Lines) -> Iterator[tuple[int, str]]:
    """Collect continued actions and drain the input after ENDPLUMED for file hashing."""
    parts: list[str] = []
    size = 0
    start: int | None = None
    ended = False
    for number, raw in lines:
        text = raw.partition("#")[0].strip()
        if ended or not text:
            continue
        if start is not None:
            if text.split(None, 1)[0] == "...":
                tail = text[3:].strip()
                head = _HEAD.match(parts[0]) if parts else None
                if (
                    size > _MAX_CHARS
                    or not head
                    or (tail and tail.upper() != head["action"].upper())
                ):
                    _partial(scan, start)
                else:
                    yield start, " ".join(parts)
                parts.clear()
                start = None
            else:
                size += len(text) + 1
                if size <= _MAX_CHARS:
                    parts.append(text)
            continue
        if text.upper() == "ENDPLUMED":
            ended = True
        elif text.rsplit(None, 1)[-1] == "...":
            start, size = number, len(text)
            if size <= _MAX_CHARS:
                parts.append(text[:-3].strip())
        elif len(text) > _MAX_CHARS:
            _partial(scan, number)
        else:
            yield number, text
    if start is not None:
        _partial(scan, start)


def _options(scan: Scan, number: int, body: str) -> dict[str, str]:
    # Protect braced lists from whitespace splitting and ignore unrecognized options.
    body = re.sub(r"\{([^{}]*)\}", lambda m: re.sub(r"[\s,]+", ",", m[1].strip()), body)
    if "{" in body or "}" in body:
        _partial(scan, number)
        return {}
    options: dict[str, str] = {}
    for token in body.split():
        name, sep, value = token.partition("=")
        key = name.upper()
        if key not in _OPTIONS:
            continue
        if not sep and key in {"NATURAL", "WALKERS_MPI"}:
            value = "YES"
        # File references are only linkable as simple local names. Preserve the
        # distinction between an unresolvable declaration and an absent option.
        if key.endswith("FILE"):
            value = value.removeprefix("./")
            if value in {".", ".."}:
                value = ""
        pattern = r"[\w.-]+" if key.endswith("FILE") else r"[\w.,+*@:-]+"
        if key == "ENERGY":
            pattern += r"(?:/mol)?"
        # PRINT can legitimately list many named outputs. Bound the list and
        # individual items independently, while retaining the stricter file limit.
        oversized = len(value) > 256
        if key == "ARG":
            names = value.split(",")
            oversized = len(names) > 4096 or any(not item or len(item) > 256 for item in names)
        if key in options or oversized or not re.fullmatch(pattern, value):
            _partial(scan, number)
            value = "<unresolved>"
        options[key] = value
    return options


def read_input(scan: Scan, lines: Lines) -> None:
    """Report requested settings. Engine defaults and restored state remain unknown."""
    facts = scan.facts
    facts.update(restart=False, biases=[], walls=[], prints=[], units={}, actions=[])
    actions: set[str] = set()
    count = 0
    for number, text in _statements(scan, lines):
        head = _HEAD.match(text)
        if not head:
            _partial(scan, number)
            continue
        action = head["action"].upper()
        if action not in actions and len(actions) == _MAX_RECORDS:
            _partial(scan, number)
        elif action not in actions:
            actions.add(action)
            facts["actions"].append(action)
        body = text[head.end() :]
        if action in {"INCLUDE", "LOAD", "CHECKPOINT"}:
            scan.add(
                "plumed.external",
                "warning",
                "An external input, plugin or checkpoint directive was not evaluated.",
                "Check the referenced configuration and the installed PLUMED version.",
                number,
            )
        elif action == "RESTART":
            if body.upper() not in {"", "NO"} or "restart_line" in facts:
                _partial(scan, number)
            facts.update(restart=not body, restart_line=number)
        elif action == "UNITS":
            facts["units_declarations"] = facts.get("units_declarations", 0) + 1
            facts["units"] = _options(scan, number, body)
        else:
            group = next((g for g, names in _GROUPS.items() if action in names), None)
            if not group:
                continue
            if count >= _MAX_RECORDS:
                _partial(scan, number)
                continue
            options = _options(scan, number, body)
            label = options.pop("LABEL", None)
            if label and head["label"] and head["label"] != label:
                _partial(scan, number)
            facts[group].append(
                {
                    "action": action,
                    "label": head["label"] or label,
                    "line": number,
                    "options": options,
                }
            )
            count += 1
    if not actions:
        scan.add(
            "plumed.no_actions",
            "warning",
            "No readable PLUMED actions were found.",
            "Check the file selection and input format.",
        )
