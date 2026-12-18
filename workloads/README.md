# Workloads

Each workload is defined in its own file at `workloads/<id>.yaml`, validated against `schema/workload/1.schema.json`. A Level 1 workload is one rung's request ([STANDARD.md §3](../STANDARD.md#3-the-request-the-rungs-the-prompts)): the model release, the prompt generator and the request shape. Model weights are never committed to this repository; instead, each workload pins them by public source, commit revision, and per-file SHA-256 hash.

`iproofs.workloads.load_workload` validates each file against its JSON schema and then checks several invariants that JSON Schema cannot express. Any violation raises a `config` error identifying the offending field:

- The filename must match `id`, and `version` must match the requested version if one was specified.
- `prompts.count == shape.batch_size * shape.batches_per_session` and `prompts.length_rule.prompt_tokens == shape.prompt_tokens`.
- `shape.context_window >= shape.prompt_tokens + shape.output_tokens - 1`.
- `model.tokenizer_file` must appear in `model.files[].path`, or match `file.path` in `model.tokenizer_source` when the tokenizer is pinned from a separate repository.
- Every system ID listed under `systems` must have a corresponding `systems/<id>/system.yaml`.
- When `precision.weight_bits` has basis `file_size`, it must reference files from `model.files` and omit a hardcoded `bits` value; the loader computes it as total bytes × 8 / `model.parameters.total`.
- When `precision.weight_bits` has basis `computed`, it must reference files from `model.files`. Its recorded `bits` value is verified whenever the files can be inspected: `iproofs fetch-model` reruns its `method` on the verified files, `iproofs fetch-model --headers-only` checks it using HTTP range requests over file headers, and CI verifies it against the stored headers in `harness/tests/fixtures/gguf/`.

The JSON schema itself enforces the closed-division rule (`claim_class` must be present if and only if `division` is `closed`), greedy decoding, and full 40-character hexadecimal model revisions. For a closed workload, the runner checks before any container starts that the job's claim card names the workload's class (`iproofs.runner.check_card_class`).

## Level 1 workloads

| Workload | Rung | Model, at its pinned revision | Precision served, proved | Shape (prompt + reply, batch, batches per session) | Systems |
|---|---|---|---|---|---|
| [`l1-maverick-p512-o512`](l1-maverick-p512-o512.yaml) | Llama 4 Maverick | `unsloth/Llama-4-Maverick-17B-128E-Instruct-GGUF`, folder `UD-Q4_K_XL` | UD-Q4_K_XL, UD-Q4_K_XL | 512 + 512, 24, 5 | `flashprove`, `ref-serve` |
| [`l1-maverick-p512-o512-b120`](l1-maverick-p512-o512-b120.yaml) | Llama 4 Maverick | `meta-llama/Llama-4-Maverick-17B-128E-Instruct` (gated) | BF16, FlashProve's `fastest` integer recipe | 512 + 512, 120, 1 | `flashprove` |
| [`l1-l31-8b-p512-o512`](l1-l31-8b-p512-o512.yaml) | Llama 3.1 8B | `unsloth/Llama-3.1-8B-Instruct` | BF16, W8A8 | 512 + 512, 1, 5 | `sash`, `ref-serve` |
| [`l1-gpt2-p512-o512`](l1-gpt2-p512-o512.yaml) | GPT-2 | `openai-community/gpt2` | FP32, quantized by the prover | 512 + 512, 1, 5 | `deepprove`, `zkvm-inference`, `ref-serve` |

`l1-maverick-p512-o512-b120` holds the same prompts as `l1-maverick-p512-o512` in one batch of 120 and Meta's BF16 checkpoint, which FlashProve 0.20.0 proves. It pins Meta's repository at `73d14711` (its main since 2025-05-22), not the `dff10dcb` that FlashProve's guide names, which is no commit of that repository ([`systems/flashprove/README.md`](../systems/flashprove/README.md)). It lists the files FlashProve reads from the checkpoint folder: the 55 shards, their index, `config.json`, `generation_config.json`, `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json` and `chat_template.jinja`. The shards and `tokenizer.json` are the bytes of the rung's reference copy (unsloth at `86c5ecb6`); `config.json`, `tokenizer_config.json` and `chat_template.jinja` differ from it. The repository is gated, so `fetch-model` passes `HF_TOKEN` for it (`model.licence.gated`), never to an adapter. FlashProve proves each prompt after its documented start token (`start_token` in its `system.yaml`), so the context window is 512 + 1 + 512 = 1,025 positions. `l1-maverick-p512-o512` stays for the serving record and the v1.0 records that name it.

Each counted session proves one slot of the rung's `beacon-window/1` stream (§3.2), so `prompts.count` is one slot. A system is added to a workload's `systems` list once its `system.yaml` is merged (the loader requires a `system.yaml` for every ID listed), and a job runs only if the system's own `system.yaml` also lists that workload under `workloads`. The serving records the baseline runs on (§4.5) are in `workloads/serving/`.

`precision.weight_bits` records the bits per weight of the precision proved, with its source. The Maverick workload records 4.83916475612899 with basis `computed` (via `gguf-active-mean/1` from the pinned GGUF tensor tables: mean storage bits per active weight, block scales included, routed experts weighted 1 in 128) and `covers: all`. The SASH workload records 8 with basis `stated` (from SASH's quantizer for weight matmuls, counting the int8 code without per-channel scales and omitting the embedding table and RMSNorm weights) and `covers: part`. These feed the proved precision (§4.2 #20). The runner copies both values into each run's `inputs`, so a later correction to `bits` (which bumps the workload version) never alters a stored run.

## Earlier workloads

The v0.1 workloads (`sash-l31-8b-c4096`, `sash-l31-8b-c1024`, `l31-8b-c1024`, `fp-maverick-w1024-b1`, `fp-maverick-w1024-b24`) stay because the records of `releases/v0.1/` name them; no new run uses them. `l31-8b-c1024` is the one closed workload, of class `greedy-continuation/exact-match/committed-weights`. `fake-tiny-ci` is the CPU workload of `systems/fake` and `systems/fake-broken`.

## Checking a prompt set

Running `iproofs level prompts --out DIR RUNG` regenerates a Level 1 rung's prompt stream from the stored beacon round (§3.2); each counted run records its slot's digest in `manifest.json` under `workload.prompt_set_digest`. For a v0.1 workload, `iproofs prompts build WORKLOAD --seed SEED [--out prompts.jsonl]` reconstructs the exact prompt set used by a job for a given seed without running a prover: it fetches and verifies the corpus (`prompts/corpus.yaml`), loads the workload's tokenizer (either from the verified model cache or by fetching it separately and checking its SHA-256), runs `corpus-window/1`, writes `prompts.jsonl`, and outputs `{workload, seed, count, digest, tokenizers_version}` as JSON. Real tokenizer files require the `[prompts]` extra (`uv sync --extra prompts`). Because different versions of the `tokenizers` library can tokenize text differently, a version mismatch appears as a digest mismatch.
