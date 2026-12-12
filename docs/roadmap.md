# MDoctor milestones

**User decision.** Which inexpensive observation could change the interpretation of
an existing MD run? Inspect file quality, sampling and event evidence together.
The package has no model dependency, scheduler or production write action.

## Implemented workflows

| Milestone | User question | Runnable workflow | Boundary |
|---|---|---|---|
| M1 | Are files internally consistent? | [File checks](checks.md) | Text subset, no restart certification |
| M2 | Did both states return? | [Sampling](sampling.md) and [weight screening](weights.md) | No unbiased kinetics claim |
| M3 | Which observation should I inspect? | [Cited options](agent.md) | No provider connection |
| M4 | Did sparse output miss a peak? | [Observation replay](events.md) | No dynamics reconstruction |
| M5 | How do I compare a single change? | [Matched plans](experiment.md) | Offline only |
| M6 | Can a policy choose among listed checks? | [Public exercises](benchmark.md) | Synthetic rubric |
| M7 | Can a new case set be evaluated separately? | [Frozen studies](trial.md) with refusals and private answers | A digest alone cannot establish independent review |
| M8 | Can I analyze a GROMACS observable? | [XVG](xvg.md) and the same state analysis | One labeled series, no trajectory import |
| M9 | Do independent finite runs agree? | [Replicate medians and known answers](replicates.md) | Intervals concern run estimates under explicit assumptions |
| M10 | Does a policy use the question? | [Question-aware checklist and masking controls](trial.md) | Keyword policy and caller-supplied agent responses |
| M11 | Can I inspect one run end to end? | [Combined review](review.md) | Suggestions are bound to the question and evidence, no execution |
| M12 | Can two reviewers assess the same cases before policy access? | [Registry, offline ballots and adjudication](panel.md) | Identities and permission are declarations |
| M13 | Which policy chooses a useful check at what cost? | [Matched comparison](panel.md) with collapsed and unmasked arms | Missing costs stay unknown. No measured human benefit yet |
| M14 | Can I inspect standard multi-line thermo? | [LAMMPS records](checks.md) | Incomplete or custom layouts trigger review |
| M15 | Is a second observable slower? | [Time dependence and hidden-mode stress test](dependence.md) | A scalar statistic can miss a frozen coordinate |
| M16 | Do neighbors visit the same part of a coordinate? | [Periodic or linear window overlap](overlap.md) | Empirical histogram intersection only |
| M17 | Can we measure time to an acceptable action? | [Preregistered assessment](usability.md) and [sensitivity controls](sensitivity.md) | Scripted validation only. Independent human outcomes pending |
| M18 | Where should I start before a run? | [Input preview and routing](start.md) | No engine execution or hardware certification |
| M19 | Did the latest output advance? | [Bounded observation](watch.md) with repeated snapshots and a continuous suffix | No scheduler liveness inference or automatic intervention |
| M20 | Can this CV distinguish states and show returns? | [Saved increments, independent labels and dwell sensitivity](cv.md) | Empirical ranking and observed transitions only |
| M21 | How can a user or agent repeat the checks? | [Short menu, packaged Skill, CLI and optional stdio MCP](integration.md) | An operator fixes the table. Selection grants no execution authority |
| M22 | What exactly did I decide to test? | [Assessment plan and version binding](assessment.md#declare-the-physics) | Physical definitions, labels and parent identity require external verification |
| M23 | Do returns survive another boundary, dwell, block or saved stride? | [Single-factor contrasts](assessment.md#one-change-at-a-time) | One stable read per table. No interpolation or reconstruction |
| M24 | Can the CV distinguish independently labeled held-out states? | [Per-parent ranks, counts and independent controls](../tests/assess_replay.py) | Linear rank withheld at periodic cuts. Correlation and bias remain |
| M25 | What changed the conclusion first? | [CLI, Python, readable reports and agent citations](assessment.md#one-command) | Unequal windows and raw count changes have separate evidence |
| M26 | How could we measure incremental benefit on raw files? | [Three-arm registration, vote lock and scoring](prospective.md) | Scripted pilot only. Human and model outcomes pending |
| M27 | Which visits changed? | [Event spans and neighbors](witness.md) | Exact saved endpoints can change while net trips stay fixed |
| M28 | Could the first saved frame change the result? | [All stride phases](assessment.md#one-change-at-a-time) on matched endpoints | A sparse grid cannot recover unseen events |
| M29 | Did a growing file advance under the same plan? | [Rolling assessment](track.md) with companion columns | Bounded, overlapping windows. Unseen records remain unchecked |
| M30 | Do external labels correspond to the same observations? | [XVG and separate labels](alignment.md) | Exact common clock and units. Each history needs both classes for rank |
| M31 | Can we assign the same raw data to three arms? | [Verified offline packets and scripted controls](assignment.md) | Infrastructure tested. Independent benefit study remains open |
| M32 | What stopped the run? | [First look](diagnose.md), [full log](checks.md) and [force vectors](forces.md) | Echoed commands, same-frame closure and scheduler status are separate observations |
| M33 | Do two coordinates give the same returns? | [Joint window](joint.md) with companion fields and exact offsets | The same timestamps can describe different physical observables |
| M34 | Can sparse labels test all CV rows? | [Declared subset and explicit conversion](alignment.md) | Full counts, matched labels only for ranking and no silent interpolation |
| M35 | Is the selected bias history internally supported? | [Term and OPES audit](bias.md) | One history, one registered snapshot and a fixed deposit grid |
| M36 | Can a reader use a compact summary? | [Paired drill and scorer](drill.md) | Two agent attempts on one synthetic item. Independent three-arm benefit measurement remains open |

## Previous numerical controls

M12–M16 implement the software and numerical controls from the prospective
review proposal. The bundled comparison is a scripted protocol test. Independent
human votes, measured user time, model costs and a held-out benefit estimate
are still outstanding. The default path stays deterministic.

Two findings guide the next experiment. In the seeded
[hidden-mode control](../tests/hidden_stress.py), declaring shared starts
independent allowed 30 of 40 groups to receive intervals, of which only four
covered the known target. Correctly declaring shared starts withheld all 40.
The experiment probes a specific failure mode. Its frequencies are not
general coverage estimates. In a separate replay of the
[26 periodic windows](https://github.com/choderalab/pymbar/tree/ed40ec3bbef03bb08938ad1a74d459b0d1ab81f7/examples/umbrella-sampling-fes/wham),
the overlap graph at threshold 0.10 had one component at 36 and 72 bins,
but two at 144. A single grid cannot justify adding windows.

## Product decisions after M17–M21

Keep the standard-library path first. CLI, Python and local stdio tools use
the same statistics. A general agent can solve a small table by inspection.
The reason to reuse MDoctor is to preserve the clock, interval boundaries,
state conventions, evidence and the policy for withholding unsupported
claims across users and sessions.

The original prospective review remains open. There is a software exercise
for timeouts, safety and uncertainty and a separate local feasibility
registration. No participants have been recruited. No independent human
votes, savings or agent advantage have been established. Keep previous
ballots with their exact tool version. A new experiment needs a new
registry. A change to the model, prompt, tool access or intended evaluation
requires a new binding before the first judgment.

## M22–M26 · What the checks establish

Version 0.6.0 implements the software objectives of the M22 proposal in
five milestones. The original plan, time bounds, line numbers and file
hashes travel with the report. A changed interpretation, a change in count
alone and a difference between unequal observation spans have separate
citations. An agent may request a listed check. It cannot change a run.

The [bundled example](assessment.md) ranks both reference classes perfectly
yet loses a return when one B boundary moves. In the independent arithmetic
[replay](../tests/assess_replay.py), a fast coordinate completes seven returns
in each of two histories. Each history has just one reference class. Pooling
can hide this failure. The checks are descriptive, including on successful
examples. They do not establish physical CV validity or unbiased kinetics.

**Open evaluation.** The [raw-file pilot](prospective.md) preserves all
seven scripted tasks, including a disagreement. Its clock readings and
responses are artificial. The earlier feasibility registration remains
separate. No independent participant or model benefit has been measured.
Do not convert pilot responses to observations or change the default path.

## M27–M31 · What changed a return count?

M27–M30 ship in 0.7.1. The [small example](witness.md) shows why an
unmatched visit and a lost round trip can refer to different rows. A phase
that drops a single return and one that preserves it belong in the same
report. During a run, inspect the latest complete segment and the evidence
for continuity separately. Use [track](track.md) on a single named table.
When structural classifications are saved separately, first prepare a
stable common clock and [verify the join](alignment.md).

The 0.7.1 corrections guard against visible changes to a large table's
schema, false step-to-time conversions and loss of clock precision at a
dwell cutoff or in a report. Use a new registration and observation
sequence after upgrading. Old reports keep their original tool version.

**M31 remains open for empirical evaluation.** The three raw-table
exercises compare numerical answers produced by a standalone counter and
the package. A coordinator can create a packet for each of two reviewers
and each of three study arms. A missing class withholds the rank even
when the same history has repeated returns. No human or model trial,
timing advantage, safety improvement or change to the default policy
follows from the rehearsal. Exclude exposed examples from a future trial.

## M32–M36 engineering evidence

The first observation keeps a reported halt separate from the final thermo
record, echoed quit command and later plugin warning. A single-frame check
requires supplied vector components. Arithmetic replacement is withheld
when they fail to close. [Synthetic regressions](../tests/test_diagnose.py)
include a clean loop summary after an explicit stop.

The [joint controls](../tests/test_joint.py) compare dependent coordinates
on one captured suffix, including an append between screens and a transient
difference in counts. The [label controls](../tests/test_sparse_alignment.py)
retain unsampled coordinate rows and reject a phase mismatch. The
[bias controls](../tests/test_bias.py) cover term closure, wrong history,
restart metadata and weight concentration. A coordinate tolerance enables
a direct deposition check only where the recorded clocks coincide.

The [matched drill](drill.md) gave 9/9 in each arm. It has no manual arm
or reliable timing. No change to the default policy is justified. The
M31/M36 benefit question remains open. Keep the exposed item out of a
future study.

## M37–M41 proposal · From an alert to verifiable evidence

A person running a long simulation needs to know what was observed,
which record to check and what remains unknowable. Prioritize incident
reconstruction and the observer's ability to abstain on incomplete data.

| Step | Deliverable | Acceptance evidence |
|---|---|---|
| M37 | Assemble a local incident timeline from selected logs, explicit run IDs and an optional scheduler export. | Distinguish intentional stops, failed runs and normal completion. Preserve source offsets. Deduplicate mirrored lines only with identity evidence. Reject ambiguous repeated fix definitions and clock resets. |
| M38 | Pair one named force CSV with saved engine frames through a generic ID, box and unit interface. Begin with LAMMPS custom dumps. | Compare to an independent vector sum and a periodic image control. Reject mixed units, changed atom identities, wrong steps and unsupported cells before attribution. |
| M39 | Connect a changed joint visit with independently saved structure labels. | Return exact matches or bracketing times and a gap. Withhold state assignments in gaps. Reproduce a frequent-recrossing example and a periodic control. Keep bead and centroid clocks distinct. |
| M40 | Audit consecutive bias segments with a declared restart chain. | Catch orphan states, duplicate boundaries, missing deposits and incompatible terms. Compare per-block concentration independently. Never treat continuations as replicas. |
| M41 | Run an independent three-arm evaluation after participants, fresh cases and permissions are available. | Freeze model, package, assignments, time and safety endpoints before exposure. Compare manual, agent-only and assisted answers. Keep errors and abstentions. Report uncertainty even if the result is a tie. |

Keep implementation tests synthetic and portable. Preserve the offline
CLI and the single-table MCP boundary. These proposals authorize no
simulation change, external disclosure or recruitment.
