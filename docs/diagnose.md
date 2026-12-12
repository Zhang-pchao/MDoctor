# What happened to my run?

Start with one observation on the machine that holds the files.

```sh
mdoctor diagnose RUN
mdoctor diagnose RUN --table COLVAR
mdoctor diagnose RUN --log engine.out --table observations.dat
mdoctor diagnose RUN/log.lammps --format json | mdoctor advise -
```

Choose one table when the directory contains several. A direct table path
also works with ordinary headers such as `time q` or `# Step q`. A direct
log filename starting with `log.lammps` or ending in `.log` selects a log
only. A directory adds recognized inputs and logs, including `screen.log`.
Use `--log NAME` to inspect one named LAMMPS log instead of the default
logs, even for a nonstandard extension. The log and table must be distinct
direct children of the directory. Use [start](start.md) to map unusual
input filenames to roles explicitly.

## Read the evidence in order

1. A reported `Fix halt condition` supplies the fix ID, step and observed
   value when parseable. Match these to the declared `fix ... halt` and
   its variable definition. Different definitions of the same ID require
   manual disambiguation. Verify units, timestep, sampling and check cadence.
2. Check the actual job exit status. A soft halt can end a run cleanly.
   An echoed `quit 1` merits review even if no halt is present. A later
   plugin warning has its own byte offset within that log. Ordering across
   files requires independent timestamps.
3. For a completed log scan the full history with
   `mdoctor check RUN --file lammps_log=log.lammps`. A loop summary alone
   can coexist with an early stop. For a force guard request the
   [same-frame decomposition](forces.md) if one exists. A restraint
   evaluated every few steps warrants checking against that frame.
4. For a growing file verify the saved interval, fields and units. Use
   [watch](watch.md) for progress or [joint](joint.md) to compare CVs
   on one captured suffix. For a stable history consider [bias](bias.md)
   and [external labels](alignment.md).

The prefix is at most 64 KiB per candidate. The spacing hint compares only
the first two intervals of three complete records. An explicit time unit
can come from table metadata or a matching PRINT/UNITS declaration in a
selected PLUMED input. Step indices retain step units. Ambiguity withholds
the unit. An input declaration may differ from the configuration in use.

The log check reads the last 64 KiB per candidate twice to check stability,
omitting incomplete boundary lines. Offsets are zero-based bytes. A digest
covers the observed bytes, including any partial line. No event in this
range leaves earlier events unknown. Files may be at different write
boundaries. This command never evaluates scripts, samples a process,
contacts a scheduler, assigns chemical states or modifies a run.
