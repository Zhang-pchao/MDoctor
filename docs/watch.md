# Inspect a running time table

For a fixed plan across complete recent windows use [track](track.md).

Use `watch` for one read-only snapshot of a text file that may still be
growing. It works where the file is visible and needs no simulation library,
scheduler access, GPU or model provider. A caller can take a second snapshot
after a meaningful output interval. No background process is started.

## Observe one continuous portion

```sh
mdoctor watch run/COLVAR --field q --interval 0.5 --cv
mdoctor watch run/COLVAR --field q --interval 0.5 --a -2 -0.5 --b 0.5 2 --min-dwell 1
mdoctor watch run/COLVAR --field q --interval 0.5 --count 3 --every 60 --format json
```

`--cv` or [CV options](cv.md) run in memory on the last contiguous valid
suffix only. The CV report references the reconstructed header and suffix
line numbers. Check its own time range and row count. A discontinuity clears
the segment, so a crossing over a restart is never counted. Fewer than two
consecutive records withhold the CV screen. A short suffix can miss prior
returns. No cross-window pooling or physical adjustment occurs.

`--every` uses wall seconds **between** snapshots. `--interval` uses the
saved simulation clock. Repeating requires both a count above one and a
positive delay. Output is flushed after each observation. Repeated JSON is
JSON Lines. For HTML or `--previous` use a single snapshot. Each snapshot
compares against the last successful one. A read failure ends the invocation.
An unchanged snapshot is a reason to check write cadence, buffering and the
scheduler separately. This tool never cancels or resubmits work.

## Compare two observations

From a trusted directory outside the simulation, select a regular table by
path and use fresh destination names. Assume that the field is `distance`
and saved observations are normally separated by 0.5 in the table clock.

```sh
mdoctor watch run/COLVAR --field distance --interval 0.5 --rows 500 --format json > first.json
# Later, when another write is expected
mdoctor watch run/COLVAR --field distance --interval 0.5 --rows 500 --previous first.json
```

The default window covers up to 1,000 candidate records. Select 1–100,000
with `--rows`. A step column needs the number of steps between writes as
`--interval`. Never substitute the integration time step without accounting
for output stride. For a snapshot view, append `--format html` and redirect
to a new file. Save the JSON separately for a subsequent comparison.

| Progress | Interpretation |
|---|---|
| `baseline` | First observation without a prior report |
| `advanced` | Newly completed numeric output with a later saved time, or a first valid observation |
| `unchanged` | Same byte count and matching sampled ranges |
| `bytes_only` | Growth without a newly accepted row, such as a partial write |
| `clock_discontinuity` | New records with a clock break, a new header boundary or no net clock advance |
| `truncated`, `rewritten`, `replaced` | Smaller file, changed bytes in the previous sampled ranges or changed file identity. Investigate continuity before joining records |

An unchanged file can reflect buffering or a long write interval. An advancing
clock can accompany biased or inadequate sampling. Check job status, output
cadence and engine logs independently. No progress category justifies killing
a job, changing a bias or editing an input automatically.

## What enters the report

- Accept a UTF-8 named whitespace table such as `#! FIELDS time distance`,
  `# Step distance`, `# TimeStep force` or `time distance`. The first field must be `time`,
  `step`, `Step` or `TimeStep`. Names must be unique. Use fixed column order and at most
  4,096 columns. Keep one table per file. For a completed run use the stable
  file readers to inspect the whole history.
- Only newline-terminated records count. `partial_bytes` reports any pending
  fragment, even if it currently looks numeric. Its presence alone does not
  mean an error. The newest complete header starts a fresh segment. A changed
  field layout, ambiguous header or late metadata can prevent evaluation.
- `rows` counts accepted numeric records among the most recent candidates.
  All columns must be finite within the supported numeric range. A malformed
  record consumes a window slot. The field range covers accepted rows in this
  window. `first_time` and `last_time` are in file order. Check `issues` before
  interpreting them. Each issue gives a count and the first zero-based byte
  offset observed for that issue. `last_offset` and `last_end` delimit the last
  valid row in the file, including its newline and excluding the end offset.
- `suffix_rows` counts the most recent contiguous valid rows after any
  interruption. Resets, duplicates and deviations from the declared spacing
  (relative tolerance 1e-6) start a new suffix. A malformed or nonfinite row
  clears the suffix. A prior clock is compared across the window boundary
  only when the previous accepted record was directly adjacent. Equal or
  decreasing final clocks are also flagged when new rows are detected.
- An empty selection returns `inconclusive`. Reported issues and incompatible
  progress prompt `review` when observations exist. `no_issues_detected` is
  local to the current screen. No inference of equilibrium follows.

## Snapshot bounds and reuse

The reader fixes an initial byte boundary, verifies identity, reads the
sampled bytes twice and checks that they agree. Appends beyond that boundary
are left for the next invocation. A detectable in-read replacement, truncation
or inconsistent sample aborts the check. Use a stable snapshot if the writer
rewrites earlier records. Atomic snapshots cannot be guaranteed.

The header and its declarations must fit in the first 64 KiB. The reader
samples up to an additional 8 MiB at the end. On large files it discards a
potentially split leading tail record. It still checks complete declarations
in the sampled head after the first data row. A visible column change, late
metadata or a recognizable declaration at the uncertain tail cut withholds
the suffix until a matching complete header restores the layout. No numeric
row is carried across the gap. When `middle_skipped` is true, columns
are assumed stable across the unseen middle. Discontinuities outside the read
ranges or row budget can go undetected. Keep records within 1 MiB. A previous
comparison may read the same bounded ranges at the previous file size.

`sample_sha256` covers the raw file up to the boundary when the entire file
fits. Otherwise it covers the first 64 KiB concatenated with the last 8 MiB.
The report includes a digest of the absolute path and a file identity derived
from device and inode. Changes of mount, machine or path can invalidate the
comparison. Reuse the same version, path, field, interval and row budget.
The report SHA-256 covers the complete report excluding its own digest, using
compact sorted-key JSON and ASCII escapes. This catches accidental edits.
It provides no identity authentication or guarantee against an intentional
rewrite. Previous reports cannot select another input path.

`mdoctor.watch.watch_table(path, field="distance", interval=0.5)` returns a
dictionary. `mdoctor.watch.snapshot_table` accepts the same arguments and
returns the report and either bytes or `None` for a missing suffix. These
bytes contain a normalized FIELDS declaration, current SET declarations and
the contiguous rows with all columns. `suffix_sha256` identifies this exact
payload. Keep both reports and any locally extracted suffix private.
