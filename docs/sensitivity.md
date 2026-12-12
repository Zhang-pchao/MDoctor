# Sensitivity checks with known answers

Run the [replay](../tests/sensitivity_replay.py) from the repository root
using a fresh destination.

```sh
PYTHONPATH=src python -S tests/sensitivity_replay.py > sensitivity.json
```

With MDoctor installed in a virtual environment, use
`python tests/sensitivity_replay.py` instead. Python callers may import
`replay()` with the tests directory on the module search path. It creates
tiny artificial tables in a temporary directory, checks precomputed
answers and returns a JSON-compatible dictionary. A mismatch raises an
exception. A pass confirms these arithmetic and decision paths only.

## Block support under a fixed bias

The same 64 rows alternate four observations of state A with four of B.
There are seven complete returns. State B has an added bias of 1 kJ/mol
relative to A. Each has 32 observations. With the fixed bias removed, the
mass ratio B/A is exp(1/RT) in these units, giving F(B) − F(A) = −1 kJ/mol.

Only `weights.blocks` changes. The four ordinary diagnostic blocks stay
fixed. Two, four or eight weight blocks give −1 kJ/mol in every block.
Sixteen blocks give only four records per block. Each block contains
one state, so the estimator withholds the result. Finer blocks can expose
limited support. Report the range examined instead of choosing only
a configuration that produced a number. See [weight screening](weights.md).

## Choice of companion

The primary square wave gives g = 1 + 2(33 + 2)/64 = 2.09375 under the
[finite-lag rule](dependence.md). The fast companion alternates every row
and gives g = 1. The slow companion changes once at row index 32.
Its four block means are 0, 0, 1, 1. The autocorrelation stays positive
through the lag limit of 16, so the second screen requests review. Changing
the companion leaves the primary statistic unchanged. These constructed
signals are arithmetic examples outside the intended stationary decay model.

## Periodic histograms

The three 360° windows have four samples each. The left sample at −215°
wraps to 145° in both ranges. Each variant changes a single setting from
the baseline. Neighbor order includes the closing right-to-left pair.

| Changed setting | Origin | Width | Threshold | Three overlaps | Components |
|---|---:|---:|---:|---|---:|
| Baseline | −180° | 60° | 0.25 | 0.25, 0.50, 0.25 | 1 |
| Origin | −150° | 60° | 0.25 | 0, 0.50, 0 | 2 |
| Width | −180° | 30° | 0.25 | 0, 0.50, 0 | 2 |
| Threshold | −180° | 60° | 0.50 | 0.25, 0.50, 0.25 | 2 |

The left window becomes isolated in each variant. Moving bin boundaries
changes shared mass. Raising the threshold leaves the histogram counts
intact while changing which links qualify. These [projected overlaps](overlap.md)
alone cannot establish PMF convergence or justify adding a window.
