"""Independent saved-grid arithmetic on synthetic parent histories. No simulator required."""
import json
from itertools import groupby, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from mdoctor.model import VERSION


def _check(actual, expected):
    if actual != expected:
        raise AssertionError(f"Expected {expected!r}, got {actual!r}")


def _verify(result, q, labels, *, edge=0.5, circular=False, dwell=0):
    # Only the synthetic points below are used. Circular points cluster near 0 and ±180.
    if circular:
        states = ["A" if abs(x) > 170 else "B" for x in q]
    else:
        states = ["A" if x < -edge else "B" if x >= edge else "other" for x in q]
    # Dwell is evaluated only on the original unit grid in this exercise.
    visits = [s for s, g in groupby(states) if s != "other" and len(list(g)) > dwell]
    changes = [(a, b) for a, b in pairwise(visits) if a != b]
    support = result["support"]
    names = ("A", "B", "other")
    _check(support["counts"], {s: states.count(s) for s in names})
    _check(support["a_to_b"], changes.count(("A", "B")))
    _check(support["b_to_a"], changes.count(("B", "A")))
    _check(support["round_trips"], len(changes) // 2)

    ref = result["reference"]
    _check(ref["counts"], {k: labels.count(k) for k in "012"})
    _check(ref["unassigned_fraction"], labels.count("2") / len(labels))
    observed = list(zip(labels, states, strict=True))
    expected = {k: {s: observed.count((k, s)) for s in names} for k in "012"}
    _check(ref["by_state"], expected)
    # Direct enumeration instead of a sorted rank calculation. Keep the direction fixed.
    zero = [x for x, k in zip(q, labels, strict=True) if k == "0"]
    one = [x for x, k in zip(q, labels, strict=True) if k == "1"]
    pairs = [(x > y) + 0.5 * (x == y) for x in one for y in zero]
    _check(ref["auc"], None if circular or not pairs else sum(pairs) / len(pairs))
    return support["round_trips"]


def _write(path, q, labels):
    rows = "".join(f"{i} {x} {k}\n" for i, (x, k) in enumerate(zip(q, labels, strict=True)))
    path.write_text("#! FIELDS time q label\n" + rows, encoding="utf-8")


def _case(paths, plan, traces, classes):
    from mdoctor.assess import assess_cv

    for path, q, labels in zip(paths, traces, classes, strict=True):
        _write(path, q, labels)
    report = assess_cv(plan, paths)
    parents = []
    for h, q, labels in zip(report["histories"], traces, classes, strict=True):
        base = h["baseline"]
        trips = _verify(base, q, labels, circular=bool(plan["period"]))
        checks = {}
        if "variants" in plan:
            # The first anchored stride of two retains endpoints 0 and 14.
            choices = {
                "boundary": [(slice(None), {"edge": 0.9})],
                "block": [(slice(7), {}), (slice(7, None), {})],
                "stride": [(slice(None, None, 2), {})],
                "dwell": [(slice(None), {"dwell": d}) for d in (1, 2)],
            }
            for kind, spans in choices.items():
                items = [c["variant"] for c in h["comparisons"] if c["kind"] == kind]
                if kind == "block":
                    first = next(c["baseline"] for c in h["comparisons"] if c["kind"] == kind)
                    items.insert(0, first)
                checks[kind] = [
                    _verify(item, q[span], labels[span], **options)
                    for item, (span, options) in zip(items, spans, strict=True)
                ]
        ref = base["reference"]
        parents.append(
            dict(
                round_trips=trips,
                variant_trips=checks,
                counts=ref["counts"],
                auc=ref["auc"],
                unassigned_fraction=ref["unassigned_fraction"],
            )
        )
    return {"status": report["status"], "parents": parents}


def _failures(paths, plan):
    from mdoctor.assess import assess_cv

    def reject(spec, files):
        try:
            assess_cv(spec, files)
        except ValueError:
            return
        raise AssertionError("Invalid assessment was accepted.")

    reject(dict(plan, development_parents=["p1"]), paths)
    reject(plan, [paths[0], paths[0]])
    with paths[1].open("a", encoding="utf-8") as stream:
        print("0 1 0", file=stream)
    reject(plan, paths)
    return ["development_overlap", "duplicate_table", "clock_reset"]


def replay():
    """Check separate parents, including misleading marginal coverage after pooling."""
    ref = dict(
        field="label",
        provenance="Scripted companion classes",
        independent=True,
        min_per_class=1,
        max_unassigned=0.5,
    )
    plan = dict(
        version=1,
        target="Synthetic two-state control",
        coordinate="q",
        interval=1,
        value_unit="nm",
        time_unit="ps",
        estimator="classical",
        period=None,
        states={"A": [-2, -0.5], "B": [0.5, 2]},
        parents=["p1", "p2"],
        development_parents=["train"],
        reference=dict(ref, direction="higher", min_auc=0.75),
    )
    perturb = dict(
        plan, variants=[{"A": [-2, -0.9], "B": [0.9, 2]}], dwells=[1, 2], strides=[2], blocks=2
    )
    circular = dict(
        plan,
        period=360,
        value_unit="degrees",
        reference=ref,
        states={"A": [170, -170], "B": [-10, 10]},
    )
    fast = ([-1, 1] * 7 + [-1], [0.75, -0.75] * 7 + [0.75])
    angles = ([-179, 179, 0, 1, 178] * 3, [-1, 177, -177, 2, 0] * 3)
    labels = ("01" * 7 + "0", "10" * 7 + "1")
    with TemporaryDirectory() as folder:
        paths = [Path(folder, f"{name}.dat") for name in plan["parents"]]
        controls = {
            "aliasing": _case(paths, perturb, fast, labels),
            "trapped": _case(paths, plan, fast, ("0" * 15, "1" * 15)),
            "reversed": _case(paths, plan, fast, labels[::-1]),
            "ties": _case(paths, plan, fast, ("0011" * 3 + "222", "1100" * 3 + "222")),
            "periodic": _case(paths, circular, angles, ("00110" * 3, "10011" * 3)),
        }
        for name in ("trapped", "reversed", "ties"):
            _check(controls[name]["status"] == "reproduced", False)
        failures = _failures(paths, circular)
    return dict(
        kind="assess_replay",
        tool_version=VERSION,
        status="passed",
        controls=controls,
        rejected=failures,
        limitations=["Synthetic arithmetic only. No physical validation."],
    )


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
