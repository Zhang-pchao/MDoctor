# Two-state weight diagnostics

Use descriptive counts first. Request weighting only after establishing the
target distribution, thermodynamic state, production window and identity of
the bias history. The result is a screened estimate of the difference between
the integrated probabilities of two **declared states**. A pointwise minimum
on a free-energy curve answers a different question.

## Configuring the estimator

An unbiased equilibrium trace sampled at a fixed interval can use this object.

```json
{
  "method": "unbiased",
  "temperature_K": 300,
  "target_restraints": "none",
  "terms_complete": true,
  "transient_excluded": true,
  "blocks": 4
}
```

For a single quasi-static PLUMED OPES_METAD term, the following example
retains any static restraining potentials in the target ensemble.

```json
{
  "method": "OPES_METAD",
  "temperature_K": 300,
  "target_restraints": "retained",
  "terms_complete": true,
  "transient_excluded": true,
  "quasi_static": true,
  "bias_column": "sampling.bias",
  "bias_sign": "added",
  "energy_unit": "kJ/mol",
  "blocks": 4
}
```

- Set `target_restraints` to `none` only if no restraints were present.
  Set it to `retained` when sampling and target share the same fixed restraints.
  Removing walls or combining arbitrary additional biases is unsupported.
  Extra printed `.bias` fields block estimation even for a retained target.
  A file alone cannot identify whether these terms are fixed restraints.
- `terms_complete` attests that the named term accounts for the entire
  sampling-to-target energy difference, or that this difference vanishes
  for unbiased data. Verify against the actual generating input and log.
- `transient_excluded` confirms that the selected rows already exclude
  transients. The estimator never guesses a cutoff or discards a prefix.
- `quasi_static` requires independent justification of a quasi-static bias
  over the window. A matching label or a plateau in a printed scalar alone
  cannot verify that. Check the generating action and the bias history.
- Every selected row must contain a finite value for the declared OPES
  column, including rows outside the two states. Supply energy in `kJ/mol`,
  `kcal/mol` or `eV`. The conversion factors to kJ/mol are 1, 4.184 and
  96.48533212331002. The observation column may differ from the biased CV.
- METAD, OPES_METAD_EXPLORE, `rct` offsets and additional weighting terms
  are unsupported. The [PLUMED OPES_METAD manual](https://www.plumed.org/doc-v2.10/user-doc/html/_o_p_e_s__m_e_t_a_d.html)
  explains quasi-static reweighting and the diagnostic role of `rct`.

These declarations are assertions by the caller. The estimator alone cannot
verify the method that generated a numeric column. Do not supply positive
assertions when the corresponding evidence is missing.

## Calculation and tests

With sampling potential `U_target + V`, each row has weight `exp(V / RT)`.
Unbiased rows have weight one. Use `R = 0.00831446261815324 kJ/(mol K)`.
For each state, sum its frame weights. `other` rows remain in the ordered
time series and block boundaries but drop out of the A-to-B ratio. Conditions
on dwell time describe visits and never redefine the occupancy measure.

```text
F_B - F_A = RT log(sum_A(w) / sum_B(w))
Kish effective sample size in s = sum_s(w)^2 / sum_s(w^2)
Largest weight share in s = max_s(w) / sum_s(w)
```

The implementation subtracts each state's maximum bias before exponentiation
and adds the difference of these energy offsets back to the log ratio. This
handles huge common offsets without exponentiating them. For A weights
`[1,1,1,1]` and B weights `[1,3,1,3]`, the difference is `-RT log(2)`,
B's Kish size is `64/20` and its largest share is `3/8`. The hand calculation
and unit conversions are checked in `tests/test_statistics.py`.

## Reading the result

The numerical API `mdoctor.statistics.assess_weights(config, series)` expects a
list of contiguous stretches. Each stretch is an ordered list of `(state, row)`
pairs with labels `A`, `B` or `other` and a numeric row dictionary. Call once
per eligible history. The caller must check regular cadence, dwell-qualified
returns and matching source provenance. The estimator declines to pool gaps,
independent runs or shared-bias walkers.

The following are conservative software checks, **not universal physical
thresholds**. The returned top-level `delta_f_kj_mol` remains null with
`status` set to `withheld` when any check fails.

1. One nonempty continuous stretch and valid declarations are required.
2. Both A-to-B and B-to-A switches must appear. Raw switches skip intervening
   `other` rows within a stretch. These counts do not establish independent
   transitions or unbiased kinetics.
3. A single row carrying more than half of either state's total weight
   triggers review. `kish_ess` measures weight concentration within that state.
4. Split the time-ordered N rows into K contiguous index blocks with boundaries
   `floor(i N / K)`. `blocks` defaults to 4 and accepts integers 2–64. Reported
   `start` is zero-based and `stop` exclusive in the selected rows. Every
   block must visit A and B. A block lacking support reports null.
5. If the range of block differences exceeds RT, the inferred B-to-A odds
   change by more than a factor of e between the extreme blocks. This flags
   sensitivity to the chosen time interval. Individual block values are
   diagnostics only, including when the overall estimate is withheld.

`time_dependence.indicator_lag1` reports the Pearson correlation of adjacent
unweighted 0/1 state indicators, with null for undefined variance. No adjacent
pair or switch spans a gap. Serial correlation and concentration are separate.
Lag one alone cannot measure long-term memory. The block range is neither a
standard error nor a confidence interval. Assess longer lags, alternate block
sizes, independently initialized repeats and alternate coordinates before
drawing scientific conclusions. Even `estimated` cannot guarantee equilibrium,
a target precision, an unbiased rate or a mechanism.
