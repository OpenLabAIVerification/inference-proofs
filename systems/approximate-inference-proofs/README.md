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

**Before the pin moved.** These runs were at upstream's `c395393`, whose prover, executor and verifier sources are the same: the pin adds only `script.reply` and `script.generate --no-model`, which two files of this adapter stood in for. On 2026-12-31 (UTC), the adapter inside an image built from this Dockerfile by the images workflow on a fork (`ghcr.io/atharvanihalani/approximate-inference-proofs@sha256:7698581e29e01a8dcee2b43efdd12ad68eb7073762b8780908528d05c99c9f2e`), as the image's own user on a rented H200 machine (AMD EPYC 9554, 32 vCPUs, 175 GiB). Development runs, called without the harness:

| What | Result |
|---|---|
| `commit` | 10 s; `cm` is the one upstream records |
| One 512 + 512 request, a sample prompt that is not one of the rung's | 1,297 s: reply 38, instance 24, witness 749, proof 486; 1,790,239 bytes; accepted in 11 s |
| Changes to it: first, a middle and the last reply token; the same of the prompt; one bit of the proof | 7 of 7 refused |
| `perturb`, twice | the same change; one committed integer differs, by one step |
| C3 (W's honest proofs, the commitment of W′) | 4 of 4 refused: three at 32 + 32, one at 512 + 512 |
| P1 (proofs made with W′, the commitment of W), at 32 + 32 | 3 of 3 refused; the same proofs are accepted under the commitment of W′ |

C3 and P1 stop at `ni-verify`'s comparison of the proof's `cm` with the pinned one. The day before, upstream's own commands, built from source on another rented machine with the same CPU model, gave the same 512 + 512 proof byte for byte. There the witness step peaked at 30 GiB, the proof at 105 GiB with 103 GB of scratch disk, and `ni-verify` at 2.0 GiB.

## Open items

1. `system.yaml` has an all-zero image digest until the project's images workflow builds the Dockerfile.
2. No counted session has run, and nothing has run under Docker's own limits (no network, read-only root filesystem).
3. The claim card has not been reviewed by the publisher. It quotes the pin, which says that nothing above 64 + 64 has run end to end.

## Tests

`uv run pytest systems/approximate-inference-proofs/tests`, on any laptop. The programs are [`tests/aip_stub.py`](tests/aip_stub.py), a stand-in written from upstream's source. [`tests/fixtures/statement-512.bin`](tests/fixtures/README.md) is a real file, which the adapter's own `statement.bin` must equal byte for byte.
