# Locate the saved visit that changed a return count

Run `mdoctor assess --example` and inspect the first history in the
[worked assessment](assessment.md). The [source table](../src/mdoctor/example/cv.dat)
has a header on line 1. With B in [0.5, 2), lines 5–6 are a B visit at
times 3–4 ps, between two rows assigned to `other`. Its saved dwell is
1 ps. Changing B to [1.1, 2) removes the visit and the return formed
by A on lines 2–3, B on 5–6 and A on 8–9. The independent ranking uses
the same coordinate and labels throughout.

For a dwell comparison on this trace, 1 ps includes the B visit exactly.
A 2 ps minimum excludes it. The first excluded visit in that comparison
is actually A at lines 2–3. Inspect the return sequence as well as the
first changed visit before attributing the count difference.

## Reading a witness

Each witness belongs to one parent and one comparison. Read the parent
file hash, saved time unit and comparison settings alongside it. In JSON,
`before_dwell` and `after_dwell` are the two requested minima. The sections
`visits`, `transitions` and `round_trips` each give the counts `lost` and
`gained`. Their difference, **gained minus lost**, equals the change in
the total for that event type. The two directions of transition count
together here. See each screen's support for the directional totals.

- `first_lost` and `first_gained` give the first unmatched event on each
  side, ordered by its ending source line. A missing event is null.
- Every example is a list of visit spans with state, original one-based
  first and last lines, start and end times, measured dwell, and the
  previous and next assigned states on that side's grid. A null neighbor
  denotes the selected window edge. Comments can separate source lines.
- A visit is identified by its state and both endpoint lines. The state
  must persist across consecutive retained rows for the required elapsed
  dwell. A single retained point has zero dwell. The same floating-point
  tolerance as [sampling](sampling.md) applies at the cutoff.
- A transition links consecutive committed visits in different states.
  Uncommitted rows and `other` can intervene. A round trip joins two
  successive transitions, pairing from the first transition in the
  selected window. If the middle state was visited twice with intervening
  `other` rows, both middle spans are shown.
- Changing one boundary can shorten a visit. The old span is lost and the
  new span gained even if the trip count is unchanged. An early change
  can also alter which legs pair up downstream. These examples locate
  changed observations. They cannot establish a unique physical cause.

## Scope and cost

Use one continuous, validated history. The two grids must have identical
first and last source rows. For a stride and phase, compare the retained
points with the dense slice between their endpoints. A skipped exit
can create apparent dwell. Different blocks, parent histories and
unmatched windows do not support a row-by-row witness. Periodic state
assignment uses the same half-open intervals as the [CV screen](cv.md).
No between-save observations are reconstructed.

The Python helper `mdoctor.witness.witness(before, after, before_dwell, after_dwell)`
consumes two lists of assigned `Point` records. It returns null for empty
or unmatched windows or identical events. A reset or conflicting retained
row on matched grids raises an error. The merge uses linear time and
constant additional space beyond the two inputs. Each comparison retains
at most six event examples, regardless of the number of transitions.
