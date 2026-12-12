# Agent integration and operator controls

Use MDoctor directly whenever a reproducible check answers the question.
An experienced agent can inspect a small table or write an exploratory
script from scratch. The reusable parts here are the versioned rules, clock
and state conventions, explicit reasons for withholding, source identity
and the ability to repeat the same comparison later.

| Interface | User provides | Tool provides | Decision maker |
|---|---|---|---|
| CLI or Python | Files, question and physical assumptions | Structured observations, text, HTML or JSON | User, with optional fixed rules |
| Agent alone | Permitted evidence and goal | No MDoctor dependency or validation | Agent and user verify the method and calculations |
| Agent with CLI and Skill | Same inputs and a trusted tool environment | Tests, cited options and a common workflow | Agent selects one check or abstains, user interprets |
| Agent with local MCP | Operator-selected table and fixed parameters | A bounded snapshot and a menu bound to that snapshot and question | Agent can select a listed check, without access to arbitrary paths through these tools |

These modes have different costs. There is no evidence yet of a general
speed or accuracy advantage from using a model. Use the [timed protocol](usability.md)
to measure matched decisions. Model choice stays optional.

## CLI and the bundled Skill

The [Skill](../src/mdoctor/skills/mdoctor/SKILL.md) is a short operator guide.
It can be read directly or used in an agent client supporting SKILL.md.
`mdoctor skill` prints the instructions and `mdoctor skill --path` finds the
packaged directory. To install in a personal Codex environment, review it
first. The following optional POSIX example refuses an existing destination.

```sh
parent="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$parent"
mkdir "$parent/mdoctor" && cp -R "$(mdoctor skill --path)/." "$parent/mdoctor/"
```

A skill does not install Python dependencies, grant shell access or create
a server. For a read-only question without intermediate report files,

```sh
mdoctor watch run/COLVAR --field q --interval 1 --cv --format json |
    mdoctor advise - --goal "What should I inspect next?" --format json
```

The dash accepts one JSON document with the usual line, size and nesting
limits. Use [the existing CLI contract](agent.md) to check a decision
against the same saved evidence. Never rerun a moving source to validate an
older choice. For multi-observation JSON Lines select one report first.

For [CV robustness](assessment.md) use `mdoctor assess --example --format json |
mdoctor advise -`. On real inputs the operator sets parent IDs, estimator,
labels and thresholds. Check the first changed comparison, label coverage
and any differences in observed duration. The multi-table workflow is
available through Python and CLI. MCP access remains limited to one table.

To evaluate assistance from raw files under matched budgets, see the
[prospective protocol](prospective.md). Scripted responses test the scorer
only. No provider, automatic intervention or participant contact is needed.

Use the CLI or Python for `diagnose`, `joint`, `forces`, `bias` and
[external labels](alignment.md). These checks can inspect additional
files and need an explicitly selected scope. Pipe JSON into `advise`
for a local menu. The [drill](drill.md) records a limited agent exercise.

## Optional stdio MCP

When an agent already has local CLI access, the CLI is sufficient. For a
tool-only client, an operator can expose diagnostics over local stdio
without granting the agent a general shell. Install the optional official
SDK in a separate environment on the data host. From a checkout,

```sh
python -m pip install '.[mcp]'
mdoctor-mcp --help
```

For a built wheel, use `python -m pip install './mdoctor-0.8.1-py3-none-any.whl[mcp]'`.
The SDK has additional dependencies. On a disconnected system use a
prepopulated, platform-compatible wheelhouse or the standard CLI.

Example client configuration, with paths supplied by the operator. Replace
the executable, input path, units and field. Start in a trusted working
directory. The service reads a single regular file on the host where it
runs. Keep the input and its parent directories under trusted control.

```json
{
  "mcpServers": {
    "mdoctor": {
      "command": "/path/to/venv/bin/mdoctor-mcp",
      "args": ["--table", "/path/to/run/COLVAR", "--field", "q",
               "--interval", "1", "--rows", "500", "--cv"]
    }
  }
}
```

1. `observe()` reads the configured table. It returns selected statistics,
   limits and a snapshot ID. Compare repeat observations within a single
   client session. The authorized path may receive a rotated file. Check
   progress and lineage after any rotation.
2. `next_checks(snapshot_sha256, goal)` takes the returned `report_sha256`
   plus the question. It returns an unranked menu with its own digest.
3. `select_check(menu_sha256, index)` validates a zero-based choice against the
   cached report. Null records abstention. A different question or another
   observation invalidates the prior menu. Selection cannot run a command.
   The result pertains to the captured data even if the file later grows.

Serve one trusted client per session. The host fixes the table, column, row
budget, cadence, state windows and reference. The adapter has no directory
browser, scheduler, simulation driver or bias-control tool. It does not start
a network listener. Client software can still send tool results to a remote
model. Check data clearance, field names, questions and numerical outputs
before connecting a provider. Treat input strings as untrusted data.
A client with other tools still needs its own permissions and controls.

Run the [stdio integration test](../tests/mcp_roundtrip.py) in an environment
with the extra installed using `python tests/mcp_roundtrip.py`. It uses a
temporary synthetic copy, appends a partial record and checks stale menus.
