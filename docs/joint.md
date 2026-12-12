# Compare coordinates in one saved window

Use `joint` when two coordinates on a growing table appear to tell different
stories. One [bounded snapshot](watch.md) supplies every screen. If the file
grows while one series is being analyzed, all other series still use the
same complete rows. No simulator, scheduler or model connection is required.

## Try a recrossing control

Run these commands in a fresh scratch directory with MDoctor installed.
The example uses synthetic, dimensionless coordinates and a companion value.

```sh
python - <<'PY'
import json
with open("trace.dat", "x") as table:
    print("#! FIELDS time fast slow signal", file=table)
    for k, x in enumerate([-1, -1, 1, -1, 1, -1, 1, -1]):
        print(k, x, -1, 10 * k, file=table)
for field in ("fast", "slow"):
    plan = dict(
        version=1, target="Synthetic recrossings", coordinate=field,
        time_unit="ps", value_unit="dimensionless", interval=1, period=None,
        estimator="classical", parents=["example"], development_parents=[],
        states={"A": [-2, -0.5], "B": [0.5, 2]}, dwells=[1],
    )
    with open(field + ".json", "x") as output:
        json.dump(plan, output)
PY
mdoctor joint trace.dat fast.json slow.json --rows 8 --also signal
```

- At 2 ps the fast coordinate visits B for one saved point. This visit
  disappears with a 1 ps minimum dwell. The companion signal is 20.
- At 3 ps the fast coordinate returns to A for the first time. The slow
  coordinate still has zero returns. The companion signal is 30.
- At 7 ps their baseline counts are 3 and 0. A disagreement warrants
  checking state definitions and available structural evidence. These
  observations alone cannot identify a reaction or validate either CV.

Add `--format json` for the full record or `--format html` for a local
review page. Redirect only to a new path outside the run directory.
For Python use `mdoctor.joint(plans, path, rows=8, also=["signal"])` with
a list of decoded plans and the same table.

## Select a real window

Supply two to eight [assessment plans](assessment.md) for distinct fields
of one table. They must declare the same single parent, saved interval,
time unit, estimator and bead index if applicable. A step axis requires
step units. Choose each field's own natural units, period and state bounds.
Match physical definitions independently before interpreting a difference.
The software cannot verify that two sets of bands describe the same states.
Use embedded labels or omit the reference. For separate label files use
[stable assessment](alignment.md). Up to 12 extra numeric fields can
be requested with `--also`.

A snapshot needs 2–100,000 consecutive complete rows, subject to the
[byte limits](watch.md#snapshot-bounds-and-reuse) and each plan's block and
stride requirements. If the suffix is too short, all assessments are
withheld together. A malformed plan, inconsistent unit or missing companion
prevents a joint result. No interpolation or concatenation across breaks
occurs. A single read cannot measure file growth over time. Use
[track](track.md) for sequential observations of one plan.

## Locate a discrepancy

| JSON entry | Meaning |
|---|---|
| `snapshot.suffix_sha256` | Digest of the reconstructed header and complete numeric suffix. Each assessment's history carries the same digest. |
| `plan_sha256`, `assessments` | Per-coordinate plan bindings and individual [assessment reports](assessment.md), including original witness offsets. |
| `round_trips`, `divergent` | Final baseline counts and whether they differ. A withheld screen has null divergence. |
| `first_difference` | Earliest row where cumulative counts differ. A return counts as soon as its final visit meets the minimum dwell. Counts can agree again later. |
| `first_changes` | Per coordinate, the earliest ending [lost or gained visit](witness.md) in a matched contrast, including its zero-based comparison index. Ties use plan order and then loss before gain. |
| `channels` | Raw minimum, maximum and last value on the selected grid for each coordinate and companion. |

Event records include all selected values at that time. `offset` is the
zero-based byte position of the original row start. `line` is one-based
in the reconstructed window. Recheck source identity before revisiting a
record. A changed visit can occur without changing any round trip.

A `review` status flags file issues, a running count difference or changed
visits. `observed` means the comparison ran without these flags. Each
coordinate retains its own evidence limitations. These unweighted screens
share one parent. Equal counts cannot establish independence, physical state
identity, equilibration or convergence.
