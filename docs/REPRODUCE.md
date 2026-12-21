# Reproducing Level 1 v1.0

This guide explains how an outside reader can check the published board from the repository alone. The first part needs only a laptop, with no GPU, no proof bytes, and no external accounts. It confirms that every state, position, and figure shown on [inferenceproofs.ai](https://www.inferenceproofs.ai) follows from the stored run records under the rules of [STANDARD.md](../STANDARD.md). It does not prove that the run records are genuine; that needs the proof bytes (part 2) or a fresh GPU rerun (part 3).

## 1. Recompute (laptop)

### Set up

Clone the full git history rather than a shallow copy: the release is checked at the commit that built it, and the level's beacon round follows the commit that fixed its constants (STANDARD.md §3.2).

```bash
git clone https://github.com/OpenLabAIVerification/inference-proofs
cd inference-proofs
uv sync --frozen
```

### The release, at the code that built it

A published release is a fixed file; later code is not required to rebuild it byte for byte (§12). Check `releases/v1.0/board.json` with the code of tag `v1.0.0`, which built it. There, `iproofs release board v1.0 --check` recomputes the board from `results/v1.0/`, `levels/L1.yaml`, the claim cards, `systems/*/properties.yaml`, and the reference profiles, and compares the output byte for byte with the committed file; `iproofs derive --check` recalculates every derived value of each run and checks for a bit-exact match.

```bash
git checkout v1.0.0 && uv sync --frozen
uv run iproofs release board v1.0 --check
# release board: releases/v1.0/board.json matches
for d in results/v1.0/*/2026-*/; do uv run iproofs --quiet derive --check "$d"; done
# derive: 0 failures (eleven times: four FlashProve, five SASH, two serving)
uv run iproofs fidelity score --rung llama-3.1-8b --release v1.0
uv run iproofs fidelity score --rung llama-4-maverick --release v1.0
uv run iproofs fidelity score --rung llama-3.1-8b --release v1.0 --part teacher-forced
git diff --stat results/        # the fidelity scores rewrite their files in place
git checkout -- results/ && git checkout - && uv sync --frozen
```

When tested on 2026-11-15, the board matched, every derived figure recomputed, and the teacher-forced scores reproduced identically. The matched-prefix scores reproduced every stored number, while the code of that day appended a `step_tests` block to each row that the stored files predate (39 added lines per rung, with no existing values altered).

### The level and its prompts

`iproofs level check` validates the level file, checks every file it references, prints the digests of the constants each rung's records are checked against (§3.1), and checks that `levels/L1-beacon.json` holds a drand `quicknet` round whose `randomness == sha256(signature)` (§3.2).

```bash
uv run iproofs level check
```

You can also regenerate a rung's prompts from the stored beacon round. Each counted run records its slot's prompt digest in `manifest.json` under `workload.prompt_set_digest`, which must match the corresponding `slot-K` digest printed by the command below.

```bash
uv run --extra prompts iproofs level prompts --out /tmp/l1-prompts llama-3.1-8b
# "slot-1": "sha256:616727b6...", the digest SASH's slot 1 session names
```

The commit timestamp reflects the committer's own clock. The level was fixed three times on 2026-11-11, taking a fresh beacon round each time; `levels/L1-beacon.json` records the round in force. The harness does not verify the round's BLS signature itself; you can check it with drand's own client.

### The repository and the site

```bash
uv run iproofs validate --all        # schemas, claim cards, derivations, pins, secrets
uv run python preview/build.py /tmp/preview      # writes the site's data, web/app/data/, again
git status --porcelain -- web/app/data           # empty: the committed data is the built data
cd web && npm ci && npm run cards:build          # the site itself, prerendered into web/app/dist/
```

The committed data is built from the development sessions in `preview/`, which `preview/build.py` places in a copy of the tree; a release's data is written by `uv run iproofs site data --board releases/<release>/board.json`.

## 2. Verify the proofs again (CPU, needs the proof bytes)

The raw proof bytes are not committed to this repository and are not yet public. Each run directory lists the SHA-256 digest of every proof and verifier file in `digests.txt`, while the bytes remain in a private storage bucket.

With the proof bytes, these checks run on a CPU alone:

- Run `iproofs reverify <run_dir>` on a machine without a GPU and without the weights to verify a kept run again (§6.4), then compare its verdicts with `run.json`.
- Run the tampering controls (`iproofs controls <run_dir>`): C1 to C3 change a stored proof's reply, prompt or commitment and verify it again (§6.2); C4 to C8 are optional (§6.3).
- Submit a forgery attempt of your own: any proof the pinned verifier accepts for a commitment, prompt, or reply it ought to reject. Report such a finding through [SECURITY.md](../SECURITY.md).

## 3. Rerun (GPU)

A rerun makes a separate record; it never overwrites a stored run or changes a published board (§12). No outside party has rerun a Level 1 job yet, and the instructions below were not executed while writing this page. [`level-1.md`](runbooks/level-1.md) gives the order of a campaign.

Hardware for each row, from [`reference/v1.0.yaml`](../reference/v1.0.yaml) (§4.6):

- SASH on Llama 3.1 8B (`l1-l31-8b-p512-o512`): `prover-h200-hosted`, one H200 SXM GPU with at least 140,000 MiB of memory, 15 logical CPUs on the GPU's NUMA node (23 in all), 200 GiB of host memory, 500 GiB of free disk, Ubuntu 24.04, Linux kernel 5.19 or newer, and cgroup v2.
- FlashProve on Llama 4 Maverick (`l1-maverick-p512-o512`): the same profile on a larger host with at least 330 GB of available memory for `commit`, a CPU with SHA extensions, and an environment that permits `madvise(MADV_WIPEONFORK)` ([`systems/flashprove/README.md`](../systems/flashprove/README.md) §Machine needs).
- FlashProve 2 (0.20.0) on Llama 4 Maverick: `prover-h200x8-hosted`, under `reference/v1.0.yaml` as every Level 1 run is (the level file names the release), eight H200 SXM GPUs bound, at least 15 logical CPUs on each bound GPU's NUMA node (180 in all), 1,741 GiB of host memory (upstream's own check reads 1.7 TiB), and 4,000 GiB of free disk. Its setup state may not be copied or restored, so setup and the three sessions run in one job on one host, and W′'s site is set up in its own job (§10.5); Lean's programs are built once in an `h200x8` job and loaded by digest; each verify job makes the verifier's own key once (§6.4), and its prompts carry the start token its verifier requires (§3.2).
- Serving baselines (vLLM, §4.5): `serving-h200x1-hosted` for 8B and `serving-h200x4-hosted` (four H200 GPUs) for Maverick.
- Maverick fidelity reference (§7.1): `fidelity-h200x8-hosted` (eight H200 GPUs).
- CPU-only verification again: `verifier-cpu-hosted`, with 16 CPUs and 115 GiB of memory.

To run one session, start a container from the image in `systems/<name>/system.yaml` (`<repository>@<digest>`, matching `system.image.ref` in the run's `manifest.json`) with at least 500 GiB of disk. Gated models need `HF_TOKEN` from your own account in the environment.

```bash
git clone https://github.com/OpenLabAIVerification/inference-proofs && cd inference-proofs
git checkout <harness.git_commit in the run's manifest.json>
uv sync --frozen --extra gpu --extra fetch --extra prompts
export IPROOFS_CACHE=<a directory on the container disk>
python3 docs/runbooks/host-probe.py --profile prover-h200-hosted
uv run iproofs machine-record --hosted --gpu <index> --provider <name> --selftest
uv run iproofs fetch-model l1-l31-8b-p512-o512
uv run iproofs run --system sash --workload l1-l31-8b-p512-o512 --profile prover-h200-hosted \
  --hosted --gpu <index> --provider <name> --level L1 --session <K> --keep-io
```

`--keep-io` keeps the proofs, so you can run `iproofs reverify <run_dir> --hosted --provider <name>` afterward in a container of the same image with no GPU, on a host that never downloaded the weights (§6.4). Compare the numbers with the matching `slot` entry under `rungs[].rows[].sessions[]` in `releases/v1.0/board.json`. The other runs of a rung follow the same pattern: the controls (`iproofs controls`), the fidelity jobs (`iproofs fidelity run`), and the serving baseline.

Three caveats apply to the resulting records:

- Every v1.0 GPU profile leaves its driver version `unpinned`, so every run on these profiles fails PC-DRIVER and sets `harness.nonconforming: true` in the manifest. The published runs record this as well; conformance failures never block a run.
- A different GPU model is its own profile and is never pooled or compared directly with H200 rows. Release v1.0 defines profiles for no other GPU model.
- All counted v1.0 runs executed on Hugging Face Jobs (recorded in `provider` in each manifest). Other providers have not been tested: gVisor blocked FlashProve's `madvise` call (#68), and the verify-without-weights check needs `strace` to trace file opens inside the container (§6.4).
