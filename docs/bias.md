# Audit a stable bias window

Use `mdoctor bias` to ask whether the named energy terms add up, the expected
kernel clock is covered, and one declared checkpoint matches a separately
recorded digest. For a growing table use [track](track.md) on the live file.
Run this audit only on stable evidence. It reads the selected files to EOF
and never executes PLUMED or a simulation.

## One command

From a checkout with MDoctor installed, run the synthetic example.

```sh
ex=src/mdoctor/example
mdoctor bias "$ex/bias-plan.json" "$ex/bias-table.dat" --kernels "$ex/bias-kernels.dat"
```

The [plan](../src/mdoctor/example/bias-plan.json) requests five observations
from 0 to 2 ps inclusive. The sampling bias and wall add up on every row.
All three expected deposits appear. The 20 kJ/mol value at 1.5 ps exceeds
the caller's largest-weight share limit after exponentiation, so the result
is `review` with `weight_concentration`. This constructed example checks
arithmetic only. There is no equilibrium assumption in the fixture.

Python callers can pass a decoded plan to
`bias_audit(plan, table, kernels=kernels, state=checkpoint)` from
`mdoctor.bias`. Use `--format json` to retain each file name, digest, selected
count, first and last selected source lines and the plan bound to this
software version. A plan digest cannot establish when it was chosen.

## Adapting the plan

A generic labeled table requires no PLUMED history. This version 1 plan
expects an energy sum in eV from a table starting with a step column.

```json
{
  "version": 1, "method": "named",
  "time_unit": "step", "interval": 100, "window": [1000, 3000],
  "energy_unit": "eV", "terms": ["restraint", "bias"],
  "total": "combined", "tolerance": 1e-6
}
```

- Use one regular whitespace table with unique names and finite numeric
  values. The first column is `time`, `step`, `Step` or `TimeStep`. A step
  index requires step units and integer records of magnitude below 2⁵³.
  Use a step column for step units and `time` for physical units. Use a plain, commented or
  `#! FIELDS` header. Multiple sections, decreasing clocks, duplicate times or
  malformed observations stop the audit. Explicit `#! SET time_unit` and
  `#! SET energy_unit` declarations must match the plan. No unit is guessed.
- Both requested endpoints must occur exactly after numeric parsing. All
  adjacent selected observations must follow `interval` within relative
  tolerance 10⁻⁶. Each term reports its raw range and first largest absolute
  magnitude location. Supply `total` with an absolute `tolerance` in the same
  unit, or omit both to skip the sum check. Choose non-overlapping terms.
  The program cannot infer omitted physics or hidden double counting.
- Energy units are `kJ/mol`, `kcal/mol` or `eV`. Keep OPES diagnostics such
  as `.rct`, `.zed`, `.neff` and `.nker` separate. Bias energy alone cannot
  identify a force component or prove which interaction stopped a run.

## Single-walker OPES history

For `OPES_METAD`, declare `coordinates` in the original ARG order and
`kernel_grid` with the first expected deposit time and its fixed interval.
Verify the schedule independently, including any adaptation delay, skipped
depositions or excluded regions. Use time units throughout. The audit
expects every scheduled time in the selected closed interval, including
times between COLVAR records. A grid is generated from the decimal plan
and compared exactly after parsing. The reader never fills gaps.

A `KERNELS` file must identify `#! SET action OPES_METAD_kernels` and use
the ordered fields `time`, each coordinate, each corresponding `sigma_NAME`,
`height`, `logweight`. Widths and heights must be positive. Kernel times must strictly
increase. A gap means a mismatch to the requested fixed schedule. Methods
with intentionally skipped deposits, pooled walkers and other OPES variants
need separate treatment. A matching time grid cannot verify kernel content
against the running engine.

To check the saved positions as well, add `"coordinate_tolerances": {"q": 1e-6}`
to the example plan. Set a non-negative absolute tolerance for **each** named
coordinate, in its own units, based on the output precision of both files.
Use this check only when the same coordinate definition, units and periodic
representation apply to both outputs. Positions are compared directly,
without periodic wrapping, interpolation or nearest-time matching.
The optional check accepts up to 500,000 selected scalar coordinate values
(rows times coordinates).

Only KERNELS deposits and observation rows at precisely equal parsed times
in the requested window are compared. Check
`kernels.coordinate_check.matched_rows` against `kernels.selected_rows` to
see how many positions were tested. Inspect `max_abs_error` for each field.
A difference above tolerance records the first affected coordinate, time
and both source lines. A request with no shared timestamps cannot support
the weight screen. Unsaved positions remain unchecked. Omit the tolerances
to check the deposition schedule without comparing positions. Neither
test proves that the files share a simulation history.

Optionally append `--state STATE` and include a `restart` object with a
`time` in the selected span and a lowercase `sha256` from the expected
paired file, such as the input copy used for reload. Use one saved
`OPES_METAD_state` block with the same fields as KERNELS except `logweight`.
All compressed rows must carry the same checkpoint time. Repeated times
are expected in that block. The `counter` metadata is required
and must be a positive integer. Widths and heights must be positive.
Compressed positions are never compared to instantaneous coordinates.
Compression can make the number of state rows smaller than the deposition
count. No row-count equality is required. A digest checks byte identity
only. Verify engine checkpoint pairing, lineage and successful reload
separately. Never use a self-computed digest of the candidate as independent
proof of identity.

## Reading the result

| Code | Follow-up |
|---|---|
| `incomplete_window`, `observation_gap` | Inspect the output interval and endpoints. |
| `missing_term`, `missing_coordinate`, `total_mismatch` | Compare actual column names, signs, units, precision and target terms. |
| `missing_kernels`, `invalid_kernels`, `kernel_grid_gap`, `no_kernel_in_window` | Locate the history, check method and schedule, and inspect the first mismatched time. |
| `kernel_coordinate_mismatch`, `no_shared_kernel_time` | Check the coordinate definition, units, wrapping, file pairing, saved clocks and output precision. |
| `restart_missing`, `invalid_state`, `restart_gap`, `restart_digest_mismatch` | Verify the single checkpoint time and expected bytes before joining histories. |
| `weight_concentration` | Check which frames dominate the hypothetical weight distribution. |

The optional `weights` object selects one declared added energy `term`
(`label.bias` for OPES), positive `temperature_K` and a user-defined
`max_share` in (0, 1]. At most 500,000 selected observations enter this
optional calculation. Any unresolved evidence issue withholds it.

The diagnostic describes what the weights would look like under
`w = exp(+V/RT)` for that one energy. It subtracts the maximum before
exponentiation and reports `sum(w)^2 / sum(w^2)` and `max(w) / sum(w)`.
For weights 1, 3, 1, 3 the independent arithmetic gives 3.2 and 0.375.
Other declared terms participate only in the energy accounting. No
correlation correction, automatic transient removal or free-energy estimate
is made. A uniform distribution of weights can still describe a trapped
trajectory. Independently justify the target and quasi-static assumptions
before any [occupancy estimate](weights.md).
