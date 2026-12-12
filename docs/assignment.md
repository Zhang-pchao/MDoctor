# Prepare a raw-file assignment

Use `mdoctor assignment PLAN PARTICIPANT TABLE` on the **coordinator's machine**
to prepare a limited packet from a [prospective registration](prospective.md).
It verifies one stable UTF-8 table and writes to standard output. No model,
upload, recruitment or automatic distribution is involved.

## Try a numerical rehearsal

From the checkout with the package installed, choose a new directory.

```sh
python tests/diagnostic_study.py rehearsal
cd rehearsal
mdoctor assignment plan.json r1 table1.dat
mdoctor assignment plan.json p11 table1.dat
mdoctor assignment plan.json p12 table1.dat --format json
mdoctor assignment plan.json p13 table1.dat --format html > preview.html
```

The [script](../tests/diagnostic_study.py) creates three small synthetic
tables, a pilot plan and registration, fifteen packet examples and a
`comparison.json`. Do not distribute this directory. It includes the task
map and known answers. These public examples are exposed practice material
and must be excluded from future held-out studies.

Two deterministic programs answer the same numerical questions on the
same bytes. One compresses integer state sequences with run grouping,
checks residence and enumerates all pairs of labeled observations.
The other uses [the CV reader](cv.md). Both count saved returns at dwell
0 and 1 ps, compare both stride-2 phases with dense slices between those
same time endpoints at dwell 0, and compute directional empirical rank.
The rank counts ties as half and excludes unassigned label 2.

| Table | Returns, 0 then 1 ps | Even phase, dense → sparse | Odd phase, dense → sparse | Rank |
|---|---|---|---|---|
| 1 | 1 → 0 | 1 → 0 | 1 → 1 | 1 |
| 2 | 2 → 0 | 2 → 2 | 1 → 0 | 1 |
| 3 | 2 → 2 | 2 → 2 | 2 → 2 | Withheld |

In table 1 the B visit at 3 ps occupies a single record. In table 2 every
odd observation lies outside both states. The phase comparison keeps the
dense intervals 0–8 ps and 1–9 ps separate. Table 3 has no label 1 despite
repeated returns. These checks establish agreement on constructed examples
only. The rehearsal binds the CV module source, a question prefix and a
no-inference marker. No person or model made judgments. There are no votes,
attempts, measured times or estimates of benefit.

## Prepare a fresh study privately

1. Follow [registration and permission requirements](prospective.md).
   Use a fresh plan with the actual model, template, settings, software
   artifact, participant allocation and budgets. Remove identifying clues
   from questions, tool names, file content and metadata **before** freezing.
   Retain the exact registration and version. Choose unique pseudonyms.
2. For each reviewer and table, generate a packet with the reviewer's ID.
   It contains all registered questions for that table digest, in plan
   order, plus the action vocabulary and review instructions. No policy
   settings or other reviewers' judgments appear. Keep the reviewer
   responses separate. Enter their answers under the corresponding task
   IDs in the private vote file. Obtain the reviewer lock before giving
   participants access to inputs.
3. For each assigned participant, run the same command with the participant's
   exact ID. Compare `registration_sha256` to the archived registration.
   Keep the mapping to the private task ID and record `packet_sha256`.
   The packet includes only that question, allowed settings, common
   choices, instructions and hashes. It omits private IDs, paths, thresholds,
   other questions, votes and assignments. The general and assisted
   settings share the registered model, prompt and token budget. Only the
   assisted recipient gets the extra MDoctor artifact digest.
4. Review the packet and send only the approved packet, neutrally named
   matching table and that recipient's authorized materials via the
   study's approved channel. Keep the plan, vote lock and all other packets
   private. Compare the received file's raw SHA-256 independently before
   starting. Identical text with different line endings fails verification.
   The coordinator must enforce clock, session and tool restrictions and
   log each attempt under the correct slot. Retain every dispute.
5. Use [prospective scoring](prospective.md#read-the-comparison) after
   completing the preregistered observations. Human feasibility and model
   benefit remain pending until those data exist.

The program checks full input bytes with the standard strict text reader.
Symlinks, binary or overlong records, unstable reads and mismatched digests
fail. Binary bundles need separate preparation. The command does not check
the actual prompt, model, artifact or permissions. Digest binding detects
changes when compared to an archived record. It cannot authenticate a
recipient or provide access control. The coordinator must withhold private
materials and check that assignment text itself reveals no identifying
information. The packet format and visible tool access can reveal the
software in use. Participant masking covers other assignments and answers.
