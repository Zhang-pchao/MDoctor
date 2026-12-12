# GROMACS XVG time series

Use `mdoctor xvg` for one scalar recorded against time. The reader keeps the
original numbers and source lines. Check the inferred labels, units and saved
interval before defining states in [sampling analysis](sampling.md).

## Example

Run this synthetic check in a scratch directory with MDoctor installed.

```sh
cat > distance.xvg <<'EOF'
# Synthetic distance trace
@ xaxis label "Time (ps)"
@ yaxis label "Distance (nm)"
@TYPE xy
@ s0 legend "separation"
0.0 0.2
0.5 0.6
1.0 0.2
1.5 0.6
2.0 0.2
EOF
mdoctor xvg distance.xvg
mdoctor xvg distance.xvg --format json
cat > distance.json <<'EOF'
{
  "version": 1,
  "coordinate": "separation",
  "time_unit": "ps",
  "interval": 0.5,
  "states": {"A": [0, 0.3], "B": [0.5, 1]},
  "observable": "support"
}
EOF
mdoctor sample distance.json distance.xvg
```

The five rows span 0–2 ps. Separation ranges from 0.2 to 0.6 nm with an
arithmetic mean of 0.36 nm. The example yields three A observations, two B
observations and two round trips. State bounds are in the value unit. Copy
`coordinate` and `time_unit` exactly from the XVG summary and keep `time_scale`
at 1. The sampling interval is the intended time between saved rows.

## Reading the summary

- `rows`, `first_time`, `last_time`, `min_value`, `max_value` and `mean_value`
  describe all saved rows. The mean gives each row equal weight even with gaps.
- `interval` is the lower median of adjacent time differences. For two
  intervals of 1 and 3 ps, the reference is 1 ps. `irregular_intervals` counts
  deviations outside relative tolerance 10⁻⁶. `first_irregular_line` is the
  one-based line of the later sample in the first such pair.
- Two observations provide one interval, so `regular` is null and `status`
  is `inconclusive`. Longer traces yield `review` for any irregular interval
  and `no_issues_detected` otherwise. Consistently missing every other frame
  can still produce a regular grid. Verify the expected stride independently.
- The file digest covers the entire input, including comments. For Python
  callers, `mdoctor.xvg.analyze_xvg(path)` returns the summary.
  `mdoctor.xvg.read_xvg(path)` returns `(summary, rows)` with rows of
  `(line_number, time, value)` in file order.

## Supported export

Use a stable, regular UTF-8 file with a header and 2–500,000 strictly
time-ordered rows of two finite decimal or scientific-notation numbers.
Keep absolute time below 10⁹⁹ and absolute value below 10¹⁰⁰. Each line
must fit in 1 MiB. Blank lines and full-line `#` comments are ignored.
Place all `@` directives before the data.

- Use a quoted `xaxis label` of `Time (ps)` or equivalent with a supported
  unit. Time units are fs, ps, ns, us, ms and s. Microsecond symbols µs and
  μs normalize to us.
- Include a name and one unambiguous value unit across `yaxis label` and
  `s0 legend`. Use parentheses or square brackets for trailing units. A
  legend takes precedence for the coordinate name. For a single energy
  component, `@ yaxis label "(kJ/mol)"` and `@ s0 legend "Potential"`
  produce `Potential` in kJ/mol. Older `@ legend string 0` is supported.
- Accepted value units include the time units and `nm`, `pm`, `Å`, `nm^2`,
  `nm^3`, `nm/ps`, `nm/ps^2`, `K`, `bar`, `Pa`, `kJ/mol`, `kcal/mol`, `eV`,
  `kJ/mol/nm`, `pN`, `kg/m^3`, `g/cm^3`, `degrees`, `deg`, `rad`, `1` and
  `dimensionless`. Common superscript spellings of kJ mol⁻¹ normalize to
  `kJ/mol`. Unit normalization does not rescale any observations.
- Optional `@TYPE xy` and `@TYPE nxy` still require two columns. Title,
  subtitle, view and legend display settings are ignored. Unsupported
  directives, extra or conflicting labels, missing units, additional series,
  dataset separators (`&`), repeated or decreasing clocks and extra columns
  stop the analysis. Export a single named observable from one history first.

The reader cannot establish equilibration, bias history, free-energy
convergence or the fidelity of an underlying trajectory.
