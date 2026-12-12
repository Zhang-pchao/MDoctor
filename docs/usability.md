# Did the user reach an acceptable next check sooner?

Use this optional analysis for a timed [panel](panel.md). A user, an agent
and a user with agent assistance can work on the same question and evidence
menu. The endpoint covers choosing one next inspection. Measuring end-to-end
diagnosis from raw files needs a separate study with the same starting
artifacts, observation budget and stopping rule in each arm.

## Test the protocol without people or a model

Run in a checkout with MDoctor installed and a new output directory.

```sh
python tests/usability_pilot.py usability-pilot
cd usability-pilot
mdoctor usability registry.json protocol.json --votes r1.json r2.json \
    --response first.json --response abstain.json --response alpha.json \
    --format json > result.json
```

The [pilot generator](../tests/usability_pilot.py) reuses the bundled
synthetic reviewer labels. Three scripts choose the first displayed option,
always abstain or pick the first non-abstention check alphabetically.
All elapsed values are artificial constants to test software paths.
Of ten evaluation questions one is disputed. The remaining nine span
seven declared families. One arm has an explicit timeout. Each arm
contains a late response. These scripts measure no user or model performance.

## Register an analysis before collecting votes

Start with a fresh private panel registry and distinct unmasked policy IDs.
For example, register `manual`, `agent` and `assisted` with fixed instructions,
models, prompts, tool access, token limits and review budgets defined in
their policy descriptions or an immutable protocol record identified by
hash. A third arm can be descriptive. Select **one** primary comparison
before collecting data. Masked, collapsed arms have different exposures.
Use `mdoctor compare` separately for those controls.

For a version 1 protocol, save a file like the following as `protocol.json`.
The numbers here are illustrative design choices.

```json
{
  "version": 1,
  "baseline": "manual",
  "candidate": "assisted",
  "deadline_seconds": 120,
  "min_gain_seconds": 10,
  "max_added_risk": 0.05
}
```

Use a positive minimum gain below the deadline and a risk fraction in
[0, 1). Predeclare inclusion criteria, the sample size, user assignment
and stopping rule. Use fresh held-out families and counterbalanced
participants. Avoid exposing the same participant to a case twice.
Record how each file, system and parent history was separated. Keep
development families separate. Get permission before involving people
or sharing any task, particularly with an external provider.

```sh
python - <<'PY'
import json
from mdoctor.io import load_json
from mdoctor.usability import bind_usability
bound = bind_usability(load_json("draft.json"), load_json("protocol.json"))
with open("registry.json", "x", encoding="utf-8") as out:
    json.dump(bound, out, indent=2, allow_nan=False)
PY
```

Binding returns a copy of the registry. Its private seed includes the
canonical protocol SHA-256 and a digest of the original random seed.
Archive the bound registry, protocol and version together. Use this exact
registry for **all** ballots. A changed protocol, policy version or set of
assessments invalidates the corresponding packets. Digest checks detect
inconsistency. The coordinator must establish when registration happened
and verify participant identity and independence separately.

Follow [the panel instructions](panel.md) to collect the two independent
votes, inspect disagreements and issue a separate packet to each policy.
Consensus covers both acceptable and unsafe sets. Human mode requires
real measurements. The HTML form records elapsed page time, including
pauses. It does not enforce a deadline. A timed study needs an independent
clock or controller using the registered deadline.

## Record elapsed time and missing decisions

The existing response envelope and zero-based option indices apply.
For each task record `seconds` from first presentation through the final
choice, including model calls, tool execution and human verification.
Record `review_seconds` as the included human review portion when known.
Use null for unavailable review or token measurements. An explicit
abstention uses its actual option index and can be correct.

For a confirmed timeout with no answer, a timed policy response alone
accepts the following extension. The elapsed value must equal the
registered deadline. Do not convert a missing record to a timeout.

```json
{"pick": null, "seconds": 120, "tokens": null, "review_seconds": null}
```

Preserve any actual late pick and its elapsed time instead. Record
each question exactly once. Omitted or duplicate tasks invalidate a
response. If a whole unmasked arm is unavailable, omit that file. The
report lists missing arms and withholds the paired result. Only pilot
data may use null elapsed time for an actual pick.

```sh
mdoctor usability registry.json protocol.json --votes a.json b.json \
    --response manual.json --response agent.json --response assisted.json \
    --format html > timed.html
```

Python callers can use
`mdoctor.usability.evaluate_usability(registry, votes, responses, protocol)`.

## Read time, safety and uncertainty together

- Each accepted on-time choice costs its actual elapsed time. An unaccepted
  choice, timeout, late choice or missing pilot time costs the full deadline.
  These are mutually exclusive outcome categories. Abstention and safety
  flags overlap them. Actual costs remain separate. A missing cost makes
  its corresponding aggregate null.
- `summary` gives the mean penalized time across eligible questions, counts,
  per-case outcomes and time to identify missing evidence when requested
  correctly. Inspect the full denominator, conflicts, unsafe choices and
  false finishes even if the candidate looks fast.
- `gain_seconds` subtracts candidate penalized time from baseline time on each
  case, averages within family, then weights families equally. Positive gains
  favor the candidate. The exact order-statistic interval targets the median
  family gain and is withheld below six families.
- A harm is a reviewer-flagged unsafe choice or an unaccepted `finish_check`.
  Count a family once if **any** candidate harm occurred on a question
  where the baseline made no harm. Count even late picks. Improvements
  elsewhere do not offset that event. `added_risk_upper` is a one-sided
  97.5% Clopper–Pearson upper bound on its family-level probability.
  With zero events in n independent families the bound is
  `1 - 0.025**(1/n)`. For example, at least 72 families with no such event
  are needed to get below 5%. This calculation does not determine the
  sample size required for the time endpoint.
- In human mode `criteria_met` requires the lower endpoint of the two-sided
  at-least-95% median interval to reach the minimum gain and the upper risk
  bound to stay within the registered limit. The two relevant one-sided
  error budgets are at most 2.5% each under independent, representative
  family sampling for the prespecified comparison. Other comparisons are
  descriptive. Small panels, nonrepresentative cases, correlated participants
  and exclusion of disagreements constrain interpretation. Repeated-user
  effects require separate analysis.
- `review` means the bounds did not establish both criteria. `pilot`
  indicates an exercise. `incomplete` takes precedence if an arm is absent.
  No status changes software defaults or certifies scientific correctness.
