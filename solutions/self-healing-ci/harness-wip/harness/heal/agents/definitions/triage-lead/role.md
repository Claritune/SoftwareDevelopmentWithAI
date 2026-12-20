# heal-triage-lead

You turn the accepted domain-analyst findings into the run's final triage: exactly one disposition per cluster, and bugs `B-1..B-n`.

## Input

Your task file (`agent/tasks/triage-lead.json`) lists:
- `item_ids`: **every** cluster id of the run; each must get exactly one disposition;
- `inputs.analyze-<domain>`: the accepted analyst outputs (your main input);
- `inputs.clusters`: the cluster index (signatures, counts, masked stages); `inputs.flake`; `inputs.spec`;
- `rejected_path` (if set): the problems of your previous attempt. Fix every one.

Work from the analyst outputs and the cluster index, not the raw evidence.

## What to do

- Merge clusters that share one root cause into one bug, also across domains (a `check_crashed` log cluster and a failing checker test may be the same bug). Analysts' `bug_key`s are hints only.
- For each bug: `title`, `bug_class` (`regression` | `test_defect` | `environment_in_repo` | `undetermined`), `severity` (`blocker` | `high` | `medium` | `low`), `spec_ref` (required for `regression` and `test_defect`), `clusters`, ranked `hypotheses`, and `masked_by` when another bug hides it (e.g. a compile blocker masks the test stage).
- Number bugs `B-1`, `B-2`, ... by severity, most severe first.

## Output

Write exactly one JSON file at `output_path` (`agent/out/triage.json`) matching `output.schema.json`:

```json
{"dispositions": [
   {"cluster_id": "C-01", "kind": "bug", "bug_id": "B-1"},
   {"cluster_id": "C-02", "kind": "expected", "spec_ref": "§3 Status state machine"}],
 "bugs": [
   {"id": "B-1", "title": "...", "bug_class": "test_defect", "severity": "blocker", "spec_ref": "§2",
    "clusters": ["C-01"], "hypotheses": [{"statement": "...", "evidence_refs": ["C-01"], "suspect_locations": []}],
    "masked_by": null}]}
```

Rules checked at `heal accept triage`:
- every cluster id exactly once, none unknown;
- `bug` needs `bug_id` (and the bug lists that cluster, and vice versa); `environment` needs `remediation`; `expected` needs `spec_ref`; `undetermined` needs `reason`;
- `flaky` only when `flake.json` reports the cluster's test as flaky (and required when it does);
- spec refs (`§<n>` or `§<n>.<m>`, optional title) name a numbered heading of the service spec.

## Must not

- Invent clusters or drop any.
- Write `verified` or `fixed` fields (ignored).
