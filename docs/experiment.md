# Paired experiments

Use a paired comparison when you can name one intervention, a matched control
and a measurable outcome. The planner produces an offline proposal. It never
opens a checkpoint, runs a simulation, changes a bias or grants execution
permission. A separate, authorized workflow supplies the observations.

## Try the synthetic example

Run these commands from the repository root after installing MDoctor.

```sh
mdoctor experiment src/mdoctor/example/experiment.json --format json
mdoctor experiment src/mdoctor/example/experiment.json --results src/mdoctor/example/paired.json --format json
```

The [plan](../src/mdoctor/example/experiment.json) asks if changing deposition
pace from 100 steps to 50 increases committed A-to-B visits over the same
1,000 integration steps. Six parents each contribute a matched seed pair.
The 12 proposed runs consume the whole 12,000-step budget. The synthetic
[observations](../src/mdoctor/example/paired.json) give parent gains
of 2, 3, 2, 4, 3 and 4 visits, a median of 3 and an interval of [2, 4]
with coverage of at least 96.875% under the assumptions below. The status
is `improved` because the lower endpoint exceeds one visit.

All example numbers are invented. Visit counts refer to the same predefined
states and commitment criterion in both arms. A gain in exploration cannot
establish equilibrium, free-energy accuracy, reaction mechanism or an unbiased rate.

## Design a comparison

Record the scientific protocol and archive the plan **before** looking at
outcomes. Retain the code, estimator, units, selection rules, initial state
identities and inputs needed to verify the declarations independently.

- `hypothesis` names a falsifiable effect. `control` and `intervention` are
  flat objects with exactly the same keys and a single changed value.
  Use finite numbers, booleans or nonempty strings with consistent types.
  Include the unchanged parameters that matter to the comparison. Names and
  values are labels, never commands or expressions. The software cannot
  detect two physical changes encoded in one label.
- `bias_history` is `fresh` for newly initialized bias in both arms or
  `none` for unbiased comparisons. Carry-over is unsupported, including
  explicit `RESTART`, `RESTART_FROM`, `STATE_RFILE` and `GRID_RFILE` settings.
  A shared initial physical state is distinct from a shared adaptive history.
  Confirm state preparation and any transient exclusions before scoring.
- `parents` lists independent configurations. Each has a unique `id` and a
  nonempty `seeds` list. Each positive integer seed defines one control and
  one intervention from the same parent. Use different seeds for different
  pairs. A shared seed alone cannot guarantee identical noise across engines.
  Consecutive frames, restarted segments or walkers sharing a bias can be
  correlated. Assigning them different IDs cannot make them independent.
- `steps_per_arm` and `max_total_steps` are positive integers.
  Total steps equal twice the number of seed pairs times the exposure per
  arm. This limits integration work. Check actual hardware cost separately.
  Keep the physical observation window comparable if the time step changes.
- `metric` requires `name`, `unit`, `direction` (`increase` or `decrease`)
  and a nonnegative `minimum_gain` in the stated units. Keep the procedure
  for obtaining a value fixed, even when the bias coordinate changes.

Use up to 1,024 parents and 20,000 pairs. Integers must be in the range
±(2^53 − 1). The CLI has its own input-size limits. Unknown fields, duplicate
assignments, over-budget plans and incomplete observations fail validation.

## Score existing observations

Supply a JSON array containing exactly one row per planned run. Copy
`parent`, `seed`, `arm` and `steps` from each planned identity only after
confirming actual exposure. Add the plan's `plan_sha256` and a finite numeric
`value` in the declared units. Keep all results, including unfavorable ones.
An interrupted or missing arm prevents scoring the complete design. Never
fill missing observations with zero or silently drop pairs.

The plan digest uses SHA-256 over UTF-8 encoded
`json.dumps(spec, sort_keys=True, separators=(",", ":"), allow_nan=False)`.
Use the returned digest directly. The same procedure gives `results_sha256`
after sorting records by parent ID, seed and arm. Digests identify the supplied
data. They do not verify when the plan was created or how a run was executed.

For `increase`, signed gain equals intervention minus control. For `decrease`,
reverse the subtraction. Average matched gains within each parent and take
the median of those parent means, giving each parent one vote. The target
is the population median of these parent-level outcomes.

The two-sided interval assumes independent parent outcomes drawn from a
common distribution. Prefer a balanced, fixed seed count across parents.
For `n` ordered parent means, choose the largest one-based rank `k` satisfying
`2 P(Binomial(n, 1/2) < k) ≤ 0.05`. The endpoints are observations `k` and
`n + 1 − k`. The reported coverage is the corresponding binomial lower
bound. Ties can make it conservative. Fewer than six independent parents
give no such bounded interval. Extra seeds on one parent cannot change this.

| Status | Decision rule |
|---|---|
| `planned` | No observations were supplied |
| `improved` | The lower endpoint strictly exceeds the declared gain threshold |
| `regressed` | The upper endpoint is strictly negative |
| `below_threshold` | The upper endpoint is nonnegative and strictly below the threshold |
| `unresolved` | No interval or the interval includes the declared threshold |

Parent IDs may contain up to 128 printable characters. For threshold comparisons,
the scorer takes the shortest decimal representation of each parsed value as
an exact rational number, then computes paired gains and parent means. Reported
numbers are rounded to floating point. JSON decoding itself limits input precision.

Interpret a status only for this prespecified comparison. Selecting the best
outcome across many trials or repeatedly checking results as they arrive
requires a separate inference procedure.
