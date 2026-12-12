# Two-state sampling support

Use `mdoctor sample` to check which states your trace actually visits, whether
it returns, and where the records stop supporting a continuous history.
Start with `"observable": "support"` and omit `weights` for descriptive evidence.

## Try a known answer

With MDoctor installed, run this synthetic example in an empty scratch directory.
The weighting assumptions are supplied for the example. Verify them independently
before using them on your own data.

```sh
cat > trace.dat <<'EOF'
#! FIELDS time q b.bias
0 -1 0
1 -1 0
2 1 1
3 1 1
4 -1 0
5 -1 0
6 1 1
7 1 1
EOF
cat > objective.json <<'EOF'
{
  "version": 1,
  "observable": "delta_f",
  "target_ensemble": "Unrestrained canonical ensemble",
  "coordinate": "q",
  "time_unit": "ps",
  "interval": 1,
  "states": {"A": [-2, -0.5], "B": [0.5, 2]},
  "blocks": 2,
  "weights": {
    "method": "OPES_METAD", "temperature_K": 300, "target_restraints": "none",
    "terms_complete": true, "transient_excluded": true, "blocks": 2,
    "quasi_static": true, "bias_column": "b.bias", "bias_sign": "added",
    "energy_unit": "kJ/mol"
  }
}
EOF
mdoctor sample objective.json trace.dat
mdoctor sample objective.json trace.dat --format json > sampling.json
mdoctor advise sampling.json
```

There are four frames per state, two A → B switches, one B → A switch and
one round trip. The added bias is 1 kJ/mol higher in B, so its reweighted
probability relative to A is `exp(1 / RT)` and F(B) − F(A) is **−1 kJ/mol**.
Both blocks give the same ratio. Eight constructed rows test the arithmetic
only. Setting `min_dwell` to 2 ps suppresses all visits and withholds the
estimate because each pair of frames spans just 1 ps.

Use `--format html` for a compact summary or `--format json` for all evidence.
The equivalent Python call is `mdoctor.analyze_sampling(objective, paths)`,
where `objective` is a dictionary and `paths` is an ordered list of table paths.

## Input tables and objective schema

Supply 1–128 stable, regular UTF-8 text files, one per source. Use numeric
whitespace-separated rows with unique column names and an initial header
such as `#! FIELDS time q`, `# Step q` or `time q`. The first column must be
`time`, `step` or `Step`. Units are declared in the objective. For a step
clock, specify time per step as `time_scale` and time per **saved row** as
`interval`. For example, 0.002 ps per step and stride 100 give interval 0.2 ps.
Check all columns before selection. Even excluded rows must be well formed.
Each table needs at least one selected row. Limits include 1 MiB per line,
4096 columns and 500,000 selected rows per file.

- `states` defines disjoint half-open intervals [low, high). All remaining
  values are `other`. With positive `period`, travel from low to high in
  the increasing direction modulo the period. At period 360, `[350, 10]`
  includes 0 and excludes 10. Each absolute endpoint difference must be
  positive and less than the period.
- Supply one `sources` descriptor per table in command order. A single table
  defaults to `{"run":"run-1"}`. Use distinct `run` labels for independent
  starts, the same `run` for continuation files, and `branch` for forks.
  Walkers sharing a bias need a common `bias_group` and distinct `walker`
  labels. The software cannot verify independence from identifiers.
- Time is the original clock multiplied by `time_scale` (default 1).
  Selection uses `start <= time < stop` in `time_unit`. Missing bounds
  include the full supported range. The default minimum dwell is zero.
- A `delta_f` objective requires `target_ensemble`. Without explicit
  `weights`, the estimate stays withheld. `uncertainty_goal_kj_mol` records
  a requested precision for review. No confidence interval is certified.

<details>
<summary>Version 1 objective JSON Schema (structural checks)</summary>

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["version", "coordinate", "states", "time_unit", "interval"],
  "properties": {
    "version": {"const": 1},
    "coordinate": {"$ref": "#/$defs/label"},
    "states": {
      "type": "object", "required": ["A", "B"], "additionalProperties": false,
      "properties": {"A": {"$ref": "#/$defs/pair"}, "B": {"$ref": "#/$defs/pair"}}
    },
    "period": {"type": ["number", "null"], "exclusiveMinimum": 0},
    "interval": {"$ref": "#/$defs/positive"},
    "time_unit": {"$ref": "#/$defs/label"},
    "start": {"type": "number"},
    "stop": {"type": "number"},
    "min_dwell": {"type": "number", "minimum": 0},
    "blocks": {"type": "integer", "minimum": 1, "maximum": 64},
    "sources": {
      "type": "array", "minItems": 1, "maxItems": 128,
      "items": {
        "type": "object", "required": ["run"], "additionalProperties": false,
        "properties": {
          "run": {"$ref": "#/$defs/label"}, "branch": {"$ref": "#/$defs/label"},
          "walker": {"$ref": "#/$defs/label"}, "bias_group": {"$ref": "#/$defs/label"},
          "time_scale": {"$ref": "#/$defs/positive"}
        },
        "dependentRequired": {"walker": ["bias_group"]}
      }
    },
    "observable": {"enum": ["support", "delta_f"]},
    "target_ensemble": {"$ref": "#/$defs/label"},
    "weights": {"type": "object"},
    "uncertainty_goal_kj_mol": {"$ref": "#/$defs/positive"}
  },
  "if": {"required": ["observable"], "properties": {"observable": {"const": "delta_f"}}},
  "then": {"required": ["target_ensemble"]},
  "else": {"not": {"required": ["weights"]}},
  "$defs": {
    "label": {"type": "string", "maxLength": 128, "pattern": "\\S"},
    "positive": {"type": "number", "exclusiveMinimum": 0},
    "pair": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"}}
  }
}
```

The reader additionally checks numeric ranges, integer literals for version and
block count, ordered windows, interval geometry and source count. Weight provider
checks are separate so unsupported declarations can retain descriptive results.

</details>

## Interpret the report

1. Review `sources[].boundaries` and `comparisons` first. Repeated headers,
   clock resets, equal timestamps, changes of cadence (relative tolerance
   10⁻⁶) and window exits separate stretches. Rows stay in file order.
   A changed header is an input error. Each source includes a whole-file
   SHA-256 digest. Segment line numbers start at one.
2. `counts` includes all selected rows. A `visit` is a contiguous A or B
   stretch spanning at least `min_dwell` from its first to last observation.
   An exact cutoff tie qualifies. For nonzero spans the comparison allows
   a relative tolerance of 10⁻⁹ and endpoint rounding up to half the sum
   of the two clock spacings in floating point, capped at 10⁻⁶ of the
   cutoff. A singleton cannot satisfy any positive dwell.
   `observed_residence` sums intervals between adjacent samples in the same
   state, regardless of dwell. Switches connect successive qualifying visits
   to different states, skipping `other` and brief visits within the segment.
   Round trips equal the smaller directional count per segment.
3. Each segment has up to `blocks` contiguous row groups (default 4).
   Visit and switch counting restarts at every block edge. A transition
   across an edge can appear only in the segment total. `weights.blocks`
   controls a separate estimator check.
4. `runs_visiting` lists declared runs with qualifying visits. Equal file
   digests trigger `identical_content`. Matching run, walker and branch
   labels trigger time-span comparisons. At touching endpoints only the
   raw coordinate is compared. Equal values cannot prove bias continuity.
   A comparison above 10,000 segment pairs reports `too_many_boundaries`.
   Repeated data can inflate the total round trips. Files are never pooled
   or silently deduplicated.
5. Inspect each `estimate.status` and `reasons`. Shared bias, disrupted
   recording, absent committed returns or conflicting bias evidence can
   withhold the estimate. See [weight diagnostics](weights.md) for required
   assumptions, concentration, time dependence and block checks. A successful
   command can return `withheld`. An `estimated` result does not establish
   convergence, a mechanism or a rate.
