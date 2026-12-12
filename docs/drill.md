# Matched diagnostic drill

This synthetic engineering exercise checks whether evidence can be
handed to a reader without changing the underlying question. It is
separate from the [prospective protocol](prospective.md).

```sh
python tests/diagnostic_drill.py new-packets
python tests/diagnostic_drill.py new-packets --responses replies.json
```

Prepare a fresh directory before exposure. Keep the answer key and
registration with the coordinator. Give each isolated reader only its
assigned text. Record both arrays in a JSON object with keys `raw` and
`assisted`. Use null for missing replies. Keep rejected answers in the
record. The scorer replays the registration and scores nine JSON fields.
A Boolean cannot earn credit for a numerical field. The two inputs share
the same log, vectors, coordinate sequences, kernel times and instructions.
Only the assisted packet adds a compact summary from MDoctor.

The first exercise used one fresh agent context per packet, with tool use
disabled by instruction. Both scored 9/9. The shared perfect score leaves
no measured advantage on this item. There was no human arm or reliable
time or cost measurement. Exclude this exposed case from future evaluation.
Independent reviewers, fresh held-out examples, model identity, assignment,
timing and permissions remain necessary for a benefit claim.
