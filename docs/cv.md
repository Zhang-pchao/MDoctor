# Screen a collective variable on the saved grid

Use `mdoctor cv` to inspect the largest recorded increment, count committed
returns between two specified ranges and compare the CV against separate
state labels. Pick the options supported by the available evidence. The
minimum command only needs a regular time series and the saved interval.

```sh
mdoctor cv COLVAR --field distance --interval 0.5
```

The interval is the difference between adjacent saved times in the file's
own clock units. Verify the CV definition, units, wrapping and output
stride first. Use a stable table from one continuous run segment. For a
running simulation, a recent complete segment can screen current behavior.
Report its observed time span. An event outside that span remains unseen.

## Try a known example

From the repository root with MDoctor installed,

```sh
mdoctor cv src/mdoctor/example/cv.dat --field q --interval 1 \
    --a -2 -0.5 --b 0.5 2 --reference label --max-jump 1 --min-dwell 1
```

The [eight synthetic rows](../src/mdoctor/example/cv.dat) give two committed
visits to A, one to B and one round trip. On line 7, q changes from 1 to
−0.5. This exceeds the supplied increment threshold, so the status is
`review`. The six labeled observations have an empirical AUC of 1. The
two unassigned rows still contribute to the increment and return checks.
These numbers illustrate separate questions. A perfect ranking of six
observations says little about the transition path between them.

The Python equivalent is

```python
from mdoctor.cv import analyze_cv

result = analyze_cv(
    "src/mdoctor/example/cv.dat",
    field="q",
    interval=1,
    states={"A": [-2, -0.5], "B": [0.5, 2]},
    reference="label",
    max_jump=1,
    min_dwell=1,
)
```

## How much does residence matter?

Use the same observed segment to ask how many returns survive longer
minimum dwell times. For the fixture above add `--dwell-grid 0 1 2`.
The counts are 1, 1 and 0. The minimum dwell refers to the elapsed time
from first to last consecutive saved observation in a state. Two points
one clock unit apart support a dwell of one. Intermediate behavior between
samples remains unknown.

The CLI, `watch` and optional stdio server accept one to eight alternative
dwells. The Python argument is `dwell_grid=[0,1,2]`. The primary
`min_dwell` is included once. At least one different value is needed.
Every count uses the same two half-open intervals and validated records.
A sensitivity flag asks for inspection. Picking the dwell that gives the
most transitions would invalidate a prospective assessment.

For multiple histories, alternative boundaries, label sources, blocks
and recording intervals, use [a prespecified assessment](assessment.md).

## Read the evidence

| Question | Evidence | Scope |
| --- | --- | --- |
| Did the recorded value jump? | `largest_jump` and the destination `largest_jump_line` | Absolute increment on the saved grid. Ties report the first occurrence. |
| Did a jump exceed my threshold? | `jump_count` and `first_jump_line` | Strictly greater than the supplied positive `--max-jump`, in CV units. Omit it to leave counts unknown. |
| Did both states return? | `support.counts`, `visits`, `a_to_b`, `b_to_a`, `round_trips` | Uses the [sampling definitions](sampling.md). Both `--a` and `--b` are required to compute support. |
| Does a scalar rank two independently defined groups? | `reference.auc`, `reference.counts`, `reference.by_state` | Raw, unweighted observations. Omit `--reference` when no independent labels exist. |

The returned `status` is `review` for a constant recorded coordinate, an
exceeded threshold, missing committed return when states were requested,
or unavailable reference discrimination. Otherwise `observed` means only
that the requested evidence was recorded. Missing optional checks are
null. There is no universal acceptable AUC, jump size or transition count.

- Use disjoint half-open intervals [low, high). Rows outside both intervals
  are `other`. A visit requires a contiguous stay whose last minus first
  time reaches `--min-dwell` in clock units. The default 0 allows single
  rows. A full A → B → A or B → A → B counts as one round trip. Test a
  range of dwell times and boundaries to detect rapid recrossings.
- Set `--period` explicitly for a periodic coordinate, for example 360 in
  degrees or 6.283185307179586 in radians. A range `--a 170 -170` at period
  360 crosses the conventional cut. Each increment uses the shortest
  absolute distance modulo the period. From 179° to −179° it is 2°. A
  complete revolution can look like zero. A threshold larger than half
  a period is rejected.
- Large increments can reflect stride, wrapping or a rapid physical event.
  Inspect the original records and higher-frequency evidence. Smooth
  recorded values cannot establish continuity of a CV derivative or the
  validity of its bias forces. A trapped or hidden orthogonal variable can
  evade this screen. Consider [a companion observable](dependence.md).

## Independent references and circular data

Use a second column of numeric labels defined independently, for example
by an external structural criterion. Label 0 and label 1 identify the two
groups. Label 2 is optional and marks unassigned observations. Never use
states computed from this candidate CV to validate its own discrimination.
The program cannot verify that label provenance is independent.

For a linear coordinate and observations in both groups, `auc` is the
empirical fraction of pairs for which the value in group 1 exceeds that
in group 0, plus half the fraction tied. Values near 0 indicate reversed
ordering. A value near 0.5 can arise from overlapping or non-monotonically
separated groups. Check the group counts and validate on separate system
histories. Time correlation and applied biases affect what is observed.

For circular coordinates the cut changes a linear ordering, so `auc` stays
null. With both state intervals declared, inspect the table of reference
labels against A, B and other in `reference.by_state`. These are row counts
before the dwell filter, including unassigned labels. The meaning of 0 and
1 relative to A and B is supplied by the user.

## Supported records

Supply 2–500,000 finite numeric rows with one unique whitespace-delimited
header beginning with `time`, `step`, `Step` or `TimeStep`. Both `#! FIELDS time q`
and `# Step q` are accepted. Use distinct non-clock field names. Repeated
headers, malformed rows, duplicate times, resets and irregular increments
are rejected. Relative time-spacing tolerance is 1e−6. Split the series
and establish provenance before interpreting separate segments.

Recognized PLUMED `#! SET` declarations include `period`, `periodic`,
their field-specific variants, and paired `min_q` and `max_q` for field q.
The declared span must match the supplied period within relative tolerance
1e−6. Values can be finite numbers or the constants `-pi`, `pi`, `+pi`
and `2pi`. Wrapping is refused when floating-point spacing at a coordinate
exceeds 1/1024 of the period. Unit conversion, bias removal, independent
validation of reaction states and kinetic inference are outside this check.
