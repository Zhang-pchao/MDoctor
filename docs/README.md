# Using MDoctor

Use MDoctor where the files live. Its command line and Python API share
the same checks. Reports go to standard output. MDoctor never starts an
engine, changes bias settings or submits a job.

## Install

Python 3.11 or later is required. In a new directory, create an isolated
environment if desired.

```sh
python -m venv .venv
. .venv/bin/activate
```

On Windows PowerShell the activation command is `.venv\Scripts\Activate.ps1`.
For an offline host, download the wheel and `SHA256SUMS` from the
[same release](https://github.com/Zhang-pchao/MDoctor/releases/latest).
Compare the digest with `sha256sum` on Linux or `shasum -a 256` on macOS.
Install the downloaded file with no network access.

```sh
python -m pip install --no-index --no-deps ./mdoctor-0.8.1-py3-none-any.whl
python -m mdoctor --version
python -m mdoctor demo
```

If the `mdoctor` executable is unavailable, use `python -m mdoctor` with
the same interpreter. To install from a checked-out repository, use
`python -m pip install .` at its root. This needs the build dependencies
listed in [pyproject.toml](../pyproject.toml).

## Follow one example

Save this synthetic text as `trace.dat` in a scratch directory. The clock
uses ps and the dimensionless coordinate is called `q`.

```text
#! FIELDS time q
#! SET time_unit ps
0 -1
1 -1
2 1
3 -1
4 -1
```

```sh
mdoctor diagnose trace.dat
mdoctor cv trace.dat --field q --interval 1 --a -2 -0.5 --b 0.5 2
mdoctor cv trace.dat --field q --interval 1 --a -2 -0.5 --b 0.5 2 --min-dwell 1
```

The first screen counts one A → B → A return. B appears at only one
saved time, so it has zero recorded duration. Requiring a 1 ps residence
removes that return. Use independently justified state definitions for
your system. [Compare two coordinates](joint.md) to locate the first
different event or [align structural labels](alignment.md) to test whether
a coordinate distinguishes independently assigned states.

## Select the right files

| Situation | Start with | Check before interpreting |
|---|---|---|
| Preparing a run | [Input declarations](start.md) | Runtime substitutions and actual units |
| Unexpected stop | [Log tail](diagnose.md), then [full file checks](checks.md) | First failure, guard condition and actual exit status |
| Large force | [Vector decomposition](forces.md) | Supply signed per-atom vectors from the same frame and units |
| Output still growing | [Watch](watch.md) or [track a plan](track.md) | Saved spacing, incomplete lines and resets |
| Completed run | [Review](review.md), [sampling](sampling.md) and [events](events.md) | One run or walker per directory and explicit lineage |
| Enhanced sampling | [OPES history](bias.md), [weights](weights.md) and [overlap](overlap.md) | Target ensemble, deposited kernels and all relevant bias terms |
| Testing a CV | [CV screen](cv.md), [robustness](assessment.md) and [changed visits](witness.md) | Physical state definitions, period, dwell and saved stride |
| Slow observables | [Dependence](dependence.md) and [replicates](replicates.md) | Autocorrelation and independence of parent runs |
| Custom text files | [Supported roles](checks.md), [XVG](xvg.md) or [Python adapters](extensions.md) | Header, time scale and units |

Use `mdoctor check RUN --file lammps_log=engine.out` for a nonstandard
log filename. For a stable whitespace table use `--file table=trace.dat`.
Explicit roles replace discovery. Binary trajectories and model inference
require external tools. Never assume that a missing observation means a
physical event did not occur.

## Interpret a result

- `review` calls for a closer look at the cited record. A stop can be intentional.
- `inconclusive`, `insufficient_evidence` or a withheld field indicates
  missing or unsuitable evidence. Inspect the reason before proceeding.
- `no_issues_detected` covers the selected records and implemented checks
  only. Always check scientific assumptions and sampling separately.

Use `--format json` for automation and `--format html` for a single
report. Repeated observations use text or JSON Lines. The `watch`
interval is the saved spacing on the simulation clock. The `--every`
option is the number of wall-clock seconds between reads. The `check`
and `demo` commands accept `--strict` to return 1 on review or inconclusive
results. A successful inspection normally returns 0 even with warnings.

## Integrate or extend

```python
from mdoctor import diagnose, inspect_run

print(diagnose("run", table="COLVAR")["next_check"])
for source in inspect_run("run").files:
    for finding in source.findings:
        print(source.name, finding.line, finding.code, finding.action)
```

An agent can use [cited next checks](agent.md) or the [Skill and optional
MCP server](integration.md). The core contacts no model provider. Review
reports for private data before sharing them.

The public repository uses `main` for integration and `vX.Y.Z` tags for
releases. Developers can install `python -m pip install '.[test]'` and
run `python -m pytest -q`. Keep new fixtures small and synthetic. See
[extension guidelines](extensions.md), [evaluation methods](prospective.md)
and the [development history](roadmap.md).
