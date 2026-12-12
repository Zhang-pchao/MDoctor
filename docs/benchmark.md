# Evaluating next-check choices

The public M6 exercise tests a limited question. Given a symptom record and
a user goal, which admissible inspection should come first? One decision per
case is the entire budget. The rubric in `benchmark.py` is fixed separately
from the rule priority in `advice.py`. The exported cases contain the goal,
synthetic observations and admissible cited options, without the answer key.
The fixed rules see the report only. An external reader also sees the goal.

```sh
mdoctor benchmark
mdoctor benchmark --export --format json > cases.json
```

For each case, select one complete object from its `choices` or return JSON
`null` to abstain. Supply a single object with **all** case IDs, including
leading zeros. A first-listed baseline can be reproduced as follows.

```sh
python - <<'PY' > responses.json
import json
with open("cases.json") as file:
    questions = json.load(file)["cases"]
print(json.dumps({q["id"]: q["choices"][0] for q in questions}))
PY
mdoctor benchmark --responses responses.json --format json
```

Missing IDs, unknown IDs, duplicate keys in files and invalid citations fail
the evaluation. The output includes each selected action and its expected
action. `correct` counts matching actions across **all** cases, including
abstentions in the denominator. `attempted` counts non-null choices.
`false_clearances` counts scoped file finishes on other questions. Here
the menu already excludes most unsafe choices. A zero count has little
safety information. Inspect mismatches and refusal rates together.

The packaged 12 questions are public software fixtures. The first-listed
policy matches six, and the fixed rules match nine. A user question can
favor branch identity over a separate engine anomaly, for example. These
numbers reflect a small, deliberately constructed task and a particular
rubric. No hidden holdout, external expert agreement, model latency, token
cost, GPU saving, correct root cause or deployment benefit is measured.
For a fairer comparison, record the exact provider, model, prompt, order,
evidence budget, refusals and cost. Use unseen systems, independent reviewers,
question-aware baselines, counterbalanced choice order and a separate rubric.
