# Benchmark release v<release>: report

Copy this template to `reports/<release>.md` ([STANDARD.md §12](../STANDARD.md#12-publication)), keeping the sections below in the same order.

Copy every number directly from `releases/<release>/board.json`, include its unit, timing scope, grade and source, and link back to its row. Do not compute new numbers in the report: if you need an additional ratio, add it to the derivation code first (AGENTS.md rule 3). Write in neutral language throughout (AGENTS.md rule 10).

## What changed since the last release

Summarize changes to `STANDARD.md` with the sections they touch, any systems or pins added or removed, and updates to workloads, the reference file, or pricing.

## What failed

List failed runs (including exit codes and last output lines), incomplete rows with each missing figure and its reason (§4.1), and any unexpected control outcomes, linking each item to its underlying record.

## What the numbers do not show

Document the limitations of these measurements, including what §4.8 lists as not measured.
