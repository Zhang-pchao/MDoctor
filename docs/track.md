# Follow a CV while a simulation is writing

Use `watch` for a first look at one field. Use `track` when the question
depends on state definitions, dwell times or recording phases. Both commands
read files locally and write to standard output. A scheduler, simulator,
AI model and GPU are unnecessary. Keep output outside the running directory.

## Run a local example

With the package installed, use these commands from a checkout.

```sh
ex=src/mdoctor/example
mdoctor track "$ex/window-plan.json" "$ex/cv.dat" --rows 8 --also label
mdoctor track "$ex/window-plan.json" "$ex/cv.dat" --rows 8 --format json | mdoctor advise -
```

The [example plan](../src/mdoctor/example/window-plan.json) inspects the
last eight complete rows. One baseline return disappears at a minimum
dwell of 2 ps. The label column in the first command is just a numeric
channel. Only explicit independent reference labels can enter a rank test.

## On a growing table

Use a [version 1 plan](assessment.md) for a single parent. Confirm the
saved interval, physical units, period and half-open state intervals. For
a step index use `step` or `steps` as the time unit. For
any independent labels use columns already in that same table. Use stable
files for [external labels or XVG](alignment.md). For example, if the
producer also saves `bias_value` and `observer`, choose a new directory
outside the run and collect two observations.

```sh
mdoctor assess plan.json --register
mdoctor track plan.json RUN/COLVAR --rows 1000 --also bias_value observer --format json > first.json
mdoctor track plan.json RUN/COLVAR --rows 1000 --also bias_value observer --previous first.json --format html > second.html
```

Use `--expect SHA256` to require a registered plan digest. For several
snapshots append `--count 3 --every 60 --format json` to a single command.
Each line is one JSON document. Choose the observation interval so at most
one window of rows is expected between checks. A wall second differs from
a unit of simulation time. `--previous` accepts a single JSON document.
Use identical plan, version, columns, path and row budget. Python users
can call `mdoctor.track(plan, path, rows=1000, previous=prior, also=["observer"])`.

## Three distinct results

1. `snapshot` reports the [bounded file observation](watch.md). The usual
   budget is a 64 KiB header and an 8 MiB tail per sampled boundary. They
   are rechecked for stability. An earlier sampled boundary is also checked
   for appends. No unseen middle is scanned. Only newline-terminated numeric
   rows qualify. Use 2–100,000 rows. Wide tables can hit the byte limit
   earlier. Reduce the row budget and start a new observation sequence.
2. `assessment` describes the latest continuous window only. A short or
   broken suffix withholds the calculation until a full requested window
   exists. A single parent cannot establish reproducibility. The report
   can still locate changed [visits and returns](witness.md). Lines refer
   to a reconstructed table with headers. For each event span use
   `first_offset` and `last_offset` to locate the **starts** of its
   original rows in bytes. Always verify file identity before revisiting.
   Up to 12 additional numeric fields in `--also` give raw ranges and the
   last value on the exact same window. No periodic transformation, label
   interpretation or time conversion is applied to those fields.
3. `comparison` concerns the two windows. A change needs verified appends,
   equal-duration windows and a visible common or directly adjacent record
   boundary. Rotations, truncation, overwritten bytes, an unobserved gap,
   clock resets, unresolved rows and unchanged observations withhold the
   difference. A withheld comparison can coexist with usable evidence for
   the current segment. Overlapping windows are dependent. Subtracting
   their return counts cannot identify how many new returns occurred.

The tool never writes a command to the simulation or modifies its inputs.
A clean window cannot certify process health, all preceding rows, physical
state definitions, stability of forces or free-energy convergence.
