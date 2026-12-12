# Independent runs and the two-state free energy difference

Use `replicates` to assess variation across independent starts. Its target
is the population median of the estimates obtained by repeatedly running
the same finite simulation and analysis protocol. A narrow interval for
this quantity can coexist with a large common bias in every run.

## Workflow

Prepare one [sampling objective](sampling.md) with `observable: delta_f`,
an explicit `target_ensemble`, two fixed state definitions, one supported
[weight provider](weights.md) and a distinct `run` ID per input. Keep each
selected production window continuous and of equal length. Put the tables
in the same order as `sources` in the objective. For instance, six prepared
input tables might be called `run1.dat` through `run6.dat`.

```sh
mdoctor sample objective.json run1.dat run2.dat run3.dat run4.dat run5.dat run6.dat --format json > sampling.json
mdoctor replicates sampling.json
mdoctor replicates sampling.json --independent --format json
```

The first replicate check deliberately withholds the aggregate until the
user supplies `--independent`. Use that flag only after verifying all of
the following.

- The starts are independent draws from the same preparation protocol.
  Each file represents one complete run. No two runs inherit a correlated
  parent trajectory, adaptive bias history or random stream.
- The physical target, units, state definitions, environment, estimator,
  production selection and observation protocol are matched. Reported
  estimates can reasonably be treated as independent and identically
  distributed. Do not mix systems or treat stratified starting conditions
  as exchangeable without specific justification.
- All planned runs are present. Selecting only successful trajectories or
  dropping estimates that were withheld introduces selection bias.

Reuse of the same clock origin across independent runs is allowed. Two
separate files from one run cannot serve as replicates. Overlaps, duplicate
file hashes, walker or branch declarations, shared bias, discontinuities,
unequal sample counts and missing local estimates prevent an aggregate.
A terminal exit from a selected time window is harmless. No rows,
statistical weights or block counts are pooled across runs.

Keep the original sampling JSON. The `estimates_kj_mol` array follows its
source order. Each null means a local estimate was unavailable. The
`report_sha256` field identifies the input report after canonical JSON
serialization using sorted keys, compact separators and default ASCII
escaping. Some internal inconsistencies are rejected. MDoctor cannot
authenticate the report, independently verify its provenance, or detect
an undisclosed common ancestor. Run the analysis on trusted inputs.

## Optional stress test

From a checkout with MDoctor available, run
`python tests/markov_stress.py > stress.json` using a new output path.
The seeded reference compares two stationary Markov processes, 100 groups
of six starts each, through the file reader and the full estimator.
It checks direct count ratios and reports withholding separately from
conditional coverage of the analytical free energy. The 95% rank interval
targets the population median of finite-run estimates. It need not have
that same coverage for a physical free energy.

## Interpret the result

| Status | Meaning |
|---|---|
| `withheld` | The independence declaration is missing, a source is ineligible, or fewer than two runs were supplied. Check `reasons`. |
| `descriptive` | Two to five eligible runs give a sample median only. Neither extra frames nor within-run blocks increase the run count. |
| `summarized` | At least six eligible runs give a sample median and a bounded, two-sided interval with nominal coverage of at least 95% under the stated assumptions. |

One estimate of `F_B − F_A` in kJ/mol enters per run. The interval uses
the same [binomial rank rule](experiment.md) as the paired-experiment
analysis. Six runs give the minimum and maximum estimates as endpoints.
Nine runs discard one extreme at each end. The coverage field gives the
binomial lower bound under the model. Ties can make the interval conservative.

For sample median `m` and interval `[L, U]`, `radius_kj_mol` is the greater
of `m − L` and `U − m`. This accounts for asymmetric endpoints. If the
objective specifies `uncertainty_goal_kj_mol`, `within_goal` checks whether
the radius is at most that value. Without an interval or a goal it remains
null. A true result only describes the observed statistical width under
these assumptions. It cannot establish thermodynamic accuracy or convergence.

## Reproduce the known-answer controls

```sh
mdoctor calibrate --format json
```

The controls use deterministic arrays at 300 K, with four equal blocks.
They run without an MD engine, training data or a model API.

| Control | Analytical reference |
|---|---|
| Frequent returns, long A-first residence, long B-first residence | Each contains 384 A and 128 B observations. All yield `RT log(3)`, about 2.74031 kJ/mol. The first has 255 switches. The other two have seven and lag-one correlation above 0.95. |
| One-way passage | All 384 A observations precede all 128 B observations. Despite identical total populations, the estimator must withhold. |
| Known bias ratio | Repeated A-B-A-B observations with weights 1, 1, 1 and 3 give `−RT log(2)`, about −1.72894 kJ/mol. |
| Six-run sign coverage | Among all 64 equiprobable six-sign sequences, the six-run interval includes zero in 62. The two exceptions have only one sign. |

The tests compare numerical results with analytical values, deliberately
contrasting identical occupancies with different temporal dependence.
These controls validate arithmetic and specific refusal conditions.
They do not calibrate the sampling quality of a real simulation.

Python callers can import `summarize_replicates` and `calibration` from
`mdoctor.replicates`. Pass the returned dictionary from `analyze_sampling`
directly to `summarize_replicates(report, independent=True)` only after
checking the conditions above.
