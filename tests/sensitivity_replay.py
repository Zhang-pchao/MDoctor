"""Replay analytic controls with one calibration choice changed per comparison."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mdoctor.dependence import analyze_dependence
from mdoctor.model import VERSION
from mdoctor.overlap import analyze_overlap
from mdoctor.sampling import analyze_sampling


def _check(observed, expected):
    if observed != expected:
        raise AssertionError(f"Expected {expected!r}, observed {observed!r}")


def _blocks(table):
    # 32 observations per state. V_B - V_A = 1 kJ/mol, so F_B - F_A = -1.
    objective = dict(
        version=1,
        coordinate="q",
        interval=1,
        time_unit="ps",
        states={"A": [-2, 0], "B": [0, 2]},
        observable="delta_f",
        target_ensemble="Synthetic fixed bias removed",
        blocks=4,
    )
    bias = dict(
        method="OPES_METAD",
        temperature_K=300,
        target_restraints="none",
        terms_complete=True,
        transient_excluded=True,
        quasi_static=True,
        bias_column="b.bias",
        bias_sign="added",
        energy_unit="kJ/mol",
    )
    results = []
    for n in (2, 4, 8, 16):
        spec = dict(objective, weights=dict(bias, blocks=n))
        report = analyze_sampling(spec, [table])
        _check(report["round_trips"], 7)
        estimate = report["sources"][0]["estimate"]
        values = [b["delta_f_kj_mol"] for b in estimate["blocks"]]
        expected = -1.0 if n <= 8 else None
        _check(values, [expected] * n)
        _check(estimate["delta_f_kj_mol"], expected)
        _check(estimate["status"], "estimated" if n <= 8 else "withheld")
        results.append(
            dict(
                weight_blocks=n,
                rows_per_block=64 // n,
                supported_blocks=n - values.count(None),
                status=estimate["status"],
                delta_f_kj_mol=estimate["delta_f_kj_mol"],
                reasons=estimate["reasons"],
            )
        )
    return results


def _companions(table):
    results = []
    for name in ("fast", "slow"):
        report = analyze_dependence(table, field="q", interval=1, companion=name)
        primary, companion = report["series"]
        # Tapered lag 1 and 2 correlations are 33/64 and 2/64. Lag 3 is negative.
        _check(primary["statistical_inefficiency"], 1 + 2 * (33 + 2) / 64)
        _check(primary["cutoff_lag"], 3)
        _check(companion["statistical_inefficiency"], 1 if name == "fast" else None)
        _check(companion["block_means"], [0.5] * 4 if name == "fast" else [0, 0, 1, 1])
        _check(report["status"], "estimated" if name == "fast" else "review")
        results.append(
            dict(
                companion=name,
                status=report["status"],
                primary_g=primary["statistical_inefficiency"],
                companion_g=companion["statistical_inefficiency"],
                companion_means=companion["block_means"],
                reason=companion["reason"],
            )
        )
    return results


def _periodic(root):
    # The same traces and centers are used throughout. -215 degrees maps to +145.
    angles = [[-215, -105, -105, -20], [-55, -31, 35, 35], [35, 55, 85, 179]]
    paths = []
    windows = []
    for name, center, values in zip(
        ("left", "middle", "right"), (-105, 0, 100), angles, strict=True
    ):
        path = root / (name + ".dat")
        path.write_text(
            "#! FIELDS time angle\n" + "".join(f"{t} {x}\n" for t, x in enumerate(values)),
            encoding="utf-8",
        )
        paths.append(path)
        windows.append(dict(id=name, center=center))
    base = dict(
        version=1,
        coordinate="angle",
        value_unit="degrees",
        time_unit="ps",
        interval=1,
        period=360,
        windows=windows,
        range=[-180, 180],
        bins=6,
        threshold=0.25,
    )
    results = []
    for factor, changes in (
        ("baseline", {}),
        ("origin", {"range": [-150, 210]}),
        ("width", {"bins": 12}),
        ("threshold", {"threshold": 0.5}),
    ):
        spec = {**base, **changes}
        report = analyze_overlap(spec, paths)
        _check(sum(w["wrapped_rows"] for w in report["windows"]), 1)
        values = [p["overlap"] for p in report["neighbors"]]
        _check(values, [0.25, 0.5, 0.25] if factor in ("baseline", "threshold") else [0, 0.5, 0])
        _check(
            report["components"],
            [["left", "middle", "right"]]
            if factor == "baseline"
            else [["left"], ["middle", "right"]],
        )
        results.append(
            dict(
                changed=factor,
                origin_degrees=spec["range"][0],
                width_degrees=360 // spec["bins"],
                threshold=spec["threshold"],
                neighbor_overlaps=values,
                components=report["components"],
            )
        )
    return results


def replay():
    """Generate all controlled records locally and return verified, portable summaries."""
    with TemporaryDirectory() as folder:
        root = Path(folder)
        table = root / "trace.dat"
        with table.open("w", encoding="utf-8") as out:
            print("#! FIELDS time q b.bias fast slow", file=out)
            for i in range(64):
                b = (i // 4) % 2
                print(i, 2 * b - 1, b, i % 2, int(i >= 32), file=out)
        return dict(
            kind="sensitivity",
            tool_version=VERSION,
            status="passed",
            trace_rows=64,
            analytic_delta_f_kj_mol=-1,
            blocks=_blocks(table),
            companions=_companions(table),
            periodic=_periodic(root),
            limitations=[
                "Constructed numerical controls only. No molecular trajectory, users or models.",
                "The fixed added bias tests the sign and block support under an artificial occupancy ratio.",
                "The square wave tests arithmetic. A scalar statistic can miss unobserved slow variables.",
                "Neighbor order is left-middle, middle-right, right-left. Projected overlap cannot certify a PMF.",
            ],
        )


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
