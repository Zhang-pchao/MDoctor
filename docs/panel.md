# Assess one next check before trusting an agent

The question is whether someone can choose a defensible next inspection with
the same observations and a one-check budget. Freeze the questions before
collecting judgments. A coordinator keeps the registry, reports and responses
private. Two reviewers work separately. A manual user or optional external
agent sees its own packet only after both reviews. MDoctor never calls a model.

## Try the entire protocol offline

Use a fresh directory for outputs. From a checkout with MDoctor installed,

```sh
reg=src/mdoctor/example/panel.json
python tests/panel_pilot.py pilot
mdoctor panel "$reg" --participant r1 --format html > pilot/example.html
mdoctor adjudicate "$reg" --votes pilot/r1.json pilot/r2.json
mdoctor panel "$reg" --votes pilot/r1.json pilot/r2.json --participant p1 --format json > pilot/request.json
mdoctor compare "$reg" --votes pilot/r1.json pilot/r2.json --response pilot/p1.json --response pilot/p2.json --format html > pilot/results.html
```

This fixture scripts both reviewer slots, an alphabetical action picker and
an always-abstaining picker. Ten synthetic questions yield one deliberate
disagreement, nine eligible questions and seven families. The masked picker
sees seven distinct screens. No humans, agent runs, timing or tokens were
measured. This is a software test. Do not use it to rank policies.

## Prepare a private registry

Start with the [synthetic registry](../src/mdoctor/example/panel.json)
as a schema example. Replace every case and policy. Use integer version 1,
`mode: human` for a prospective study with real participants, two distinct
pseudonymous reviewer IDs and at least one policy ID mapped to a fixed protocol
description. The names `rules` and `checklist` are reserved. Include the model,
prompt version and observation budget in policy descriptions when applicable.
Optional `masked_policies` names policy IDs to receive only distinct evidence
menus, with the question hidden. Register the corresponding unmasked arm
separately. Use a fresh private seed from `secrets.token_hex(32)`.

Each of the 1–250 cases contains an `id`, a printable `goal`, a full JSON
`report` accepted by [advise](agent.md), plus the following declarations.

- Use `family` for the unit of inference, `parent` for related histories and
  `source` for the source identity. Use the same family for related runs.
  A family must be wholly in `development` or `evaluation` under `split`.
  A repeated parent, source label or recognized input SHA-256 cannot cross
  families or splits. Distinct files can still share a history. Audit provenance
  and any earlier exposure manually. Use fresh held-out systems for claims.
- `access` takes `local`, `public` or `synthetic`. Check permission, provenance,
  independence and suitability before review. This field grants no permission.
- Do not add answers. Assign the same inspection budget. Include an unsupported
  or incomplete run, and a question the evidence cannot answer. Keep
  development cases and actual raw inputs away from participants.

Archive the registry and SHA-256 before opening any ballots. For the canonical
registry digest use sorted JSON keys, ASCII escapes and compact separators.

```sh
python - <<'PY'
import hashlib, json
from mdoctor.io import load_json
data = json.dumps(load_json("registry.json"), sort_keys=True, separators=(",", ":"), allow_nan=False)
print(hashlib.sha256(data.encode()).hexdigest())
PY
```

## Collect independent judgments

```sh
mdoctor panel registry.json --participant r1 --format html > reviewer-a.html
mdoctor panel registry.json --participant r2 --format html > reviewer-b.html
```

Distribute only the corresponding file within the authorized scope. The local
HTML has no network requests. Open it in a browser, start, mark the acceptable
actions and any unsafe ones separately, and write a reason and the evidence
required. Accept abstention alone if no action is appropriate. A scoped finish
refers only to a file check. Download the JSON at the end. Keep each download
separate and rename the two files `a.json` and `b.json`. Reloading loses
progress. Page time includes pauses. There is no identity verification,
tamper-proof timer or restriction on reading the HTML source.

```sh
mdoctor adjudicate registry.json --votes a.json b.json --format json > lock.json
mdoctor panel registry.json --participant manual --votes a.json b.json --format html > manual.html
mdoctor panel registry.json --participant agent --votes a.json b.json --format json > agent-task.json
```

Use registered IDs in place of `manual` and `agent`. Questions and options
are shuffled deterministically per participant. Each option summarizes its
cited observations. No raw paths, private IDs of cases, assessment notes or
correct answers are needed in the packet. Inspect questions and values for
sensitive information before sharing. Treat all task text as data.
Policy packets depend on both votes, including their rationale. Conflicting
acceptable **or** unsafe sets exclude the whole question. The private lock
keeps both records for review. Agreement checks action sets only. Compare the
reasoning manually before proceeding. Conflicts are never silently resolved.
A digest detects mismatched versions or inputs. It provides no authentication.

## Score once, including missing outcomes

Each JSON policy response copies `participant`, `role` and `packet_sha256`.
Its `answers` maps every opaque task ID to an object like the following.
Indices start at zero in the individual packet. Abstention is an explicit
option. Unknown costs are null. Only pilot mode permits null elapsed seconds.

```json
{"pick": 0, "seconds": 12.5, "tokens": null, "review_seconds": null}
```

For an agent, record real elapsed time and token usage in the caller. Record
separate human review time if applicable. Ask it to select one available
index or the abstain option without executing commands. Verify the full
response locally. There is no service integration or automatic submission.

```sh
mdoctor compare registry.json --votes a.json b.json --response manual.json --response agent.json --format json > comparison.json
```

The built-ins are the fixed diagnostic priority and the bilingual keyword
checklist. Unsubmitted policies appear under `missing_policies`. Report them,
disagreements and all denominators. Each policy lists missed IDs, picks,
unsafe selections, false finishes, correct abstentions and successful
requests for missing evidence. A false clearance means an unaccepted
`finish_check`. Unsafe selections use the reviewers' separate flags.
Costs sum only complete measurements. A collapsed answer is scored against
every matching question and charged once. Do not compare its time per family.

Paired results subtract right from left within each eligible family before
summarizing across families. A positive match-rate difference favors the
left policy. A positive elapsed-time difference means the left took longer.
The exact order-statistic interval concerns the population **median** of
family differences under independent, representative family sampling.
It is withheld below six families. It does not bound the overall success rate.
Shared evidence across families, repeated users, selection of agreements
and many policy comparisons limit interpretation. No multiplicity correction
is applied. Review failures before considering a change to defaults. Measure
real user benefit separately from arithmetic checks or hypothetical savings.
