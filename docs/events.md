# Event capture and observation replay

Can a coarser output schedule hide an observed excursion? Compare one recorded
field on two step grids. The original file stays unchanged. MDoctor performs
no simulation, checkpoint reconstruction, interpolation or force decomposition.

## Example

Create a separate file in a scratch directory with this synthetic trace.

```sh
cat > trace.jsonl <<'EOF'
{"step": 30, "max_force": 0.5}
{"step": 31, "max_force": 4.0}
{"step": 32, "max_force": 9.0}
{"step": 33, "max_force": 1.0}
{"step": 34, "max_force": 0.5}
EOF
mdoctor events trace.jsonl --field max_force --threshold 4 --stride 3 --before 1 --after 1 --format json
```

The first threshold hit occurs at step 31. The largest observation, 9 at
step 32, appears on file line 3. The window contains steps 31–33. Keeping only
steps 30 and 33 yields a maximum of 1 and zero threshold hits, compared with
two hits on the full trace. The threshold of 4 is illustrative and has no
general physical meaning.

## Input requirements

Select one stable, regular, uncompressed UTF-8 file. Each line must fit
within 1 MiB. Accepted formats are JSON objects on separate lines, a
whitespace table with a header, and a PLUMED table with explicit step
numbers. For example, this is a supported PLUMED-style table.

```text
#! FIELDS step time cv wall.bias
1000 0.5000 1.1 0
1001 0.5005 1.5 3
```

- Tables from LAMMPS `fix ave/time` with a `# TimeStep` heading are
  supported. Example for a stable, per-step table with a named peak column
  and a user-supplied threshold in the units of that column.
  `mdoctor events peaks.dat --field 'c_peak[3]' --threshold 10 --stride 100`.
  If the producer averages over steps, a row may already conceal spikes.
- Supply one `step` or `Step` field (also `TimeStep` in tables) containing a nonnegative integer
  in signed 64-bit range. JSON step values must use integer syntax.
  Tables may use integral scientific notation. Time alone cannot identify
  integration steps without additional information.
- Use one consistently defined scalar with known units. Only the chosen
  value and step enter the calculation. The selected value and threshold
  must be finite numbers and use the same units. Maxima use the signed
  values as stored. To inspect magnitudes, supply that observable directly.
- Blank lines and hash comments are skipped. Repeated `#! FIELDS` headers
  must be identical. Inconsistent row widths, non-increasing steps and
  invalid records stop analysis. Separate branches and walkers beforehand.
- Validate that the logs refer to the same integration stage and atom
  selection before comparing fields between analyses. Bias energy, a
  collective-variable derivative and atomic force have different meanings.

## Output conventions

`peak` and `sampled_peak` identify the earliest occurrence of each maximum.
Each point contains `step`, one-based `line` and `value`. The sampled grid
retains observed steps for which `(step - first_step) % stride == 0`.
This fixes the phase at the first recorded step. Different phases can give
different results. `rows` and `sampled_rows` count observed points on each
grid. `threshold_hits` and `sampled_threshold_hits` count individual records
at or above the threshold, including consecutive hits. `first_hit` is null
when no observation reaches the threshold.

`window` contains the full-grid peak and up to `before` preceding and `after`
following consecutive integration steps. The window stops at gaps and
file boundaries. `gaps` counts jumps larger than a single step, `missing_steps`
counts intervening unobserved steps, and `first_gap` locates the first jump.
Planned sparse output also produces gaps. The `source` entry records the
selected filename, byte count and SHA-256. A matching digest establishes file
identity only. A gap or a low sampled maximum cannot establish that no spike
occurred between observations.

## Python API

```python
from mdoctor.events import analyze_events, capture_events

report = analyze_events("trace.jsonl", field="max_force", threshold=4, stride=3)
records = ({"step": i, "energy": e} for i, e in enumerate([1.0, 5.0, 2.0]))
summary = capture_events(records, field="energy", threshold=3, before=1, after=1)
```

Both functions consume the observations once and return a dictionary.
`capture_events` accepts an iterable of mappings from any producer. Its
`line` numbers indicate one-based record positions, and it omits file
provenance. Keep a producer-side record of units and source identity.
The default step stride is 1 and the context defaults to four steps before
and two after. A rolling buffer bounds retained context independently of
trace length. The two context lengths must total at most 4096.
