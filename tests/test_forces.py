"""Verify signed vector sums, peak identity changes and failed comparisons."""
import json

import pytest
from mdoctor import advise, force_audit
from mdoctor.cli import main

FRAME = (
    "id,t_x,t_y,t_z,x_x,x_y,x_z,y_x,y_y,y_z,z_x,z_y,z_z\n"
    "3e0,3,4,0,-3,4,0,6,0,0,3,0,0\n"
    "1,0,0,4.5,0,0,4.5,0,0,0,0,0,0\n"
)
ARGS = dict(total="t", terms=["x", "y"], unit="unit", tolerance=1e-6, replace=["y", "z"])


def test_signed_closure_and_alternative(tmp_path, capsys):
    p = tmp_path / "f.csv"
    p.write_text(FRAME)
    r = force_audit(p, **ARGS)
    assert r["at_peak"]["atom"] == 3 and r["at_peak"]["largest_terms"] == ["y"]
    assert r["peaks"]["t"]["norm"] == 5 and r["residual"]["value"] == 0
    assert r["alternative_peak"] == dict(atom=1, line=3, norm=4.5)
    assert (
        main(
            [
                "forces",
                str(p),
                "--unit",
                "unit",
                "--total",
                "t",
                "--terms",
                "x",
                "y",
                "--tolerance",
                "1e-6",
                "--replace",
                "y",
                "z",
                "--format",
                "json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == r
    assert advise(r)["selected"]["action"] == "verify_record"


def test_disagreement_withholds_attribution(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text(FRAME.replace("-3,4", "3,4"))
    r = force_audit(p, **ARGS)
    assert r["status"] == "inconsistent" and "largest_terms" not in r["at_peak"]
    assert r["alternative_peak"] is None and r["residual"]["value"] == 6


@pytest.mark.parametrize("wrong", ["3", "2.9", "-1", "NaN", "1,2", "inf", "1e200"])
def test_reject_bad_or_duplicated_ids(tmp_path, wrong):
    p = tmp_path / "f.csv"
    p.write_text(FRAME.replace("\n1,", f"\n{wrong},"))
    with pytest.raises(ValueError):
        force_audit(p, **ARGS)


@pytest.mark.parametrize(
    "old,new", [("z_z", "t_x"), ("x_x", "aa"), ("3e0,3", "3e0,nan"), ("3e0,3", "3e0,inf")]
)
def test_reject_bad_columns(tmp_path, old, new):
    p = tmp_path / "f.csv"
    p.write_text(FRAME.replace(old, new))
    with pytest.raises(ValueError):
        force_audit(p, **ARGS)


def test_packet_matching_and_scoring(tmp_path):
    from diagnostic_drill import prepare, score

    d = tmp_path / "new"
    record = prepare(d)
    assisted = json.loads((d / "assisted.txt").read_text().split("MDoctor output: ")[1])
    assert list(assisted["counts"].values()) == record["expected"][4:6]
    assert assisted["first_difference"] == record["expected"][6]
    assert assisted["force"]["alternative"]["atom"] == record["expected"][3]
    response = record["expected"][:-1] + [0]
    r = score(record, dict(raw=[], assisted=response))
    assert r["raw"]["invalid"] and r["assisted"]["points"] == 8
    with pytest.raises(ValueError):
        score(record, dict(raw=response))
