# Serial dependence of recorded observables

Use `mdoctor dependence` when a plausible number of saved frames may hide
a slowly relaxing observable. Supply a single continuous, evenly saved table.
Use a companion field when a second measurement might expose slow behavior
missed by the primary scalar.

```sh
mdoctor dependence COLVAR --field distance --interval 0.5 --companion coordination --max-lag 128
```

Here 0.5 is the clock increment between saved rows in the table's own units.
It can differ from the integration time step. The lag limit is a number of
saved observations. The Python equivalent is
`mdoctor.dependence.analyze_dependence("COLVAR", field="distance", interval=0.5, companion="coordination", max_lag=128)`.

## A reproducible example

Run in an empty scratch directory with the package installed.

```sh
python - <<'PY' > example.dat
print("#! FIELDS time distance coordination")
for i in range(64):
    print(i / 2, (i // 4) % 2, int(i >= 32))
PY
mdoctor dependence example.dat --interval 0.5 --field distance --companion coordination --format json
```

The constructed distance repeats every eight records. The first two
tapered correlations are 33/64 and 2/64. The third is negative, giving a
truncated factor of 2.09375. The companion changes only once, has block
means `[0, 0, 1, 1]` and receives no estimate. The overall report status
is `review`. The periodic distance here is an arithmetic test, outside the
intended stationarity and decay assumptions of the estimator.

## Method and assumptions

For a stationary, regularly sampled scalar with predominantly positive,
decaying correlations, center the N recorded values to obtain d. For each
lag k, calculate the finite-sample tapered autocorrelation C. Let b be the
first lag with C at or below zero.

```text
C(k) = sum(d[i] d[i+k], i=0..N-1-k) / sum(d[i]^2, i=0..N-1)
g    = 1 + 2 sum(C(k), k=1..b-1)
effective_samples = N / g
```

The common denominator already includes the finite-record taper relative
to normalizing each covariance by N−k. Avoid applying this factor twice.
`lag1` is C(1), `cutoff_lag` is b, and `statistical_inefficiency` is g.
A nonpositive first lag gives g = 1. The method deliberately ignores
possible gains from negative correlations. For an independent comparison
on eligible records, the corresponding
[PyMBAR time series](https://pymbar.readthedocs.io/en/stable/timeseries.html)
call uses `statistical_inefficiency(x, fast=False, mintime=0, fft=False)`.
Only compare when the first nonpositive lag is observed within the local
bound. Numerical roundoff near zero can shift the cutoff.

An effective count concerns the mean of the selected recorded scalar.
Statistical inefficiency cannot certify equilibration or a rate. An early
noise crossing can hide a long weak tail. Avoid using this estimate alone
for oscillatory signals, wrapped angles, nonstationary trajectories or
time-dependent bias. The output does not reweight the data. Do not combine
it mechanically with Kish sizes from [weight diagnostics](weights.md).

## Input and limits

- Use a stable regular UTF-8 table with one `#! FIELDS time ...`, `# Step ...`
  or plain time/step header. The first column is the clock. Supply distinct
  non-clock columns by name. A second header, duplicate or decreasing time,
  gap or spacing error beyond relative tolerance 10⁻⁶ stops analysis. Select
  one continuous segment and split at restarts.
- The shared table reader checks every numeric value and supports up to
  4,096 columns. This diagnostic accepts 1–500,000 rows. The requested lag
  cap defaults to 128 and accepts integers from 1 to 4,096. The actual
  `lag_limit` is the minimum of that request, floor(N/4), and
  floor(16,000,000/N). This bounds pair products per observable. These
  software limits control the cost of the calculation.
- Each series returns up to four consecutive, similarly sized block means.
  A constant field, fewer than 32 observations or no observed nonpositive
  lag within the limit gives `withheld` with a reason and null g and
  effective count. Inspect longer observations, possible trapping and the
  selected lag limit. Avoid interpreting a constant series as independent
  draws.
- The companion uses the same time rows and is analyzed separately. It
  does not compute a cross-correlation or infer a hidden state from a
  single observable. The overall status is `estimated` only if each selected
  field has its own estimate. Even then, an unmeasured mode can remain slow.

## Optional hidden-mode stress test

Run `python tests/hidden_stress.py > hidden.json` from a checkout with
MDoctor importable. The standard-library script uses temporary files,
[the sampling reader](sampling.md) and
[the independent-run estimator](replicates.md).

A synthetic hidden binary state switches with fixed probability per row.
Each mode has equilibrium probability 1/2. The probability of observing
state A is 0.9 or 0.5 conditional on the hidden mode. The true marginal
probability is 0.7 and the equilibrium contrast is RT log(0.7/0.3).
Independent starts are compared with a counterexample where all six runs
inherit one randomly drawn initial mode. Random streams are paired across
scenarios. No molecular trajectories are generated.

Read `issued_under_correct_declaration` first. For shared starts the script
also intentionally supplies a false independence declaration. This stress
arm demonstrates how narrow intervals can fail when provenance is wrong.
`conditional_truth_coverage` considers only issued intervals.
`issued_and_covered_all_groups` includes all attempted groups in the
denominator. Withheld cases remain visible separately. The rank interval
targets the population median of finite-run estimates under independent,
identical sampling. Its theoretical coverage does not apply automatically
to the analytical equilibrium contrast used in this stress test.
