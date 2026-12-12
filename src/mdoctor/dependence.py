"""Screen observed serial dependence in regularly recorded scalar series."""
from math import fsum, isclose
from pathlib import Path

from .io import CLOCK_NAMES
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number, _table_records

_MIN_ROWS = 32
_MAX_ROWS = 500_000
_MAX_PAIRS = 16_000_000


def _estimate(field: str, observations: list[float], max_lag: int) -> dict:
    n = len(observations)
    boundaries = [n * i // min(n, 4) for i in range(min(n, 4) + 1)]
    blocks = [fsum(observations[a:b]) / (b - a) for a, b in zip(boundaries, boundaries[1:])]
    limit = min(max_lag, n // 4, _MAX_PAIRS // n)
    out = {
        "field": field,
        "block_means": blocks,
        "lag_limit": limit,
        "cutoff_lag": None,
        "lag1": None,
        "status": "withheld",
        "reason": None,
        "statistical_inefficiency": None,
        "effective_samples": None,
    }
    if n < _MIN_ROWS:
        out["reason"] = f"Fewer than {_MIN_ROWS} observations."
        return out
    # Shift before rescaling to preserve variation around a large common offset.
    origin = min(observations)
    span = max(observations) - origin
    if not span:
        out["reason"] = "Constant observations. Serial dependence is unidentified."
        return out
    scaled = [(x - origin) / span for x in observations]
    avg = fsum(scaled) / n
    centered = [x - avg for x in scaled]
    denom = fsum(x * x for x in centered)
    positive = []
    for k in range(1, limit + 1):
        # The common denominator includes the finite-sample (1-k/n) taper.
        corr = fsum(centered[i] * centered[i + k] for i in range(n - k)) / denom
        if k == 1:
            out["lag1"] = corr
        if corr <= 0:
            g = 1 + 2 * fsum(positive)
            out.update(
                status="estimated",
                cutoff_lag=k,
                statistical_inefficiency=g,
                effective_samples=n / g,
            )
            return out
        positive.append(corr)
    out["reason"] = "No nonpositive autocorrelation within the lag limit. Check longer records."
    return out


def analyze_dependence(
    path: str | Path,
    *,
    field: str,
    interval: float,
    max_lag: int = 128,
    companion: str | None = None,
) -> dict:
    """Compare up to two observables on the same uninterrupted saved time grid."""
    fields = [_label(field, "field")]
    if companion is not None:
        fields.append(_label(companion, "companion"))
    if len(set(fields)) != len(fields) or any(x in CLOCK_NAMES or x.split() != [x] for x in fields):
        raise ValueError("Use distinct non-clock column names without whitespace.")
    interval = _number(interval, "interval", positive=True)
    if not isinstance(max_lag, int) or isinstance(max_lag, bool) or not 1 <= max_lag <= 4096:
        raise ValueError("Use an integer max_lag from 1 to 4096.")
    info = {}
    data = {name: [] for name in fields}
    first = last = None
    for line, t, x, extra in _table_records(path, field, companion, info, set()):
        if t is None:
            raise ValueError(f"Repeated table header at line {line}. Select one continuous series.")
        if abs(t) >= 1e99:
            raise ValueError(f"Clock outside supported range at line {line}.")
        if last is None:
            first = t
        elif not isclose(t - last, interval, rel_tol=1e-6):
            raise ValueError(f"Unexpected time interval at line {line}. Select one regular clock.")
        last = t
        if len(data[field]) >= _MAX_ROWS:
            raise ValueError(f"Select at most {_MAX_ROWS} rows.")
        data[field].append(x)
        if companion is not None:
            if companion not in extra:
                raise ValueError(f"Missing companion field at line {line}.")
            data[companion].append(extra[companion])
    if not data[field]:
        raise ValueError("Table contains no observations.")
    series = [_estimate(name, values, max_lag) for name, values in data.items()]
    return {
        "kind": "dependence",
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        **info,
        "status": "estimated" if all(s["status"] == "estimated" for s in series) else "review",
        "rows": len(data[field]),
        "first_time": first,
        "last_time": last,
        "interval": interval,
        "max_lag": max_lag,
        "series": series,
        "limitations": [
            "Assumes stationary observations and predominantly positive, decaying correlations.",
            "Stopping at the first nonpositive lag can miss long tails, oscillations and hidden modes.",
            "Effective samples refer to one recorded scalar mean. No weight correction or kinetic inference.",
            "Block means and companion fields are diagnostics only. No equilibrium or independence guarantee.",
        ],
    }
