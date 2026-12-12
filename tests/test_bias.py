"""Independent arithmetic, coverage and failure controls for the bias audit."""
from hashlib import sha256
from math import exp, log
from importlib.resources import files

import pytest

from mdoctor.bias import bias_audit, bias_rows
from mdoctor.io import load_json

EXAMPLE = files("mdoctor").joinpath("example")


def named(**options):
    return (
        dict(
            version=1,
            method="named",
            interval=1,
            window=[1, 4],
            energy_unit="kJ/mol",
            time_unit="ps",
            terms=["bias", "wall"],
            total="sum",
            tolerance=1e-7,
            weights={"term": "bias", "temperature_K": 300, "max_share": 0.5},
        )
        | options
    )


def write(tmp, name, value):
    file = tmp / name
    file.write_text(value)
    return file


@pytest.fixture
def energies(tmp_path):
    return write(
        tmp_path,
        "series",
        "time bias wall sum\n0 100 100 200\n1 0 0 0\n2 0 1 1\n3 0 2 2\n4 0 1 1\n5 -100 -100 -200\n",
    )


@pytest.mark.parametrize(
    "unit,scale", [("kJ/mol", 1), ("kcal/mol", 4.184), ("eV", 96.48533212331002)]
)
def test_mass_hand_calculation_and_window(energies, unit, scale):
    # Selected energies correspond to relative weights 1, 3, 1, 3.
    value = log(3) * 300 * 0.00831446261815324 / scale
    energies.write_text(energies.read_text().replace("0 1 1\n", f"{value} 1 {value+1}\n"))
    r = bias_audit(named(energy_unit=unit), energies)
    assert r["status"] == "no_issues_detected" and r["issues"] == []
    assert r["weights"]["kish_ess"] == pytest.approx(64 / 20)
    assert r["weights"]["max_weight_fraction"] == pytest.approx(3 / 8)
    assert r["terms"]["wall"] == dict(min=0, max=2, peak_time=3, peak_line=5)
    assert r["table"]["selected_rows"] == 4 and r["table"]["rows"] == 6
    assert r["table"]["sha256"] == sha256(energies.read_bytes()).hexdigest()


def test_static_example_and_missing_kernel_file():
    plan = load_json(EXAMPLE / "bias-plan.json")
    table = EXAMPLE / "bias-table.dat"
    assert codes(bias_audit(plan, table)) == ["missing_kernels"]
    r = bias_audit(plan, table, kernels=EXAMPLE / "bias-kernels.dat")
    assert codes(r) == ["weight_concentration"]
    v = exp(20 / (300 * 0.00831446261815324))
    assert r["weights"]["max_weight_fraction"] == pytest.approx(v / (v + 4))
    assert r["weights"]["kish_ess"] == pytest.approx((v + 4) ** 2 / (v * v + 4))
    assert dict(bias_rows(r))["KERNELS"] == "3 selected · 3 expected"


def codes(report):
    return [x["code"] for x in report["issues"]]


@pytest.mark.parametrize(
    "old,new,issue",
    [
        ("wall", "other", "missing_term"),
        ("3 0 2 2", "3 0 2 3", "total_mismatch"),
        ("3 0 2 2\n", "", "observation_gap"),
        ("4 0 1 1\n", "", "incomplete_window"),
    ],
)
def test_incomplete_inputs_block_weights(energies, old, new, issue):
    energies.write_text(energies.read_text().replace(old, new))
    report = bias_audit(named(), energies)
    assert codes(report) == [issue] and report["weights"] is None
    assert report["status"] == "review"


def test_equal_huge_weights_and_unequal_negative_weights(energies):
    energies.write_text("time bias wall sum\n" + "".join(f"{i} 1e80 0 1e80\n" for i in range(1, 5)))
    assert bias_audit(named(), energies)["weights"]["kish_ess"] == 4
    energies.write_text(energies.read_text().replace("1 1e80 0 1e80", "1 -1e80 0 -1e80"))
    assert bias_audit(named(), energies)["weights"]["kish_ess"] == 3


@pytest.fixture
def opes(tmp_path):
    state = write(
        tmp_path,
        "state",
        "#! FIELDS time q sigma_q height\n#! SET action OPES_METAD_state\n#! SET counter 4\n2 0 0.1 0.1\n2 1 0.1 0.4\n",
    )
    kernels = write(tmp_path, "kernels", (EXAMPLE / "bias-kernels.dat").read_text())
    plan = load_json(EXAMPLE / "bias-plan.json")
    plan["restart"] = {"time": 2, "sha256": sha256(state.read_bytes()).hexdigest()}
    plan["weights"]["max_share"] = 1
    return plan, EXAMPLE / "bias-table.dat", kernels, state


def test_checkpoint_with_compressed_equal_times(opes):
    plan, t, k, s = opes
    r = bias_audit(plan, t, kernels=k, state=s)
    assert r["issues"] == []
    assert r["state"]["rows"] == 2 and r["state"]["metadata"]["counter"] == "4"
    assert r["kernels"]["rows"] == 3
    plan["restart"]["time"] = 1
    assert r["plan"]["restart"]["time"] == 2
    assert codes(bias_audit(plan, t, kernels=k, state=s)) == ["restart_gap"]


def test_missing_or_altered_checkpoint(opes):
    plan, t, k, s = opes
    assert codes(bias_audit(plan, t, kernels=k)) == ["restart_missing"]
    s.write_text(s.read_text() + "# changed\n")
    assert codes(bias_audit(plan, t, kernels=k, state=s)) == ["restart_digest_mismatch"]
    s.unlink()
    assert codes(bias_audit(plan, t, kernels=k, state=s)) == ["restart_missing"]


@pytest.mark.parametrize(
    "old,new,issue",
    [
        ("1.5 0 0.2 0.1 0\n", "", "kernel_grid_gap"),
        ("1.5 0", "1.4 0", "kernel_grid_gap"),
        ("1.5 0", "1 0", "kernel_grid_gap"),
        ("2 -1", "2.2 -1", "kernel_grid_gap"),
        ("sigma_q", "sigma_other", "invalid_kernels"),
        ("_kernels", "_state", "invalid_kernels"),
        ("0.2", "0.0", "invalid_kernels"),
        ("0.2", "nan", "invalid_kernels"),
        ("1.5 0", "#! FIELDS time q sigma_q height logweight\n1.5 0", "invalid_kernels"),
    ],
)
def test_history_errors_withhold_concentration(opes, old, new, issue):
    p, t, k, s = opes
    k.write_text(k.read_text().replace(old, new))
    report = bias_audit(p, t, kernels=k, state=s)
    assert codes(report) == [issue]
    assert report["weights"] is None


def test_phase_and_subset_with_fractional_grid(opes):
    plan, table, k, state = opes
    plan.update(window=[1.5, 2], kernel_grid={"first": 0, "interval": 0.5})
    assert bias_audit(plan, table, kernels=k, state=state)["kernels"]["selected_rows"] == 2
    plan["kernel_grid"]["interval"] = 0.1
    r = bias_audit(plan, table, kernels=k, state=state)
    assert r["kernels"]["expected_rows"] == 6 and codes(r) == ["kernel_grid_gap"]


@pytest.mark.parametrize(
    "overrides",
    [
        dict(window=[2, 2]),
        dict(interval=0),
        dict(terms=["bias", "bias"]),
        dict(total="wall"),
        dict(version=True),
        dict(tolerance=-1),
        dict(energy_unit="K"),
        dict(unknown=True),
        dict(weights={"term": "other", "temperature_K": 300, "max_share": 0.5}),
        dict(weights={"term": "bias", "temperature_K": 0, "max_share": 0.5}),
        dict(weights={"term": "bias", "temperature_K": 300, "max_share": 1.5}),
        dict(
            terms=["opes.neff"],
            weights={"term": "opes.neff", "temperature_K": 300, "max_share": 0.5},
        ),
    ],
)
def test_plan_rejection(energies, overrides):
    with pytest.raises(ValueError):
        bias_audit(named(**overrides), energies)


@pytest.mark.parametrize("change", ["nan", "header", "order", "width", "unit"])
def test_malformed_observations_stop(energies, change):
    text = energies.read_text()
    bad = {
        "nan": "3 nan 2 2",
        "header": "time bias wall sum",
        "order": "1 0 2 2",
        "width": "3 0 2",
        "unit": "#! SET energy_unit eV",
    }
    energies.write_text(text.replace("3 0 2 2", bad[change]))
    with pytest.raises(ValueError):
        bias_audit(named(), energies)


def test_no_silent_step_conversion(energies):
    energies.write_text(energies.read_text().replace("time", "# TimeStep"))
    with pytest.raises(ValueError, match="step"):
        bias_audit(named(), energies)
    assert not bias_audit(named(time_unit="steps"), energies)["issues"]


@pytest.mark.parametrize("counter", ["nan", "inf", "0", "-2", "1.3"])
def test_impossible_counter_does_not_support_restart(opes, counter):
    plan, t, k, s = opes
    s.write_text(s.read_text().replace("counter 4", "counter " + counter))
    plan["restart"]["sha256"] = sha256(s.read_bytes()).hexdigest()
    assert codes(bias_audit(plan, t, kernels=k, state=s)) == ["invalid_state"]


def test_declared_named_terms_without_weight_model(energies):
    simple = named()
    for key in ["total", "tolerance", "weights"]:
        del simple[key]
    report = bias_audit(simple, energies)
    assert report["weights"] is None
    assert "max_abs_error" not in report["table"]
    assert not report["issues"]
    with pytest.raises(ValueError):
        bias_audit(simple, energies, state=energies)


def test_no_time_conversion_for_fractional_steps(energies):
    energies.write_text(
        energies.read_text().replace("time", "step").replace("3 0 2 2", "3.5 0 2 2")
    )
    with pytest.raises(ValueError, match="Fractional"):
        bias_audit(named(time_unit="step"), energies)


def test_cannot_read_symlink_as_evidence(opes, tmp_path):
    p, t, k, s = opes
    link = tmp_path / "alias"
    link.symlink_to(s)
    assert codes(bias_audit(p, t, kernels=k, state=link)) == ["invalid_state"]


@pytest.mark.parametrize("role", ["state", "kernels"])
@pytest.mark.parametrize("height", ["0", "-0.1"])
def test_nonpositive_kernel_height_blocks_weights(opes, role, height):
    p, t, k, s = opes
    src = s if role == "state" else k
    src.write_text(
        src.read_text().replace(" 0.1\n", f" {height}\n").replace(" 0.1 0\n", f" {height} 0\n")
    )
    p["restart"]["sha256"] = sha256(s.read_bytes()).hexdigest()
    r = bias_audit(p, t, kernels=k, state=s)
    assert codes(r) == ["invalid_" + role]
    assert r[role]["invalid_height_line"] > 0 and r["weights"] is None


def test_missing_state_counter_blocks_weights(opes):
    p, t, k, s = opes
    s.write_text(s.read_text().replace("#! SET counter 4\n", ""))
    p["restart"]["sha256"] = sha256(s.read_bytes()).hexdigest()
    r = bias_audit(p, t, kernels=k, state=s)
    assert codes(r) == ["invalid_state"] and r["weights"] is None


def test_step_unit_needs_step_clock(energies):
    with pytest.raises(ValueError, match="step column"):
        bias_audit(named(time_unit="step"), energies)
    energies.write_text("Step bias wall sum\n9007199254740992 0 0 0\n")
    with pytest.raises(ValueError, match="out-of-range"):
        bias_audit(named(time_unit="step"), energies)


def test_shared_coordinate_precision_and_mismatch(opes):
    p, t, k, s = opes
    k.write_text(k.read_text().replace("1.5 0 ", "1.5 4e-13 "))
    r = bias_audit(p, t, kernels=k, state=s)
    assert "Not compared" in dict(bias_rows(r))["Kernel positions"]
    p["coordinate_tolerances"] = {"q": 1e-12}
    r = bias_audit(p, t, kernels=k, state=s)
    assert r["issues"] == []
    assert r["kernels"]["coordinate_check"] == dict(matched_rows=3, max_abs_error={"q": 4e-13})
    assert "3 shared" in dict(bias_rows(r))["Kernel positions"]
    k.write_text(k.read_text().replace("1.5 4e-13 ", "1.5 400 "))
    r = bias_audit(p, t, kernels=k, state=s)
    assert r["issues"] == [
        dict(
            code="kernel_coordinate_mismatch",
            field="q",
            time=1.5,
            kernel_line=4,
            table_line=7,
            difference=400,
        )
    ]
    assert not r["weights"]


def test_sparse_kernel_overlap_is_not_interpolated(opes):
    p, t, k, s = opes
    p.update(coordinate_tolerances={"q": 0}, kernel_grid=dict(first=1, interval=0.25))
    k.write_text(
        k.read_text()
        .replace("1.5 0", "1.25 50 0.2 0.1 0\n1.5 0")
        .replace("2 -1", "1.75 -50 0.2 0.1 0\n2 -1")
    )
    r = bias_audit(p, t, kernels=k, state=s)
    assert r["issues"] == [] and r["kernels"]["coordinate_check"]["matched_rows"] == 3
    p["kernel_grid"] = dict(first=1.25, interval=0.5)
    k.write_text(
        "".join(x for x in k.read_text().splitlines(True) if x.startswith(("#", "1.25", "1.75")))
    )
    r = bias_audit(p, t, kernels=k, state=s)
    assert codes(r) == ["no_shared_kernel_time"] and r["weights"] is None


@pytest.mark.parametrize(
    "tolerances", [{}, {"wrong": 0}, {"q": -1}, {"q": False}, {"q": float("nan")}]
)
def test_invalid_coordinate_tolerances(opes, tolerances):
    p, t, k, s = opes
    with pytest.raises(ValueError):
        bias_audit(dict(p, coordinate_tolerances=tolerances), t, kernels=k, state=s)
