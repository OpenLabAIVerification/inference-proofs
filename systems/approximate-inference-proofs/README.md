# approximate-inference-proofs (experimental preview)

> **Experimental preview.** The prover is research code that has not been audited, this row has no counted session, and its figures, grades and files may change.

Adapter for [`OpenLabAIVerification/approximate-inference-proofs`](https://github.com/OpenLabAIVerification/approximate-inference-proofs) pinned at commit `c371242af32a243cbf6c74a368d0dbc1fa99229d`. Below, `U/` stands for `https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/`. Upstream describes itself as research code that has not been audited; what a proof states is in [`claim.yaml`](claim.yaml).

The prover shows that a reply is GPT-2's greedy reply under committed weights: Spain's approximate constraints with a new hash-based back end. It runs on CPUs only.

## 1. Subcommands and the arguments passed

| Subcommand | What runs | Source |
|---|---|---|
| `info`, `setup` | No upstream command | |
| `commit` | `tools/convert_gpt2.py make 1 --out /io/state/gpt2.onnx --release /models`, then `theta-commit --safetensors /models/model.safetensors --f-theta 32 --b-theta 38 --split 6/10 --out /io/state/theta` | [U/docs/BUILD.md](https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/docs/BUILD.md) §5 |
| `prove` | `python -m script.reply` for every reply; then for each request `python -m script.generate --margin-t 47:2^-23 ...`, `ni-v2-witness --exec ... --out ... --reply ...` and `ni-prove --data-dir ... --model F47 --out ...` with `BITZ_HUGE=0` | [U/website/src/content/docs/quickstart.md](https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/website/src/content/docs/quickstart.md) |
| `verify` | `python -m script.generate --no-model ...`, then `ni-verify --data-dir ... --model F47 --in ...` | the same |
| `perturb` | `theta-commit` twice, on W and on W′ made by `weight_change.py` | STANDARD.md §6.2 |

The first request's instance is made with `--onnx`, the others with `--graph-from` the first, since the model depends on the lengths and the store only. `mutate_reply` is not needed: the adapter gives the verifier the reply.

**`verify` reads nothing the prover says about the request.** `ni-verify` takes the prompt and the reply from a file, `statement.bin`, that `ni-prove` writes. The adapter writes that file itself from the harness's prompt and claimed reply ([U/docs/FORMAT.md](https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/docs/FORMAT.md) §9), makes its own instance from `cm.json`, and releases only `proof.bin`.

## 2. Verdict mapping

`ni-verify` prints one JSON line ([U/nizk/ni/src/v2/cli.rs](https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/nizk/ni/src/v2/cli.rs), `verify_main_with`).

| Upstream outcome | Verdict |
|---|---|
| Exit 0, `"verdict": "accept"` | `accept` |
| Exit 1, `"verdict": "reject"` | `reject` |
| The proof directory holds no `proof.bin` | `invalid_call` |
| Exit 101, a panic | `no_verdict` |
| Exit 1 with a reason that begins `instance:`: it refuses the instance, which the adapter wrote | the adapter exits non-zero |
| Anything else, an exit code and a verdict that disagree included | the adapter exits non-zero |

In `prove`, `ni-v2-witness` exits 3 when a reply token does not beat every other by the threshold T. The adapter stops and names it as upstream's refusal.

## 3. commitment_id, verifier_files, prover_files

- `verifier_files`: `cm.json`, 44 kB: the 32-byte weight commitment `cm`, its parameters and the layout of the store.
- `commitment_id`: SHA-256 over the verifier files' names and digests, as the other adapters make it.
- `prover_files`, 8.1 GB: the weight store with its Merkle tree, GPT-2's graph, and `made-from.json`, by which `prove` checks that `/models` is what `commit` read.

## 4. Values for system.yaml

One proof directory a request, one part, `proof.bin`, covering the prompt and the reply. `deterministic_proofs` is true: upstream states that the bytes do not depend on the build, the CPU or the thread count, and its smoke test gave the recorded bytes on our rented machine. `forbidden_flags` are the test knobs of upstream's programs.

**The threshold is T = 2^-23**, the one of upstream's specification ([U/docs/PROTOCOL.md](https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/c371242af32a243cbf6c74a368d0dbc1fa99229d/docs/PROTOCOL.md) §0.4). The generator's default is 2^-12, under which the honest prover refuses more near-ties, and a refusal fails RUN (STANDARD.md §5). Over five 512-token test replies (not the rung's prompts) the smallest gap between the two highest logits was 6.9e-4, seen on 2026-12-30.

## 5. Toolchain

Python 3.11, the packages of upstream's `requirements.txt` with their hashes, and the Rust nightly of its `rust-toolchain.toml` (2026-06-28). `tools/convert_gpt2.py` refuses other versions. The image has both of upstream's builds, and `tools/cpu-level.sh` picks one on the host. The AVX-512 build adds `--target x86_64-unknown-linux-gnu` to upstream's command, so that its flags do not reach the build scripts, which run on the machine that builds the image.

## 6. CPU and GPU binding

Upstream sizes its thread pool from the CPU affinity mask and the cgroup's quota (U/docs/BUILD.md §1), so it uses the CPUs the harness binds. The H200 is held and stays idle (STANDARD.md §4.6).

`ni-prove` runs with `BITZ_HUGE=0`, a documented option that changes no byte of a proof. With its default, 2 MB pages, the first full-size run sat in the kernel for 12 minutes on a shared host with fragmented memory (seen once).

## 7. Deviations from upstream's own set-up

- `control_graph.py` calls `convert_gpt2.build` directly, in a C3 or P1 job only: the command refuses any model but the published one.

## 8. Plan

[`plan.yaml`](plan.yaml) names the source of every figure and check. It has no job yet.

## What has run

**Three development sessions, not counted ones,** on 2027-01-01 at this pin: one of each slot, five requests each, through `iproofs run --hosted` in an image built from this Dockerfile on a fork (`ghcr.io/atharvanihalani/approximate-inference-proofs@sha256:00b9f8f8c13955e6183d5c04195717bcaafc47d31f374b19db0d898a49cbcee7`), on three rented H200 machines. The harness bound 15 CPUs of an Intel Xeon Platinum 8570.

| | Slot 1 | Slot 2 | Slot 3 |
|---|---|---|---|
| Held GPU-seconds a reply | 1,574 | 1,628 | 1,600 |
| of which witness | 972 | 984 | 960 |
| of which proof | 568 | 599 | 604 |
| of which writing the reply | 23 | 30 | 25 |
| `commit`, once | 17 s | 18 s | 22 s |
| Peak host memory | 102 GiB | 101 GiB | 102 GiB |
| Proof, mean | 1,790,341 B | 1,788,402 B | 1,791,425 B |
| Proofs accepted by `iproofs reverify` | 5 of 5 | 5 of 5 | 5 of 5 |
| C1, a changed reply token | 9 of 9 refused | 9 of 9 | 9 of 9 |
| C2, a changed prompt token | 3 of 3 refused | 3 of 3 | 3 of 3 |
| C3, the commitment of W′ | 3 of 3 refused | 3 of 3 | 3 of 3 |
| P1, proved with W′ | not run | 3 of 3 refused | not run |

Each trial's untouched twin was accepted. The mean is 1,601 held GPU-seconds a reply (1,574 to 1,628, n = 3).

What was not by the book: the checks ran on other machines than the sessions, after a slip in our job script; for slots 2 and 3 the GPT-2 files were on the checking machine's disk during `reverify`, where the traces show that the verifier opened none; and the machines had 499.3 GiB of free disk where the profile asks 500.

Before the pin moved, on 2026-12-31 (UTC) at `c395393`, whose prover, executor and verifier sources are the same, one 512 + 512 proof made in the image was byte for byte the one that upstream's own commands gave on another machine.

## Open items

1. `system.yaml` has an all-zero image digest until the project's images workflow builds the Dockerfile.
2. No counted session has run, and nothing has run under Docker's own limits (no network, read-only root filesystem).
3. The rung's fidelity scoring has not run on this row's replies.
4. The claim card has not been reviewed by the publisher. It quotes the pin, which says that nothing above 64 + 64 has run end to end.

## Tests

`uv run pytest systems/approximate-inference-proofs/tests`, on any laptop. The programs are [`tests/aip_stub.py`](tests/aip_stub.py), a stand-in written from upstream's source. [`tests/fixtures/statement-512.bin`](tests/fixtures/README.md) is a real file, which the adapter's own `statement.bin` must equal byte for byte.
