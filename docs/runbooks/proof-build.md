# Proof build

A machine-checked proof claim counts for the Formally verified criterion only after we record a build of the publisher's named theorem at the row's pinned commit and toolchain (STANDARD.md §8.5). The build is a rung job: it has an entry in `reference/<release>-plan.yaml` (§10) with its flavor, timeout and expected bytes, and `iproofs plan check` prints its cost from the reference prices. This runbook describes the job and how its outcome is recorded.

We run the publisher's own build command without patches. For FlashProve at `9e2bdd8`, that command is `LEAN_ABORT_ON_PANIC=1 lake build Johnson.Goal.Skeleton.SoundOfVerifyAt`, which prints the axiom summary line `'VerifierAndGoals.AtTheName.sound_of_verify_at' depends on axioms: [...]` ([lean/THEOREM.md L445-L457](https://github.com/anthropics/FlashProve/blob/9e2bdd8ff5bf9c62f18263d7dac189b0400b260c/lean/THEOREM.md#L445-L457)). As documented by the publisher (`lean/CHECKING.md` L270-L271, `lean/THEOREM.md` L487), this targeted build trusts Mathlib's downloaded compiled files and does not run a second kernel replay pass.

## Run

[`proof-build.sh`](proof-build.sh) executes inside the digest-pinned Ubuntu base image referenced by `systems/flashprove/Dockerfile`. Running as an unprivileged user, the script installs Lean 4.29.1 from its release archive (verifying the release sha256), clones the pinned commit, checks `HEAD`, runs the publisher's build-file check (`scripts/check.py --only tree`), downloads Mathlib's precompiled cache (failing on an empty fetch), and starts the build under `BUILD_TIMEOUT_S` (set below the job timeout). All output streams directly into `OUT`.

```sh
TS=$(date -u +%Y%m%dT%H%M%SZ); D=runs/$TS-proof-build-flashprove
hf buckets cp docs/runbooks/proof-build.sh hf://buckets/<namespace>/iproofs-dev-runs/$D/proof-build.sh
IMG=docker.io/library/ubuntu@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
hf jobs run --detach --flavor cpu-performance --timeout 8h --name iproofs-proof-build-flashprove \
  -v hf://buckets/<namespace>/iproofs-dev-runs:/upload \
  -e OUT=/upload/$D/out -e IMAGE=$IMG -e BUILD_TIMEOUT_S=25200 \
  "$IMG" bash /upload/$D/proof-build.sh
```

The targeted build on 2026-11-15 finished in 6,388 s on `cpu-performance`.

For the publisher's full check (`MODE=check`, `lean/CHECKING.md` step 5), the script builds the library from scratch, replays the kernel, and audits the named theorems. Its heaviest files use up to 49 GiB per process, and the publisher's reference run took 4 h 26 min on 84 cores and 960 GiB (`CHECKING.md` L83-L105), so this mode needs a machine with roughly 1 TB of memory. Our recorded run on 2026-11-16 used `rtx-pro-6000x4` (92 vCPU, 1,024 GB, 11.00 USD per hour, with the GPUs idle) and settings close to the publisher's:

```sh
hf jobs run --detach --flavor rtx-pro-6000x4 --timeout 21h --name iproofs-proof-check-flashprove \
  -v hf://buckets/<namespace>/iproofs-dev-runs:/upload \
  -e OUT=/upload/$D/out -e IMAGE=$IMG -e MODE=check -e BUILD_TIMEOUT_S=72000 \
  -e LEAN_NUM_THREADS=64 -e WIDE_JOBS=24 "$IMG" bash /upload/$D/proof-build.sh
```

That run took 68,494 s (19 h): roughly 2 h 30 min for the build, followed by kernel replay that ran much slower than the publisher's 2 h 24 min. Because the check cannot resume after an interruption, `BUILD_TIMEOUT_S` should only act as a hang guard. An earlier attempt capped at 23,400 s timed out during kernel replay and wrote no record. The timeout is at least 3 times the slowest measured build on that machine class, set again when the machine changes (§10.2). For a local dry run in Docker (`--platform linux/amd64`), set `SETUP_ONLY=1` to stop right after the publisher's build-file check.

For FlashProve 0.20.0 at `c0b9013` the named theorem is `FV.verify_sound` ([proved/FV/Top.lean L66](https://github.com/anthropics/FlashProve/blob/c0b901329435f3060a9b98720529ef1d5575ae69/proved/FV/Top.lean#L66)), and `MODE=proved` runs the publisher's check of that folder without Charon and Aeneas, `bash proved/check.sh proofs` ([proved/check.sh L6](https://github.com/anthropics/FlashProve/blob/c0b901329435f3060a9b98720529ef1d5575ae69/proved/check.sh#L6)): its text checks, the compilers' MIR, a build of the proofs from nothing on Lean 4.33.1, the walk of the axioms, the replay in Lean's kernel, the tests and the builds' sums. The translation of the Rust (`FV/Gen`) is taken as the publisher prints it, held to the sum of `proved/pins`. Before it the script runs the publisher's own fetches (`lake exe cache get` in `lean/`, `sh proved/build.sh fetch`, `bash proved/check.sh fetch`). After a pass it asks Lean for the theorem's axioms on the compiled files (`#print axioms FV.verify_sound`, from a file outside the tree).

```sh
hf jobs run --detach --flavor cpu-performance --timeout 11h --name iproofs-proof-build-flashprove \
  -v hf://buckets/<namespace>/iproofs-dev-runs:/upload \
  -e OUT=/upload/$D/out -e IMAGE=$IMG -e MODE=proved -e BUILD_TIMEOUT_S=36000 \
  "$IMG" bash /upload/$D/proof-build.sh
```

A record for a row that is not in a release yet goes under `preview/`: `iproofs proof-build record OUT --system flashprove --release v1.0 --out preview/proof-build/flashprove/proof-build.json`; `preview/build.py` puts it in its copy of the tree.

## Record

Download `OUT` from the bucket, then record the build and rebuild the board of the release it belongs to:

```sh
iproofs proof-build record OUT --system flashprove --release <release> [--replace]
iproofs release board <release>
iproofs validate --all
```

The harness derives the record status from the exit code and log output (§8.5):

- `built`: exited 0 and printed the theorem's axioms line.
- `failed`: Lean aborted on its own (for example, a panic converted to an abort by `LEAN_ABORT_ON_PANIC=1`, a stack overflow, or another abort) or exited with a non-zero build error. The criterion is Failed.
- `stopped`: terminated by `BUILD_TIMEOUT_S`, `SIGKILL`, or `SIGTERM` (including out-of-memory kills). The criterion is Not decided.

No record is written if setup failed before the build started, or if a full check failed to reach a verdict on the library (for instance, it ran nothing, exited 2 or 3, or every failed step was a skipped Lake invocation due to insufficient memory at startup, missing Lake calls, or unexpected Lake files). Passing `--replace` lets a full check with a verdict (`built` or `failed`) replace an existing targeted build. A stopped build, a targeted build attempting to overwrite a full check, or a second full check will never replace an existing record.
