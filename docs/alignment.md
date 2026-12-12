# Check a saved coordinate against a separate label table

Use [assessment](assessment.md) on a regular [GROMACS XVG](xvg.md) series
or a numeric table. A label file lets you supply an independent structural
annotation without editing the coordinate file. The order of both file
lists must match the declared evaluation parents. Each file must represent
one stable segment. Align clocks before assessment and record the source
of each label in the plan.

## Small example

From a new scratch directory with MDoctor installed, create three synthetic
files. The labels illustrate file alignment only.

```sh
cat > q.xvg <<'EOF'
@ xaxis label "Time (ps)"
@ yaxis label "q (nm)"
0 -1
1 1
2 -1
EOF
cat > classes.dat <<'EOF'
#! FIELDS time label
#! SET time_unit ps
0 0
1 1
2 2
EOF
cat > plan.json <<'EOF'
{
  "version": 1, "target": "Synthetic saved-state returns",
  "coordinate": "q", "value_unit": "nm", "time_unit": "ps",
  "estimator": "classical", "interval": 1, "period": null,
  "states": {"A": [-2, 0], "B": [0, 2]},
  "parents": ["test"], "development_parents": [],
  "label_time_unit": "ps",
  "reference": {
    "field": "label", "provenance": "Separate scripted example labels",
    "independent": true, "direction": "higher", "min_auc": 0.9,
    "min_per_class": 1, "max_unassigned": 0.5
  }
}
EOF
mdoctor assess plan.json q.xvg --labels classes.dat --format json
```

The three saved rows give one round trip. The two assigned rows give a
directed rank of 1. The third row is unassigned and remains in the return
count. One evaluation parent cannot establish reproducibility.

For a Python call, use `assess_cv(plan, ["q.xvg"], labels=["classes.dat"])`
with a decoded plan. When two parents have separate annotations, use
`mdoctor assess plan.json a.xvg b.xvg --labels a.dat b.dat` with two
registered parent IDs. Supply distinct data from each parent.

## Default one-to-one alignment

- For a single named two-column XVG, copy the exact coordinate, time unit
  and value unit from `mdoctor xvg q.xvg`. Use a single-token series name.
  The series must contain 2–500,000 rows on the declared regular grid.
  A reference requires a separate label table. For a returns-only XVG
  assessment, omit `reference`, `alternative_labels`, `label_time_unit`,
  `label_grid` and `--labels`.
- Supply one stable numeric label file per parent, with a clock column
  followed by uniquely named fields. Use 0 and 1 for assigned classes
  and 2 for unassigned rows. Supply the primary and every alternative
  label in this file. If a declared label also occurs in the coordinate
  table, resolve the ambiguity before assessment. To use embedded labels
  in a numeric coordinate table, omit `--labels`, `label_grid` and `label_time_unit`.
- Declare `label_time_unit` equal to `time_unit`. An optional numeric-table
  `#! SET time_unit ps` declaration must agree. A step index and a time
  axis cannot be joined. For a `Step`, `step` or `TimeStep` axis, set
  `time_unit` to `step` or `steps` and express intervals and dwells in steps.
  Assessment never infers a physical timestep. Adjacent spacings must match the registered
  interval within relative tolerance 10⁻⁶. Corresponding timestamps in
  both files must be exactly equal after floating-point parsing. The
  program never sorts, interpolates, truncates or shifts one source to fit.
  Missing, duplicate, extra or shifted rows stop the assessment.
- JSON histories retain the coordinate filename, SHA-256 digest and source
  line references. The `label_source` object records a second digest,
  first and last data lines, row count, selected fields and declared unit.
  File integrity and matching clocks cannot establish parent identity,
  label independence, correct units or adequacy of the sampled states.

## Sparse structural labels

A structural frame may be saved less frequently than the CV. Use a
`label_grid` in the assessment plan only when the expected alignment is
known in advance. Keep the CV table on its original clock. All its rows
contribute to the baseline return count. Only matched rows enter the label
screen, with class 2 counted in the unassigned fraction.

In the scratch directory above, keep the original `plan.json` and run

```sh
cat > trace.dat <<'EOF'
#! FIELDS time q
#! SET time_unit ps
0.000 -1
0.005 1
0.010 -1
0.015 -1
0.020 1
0.025 1
0.030 -1
EOF
cat > sparse.dat <<'EOF'
#! FIELDS Step label
#! SET time_unit step
10 1
30 0
50 2
EOF
python - <<'PY'
import json
from pathlib import Path
plan = json.loads(Path("plan.json").read_text())
plan.update(
    interval=0.005,
    label_time_unit="step",
    label_grid={
        "stride": 2, "phase": 1, "scale": 0.0005,
        "provenance": "Synthetic run, 0.5 fs per MD step, common clock origin"
    },
)
Path("sparse.json").write_text(json.dumps(plan))
PY
mdoctor assess sparse.json --register
mdoctor assess sparse.json trace.dat --labels sparse.dat --format json
```

The labels at steps 10, 30 and 50 identify CV times 0.005, 0.015 and 0.025 ps.
There are two returns on the seven CV records. Three rows have labels,
one of which is unassigned. The unassigned fraction is 1/3. Four CV rows
have no label. Counting only the three labeled snapshots would give a
different observable.

### Declare and check the clock

- `stride` counts saved CV **rows** between expected structural labels.
  `phase` is the zero-based index of the first expected row, between zero
  and `stride - 1`. Ignore headers and comments when counting. Supply every
  label at indices `phase + k * stride` through the last CV row, with at
  least two labels. No extra labels may lie outside the coordinate window.
  Keep the same plan across parents. Use stride 1 and phase 0 for conversion
  on a one-to-one grid.
- Multiply each label clock by `scale` to obtain the coordinate clock.
  For 0.5 fs integration steps and CV times in ps, use 0.0005. If CVs are
  saved every 10 steps and structures every 1,000 steps, use stride 100.
  The origins must already coincide. Record the source of the scale,
  spacing and origin in `provenance`. File metadata must agree with the plan.
- Supported units are `fs`, `ps`, `ns`, `us`, `ms`, `s`, `step` and `steps`.
  Physical units fix the scale. Two step axes require scale 1. For a single
  step axis, provide the verified fixed conversion. Step axes require a
  step column and integer indices of absolute value below 2⁵³. No offset,
  variable timestep or clock reset is fitted.
- Comparison uses exact rational arithmetic on the shortest round-trip
  decimal strings of the parsed floating-point clocks and the declared
  scale. Differences lost during numeric parsing cannot be recovered.
  Grid spacing checks retain the 10⁻⁶ relative tolerance. A shifted timestamp,
  repeated time or missing expected label fails alignment.
- Inspect `histories[i].label_source` for the grid, source lines, file digest,
  `matched_rows`, `omitted_coordinate_rows` and `omitted_label_rows`.
  A successful join uses every label. For each block or stride phase
  the reference reports the matched and unmatched coordinate counts again.
  An empty intersection has no rank or unassigned fraction. Neither a missing
  class nor missing annotations are filled from another parent.
