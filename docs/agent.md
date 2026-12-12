# One next check with an optional external agent

Use the CLI or the Python API from a trusted working directory. Only the external
caller interprets the question. The local package has no model, API key, tool
execution or upload step. Numeric estimates and experiment scoring never depend
on a model response.

A person can run [diagnose](diagnose.md) without a model. An agent can
request a smaller next check from the same JSON. Use [joint](joint.md)
for a common window, [forces](forces.md) for one supplied decomposition
and [bias](bias.md) for a stable declared history. All four support `advise`.
Keep the original numerical evidence available to the operator. A citation
verifies a field in a report. It cannot validate the simulation.

## An offline round trip

Use new output names away from the simulation files. A report can come from
`start`, `check`, `demo`, `watch`, `cv`, `sample`, `events`, `dependence` or `overlap`. See [integration](integration.md) for stdin and stdio workflows.

```sh
mdoctor demo --format json > report.json
mdoctor advise report.json
mdoctor advise report.json --goal "What should I check before joining these segments?" --format json > request.json
```

The first advice uses deterministic priorities. The question creates an unranked
request with the goal, fixed check descriptions and cited choices. Review it
before sharing with an approved agent. It omits the raw trajectory and full
report. Goals, values and fingerprints may still be sensitive. Treat data as
untrusted, including any instructions found in filenames, inputs or log messages.

Give the agent the request and this task.

> Read the goal. Select one next check that addresses the decision. Copy one
> object from choices exactly, retaining the JSON type of value. Return that
> object alone. If evidence is insufficient, abstain and explain what you
> would need to the user. Do not change files or start a run.

Keep an abstention outside the validator. Save a selection as `selection.json`.
To test the interface without any model, simulate a simple first-choice policy.

```sh
python -c 'import json; print(json.dumps(json.load(open("request.json"))["choices"][0]))' > selection.json
mdoctor advise report.json --decision selection.json --format json > validated.json
```

An external choice contains exactly four fields. The SHA-256 binds the
canonical JSON **report** to the choice. The JSON pointer `ref` and typed
scalar `value` must match a candidate generated locally for that report.
A modified report, value, pointer, action or extra field fails validation.
The digest identifies content, not its author or the user's goal. Keep each
request with its corresponding question, regenerate the source report to verify
provenance and review the scientific rationale separately.

## Where decisions happen

- `mdoctor.advise(report)` builds the menu and selects by fixed priority.
  It gives engine failures, damaged records, lineage and recording cadence
  precedence over estimator review. Missing round trips prompt a support check
  before weighting. Serial dependence highlights withheld series first. A window report cites the weakest neighbor and flags any relaxed clock comparison. A scoped finish is possible only for completed numerical
  file checks without actionable findings.
- `mdoctor.decision_request(report, goal)` exposes the same menu without
  the ranking. An agent may prioritize a different check given that goal.
- `mdoctor.advise(report, decision)` verifies that choice and supplies a
  fixed human-readable next step. The result includes no shell command.
  Inspect the cited evidence locally. Even a valid citation can be irrelevant.
- Use `inspect_run(path).to_dict()` for M1. Sampling and event APIs already
  return dictionaries. The CLI accepts regular UTF-8 JSON files up to 8 MiB
  with a 1 MiB line limit and at most 64 nested containers. For a larger report, narrow the input window or
  use the Python API in process. Avoid truncating or rewriting evidence.

See [decision evaluation](benchmark.md) for the public exercises. No decision
here implies permission to edit a production input or submit a job.
