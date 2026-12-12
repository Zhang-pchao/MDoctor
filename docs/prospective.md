# Compare raw-file diagnosis with and without MDoctor

Use this optional offline workflow to ask whether adding MDoctor to the
same general agent shortens the time to an acceptable next inspection.
All three arms start with the same question, raw file and action vocabulary.
A manual arm gives context. The [timed panel](usability.md) separately
measures choices from already prepared evidence menus.

## Exercise the protocol

From a checkout with the package installed, use a new directory.

```sh
python tests/prospective_pilot.py prospective-pilot
cd prospective-pilot
mdoctor prospective plan.json
mdoctor prospective plan.json --results votes.json
mdoctor prospective plan.json --results results.json --format html > comparison.html
```

The [pilot generator](../tests/prospective_pilot.py) creates seven tiny
synthetic data files, a plan, two scripted ballots, artificial attempts
and the three reports. Inspect the JSON files for a complete template.
Python callers can pass decoded objects to
`mdoctor.prospective.prospective(plan, results=None)`.
The commands only validate, bind and score supplied data. The coordinator
handles task distribution, permissions, timing and independent review.

## Freeze the design

1. Use a new version 1 plan. Keep `mode` as `pilot` and
   `permissions_confirmed` false for software tests. Use `human` and true
   only after obtaining permissions for participants, data and all tools.
   Keep identities pseudonymous and keep ballots and logs private.
2. Declare two independent `reviewers`. Specify the exact model revision,
   the SHA-256 of the common prompt template, the SHA-256 of the inference
   settings and the SHA-256 of the MDoctor artifact. Use 64 lowercase hex
   digits for each digest. Archive the actual bytes, including full model
   parameters, clock rules and tool specifications. List exact allowed
   tools in `shared_tools` with versions. All arms receive those tools.
   The manual arm has no AI. The agent arm adds the model. The assisted
   arm adds the same model and MDoctor. Keep prompt content, model settings
   and the agent token cap identical. Start with a fresh session each time.
3. Freeze 1–250 tasks. Each has an ID, question (`goal`), parent history,
   family, SHA-256 of the raw file or immutable input bundle and three
   assigned participant IDs (`manual`, `agent`, `assisted`). Randomize
   comparable participants across arms before registration. This version
   requires a separate person per slot, with no reviewer overlap. IDs use
   1–48 ASCII letters, digits, underscores or hyphens. Supply exact IDs
   in results. Case variants count as duplicates during enrollment.
4. List previously exposed families, parents and file hashes in `prior`,
   including development data. Cluster dependent tasks within a family.
   A parent cannot cross families, a digest cannot cross parents and the
   same question on the same bytes cannot be repeated. Renamed or edited
   data, session isolation and actual independence require external checks.
5. Prespecify a common elapsed deadline, positive integer token budget
   per agent attempt, minimum gain in seconds below the deadline and
   maximum added risk in [0, 1). Choose sample size beforehand. The only
   stopping rule is `all_assigned_once`. Every slot must be logged once,
   including timeouts and failures. No interim success stopping or retries.
6. Run the plan alone and archive the registration and plan **before**
   the first judgment. The registration binds the plan, action vocabulary
   and scoring version. Any material change needs a fresh registration.
   A hash cannot establish when registration occurred or verify declarations.

## Lock review, then collect attempts

Give reviewers the question, identical raw evidence and the fixed action
descriptions in [ACTIONS](../src/mdoctor/advice.py), plus `abstain`.
Keep their assessments separate until both are complete. Use the
`registration_sha256` in a votes file with `attempts` and `lock_sha256`
set to null. Key `votes` by reviewer and then by task ID. For each task
record a rationale (`reason`) and disjoint action lists `accept` and
`unsafe`. At least one acceptable action is required. An acceptable
abstention must stand alone. Abstention cannot be marked unsafe.

Run with the votes file to obtain `lock_sha256` before starting the arms.
Any disagreement about acceptable or unsafe actions marks the task disputed.
Keep these tasks in all arms. Give participants only their assigned inputs,
question, action vocabulary and tools. Hide votes and other attempts.

For scoring, copy the votes document with its unchanged votes, insert the
lock digest and supply `attempts` keyed by arm and then task ID. Each entry
records the assigned `participant`, action `pick`, actual elapsed `seconds`
including all processing and review, the included `review_seconds` and
measured integer `tokens` (zero for manual). Measure from first access to
final answer using the registered clock. Use `timeout` at exactly the
deadline for a confirmed timeout without an answer, `error` for an observed
execution failure or `abstain` for a deliberate refusal. Preserve late or
over-budget choices. Missing records invalidate scoring. Verify input hashes,
allowed tools and sessions independently before interpreting the results.

## Read the comparison

Each arm retains every assigned task in the denominator. An accepted
on-time action within budget costs its elapsed time. Every other outcome,
including a dispute, costs the deadline. Disputed choices remain unresolved.
Timeout and error flags take precedence in the outcome classification.
Safety, abstention, late and excess-token counts can overlap outcomes.
Either reviewer's unsafe designation counts. A `finish_check` without
both reviewers' acceptance counts as false clearance, even on a late answer.

The [paired time and safety rules](usability.md#read-time-safety-and-uncertainty-together)
apply to the prespecified agent minus assisted contrast. Compute paired
penalized time differences within each family, then weight families equally.
The median interval is withheld below six families. Count a new harm once
per family if any assisted response is unsafe or falsely clears a task on
which the agent had neither flag. Human `criteria_met` requires the lower
median interval endpoint to reach the minimum gain and the one-sided 97.5%
upper bound on added harm to stay within the risk cap. Independent,
representative families are essential. Neither a successful study nor a pilot
changes defaults or establishes physical correctness.

The synthetic exercise retains one disputed case out of seven across six
families. It includes a manual timeout, an agent error, an assisted abstention,
a token overrun and a late unsafe answer on the dispute. The artificial
family gains are 7.5, 55, −40, −40, 15 and 15 s, giving a median of
11.25 s and an interval of [−40, 55] s. One family has new harm, with
upper bound 0.6412. These are arithmetic checks. No human or agent advantage
has been measured.
