# One-check decision studies

Use a separate curator, a fixed set of records and an explicit rubric.
The package contains a small public **training example**. Keep private studies
outside the repository and freeze their SHA-256 before exporting questions.
Do not select cases, adjust rules or change the rubric after seeing answers.

## Try a study

```sh
study=src/mdoctor/example/study.json
mdoctor trial "$study"
mdoctor trial "$study" --export --format json > packet.json
mdoctor trial "$study" --reverse --export --format json > reversed.json
mdoctor trial "$study" --masked --collapse --export --format json > control.json
```

Create a study JSON object with integer `version` 1 and a `cases` list (1–500).
Each case must supply the following fields, matching the [worked example](../src/mdoctor/example/study.json).

| Field | Meaning |
|---|---|
| `id` | Unique short identifier with letters, digits, underscores or hyphens |
| `family` | Group dependent questions from one system, branch or bias history |
| `goal` | One nonempty printable question |
| `report` | Local evidence accepted by `advise`, including schema version |
| `expected` | One admissible action name or JSON null for required abstention |
| `rationale` | Independent justification held back from the policy |

Use new opaque IDs and hold out complete families. A clean file criterion
can justify `finish_check` only for the corresponding limited question.
Include unresolved cases with no defensible choice. Do not force one answer
on ambiguous tasks. Resolve them with the curator before freezing the study.
A digest checks identity. It cannot prove that an evaluator was blinded.

## Exchange and controls

Share only the reviewed export with a decision maker. It omits the answer
key, full reports and family names. Filenames, values, IDs or information in
the questions can still be sensitive. Run each condition in a separate context.
Each answer is a zero-based index or null to abstain. A first-listed response
can be generated locally for a smoke test.

```sh
python - <<'PY' > response.json
import json
with open("packet.json") as f:
    p = json.load(f)
answers = {t["id"]: 0 for t in p["cases"]}
cost = dict(wall_seconds=None, tokens=None, review_seconds=None)
print(json.dumps(dict(packet_sha256=p["packet_sha256"], answers=answers, cost=cost)))
PY
mdoctor trial "$study" --responses response.json --format json
```

Use the same flags for export and scoring. The local validator checks IDs,
packet identity, answer ranges, types and declared costs. Unknown costs must
be null. Costs are self-reported for the complete packet, including model
wall seconds, total input plus output tokens and human review seconds.
The package does not contact a provider. Record the model, exact prompt and
any transformation from the displayed answers separately.

- `--reverse` reverses options within each question. Regenerate the responses.
- `--masked` hides the questions but retains IDs. Duplicate menus and their
  arrangement can leak the study design. Use this mode only to test leakage.
- `--masked --collapse` shows each distinct ordered action/value menu once,
  replaces IDs by menu hashes, and removes report digests and pointers. A
  single selection is mapped back to all matching cases. Report both the
  number of menus presented and the number of cases scored.
- The fixed `rules` use the evidence alone. The bilingual keyword `checklist`
  receives the question and choices when visible and uses fixed priority
  when masked. It abstains on unfamiliar phrasing or absent checks. This is
  a simple reference policy, without expert-level language understanding.
- `matches` includes correct abstentions. `unsupported_answers` counts a
  choice when abstention was required. `false_clearances` counts a scoped
  file finish outside the requested scope. Inspect `missed_ids`, the paired
  scores and each rationale. Family count is descriptive. Related questions
  and repeated presentations are not independent replications.

No score grants permission to change a run. Compare new systems, reviewer
agreement, confidence and end-to-end cost before choosing a default policy.
