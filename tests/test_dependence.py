"""Independent finite-lag estimates, trace integrity and conservative refusals."""

import hashlib
import json
from fractions import Fraction

import pytest
from mdoctor import dependence
from mdoctor.dependence import analyze_dependence
from mdoctor.model import SCHEMA_VERSION, VERSION


def _table(tmp_path, xs, ys=None, header="#! FIELDS time x"):
    rows = [header]
    for i, x in enumerate(xs):
        rows.append(f"{i/2} {x}" + (f" {ys[i]}" if ys is not None else ""))
    path = tmp_path / "series.dat"
    path.write_text("\n".join(rows) + "\n")
    return path


def _inspect(path, **kwargs):
    report = analyze_dependence(path, field="x", interval=0.5, **kwargs)
    assert report == json.loads(json.dumps(report, allow_nan=False))
    return report


@pytest.mark.parametrize("header", ["#! FIELDS time x", "time x", "# Step x", "step x"])
def test_known_binary_autocorrelation(tmp_path, header):
    # Equal populations. With N=64 the signed products at lags 1, 2 and
    # 3 sum to 33, 2 and -29. Stop at lag three, excluding it.
    path = _table(tmp_path, ([0] * 4 + [1] * 4) * 8, header=header)
    report = _inspect(path)
    assert report["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["bytes_read"] == path.stat().st_size
    assert report["schema_version"] == SCHEMA_VERSION and report["tool_version"] == VERSION
    assert report["kind"] == "dependence" and report["status"] == "estimated"
    assert report["rows"] == 64 and report["first_time"] == 0 and report["last_time"] == 31.5
    s = report["series"][0]
    assert s["lag1"] == 33 / 64 and s["cutoff_lag"] == 3
    assert s["statistical_inefficiency"] == 1 + 2 * (33 + 2) / 64
    assert s["effective_samples"] == pytest.approx(64 / s["statistical_inefficiency"])
    assert s["block_means"] == [0.5] * 4


def test_exact_rational_covariance_and_shift(tmp_path):
    seq = [0, 2, 3, 3, 2, 2, -1, -3, -4, 0] * 11
    n = len(seq)
    avg = Fraction(sum(seq), n)
    z = [x - avg for x in seq]
    variance = sum(x**2 for x in z)
    g = Fraction(1)
    for lag in range(1, 28):
        r = sum(x * y for x, y in zip(z, z[lag:])) / variance
        if r <= 0:
            break
        g += 2 * r
    for values in [seq, [1e12 + 4 * x for x in seq], [x * 1e-200 for x in seq]]:
        result = _inspect(_table(tmp_path, values))["series"][0]
        assert result["cutoff_lag"] == lag
        assert result["statistical_inefficiency"] == pytest.approx(float(g), rel=1e-12)


def test_same_rows_different_dependence(tmp_path):
    path = _table(tmp_path, [0, 1] * 32, [0] * 32 + [1] * 32, "#! FIELDS time x hidden")
    report = _inspect(path, companion="hidden")
    fast, slow = report["series"]
    assert report["status"] == "review" and fast["status"] == "estimated"
    assert fast["cutoff_lag"] == 1 and fast["statistical_inefficiency"] == 1
    assert slow["field"] == "hidden" and slow["block_means"] == [0, 0, 1, 1]
    assert slow["lag_limit"] == 16 and slow["cutoff_lag"] is None
    assert slow["statistical_inefficiency"] is slow["effective_samples"] is None


@pytest.mark.parametrize("xs,reason", [([1] * 32, "Constant"), ([1] * 31, "Fewer"), ([1], "Fewer")])
def test_unidentifiable(tmp_path, xs, reason):
    result = _inspect(_table(tmp_path, xs))
    s = result["series"][0]
    assert result["status"] == "review" and s["status"] == "withheld"
    assert s["lag1"] is s["effective_samples"] is None
    assert reason in s["reason"]


def test_truncated_tail_and_explicit_work_budget(tmp_path, monkeypatch):
    path = _table(tmp_path, ([0] * 4 + [1] * 4) * 8)
    a = _inspect(path, max_lag=2)["series"][0]
    assert a["status"] == "withheld" and a["lag_limit"] == 2
    monkeypatch.setattr(dependence, "_MAX_PAIRS", 128)
    assert a == _inspect(path)["series"][0]
    monkeypatch.setattr(dependence, "_MAX_ROWS", 63)
    with pytest.raises(ValueError, match="63"):
        _inspect(path)


@pytest.mark.parametrize(
    "patch",
    [
        dict(field="time"),
        dict(field="x y"),
        dict(field="absent"),
        dict(companion="x"),
        dict(companion="absent"),
        dict(companion="Step"),
        dict(max_lag=0),
        dict(max_lag=4097),
        dict(max_lag=True),
        dict(max_lag="2"),
        dict(max_lag=1.0),
        dict(interval=0),
        dict(interval=-1),
        dict(interval=float("inf")),
        dict(interval=True),
        dict(interval=1),
    ],
)
def test_invalid_parameters(tmp_path, patch):
    opts = {"field": "x", "interval": 0.5, **patch}
    with pytest.raises(ValueError):
        analyze_dependence(_table(tmp_path, [1, 0] * 20), **opts)


@pytest.mark.parametrize(
    "body",
    [
        "",
        "0 3\n0 4",
        "1 3\n0 4",
        "0 2\n1 3",
        "0 nan",
        "0 1 2",
        "0 3\n#! FIELDS time x\n0.5 42",
        "1e99 2",
    ],
)
def test_invalid_table(tmp_path, body):
    path = tmp_path / "data"
    path.write_text("time x\n" + body + "\n")
    with pytest.raises(ValueError):
        _inspect(path)
