# Audit of the zkvm-inference adapter

*This folder's adapter is `systems/zkvm-inference`'s with the model's own lines. This file is that folder's audit as
the maintainers wrote it; its last section lists the changes for Llama 3.1 8B Instruct (2026-12-21).*

The adapter was offered in issue #455. This project audited it on 2026-12-03, before merging it, and changed it where the audit asked (§Changed after the audit). From the merge on it is this project's adapter like any other: the project decides every choice in it.

**What was audited.** The adapter at commit `16fd7823acde5cd929216925fa707a965a95f199`, against upstream at the
pin `b428baf966918c88d967ab99ba1d1b359343deef` and SP1 at tag `v6.10.0` (commit
`d83ed91f96701209613720708f36ffce0e98ed33`). These bytes:

| File | SHA-256 |
|---|---|
| `entrypoint` | `c8125dcbe8d8b98be378b0a83ee9faa9516fef6ee5549335a1ba96292ddf773f` |
| `Dockerfile` | `32af6be139a89dd1c89052bd28f34cc674faecb150cb392d6cf93d60014a2b6d` |
| `inputs.lock` | `222e2d388f250900b7166542f7070637fe656895b5baea0902fbe85bcd6ab44d` |
| `system.yaml` | `afefe986d5ada6d9e764a8f250dac6eff62549188b5cb77ece7d8797cbba89cc` |
| `claim.yaml` | `784f5cb53896f15dc718151a7ac20c39c162387054664fd27d1a25427b4feb7a` |
| `properties.yaml` | `45efa52381248c0d70307f9eee8de57b8571d8ae11a3319ce4116c1193709567` |
| `policy-allow.txt` | `3529c0c4271eceac31dfcb9b64a796b0edd6f9ce8a6c674f4e4cd946ab5c3a91` |

`git diff 16fd7823 -- systems/zkvm-inference` shows every change made since (§Changed after the audit).

**What was not done.** No image was built, no GPU was used and no session ran through the harness. Every time
and size below is the maintainer's, from one run outside the harness, and is marked "reported".

## Result

No rule of systems/README.md or STANDARD.md, and no hard rule of `AGENTS.md`, is broken by a file read here. One
rule of the draft standard below was not followed at `16fd7823` (rule 6, where the reply is made); the adapter
was changed to follow it. The guest program was rebuilt from its sources and is the tracked file (§The guest
program).

## The existing rules

| Rule | Result | How it was checked |
|---|---|---|
| No patch to upstream, no undocumented parameter (rule 1, INV-ADAPTER-1, B4) | holds | Every argument the entrypoint passes was found in upstream's documents at the pin: the converter (`scripts/m1-setup.sh` L91-L92), `intgpt2 commit` (`INTEGRATION.md` L64), `make-request`, `witness` and `prove --prover cuda` (`INTEGRATION.md` L85-L89, `crates/README.md` L361-L384), the verifier (`crates/README.md` L401). The Dockerfile has no `patch` or `sed` over `/src`. SP1's crates come from the crates.io registry at 6.10.0 in the three lockfiles (725 registry entries, none from git or a path) |
| The pin (INV-ADAPTER-2, rule 11) | holds | The pin is the merge commit of upstream's pull request 38. `git archive --format=tar HEAD` at the pin hashes to the digest `inputs.lock` records (recomputed here, git 2.48.1) |
| Every download pinned (B1 to B3) | holds | `iproofs.provenance.dockerfile_problems` reports none. Each SHA-256 of `inputs.lock` was read again at its publisher: Rust 1.99.0 (static.rust-lang.org), SP1's GPU server 6.10.0 (the release asset's digest), protoc 29.4 (downloaded and hashed), NumPy 2.5.5 and safetensors 0.8.0 (PyPI). The base image is the digest `systems/sash` uses |
| No network in a step (INV-ADAPTER-4) | holds | The entrypoint imports no network module and starts only the programs of the image |
| The commitment the verifier checks comes from the harness record (rule 6, INV-ADAPTER-5) | holds | `verify` passes `job["commitment_id"]` to `--commitment`, refuses verifier files that do not match it, and writes the request file from the job's prompt and claimed reply. Nothing is read from the proof folder but `reply.proof` |
| Verdict mapping (STANDARD.md §6.1, INV-ADAPTER-9) | holds | `accept` needs exit code 0 and the line `VERIFIED`; `reject` needs exit code 1 and one of the documented words (`crates/README.md` L411-L425, L660-L661); anything else stops the adapter. Before its verdict the verifier prints the expected program, the expected claim and the proof file's size and digest, nothing from the file's content (`crates/verifier/src/main.rs` L69-L123), so reading the first verdict line is sound |
| Weakening flags (rule 4) | holds | `--any-program` and `--unchecked` are the two options upstream documents as existing "only for the tests of the verifier" (`crates/README.md` L392-L394). `run()` refuses any argument that starts with either, and `main()` refuses every control flag |
| Path safety, proof release (INV-ADAPTER-6, INV-ADAPTER-8) | holds | Paths outside `/io` and `/models` are refused. Each proof is written under `/io/proofs/.tmp-<id>` and renamed once |
| Level 1 duties (STANDARD.md §2, §6.2) | hold | The verifier compares the whole claim, all 512 reply tokens (§2). The reply is `make-request`'s, the integer model's own greedy reply (§2). `perturb` changes one F32 value and stops unless upstream's converter then moves exactly one int8 by one (§6.2). The verifier takes the claimed reply as an input, so `mutate_reply` is not needed (§6.2) |
| Claims follow the documentation (rule 9) | holds | All 9 quotes of `properties.yaml` are in the cited lines at the pin (checked by program, white space folded). All 18 sources of `claim.yaml` were read at their lines. Each value is copied from them or restates them; `coverage.tokens_covered` and `security.notion.verifier` are restatements, not copies. `security.level`, `relation_formal` and the security model are "not stated". No security property is inferred |
| Neutral language, no secrets or hosts (rules 7, 10) | holds | Searched; none found |
| Gates | pass | At `16fd7823`: `ruff check`, `ruff format --check`, `mypy --strict harness/src/iproofs harness/tests`, `iproofs validate --all`, `iproofs level check --frozen`, and `pytest harness/tests systems` (2,037 passed, 16 skipped, 1 expected failure), of which the adapter's 46 tests |
| The image by digest (INV-ADAPTER-3, B7) | not yet | `system.yaml` holds a placeholder digest, so the runner refuses every job until the image is built |

## The draft standard

Nine rules for an adapter's choices, proposed on 2026-12-03 and not part of STANDARD.md. They are written here so this
audit can be read alone.

| # | Rule | Result |
|---|---|---|
| 1 | Use upstream's default. Leave it only for a configuration upstream publishes at the pin as its recommended or recorded one | holds (§Choices) |
| 2 | Every environment variable the adapter sets is in the run record | partly: the four variables are constants of `entrypoint` (`SP1_ENV`, `TMPDIR`), so the adapter commit in the manifest fixes them, and the README lists them. The command log leaves the environment out for every adapter (STANDARD.md §5.2) |
| 3 | No setting that skips a check, unless a source shows the verifier's statement is unchanged | holds. `SP1_WORKER_VERIFY_INTERMEDIATES=false`: read in SP1's source, it turns off the prover's own verification of each shard proof, whose failure is an error the prover retries (`crates/prover/src/worker/config.rs` L64-L68, `prover/core.rs` L670-L680). The final proof is verified by `intgpt2-verify` as before. Upstream says the same (`INTEGRATION.md` L137-L138) |
| 4 | The workload fixes how many requests a proof holds, never the adapter | holds: `shape.batch_size` is 1 in `l1-gpt2-p512-o512`, set before this system, and `prove` refuses another |
| 5 | Work that depends on the model runs in `setup` or `commit`; work that depends on a request runs in `prove` | holds: `commit` converts and hashes the weights; `setup` does nothing. Each `intgpt2-sp1 prove` call sets up SP1's key again (about 11 s, reported): upstream's command keeps no prover between calls |
| 6 | The reply is made in a phase of its own, with §4.3 marks, where upstream allows it | not followed at `16fd7823`, where each reply was made inside `prove` just before its proof and the adapter reported the phase itself (27 s of 2,680 s for one request were not proving, reported). `make-request` is its own command, so the adapter now makes every reply before the first proof, between the two marks: holds after the change |
| 7 | `verify` does nothing but write the verifier's inputs and call it | holds |
| 8 | Each optional subcommand that is not built is listed with its reason and the figure that prints "not measured" | holds: `logprobs` and `score` (README §Subcommands). Upstream's documented commands at the pin are `commit`, `make-request`, `request`, `witness`, `greedy` and `digests`: none scores a given reply position by position |
| 9 | The README has one table of the choices | added here (§Choices) |

## Choices

| Choice | What upstream offers at the pin | What the adapter takes | Why | Figure it can move |
|---|---|---|---|---|
| Prover | `cpu` (default), `cuda`, `mock` | `cuda` | the rung's profile is one H200; upstream's GPU figures use it (`crates/README.md` L383-L384) | prove time |
| Proof kind | `compressed` (default), `core` | the default | the verifier accepts compressed proofs only (`crates/README.md` L416) | proof size, verify time |
| SP1 settings | SP1's defaults: verify intermediates `true`, fixed key `false`, 4 core workers | `false`, `true`, 8 | upstream's "fastest recorded configuration", the one of its published figures (`INTEGRATION.md` L130-L138, L164-L166) | prove time |
| Requests in a proof | 1 to 256 | 1 | the workload's `shape.batch_size` | cost, proof size and verify time per reply |
| Where the weights are converted | no rule | `commit` | the file depends on the model alone | the one-time work (§4.2) |
| Where the reply is made | `make-request`, its own command | every reply before the first proof, between the §4.3 marks | rule 6 above | the generation and proving split, now timed by the harness |
| Guest program | built with SP1's toolchain, or the tracked files of `programs/` | the tracked file, checked against `program.txt` | upstream's documented route without the toolchain (`programs/README.md`) | none |
| Converter's Python | a uv environment, Python 3.14 | the image's Python 3.12 with the same NumPy 2.5.5 and safetensors 0.8.0 wheels | an offline build | the commitment, if floating point differs |
| `TMPDIR` | unset | `/io/work/tmp` | SP1 runs its executor from there, and a runner's `/tmp` may forbid running files | possibly prove time |

## Changed after the audit

- **`entrypoint`.** `prove` makes every reply first, between the marks `generation.start` and `generation.end`
  (rule 6), then each request's hints and proof as before. No argument to upstream changed. A test checks the
  order and the marks. The harness needs no entry for this system in `GENERATION_PHASES`.
- **`claim.yaml`, `properties.yaml`.** Header comments only: they no longer say the files were not reviewed.
  No value, quote or source changed.

## The guest program

A proof is about one compiled program, named by its hash. Upstream tracks that compiled file,
`programs/intgpt2-guest` (206,464 bytes, SHA-256
`7a0edb4884947c4f130abf306d0d6824838587b7113274ca730d7afe5b2b08ae`, as `crates/verifier/program.txt` records),
next to its sources, and the image uses the tracked file. Upstream built it on its development machine and had
not tried another machine ("whether another machine builds the same program was not tried",
`crates/sp1/build.rs`).

This project built the guest from the sources at the pin on 2026-12-03, twice, by upstream's own build script
(`crates/sp1/build.rs`, SP1's toolchain 6.10.0, `cargo-prove` at `d83ed91`, the tracked file never placed):

| Where | Rust | Result |
|---|---|---|
| macOS 15.7.3, arm64 | 1.99.1 | 206,464 bytes, SHA-256 `7a0edb48…08ae`: the tracked file, byte for byte (`cmp`) |
| a clean Ubuntu 24.04 container, Linux arm64 | 1.99.0 | 206,512 bytes, SHA-256 `ea1d7df82b76f17066c886389192305f69d166cf43aec532a68ed56ed745709b`: another file |

So the tracked file is what the sources at the pin compile to, on macOS arm64. The build does not give the
same bytes on Linux: the two files hold the same number of strings of 6 characters or more (1,453), and every
string that differs is a name the compiler makes (a crate hash in a symbol, the label of an anonymous constant,
the name of a codegen unit; one more text, `hints di`, is the same in both with another byte before it). A
file built on Linux cannot stand in for the tracked one: `prove` refuses to start with a guest that is not the
recorded one, and the verifier refuses its proofs (`program`). The image therefore keeps using the tracked
file, which is upstream's documented route (`programs/README.md`).

## To confirm on the first run

- The commitment `commit` writes in the image equals upstream's recorded one for GPT-2 124M (`9143b1e2…500a`,
  `tests/expected/gpt2-int.digests.txt` at the pin). The converter uses floating point, and the image's Python
  differs from upstream's.
- The verifier fixtures of `tests/fixtures/verifier` equal the output of the verifier built in the image.
- `/dev/shm` use (3.34 GiB at peak, reported) and the bound GPU being index 0 on a one-GPU job.

## What changed since the audit (2026-12-14)

The audit above stays as written: it is of the adapter for v0.1.0, at pin `b428baf`. On 2026-12-14 the adapter
was moved to build B, upstream's `v0.2.0` design, by zkvm-inference's owner, for the maintainers' review. No
image was built, no GPU was used and no session ran through the harness.

- **The pin.** `b428baf` is now `a9c634a314c826981f11b99a77555dcd75c5550e`, the commit upstream's `v0.2.0` is to be
  tagged at. `git archive --format=tar` at the pin hashes to `3079360a…f3f703`, which `inputs.lock` records. The
  same method gives `d136ed0c…`, the digest of the old pin.
- **Upstream calls.** The first design's `intgpt2 commit`, `make-request`, `witness`, `intgpt2-sp1 prove` and
  `intgpt2-verify` are now `tensor model-root`, `tensor model-request`, `tensor card-prove … 28`,
  `tensor card-sp1-prove … cuda` and `tensor-model-verify` (`INTEGRATION.md` L54-L89, `crates/README.md` L980-L986
  and L1165). The converter call is unchanged.
- **The commitment.** It is `R`, the root `tensor model-root` prints, not the file's SHA-256 `H`. `commit` requires
  GPT-2 124M's description and `H` equal to the file's own SHA-256. `commitment.txt` holds `R`, `H`, the semantics
  and the description's SHA-256. The prover files add `R`'s saved tree (`W.r`, about 1 GiB).
- **The proof.** One part, `full.sp1`. The tensor proof and the claim are deleted before the release; they stay
  with the prover (`INTEGRATION.md` L74).
- **SP1 settings.** The three `SP1_WORKER_*` variables of the first design's recorded configuration are gone. Build
  B's per-request commands set none (`INTEGRATION.md` L69-L72), and M34's proof was made with none.
- **Verdict words.** These are build B's (`crates/tensor-model-verifier/src/lib.rs` L136-L160). `REFUSED request`,
  which the first design's verifier printed and the adapter read as `invalid_call`, no longer exists: `H` is
  printed and not compared (`main.rs` L10-L14).
- **The image.**
  - One input is new: SP1's toolchain `succinct-1.96.0-64bit-v3`, SHA-256 `23905647…68ce07`, equal to the
    digest its release gives for the asset (read 2026-12-14).
  - The toolchain builds the two smaller guests, which `tensor-host` embeds and `programs/` does not track.
  - The guest a proof is about, `tensor-model-guest`, is the tracked file, checked by
    `scripts/place-programs.sh --check`.
  - `tensor` is built with the features `card,cuda` for `sm_90`, for `x86-64-v3` (README, Deviations).
  - The build checks that `tensor model-program` prints `program.txt`'s bytes, SHA-256 and key hash, and that
    `tensor-model-verify program` prints `program.txt` itself.
  - The build steps run with no network.
- **The guest program, built again.** On the laptop (macOS 15, arm64), SP1's build of the three guests from the
  pin gave `tensor-model-guest` of 1,609,104 bytes, SHA-256 `cfcd7e44…706052`: the tracked file. A Linux build was
  not tried. As at the audit, the image uses the tracked file.
- **Fixtures.** `tests/fixtures/verifier` was captured again on 2026-12-14 with `tensor-model-verify` built at the
  pin, on M34's proof (`INTEGRATION.md` L106). `other-commitment` and `request-mismatch` are gone, and
  `other-root` and `other-h` are new (their README).
- **`claim.yaml`, `properties.yaml`.**
  - Both were read again at the pin.
  - Integrity rests on the bound of D-026, which upstream's maintainer took on 14 Dec 2026, quoted from
    `SECURITY.md` L36-L45.
  - Trust rests on `SECURITY.md` L10-L11.
  - Every quote of `properties.yaml` was checked by a script to be a substring of the lines its link names.
  - `iproofs.glyph` gives Integrity Partly met, Confidentiality Not met, Formally verified Not met and Trust Met.
- **`plan.yaml`.**
  - The standard is `d5027ef6`, and the configuration is build B's.
  - Every figure and check has evidence.
  - The jobs are three counted sessions of build B. The re-verify jobs of v0.1.0's sessions were dropped.
  - `iproofs plan check --job session-N` passes for each.
- **`system.yaml`, `Dockerfile.adapter`.** The image, its base and the identity are the maintainers' to fill in,
  and are marked so.

### 2026-12-15: the pin at the tag `v0.2.0`, sessions, two builds

- **The pin.** `a9c634a` is now `cc176ff8f9d024508f1849c0fd0a8cddcad2a100`, the commit upstream's tag `v0.2.0`
  names. `git archive --format=tar` at the pin hashes to `c40ea7a7…6e29c4a`, which `inputs.lock` records; the same
  method gives `3079360a…f3f703` at `a9c634a`. Every link moved to the line range where the same lines stand at the
  pin, found by their content. Three quoted passages changed upstream and were read again: `SECURITY.md` L47-L48 and
  `README.md` L26-L27 now give the level in D-029's sentence, which `claim.yaml`'s `security.level` quotes.
- **`prove`.** The replies are written in parallel, one `tensor model-request` process each, up to the host's CPUs
  (`INTEGRATION.md` L91-L96). The requests are proved in one `tensor card-session` (L74-L89), which sets up the
  weights, `R` and SP1's key once and writes each proof as soon as it is made; the adapter streams the session's
  lines and releases each proof by an atomic rename. The tensor proofs are those of `card-prove`, byte for byte.
- **Two builds.** The image holds `tensor` for x86-64-v3 and `tensor-v4` for x86-64-v4, built with `--target` so the
  v4 flags never reach a build script. `prove` runs `tensor-v4` when `/proc/cpuinfo` has `avx512f`, `avx512bw`,
  `avx512cd`, `avx512dq` and `avx512vl`; the build's own checks use `tensor`. The tests point `IPROOFS_CPUINFO` at a
  file of their own, so the runner's CPU never chooses.
- **One session on an H200, as a test, not a benchmark session** (upstream's record `research/runs/M35-h200.md`).
  The image built on the machine; the job ran a session of five requests and exited 0; the phases summed to the
  prove call within 0.1 %; five proofs verified in the image with no GPU and no network; C1, C2 and C3 were refused,
  and P1's three proofs were refused on a CPU host. Of the items below: `R` and `H` were `96361072…5e687777` and
  `9143b1e2…d93500a`; `R_from=saved`; the verifier's output in the image equalled the fixtures; request 0's tensor
  proof took 31.480 s with the x86-64-v3 build and 27.850 s with the x86-64-v4 build, the same proof.
- **The image on a hosted runner.** `images.yml`'s build steps built the image at the fork's commit `d5d8de30`; no
  image was pushed.

### To confirm on build B's first run

- `R` and `H` from `commit` in the image equal `96361072…5e687777` and `9143b1e2…d93500a`. The converter uses
  floating point.
- `prove` reads `R` back (`R_from=saved`); the adapter warns otherwise.
- The verifier fixtures equal the output of the verifier built in the image.
- What `x86-64-v3` costs against a build for the machine's own CPU.

## Changes for Llama 3.1 8B Instruct (2026-12-21)

The folder was copied from `systems/zkvm-inference` at `195e5390` and changed where the model differs. Nothing above
was changed: its conclusions are about GPT-2's adapter at its pins. `git diff --no-index systems/zkvm-inference
systems/zkvm-inference-8b` shows every change. They are:

- **The pin.** `cc176ff` (`v0.2.0`) is now `d39235e372b84e169586e647530b1fdd5039d97a` (`v0.3.0`), the merge of
  zkvm-inference's pull request 72, whose tree is its head `73e8f7e`'s. `git archive --format=tar` at the pin hashes
  to `40669958…7067771a`, which `inputs.lock` records; the same method gives `c40ea7a7…6e29c4a` at `cc176ff`, as
  recorded there before. Every link moved to the line range where the same lines stand at the pin, found by their
  content. The passages that changed were read again: `SECURITY.md` L47-L56 (the bound for Llama 3.1 8B and Llama
  3.1 8B Instruct, and D-029's sentence), `INTEGRATION.md` L143-L149 (the verifier and the batch of one) and
  L212-L217 (this model's session settings, to which `v0.3.0` adds the rehearsal's time), and
  `crates/tensor-host/src/card.rs` L553-L558 (the public values' check). The build's toolchains are the same; the
  guest program is M37's, and `crates/tensor-host` uses two more crates already in its `Cargo.lock`. From `7f02672`,
  at which the rehearsal in README.md's "Expected run times" ran, `v0.3.0` changes documents and upstream's own
  checking scripts (`model/m44_instruct.py`, `model/public.py`, `tests/stage4/test_m44.py`), none of which the
  image builds or runs.
- **The start's fixed work.** As upstream's `ca0aa35f` did for GPT-2's row: `system.yaml` names `session_setup` in
  `fixed_phases`, README.md says so before "P1 (§6.2)", and `plan.yaml`'s figures 1, 3, 5 and 7 follow. At the pin,
  `card-session`'s passage is `crates/tensor-host/src/card.rs` L567-L576 and L815-L835.
- **The model.** `commit` runs upstream's converter for Llama 3 (`intgpt2.llama3.convert`, as `scripts/m30-setup.sh`
  L244-L245 runs it) on the four safetensors files and their index. The integer file is
  `llama3-8b-instruct-int.bin`, and the semantics `intllama3-v1`.
- **The description.** Every `tensor` call gets `DESCRIPTION=/src/descriptions/llama-3.1-8b-instruct.txt`. `commit`
  requires `model-root` to print that file's SHA-256, `afb0b945…986d`, and `verify` passes `--description` with the
  same file. The Dockerfile checks its SHA-256 and that `intgpt2.llama3.convert` imports.
- **The session's settings.** `card-session` gets `CARD_TREES=card CARD_WITNESS=card CARD_MEMORY=21 CARD_SP1=overlap`
  (`INTEGRATION.md` L195-L196, L212-L217).
- **`perturb`.** One BF16 weight of `model.layers.0.self_attn.o_proj.weight` (row 0) in place of GPT-2's F32 change,
  and no conversion. The one-int8 property was checked once on a laptop with upstream's converter: the integer files
  differ in byte 33,554,270 alone (README.md, "The MODEL check's weight change"). In C3, `commit` of W′ holds the
  converted file to W′'s SHA-256 when the record's shard digests are the one-time check's; the record holds
  adapter-job/1's fields only.
- **`prove`'s phases.** With `CARD_SP1=overlap`, one request's SP1 proof runs beside the next one's tensor proof, so
  the two times overlap: they are parts (`session_requests__tensor_proof`, `session_requests__sp1_proof`) of one
  phase, `session_requests`, and the whole phases sum to the call (§4.3; `harness/src/iproofs/derive.py`, `PART`).
- **`info`** names the system `zkvm-inference-8b`.
- **`system.yaml`.** `name`, `workloads` and `w_prime`, and an image placeholder (all zeros, NOT BUILT): the image,
  its base and the row's identity are the maintainers'.
- **`claim.yaml` and `properties.yaml`.** `SECURITY.md`'s sentences for Llama 3.1 8B Instruct beside the bound; the
  number format's sources from SPEC-0005; the precision as the 8 bits SPEC-0005 states for each weight, since
  `iproofs.formats` computes the row multipliers for GPT-2's shapes only (with them, 8.0065 bits a weight, derived).
- **`plan.yaml`.** The configuration lines for this model, the limits and the jobs; every figure that rests on a
  stored run is null.
- **The tests.** Renamed (`zkvm8b_*`), 73 on small synthetic BF16 models through the stub; GPT-2's verifier fixtures,
  of an older program, are not copied.
- **Outside the folder** (a separate commit): `levels/L1.yaml` (the model change for `zkvm-inference-8b`, and the
  rung's workloads), `workloads/l1-l31-8b-p512-o512.yaml` (its systems) and `.github/workflows/images.yml` (the
  system to build).

### To confirm on this row's first run

- `R` and `H` from `commit` in the image equal `611d9569…ac0541` and `160e55c9…bfa5d5`. The converter uses
  floating point.
- `perturb`'s digests equal the table of README.md, and the harness's digest of W′ is `w_prime`.
- `prove` reads `R` back (`R_from=saved`), and the prove call's time, against M44's 2,396.0 s on 16 CPUs (README.md, "Expected run times").
