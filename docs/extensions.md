# Extend MDoctor

Use an adapter when adding a file format. Keep cross-file interpretation in a check.
Avoid adding a case name, force field, chemical species or host to the core.

```python
from mdoctor import ADAPTERS, Adapter, inspect_run
from mdoctor.checks import check_links

def read_events(scan, lines):
    count = 0
    for line, text in lines:
        if text.startswith("EVENT "):
            count += 1
            if text.endswith(" FAILED"):
                scan.add("events.failure", "warning", "Failed event recorded.",
                         "Inspect this event and its source log.", line)
    scan.facts["event_count"] = count

def compare_events(scans):
    logs = [s for s in scans if s.role == "events" and s.complete]
    if len(logs) > 1:
        logs[0].add("events.multiple", "info", "Multiple event streams.",
                    "Identify the producing process for each stream.")

adapter = Adapter("events", ("events.log",), read_events)
report = inspect_run("run", adapters=(*ADAPTERS, adapter),
                     checks=(check_links, compare_events))
```

Use a unique role and non-overlapping filename patterns. The reader receives a single-pass
iterator of one-based line numbers and decoded text without line endings. Consume through
EOF so the source digest can be finalized. Keep bounded, strictly JSON-serializable facts,
avoid embedding raw private content and use stable codes with one severity each. Reserve
`rows` for valid numerical observations. Never evaluate commands or follow referenced paths.

For a new check, add small synthetic healthy, damaged and insufficient-evidence tests.
Verify that a file from an unsupported method triggers an explicit limitation where
applicable. A check may read the observations and append findings. It must preserve
the original reader evidence. Extension code runs as trusted Python supplied by the
caller. There is no automatic loading of plugins from a simulation directory.
