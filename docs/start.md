# Start with a simulation directory

MDoctor is a local diagnostic tool for people who run simulations, maintain
workflows or review other researchers' data. A trajectory can be expensive
to repeat and inexpensive to misinterpret. The first useful output is a
reproducible observation, its scope and one next check.

## Find the right entry point

| Situation | Try first | Decision supported | Evidence still required |
|---|---|---|---|
| Planning output | `mdoctor start RUN --field distance` | Check how a field would be saved | Actual executable, plugins, units, resolved variables and peers |
| Unfamiliar files | `mdoctor start RUN --file table=observations.dat` | Map columns to available checks | Physical meaning, declared clock and intended settings |
| Running calculation | `mdoctor watch RUN/COLVAR --field d --interval 0.5` | Inspect complete records and compare snapshots | Separate scheduler and writer evidence |
| Testing a coordinate | `mdoctor cv RUN/COLVAR --field d --interval 0.5` | Locate large saved changes or missing returns for declared states | Independent labels, orthogonal coordinates, finer observations |
| Finished segment | `mdoctor review RUN` | Inspect records, biases and restarts | Actual restart and sampling assumptions |
| Multiple runs or windows | `replicates` or `overlap` | Identify disagreements and unsupported regions | Common target, independent starts, grid and threshold sensitivity |

Use observed quantities and justified tolerances for your system. Do not
copy tutorial time increments or thresholds into a physical conclusion.

## What start reads

One directory, no recursion. Discovery recognizes common LAMMPS, PLUMED,
DeePMD model-deviation and XVG names. Repeat `--file ROLE=NAME` to replace
discovery. For a custom engine a labeled table is sufficient.

```sh
mdoctor start .
mdoctor start run --file lammps_input=in.water --file plumed_input=bias.dat --field q
mdoctor start run --file table=custom.out --field z --format html > preview.html
```

The input readers inspect literal declarations with a 1 MiB input-size
screen. Checks include a referenced PLUMED file outside the selection,
nonpositive timestep or output cadence, an absent PRINT for a biased run,
literal CV arguments missing from PRINT and wildcard uncertainty.
Output files need not exist before launch. The preview never loads a plugin,
evaluates a shell directive, submits work or tests accelerator compatibility.
A plugin declaration is an instruction to verify its actual availability.
For restart history run a full [file check](checks.md) on stable data.

For time tables the preview samples the first 64 KiB and up to three complete
observations. Two matching intervals provide a spacing hint. Confirm it using
the executed settings. All other outputs are listed by name only. Directory
discovery stops beyond 10,000 entries or 64 candidate files. Select fewer
files explicitly. The status `inspected` carries no scientific clearance.
Keep reports outside the run. They can contain sensitive metadata.

## Environments and extensions

The core needs Python 3.11+ and the standard library. Use it in a separate
environment on any host where the selected files are visible. The MD engine
can run on other CPUs or GPUs. These checks consume its text exports and
make no device or vendor inference. No parallel file system or queue API is
required. Avoid tight polling on a shared filesystem.

- A DeePMD log can expose a declared pair style. Model deviation is a saved
  observable. Thresholds depend on the ensemble and model calibration.
- A custom Voronoi action can expose its output through PLUMED. The physical
  CV formula, atom groups and implementation remain the caller's responsibility.
- For PIMD name the estimator explicitly. A coordinate of the centroid and
  a bead-averaged coordinate need not agree. Keep their files and histories
  separate. Beads of one path are correlated.
- For external engines use a UTF-8 whitespace table beginning with
  `time q`, `# Step q` or `#! FIELDS time q`. Binary trajectories and
  arbitrary engine languages need a trusted exporter or [adapter](extensions.md).
  For a labeled XVG series use `xvg` directly.
