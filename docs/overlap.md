# Umbrella window overlap

Use `mdoctor overlap` to locate neighboring windows that rarely visit the
same bins of one recorded coordinate. Supply one production trace per
window in order of increasing restraint center. Keep the links between
file, center and window ID when sorting. A filename alone cannot establish
which restraint was applied.

## Reproduce a three-window screen

From the repository root with MDoctor installed, run

```sh
mdoctor overlap src/mdoctor/example/windows.json \
    src/mdoctor/example/window-1.dat \
    src/mdoctor/example/window-2.dat \
    src/mdoctor/example/window-3.dat --format json
```

Python callers can use `mdoctor.overlap.analyze_overlap(spec, paths)`.
The packaged example uses this specification.

```json
{
  "version": 1,
  "coordinate": "q",
  "value_unit": "nm",
  "time_unit": "ps",
  "interval": 1,
  "period": null,
  "range": [0, 4],
  "bins": 4,
  "threshold": 0.3,
  "windows": [
    {"id": "left", "center": 0.5},
    {"id": "middle", "center": 1.5},
    {"id": "right", "center": 3.5}
  ]
}
```

Each row gets equal weight within its window. With counts `n[i,b]` and
total observations `N[i]`, the shared probability mass is

```text
overlap(i,j) = sum over bins b of min(n[i,b] / N[i], n[j,b] / N[j])
```

| Window | Counts | Intersection with next window |
| --- | --- | --- |
| left | 2, 2, 0, 0 | 0.50 |
| middle | 0, 3, 1, 0 | 0.25 |
| right | 0, 0, 1, 3 | — |

The left and right windows share no occupied bin. At threshold 0.30 the
middle/right pair is weak, the right window is isolated and the result
is `review`. At 0.15 all three windows connect. At 0.45 the right window
is isolated again.

## Input contract

All example keys are required. The only optional key is `clock_atol`.
Use 2–128 unique window IDs, strictly increasing centers, 2–2048 equal
width bins and a threshold in (0, 1]. Pass one explicit path per window.
Unequal trace lengths are allowed. Each file must contain at least two
rows. Duplicate file digests, repeated headers, malformed records, invalid
numbers and repeated, reversed or irregular clocks are refused.

- Plain tables start with a clock field (`time`, `step` or `Step`) and a
  named coordinate. The reader also accepts `# Step q` and PLUMED
  `#! FIELDS time q` headers. Check undeclared units yourself.
  `#! SET time_unit` and `#! SET value_unit` must agree when present.
- [Two-column XVG](xvg.md) labels must match the declared coordinate,
  time unit and value unit after parsing. Both `@` and legacy `#@`
  directives are checked. Values are never converted between units.
- Set `interval` to the common spacing between saved rows in `time_unit`
  (fs, ps, ns, us, ms, s or step). Integer steps require exact spacing.
  For physical time the default relative tolerance is 1e-6. An optional
  absolute tolerance `clock_atol` in the same unit defaults to zero and
  cannot exceed 1% of the interval. Use it only for documented output
  rounding. Each window reports `max_interval_error` and the number of
  intervals that needed the extra tolerance in `relaxed_intervals`.

## Linear and periodic grids

With `"period": null` both endpoints are included. Internal edges belong to
the bin on their right. Out-of-range values and possible periodic metadata
for the selected field are refused. The code never clips observations.

For a periodic coordinate, supply a positive period in the coordinate
unit. The declared range must cover exactly one period. For example,
a GROMACS dihedral trace could use the following fields in the full spec.

```json
{
  "coordinate": "Angle",
  "value_unit": "degrees",
  "time_unit": "ps",
  "interval": 0.2,
  "clock_atol": 0.000011,
  "period": 360,
  "range": [-180, 180],
  "bins": 72
}
```

Centers must lie in the half-open interval [-180, 180). Values are mapped
to this interval by modulo arithmetic. For example, 180 maps to −180 and
187 to −173. Each window reports `wrapped_rows`. Values requiring wrapping
are rejected if their floating-point spacing exceeds 1/1024 of a bin.
PLUMED `min_<coordinate>`, `max_<coordinate>` and period declarations must
agree with the specification. The last and first centers are also neighbors.
A two-window pair is counted only once.

## Interpret the result

`pairs` includes every distinct pair. An edge exists when its intersection
is at least the threshold. `components` and `connected` summarize this graph.
`neighbors` follows the order of centers. A pair below the cutoff appears in
`weak_neighbors` and triggers `review`, even if another edge keeps the graph
connected. `no_issues_detected` applies only to this neighbor screen.
`sensitivity` repeats the graph calculation for the distinct positive
levels t/2, t and min(1, 1.5t). These levels are user-selected diagnostics.

Inspect the counts and try a second bin width or origin before acting on
a marginal pair. Verify the common Hamiltonian, temperature, coordinate
definition and production ranges. Check stationarity within each window
and inspect orthogonal slow modes. Correlated rows and projection onto
one coordinate can make shared support misleading. The calculation omits
bias correction, force constants and statistical inefficiency. It provides
no MBAR overlap matrix, PMF, uncertainty estimate or convergence verdict.
