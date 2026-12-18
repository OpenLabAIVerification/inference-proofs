# Schemas

JSON Schema Draft 2020-12 for every document the project reads or writes (STANDARD.md §12, §13).

```
schema/<name>/<major>.schema.json   $id = https://inference-proofs.org/schema/<name>/<major>.schema.json
schema/<name>/examples/valid/*      must validate; test fixtures load them
```

- A document names its schema in a top-level `schema` field, `<name>/<major>` (for example `run/1`), which the schema fixes with `const`.
- `$id` and `$ref` resolve inside this tree only. The validator never fetches anything; the `$id` host is a name, never dereferenced.
- Objects set `additionalProperties: false` unless they are an open map. Formats checked: `date`, `date-time`, `uri` (syntax only).
- `quantity/1` holds shared `$defs` only (`quantity`, `statistic`, `source`, identifier patterns). Its examples are single values named `<def>.<case>.json`, validated against `$defs/<def>`; `examples/invalid/` holds the label cases `test_quantity.py` checks are refused.
- A schema changes in place. Where a stored record (§12: never edited) would stop validating, the change is a new major beside the old one, as `board/2` beside `board/1` and `properties/2` beside `properties/1`.

| Schema | Documents |
|---|---|
| `adapter-job/1`, `adapter-out/1` | `/io/job.json` and `/io/out.json` inside an adapter container (the adapter interface, `systems/README.md`) |
| `beacon/1` | `levels/L<k>-beacon.json`: the drand round the prompts come from (§3.2) |
| `board/1`, `board/2` | `releases/<release>/board.json`: `board/1` the stored v1.0 board, `board/2` what `iproofs release board` writes (§4, §9) |
| `claim/1` | `systems/<name>/claim.yaml`, `systems/<name>/claims/<configuration>.yaml` (§4.4) |
| `controls/1`, `controls-part/1`, `controls-seed/1` | a run's controls, the parts merged into them, and their seed (§6.2) |
| `corpus/1` | `workloads/prompts/corpus.yaml` (§3.2) |
| `fidelity/1`, `fidelity-run/1` | `results/<release>/fidelity/<rung>/`: a stored rung document, and each fidelity run (§7) |
| `level/1` | `levels/L<k>.yaml`, the constants of §3 to §9 (§3.1); `levels/archive/` keeps earlier level files by digest |
| `manifest/1`, `run/1` | `results/<release>/<system>/<run-id>/manifest.json` and `run.json` (§5.2) |
| `perturbed-commitment/1` | `results/<release>/<system>/_controls/<workload>/perturbed.json` (§6.2) |
| `plan/1`, `rung-plan/1` | `systems/<name>/plan.yaml` and `reference/<release>-plan.yaml` (§10) |
| `proof-build/1` | `results/<release>/proof-build/<system>/proof-build.json` (§8.5) |
| `properties/1`, `properties/2` | `systems/<name>/properties.yaml` (§8); `properties/1` is superseded |
| `quantity/1` | shared definitions: the labelled quantity (§12) |
| `reference/1` | `reference/<release>.yaml`: profiles and prices (§4.6) |
| `refusal/1` | `results/<release>/<system>/refusals/slot-<k>.json` (§5.1) |
| `release/1`, `release-index/1` | `releases/v0.1/release.yaml` and `index.json`, the v0.1 release |
| `reverify/1` | `<run-dir>/reverify/reverify.json`: a verify of kept proofs on a host with no GPU (§6.4) |
| `serving-model/1` | `workloads/serving/<id>.yaml`: the release the baseline serves (§4.5) |
| `setup/1` | `results/<release>/<system>/_setups/<id>/setup.json`: a stored setup (§11.2) |
| `site-facts/1` | `web/content/facts.json`: display facts no harness record holds |
| `system/1` | `systems/<name>/system.yaml` |
| `teacher-forced/1`, `teacher-forced-run/1` | `results/<release>/teacher-forced/<rung>/`: the passes of the definition §7.4 replaced, stored; the KL detail is read from them (§7.5) |
| `top-token-run/1` | `results/<release>/top-token/<rung>/run-<name>.json`: a run of the reference over keyed replies, its scores beside it (§7.4) |
| `verifier-trial/1` | `results/<release>/<system>/_trials/<id>/trial.json`: verify calls on stored proofs that set no check (§4.8) |
| `verify-trace/1` | `<run-dir>/verify-trace/<proof-id>.json`: the files one verify call opened (§6.4) |
| `workload/1` | `workloads/<id>.yaml` |
