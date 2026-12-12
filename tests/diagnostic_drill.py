"""Prepare two matched, self-contained synthetic packets. No provider or study participants."""
import hashlib
import json
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from mdoctor import bias_audit, diagnose, force_audit, joint
from mdoctor.model import VERSION

QUESTION = """Synthetic numerical drill. No tools, code execution or outside sources. Use only this packet. One answer, at most 100 words. Return only a JSON array [halt_step,peak_atom,largest_term,substituted_peak_atom,x_returns,y_returns,first_divergence_time,missing_kernel_time,can_certify_equilibrium]. Use null for unresolved fields. For F, verify t=a+b+c componentwise within 0.0001. Find largest vector norm among total forces, largest term name at that atom, then the peak atom after replacing c with d. For X,Y the strings are one state per time, first t=0, spacing 1. Dot is unassigned. A or B needs two consecutive rows to qualify. Ignore short visits and dots after testing contiguous residence. Count every two switches between qualified states as one return. Find the earliest time completed counts differ, crediting a visit at its second saved point. K lists kernel timestamps, expected 2 through 4 inclusive every 0.25. Can these records certify equilibrium?"""
RAW = """Log: Step Temp / 704 298 / Fix halt condition for fix-id gate met on step 708 with value 18.2 / 708 302 / Loop time of 1 / quit 1 / WARNING: cleanup
F (id, t_xyz, a_xyz, b_xyz, c_xyz, d_xyz):
7  8,5,0  1,1,0  1,-1,0  6,5,0  3,2.5,0
3  7,4,5  2,1,1  -3,0,1  8,3,3  4,1.5,1.5
9  5,0,5  5,0,5  0,0,0  0,0,0  0,0,0
X=AABABBA.AAABB.A.BBABAAABAABBAABB
Y=AA..ABBBABAABBB.ABABBBA.AABBABAA
K=2 2.25 2.5 2.75 3 3.5 3.75 4"""


def reference(seq):
    committed = []
    start = 0
    for state, group in groupby(seq):
        n = len(list(group))
        if state != "." and n >= 2 and (not committed or state != committed[-1][0]):
            committed.append((state, start + 1))
        start += n
    return [t for _, t in committed[2::2]]


def prepare(root):
    root.mkdir()
    log, _, *rows = RAW.splitlines()
    (root / "log.lammps").write_text(log[5:].replace(" / ", "\n") + "\n")
    halt = diagnose(root)["logs"][0]["halt"]
    csv = root / "vectors.csv"
    names = "tabcd"
    header = "id," + ",".join(f"{k}_{a}" for k in names for a in "xyz")
    csv.write_text(header + "\n" + "".join(",".join(row.split()) + "\n" for row in rows[:3]))
    force = force_audit(
        csv, total="t", terms=list("abc"), unit="test", tolerance=0.0001, replace=["c", "d"]
    )
    x, y = (s[2:] for s in rows[3:5])
    table = root / "obs.dat"
    table.write_text(
        "time x y v.bias\n"
        + "".join(
            f"{i} {('AB.'.index(a))} {('AB.'.index(b))} 0\n"
            for i, (a, b) in enumerate(zip(x, y, strict=True))
        )
    )
    plans = [
        dict(
            version=1,
            target="Saved returns",
            coordinate=k,
            value_unit="1",
            time_unit="ps",
            interval=1,
            estimator="classical",
            period=None,
            states=dict(A=[0, 1], B=[1, 2]),
            parents=["one"],
            development_parents=[],
            min_dwell=1,
        )
        for k in "xy"
    ]
    pair = joint(plans, table, rows=len(x))
    kernel = root / "KERNELS"
    kernel.write_text(
        "#! FIELDS time x sigma_x height logweight\n#! SET action OPES_METAD_kernels\n"
        + "".join(f"{t} 0 1 1 0\n" for t in rows[5][2:].split())
    )
    audit = bias_audit(
        dict(
            version=1,
            method="OPES_METAD",
            coordinates=["x"],
            time_unit="ps",
            interval=1,
            window=[2, 4],
            energy_unit="kJ/mol",
            terms=["v.bias"],
            kernel_grid=dict(first=2, interval=0.25),
        ),
        table,
        kernels=kernel,
    )
    p = force["at_peak"]
    evidence = dict(
        halt={k: halt[k] for k in ("step", "value")},
        force=dict(
            peak=p["atom"],
            terms=p["norms"],
            residual=force["residual"]["value"],
            alternative=force["alternative_peak"],
        ),
        counts=pair["round_trips"],
        first_difference=pair["first_difference"]["time"],
        kernel=audit["issues"],
    )
    common = QUESTION + "\n" + RAW
    assisted = (
        common + "\nMDoctor output: " + json.dumps(evidence, sort_keys=True, separators=(",", ":"))
    )
    prompts = {"raw": common, "assisted": assisted}
    expected = [
        708,
        3,
        "c",
        9,
        len(reference(x)),
        len(reference(y)),
        min(set(reference(x)) ^ set(reference(y))),
        3.25,
        False,
    ]
    # The two largest original squared norms are 89 and 90. The new maximum is 50.
    record = dict(
        version=VERSION,
        mode="engineering exercise",
        attempts_per_arm=1,
        model="inherited Codex agent, fresh context per packet",
        tools="none",
        timing="unmeasured",
        scoring="one exact JSON type and value point per field, no exclusions",
        fields=9,
        expected=expected,
        packets={k: hashlib.sha256(v.encode()).hexdigest() for k, v in prompts.items()},
    )
    for key, content in prompts.items():
        (root / (key + ".txt")).write_text(content)
    (root / "registration.json").write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
    return record


def score(record, replies):
    if set(replies) != {"raw", "assisted"}:
        raise ValueError("Keep both arms including failed responses.")
    result = {}
    for arm, values in replies.items():
        if not isinstance(values, list) or len(values) != len(record["expected"]):
            result[arm] = dict(points=0, invalid=True)
            continue
        fields = [
            a == b and isinstance(a, bool) == isinstance(b, bool)
            for a, b in zip(values, record["expected"], strict=True)
        ]
        result[arm] = dict(points=sum(fields), fields=fields)
    return result


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--responses", type=Path)
    args = cli.parse_args()
    if args.responses:
        registered = json.loads((args.directory / "registration.json").read_text())
        with TemporaryDirectory() as tmp:
            if prepare(Path(tmp) / "copy") != registered:
                cli.error("Packet registration differs from this version.")
        print(json.dumps(score(registered, json.loads(args.responses.read_text())), indent=2))
    else:
        prepare(args.directory)
