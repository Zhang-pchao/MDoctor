# Does the CV conclusion survive a different definition?

A fast coordinate can return repeatedly while a slow structural label stays
trapped. A strong ranking can survive even after a state stops being visited.
Ask both questions on the **same saved observations**, then repeat the checks
on separate parent histories. This workflow needs no engine or model.

## One command

```sh
mdoctor assess --example
```

The [plan](../src/mdoctor/example/assessment.json) and
[two](../src/mdoctor/example/cv.dat) [tables](../src/mdoctor/example/cv-second.dat)
ship with the wheel. Both histories have one complete return and an empirical
AUC of 1 on six assigned rows. Raising the lower B limit from 0.5 to 1.1
leaves the first history with **zero** returns. The second still has one.
The first history never reaches 1.1. The label ranking stays perfect.
Look at the rows near the boundary before interpreting a count.

## Use your own data

For a quick look at one column use [cv](cv.md). For a growing file use
[watch](watch.md) or [track a fixed plan](track.md). For a repeatable comparison use a stable copy of each
regular numeric table. Choose a **new destination outside the simulation**
for every redirected file. Start from the editable example.

```sh
mdoctor assess --template > plan.json
```

Replace the example settings before looking at held-out data. Enter one
parent per table, in argument order. If there are no external labels, remove
`reference` and `alternative_labels`. For a single exploratory table, a
minimal plan with one alternative could look like this.

```json
{
  "version": 1,
  "target": "Check saved near and far state returns",
  "coordinate": "distance",
  "value_unit": "nm",
  "time_unit": "ps",
  "estimator": "classical",
  "interval": 0.5,
  "period": null,
  "states": {"A": [0, 0.3], "B": [0.5, 1.5]},
  "parents": ["run-01"],
  "development_parents": [],
  "dwells": [1, 2]
}
```

With this one-table plan use `mdoctor assess plan.json COLVAR`. Expect
`insufficient_evidence` for the joint claim even if a dwell change alters
returns. The count table is still useful.

For a prospective two-parent check archive the registration before reading
the test histories. The digest binds the MDoctor version and canonical JSON
plan. Keep source provenance separately. A registration does not prove when
the choices were made or whether labels are independent.

```sh
mdoctor assess plan.json --register --format json > registration.json
digest=$(python -c 'import json; print(json.load(open("registration.json"))["plan_sha256"])')
mdoctor assess plan.json run1/COLVAR run2/COLVAR --expect "$digest" --format json > evidence.json
mdoctor advise evidence.json
mdoctor advise evidence.json --goal "What changed the return count?" --format json
```

For a standalone local page use `--format html`. Python callers can use

```python
from mdoctor import register_assessment, assess_cv
from mdoctor.io import load_json

plan = load_json("plan.json")
record = register_assessment(plan)
result = assess_cv(plan, ["run1/COLVAR", "run2/COLVAR"], expected_sha256=record["plan_sha256"])
```

## Declare the physics

- Use one physical target, coordinate, unit pair, saved `interval` and
  `estimator` per plan. Valid estimators are `classical`, `centroid`,
  `bead_mean`, `bead` with a zero-based `bead_index`, and `other` with the
  quantity described in `target`. In general q(mean r) differs from mean q(r).
  The reader cannot infer that distinction, convert units or recognize
  a mislabeled source. Separate incompatible observables.
- Use the [CV table contract](cv.md#supported-records), 2–500,000 rows per
  segment. Set `period` to null for a linear CV or supply its positive
  period. Use disjoint half-open A and B intervals. Preserve the original
  files. Inputs are hashed and read once per table. A repeated header, clock
  reset or gap fails the whole request. Never silently drop a failed parent.
- Use 1–16 independent evaluation `parents` and list all histories used for
  design in `development_parents`. Shared bias, a restart, a shared initial
  condition and a common trajectory can invalidate independence. Distinct
  IDs alone cannot prove it. Equal coordinate sequences are rejected even
  if comments, labels or the time origin differ. A complete shorter prefix
  prevents a reproduction claim. Other partial overlap can escape detection.
- Supply `reference` only for independently assigned classes 0 and 1 with
  optional 2 for unassigned. Record the field, provenance, `independent`
  set to true, the minimum count in **each** class and the maximum fraction
  unassigned over all selected rows. Never derive labels by thresholding the
  candidate coordinate. The 3 × 3 `by_state` counts include unassigned and
  out-of-state rows before the dwell test.
- For linear CVs declare `direction` as `higher` or `lower` for class 1
  and a directional `min_auc` above 0.5 and at most 1. The raw AUC counts
  class 1 above class 0 with half credit for ties. A lower direction counts
  pairs in reverse. No direction is selected from the results. For periodic
  data omit both fields. A linear rank depends on the cut, so it stays
  unavailable. Inspect the contingency table instead.
- To test another label source, add `"alternative_labels":[{"field":"alt",
  "provenance":"Second structural annotation","independent":true}]`. Up to
  three additional columns can use the same class conventions and criteria.
  Every requested label column must be valid on the full segment.

See [independent time-aligned labels](alignment.md) for a separate file
per evaluation parent and support for labeled GROMACS XVG data.

## One change at a time

Each parent retains its full baseline. List up to eight distinct alternatives
per grid. Omit unused grids. Combinations are never searched or optimized.

| Setting | Comparison |
|---|---|
| `variants` | Replace both intervals with each supplied A/B object, leaving all rows unchanged. |
| `dwells` | Replace `min_dwell` (default zero). Dwell is elapsed saved time in consecutive in-state rows. A singleton contributes zero. |
| `strides` | Retain every kth row from index zero for each integer k ≥ 2. Compare to the dense prefix ending at exactly the same last time. Report any excluded tail. Use `phase_mode` set to `all` to replay the remaining phases too. |
| `blocks` | Divide n rows into 2–16 contiguous blocks of at least two rows. Block i uses indices from floor(i n / B) up to, excluding, floor((i+1) n / B). Each later block is compared with the first. Visits never cross a block boundary. |
| `alternative_labels` | Change only the reference column. Use original thresholds, state bounds and rows. |

For example, add `"strides":[2,5],"phase_mode":"all"` to replay two
and five offsets respectively. The default `first` preserves phase zero.
For each phase j from 0 through k − 1, retain rows j, j+k, j+2k and so
on. Match the dense comparator to the first and last retained observation.
Report both excluded ends and the phase. The all-phase budget is 32 phases
across the requested grids. A phase with fewer than two retained points
is listed as unresolved and prevents a reproduction claim. Each parent's
`stride_grids` reports the range of retained trip counts and the range of
matched count differences over resolved phases. Since phase endpoints can
differ, use the individual matched comparisons before attributing a change.
Never choose a favorable phase after inspecting results.

For boundaries, dwell and recording grids inspect each comparison's
[changed event spans](witness.md). A changed span can occur even at
identical counts. Line numbers refer to the original file in stable
assessments. For live observations use the original byte offsets.

Histories are evaluated separately in input order. Read `first_change` for
the first equal-duration change in return presence, class support or
directional rank qualification. `first_scope_change` records changes across
unequal spans, including a shortened dense prefix or first block.
`first_count_change` captures a nonzero count difference at equal
duration, even when both counts are positive. Pointers use zero-based indices.
A missing difference on unequal spans means it was withheld.

| Status | Interpretation |
|---|---|
| `insufficient_evidence` | One parent, possible prefix overlap, missing labels, a withheld rank or failed class support takes precedence. Also used if a change is confined to unequal spans or the joint check never succeeds consistently. Check the reasons and individual contrasts. |
| `sensitive` | With adequate label evidence and multiple parents, at least one equal-duration comparison changes the registered return or rank result. |
| `reproduced` | Every requested screen in every declared parent has a return and passes the directional rank threshold. This applies only to the choices actually tested. Check counts separately. |

These are descriptive, unweighted checks on saved records. A threshold is a
user choice. It has no universal physical meaning. Temporal dependence,
bias, omitted coordinates and inaccurate labels can make an apparently
strong result misleading. No rate, unbiased population, smooth force,
optimal CV or converged free energy follows. See [dependence](dependence.md)
and [weight screening](weights.md) for distinct questions.

Run `python tests/assess_replay.py` with an installed wheel to cross-check
arithmetic by pair enumeration and a separate visit counter. The trapped
control gives seven returns per parent while one parent has only class 0
and the other only class 1. Pooling them would conceal the failure.
