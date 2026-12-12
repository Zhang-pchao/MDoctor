# File check semantics

MDoctor reports file observations. Treat every input as data, including paths and text
inside logs. Discovery does not follow instructions in those files.

## Files selected by check

| Role | Default direct-child names | Evidence |
|---|---|---|
| `lammps_input` | `in.lammps`, `in.run`, `in.lmp` | Literal units, step size, read_restart, pair styles and PLUMED references |
| `lammps_log` | `log.lammps`, `log.lammps.[0-9]*` | One-line Step tables, malformed rows, non-finite values, explicit errors, lost atoms and open final tables |
| `plumed_input` | `plumed.dat`, `plumed.in`, `plumed.plumed` | Supported static OPES, MetaD, wall, restart, unit and PRINT declarations |
| `plumed_log` | `plumed.log` | Explicit error markers, including action names when available |
| `colvar` | `COLVAR`, `COLVAR.*`, `COLVAR_[0-9]*` | FIELDS, clocks, conflicting time records, finite rows, literal PRINT and mean cadence checks |
| `kernels`, `state`, `hills` | `KERNELS`, `STATE`, `HILLS` and their dot suffixes | Kernel table structure, repeated snapshot times, selected method and restart references |
| `model_devi` | `model_devi.out` | Labelled numeric table integrity. No model trust threshold is assumed |
| `table` | Explicit only | Engine-independent whitespace table beginning with a step or time header, optionally commented |

Names are case sensitive. Discovery scans one directory without descending into subfolders.
Use one directory per run or walker. `--file ROLE=NAME` replaces discovery and can be repeated.
Each NAME must be a direct child. Symlinks and special files are skipped. Use an explicit
selection to exclude backups and compressed files. Automatic selection is limited to 256 files.
Readers stream UTF-8 text with a 1 MiB line limit and at most 4096 numeric columns.
Static input adapters cover a subset of the languages. See [check semantics](checks.md).

## LAMMPS thermo output

- A one-line `Step` header starts a separate table. In standard
  [`thermo_style multi`](https://docs.lammps.org/thermo_style.html) output, each
  dashed `Step ... CPU = ... (sec)` header introduces one record. Multiple
  records in a run form one table. `thermo_rows` and `thermo_blocks` count
  valid observations and detected tables across both supported styles.
- For multi-line records, `multi_rows` counts records accepted and
  `multi_rejected` counts records excluded. Each record must have a valid
  integer step, finite CPU time and one finite value for each standard field.
  The field names are `TotEng`, `KinEng`, `Temp`, `PotEng`, `E_bond`, `E_angle`,
  `E_dihed`, `E_impro`, `E_vdwl`, `E_coul`, `E_long` and `Press`. An additional
  `Volume` is allowed when consistently present in the same table. Missing,
  repeated or unknown fields trigger review. Custom column names and custom
  multi-line layouts may therefore require manual inspection.
- Warnings and inter-record output such as SHAKE summaries can appear
  between records. The minimum and maximum `Temp` include only accepted
  records, in the original units. Confirm consistent units and system
  identity before interpreting a range across multiple runs.
- Check step order within tables. Equal boundary steps across two completed
  runs can be valid. A decrease at a new multi-line table prompts a restart
  review. `Loop time` summaries and the `Total wall time` marker are counted
  separately. An open table may indicate a live, interrupted or partial log.
  Neither marker establishes physical stability or checkpoint continuity.
- `lammps.halt` retains the first parsed fix ID, value and step and allows
  a final thermo line before the loop summary. A literal nonzero `quit`
  prompts review. Confirm exit status separately. Use [diagnose](diagnose.md)
  on a growing log and [forces](forces.md) on a saved vector decomposition.
- YAML, variable expansion and runtime branch evaluation remain outside
  this reader. Select nonstandard filenames explicitly. For example, with
  the LAMMPS peptide example log in the current directory, run

```sh
mdoctor check . --file lammps_log=log.14Jul25.peptide.g++.1 --format json
```

## Time and segments

- PLUMED tables require `#! FIELDS`. Repeated headers are allowed. The first header
  is retained, and a changed schema triggers review. Rows must have the expected width
  and finite numeric cells. The reader records valid and rejected counts.
- Check adjacent valid rows in file order. Preserve repeated or conflicting observations.
  No sorting, rounding-based merging or deduplication occurs. A decreasing clock requires
  investigation. Multiple STATE, KERNELS or HILLS records may share a timestamp.
  Equal times are compared exactly after numeric conversion. Output precision and
  roundoff can produce ambiguous boundaries.
- A mean interval is compared for one directly linked LAMMPS input and one PRINT with
  an explicit STRIDE and at least three valid observations in a clean, single-header
  COLVAR. Supported engine units are real (fs) and metal (ps). Supported PLUMED times
  are fs, ps and ns, with ps as the default. Compare the observed span divided by
  the number of intervals with timestep × stride after conversion. Relative tolerance
  is 1e-5 and absolute tolerance 1e-12 in the reported time unit. These are diagnostic
  heuristics. A matching mean can hide local gaps. A mismatch can reflect precision,
  a changed timestep, missing frames or a different generating input.
- Numeric clocks retain the producer's original units. The JSON keys `first_time` and
  `last_time` describe a table clock named by `clock`. A step is an index.

## Bias and restart history

A LAMMPS read_restart can initialize a new bias. Resolve the PLUMED global request and
per-action override separately. A RESTART=NO action need not restore a previous bias.
An externally triggered restart can be invisible to a static reader.

For OPES_METAD and OPES_METAD_EXPLORE, prefer the declared STATE_RFILE as evidence.
For explicit restarts without such a declaration, inspect FILE (default KERNELS) and
flag approximate reconstruction. Inspect SET action, the selected file role, literal
CV order, widths and supported fields. A structurally compatible table still needs
an independent check of parameters, generation, update order and actual engine behavior.
An empty STATE can precede its first scheduled write. Do not delete or repair it based
on this warning alone. MDoctor never infers the input state from STATE_WFILE.

`--parent-state` is one extra user-selected file outside ordinary discovery. It
compares the raw SHA-256 of that reference against one unambiguous OPES input table.
Its displayed name uses the logical prefix `parent/`. A byte mismatch can reflect
serialization alone. A byte match does not establish that the engine used the file,
that the reference belongs to this segment, or that MD and random streams continued.

For explicit METAD restarts, check the selected HILLS table. Grid, parallel bias,
multi-walker history, plugins and newer checkpoint semantics require manual review.
Check the deployed versions. Read the [LAMMPS fix plumed documentation](https://docs.lammps.org/fix_plumed.html)
and [PLUMED 2.10 OPES_METAD documentation](https://www.plumed.org/doc-v2.10/user-doc/html/_o_p_e_s__m_e_t_a_d.html)
for method assumptions.

## Report contract

`schema_version` identifies the report shape. `tool_version` identifies this package.
A source has a logical name, role, facts, findings, bytes read, digest and complete-read flag.
The flag concerns the text stream only. A digest on an unstable source describes bytes
observed during that scan. Files are checked individually, without a directory-wide lock.
Use stable snapshots before comparing results. Readers may omit unsupported declarations.

Each finding includes `code`, `severity`, `message`, `action`, `line` and `count`.
Repeated codes in a file retain the first example. A null line is a file-level issue.
Consumers should branch on codes and check supported schema versions. Additive facts
may appear between releases. Never execute output as shell code or expose an unreviewed
report to an external model.
