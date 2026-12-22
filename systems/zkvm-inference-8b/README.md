# zkvm-inference adapter for Llama 3.1 8B Instruct

[zkvm-inference](https://github.com/darshankabariya/zkvm-inference) proves that the integer version of a model
gave this reply to this prompt under greedy decoding. This adapter runs its build B on Level 1's Llama 3.1 8B rung,
workload `l1-l31-8b-p512-o512`, with the model the workload pins, Llama 3.1 8B Instruct. It is a second row of the
same prover: [`systems/zkvm-inference`](../zkvm-inference/README.md) runs it on GPT-2's rung, and this folder is that
one with the model's own lines, listed in [`AUDIT.md`](AUDIT.md). In build B, upstream's own prover commits to every
value of the model's forward pass and proves its tensor work on a GPU; a program inside SP1 6.10.0 verifies that
tensor proof; and SP1 proves the program's run. A verifier with no GPU and no weights checks the one SP1 proof
([README.md L5-L8](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/README.md#L5-L8)).
Upstream is licensed MIT or Apache-2.0
([`LICENSE-MIT`](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/LICENSE-MIT),
[`LICENSE-APACHE`](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/LICENSE-APACHE)).
Llama 3.1 8B Instruct is Meta's model, released under Meta's Llama 3.1 Community License Agreement; whoever runs
upstream's `scripts/m30-setup.sh` is bound by it.

Upstream is pinned at `d39235e372b84e169586e647530b1fdd5039d97a`. Every link below is at the pin. The program it
proves is the one `crates/tensor-model-verifier/program.txt` records, M37's, one program for every model a
description names: 1,622,640 bytes, SHA-256 `c3bb3e474eaded855d65387e0df68bb8ec6b4b42f1a8ec8f3986e292ce892325`,
verifying key hash `0x00b544c08ef6f5e192b995fe71e2c638ddaae50e5786c5ba4d1358f18c2f941a`
([program.txt L1-L19](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-model-verifier/program.txt#L1-L19)).

## Subcommands and upstream calls

Every `tensor` call runs with `DESCRIPTION=/src/descriptions/llama-3.1-8b-instruct.txt`, the description upstream
names for this model ([INTEGRATION.md L186-L199](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L186-L199)).

| Subcommand | Upstream tools and every argument (at the pin) |
|---|---|
| `info` | none |
| `setup` | none. Everything the steps need depends on the weights, so `commit` makes it. A session that reuses a setup restores `/io/state` after `setup` and refuses one that holds files (`harness/src/iproofs/setups.py`) |
| `commit` | `python3 -m intgpt2.llama3.convert --model /models/model.safetensors.index.json --config /models/config.json --calibration <convert>/calibration/llama3.calibration.tokens.txt --n-ctx 1024 --out /io/state/llama3-8b-instruct-int.bin --report /io/state/llama3-8b-instruct-int.report.json`, upstream's converter for Llama 3, as `scripts/m30-setup.sh` runs it ([L244-L245](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/scripts/m30-setup.sh#L244-L245)); then `tensor model-root /io/state/llama3-8b-instruct-int.bin`, which checks the file against the description, prints `R` and the file's SHA-256 `H`, and saves `R`'s tree beside the file as `llama3-8b-instruct-int.bin.r`, 1,073,742,136 bytes (measured on a laptop), where each request reads it back ([INTEGRATION.md L57-L66](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L57-L66)). The adapter requires the printed description to be Llama 3.1 8B Instruct's (SHA-256 `afb0b945…986d`) and `H` to equal the file's own SHA-256. With `setup_state` (a reused setup), the restored file's `R` must be the setup's commitment; nothing is converted. In C3's commit of W′, when `perturb`'s record holds the one-time check's shard digests, `H` must be that check's W′ file (see [The MODEL check's weight change](#the-model-checks-weight-change-perturb)) |
| `prove` | first, for every request `i`, between the marks `generation.start` and `generation.end` (§4.3): `tensor model-request W /io/work/prompt-i.txt ri 512 512`, which writes the integer model's greedy reply into a request file, one process a reply, all at once up to the host's cores ([INTEGRATION.md L127-L132](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L127-L132), [L209-L211](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L209-L211)); then one `CARD_TREES=card CARD_WITNESS=card CARD_MEMORY=21 CARD_SP1=overlap tensor card-session W 28 /io/work/session cuda /io/work/request-0.txt …` ([INTEGRATION.md L77-L92](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L77-L92), [L195-L196](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L195-L196), [L212-L217](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L212-L217)). It loads `W` and the saved `R` and sets SP1's key up once, then makes each request's tensor proof on the card and SP1's compressed proof of the guest's run, writing `K.proof`, `K.claim` and `K.sp1` under temporary names and renaming them. On its line `card_session_request index=K`, `prove` moves `K.sp1` into `/io/proofs/.tmp-req-K/full.sp1`, renames that folder to `req-K`, and deletes the tensor proof and the claim, which stay with the prover ([INTEGRATION.md L134](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L134)). `prove` stops unless each `card_sp1_prove` line says `public_values_equal_claim_C_description=yes` ([card.rs L553-L558](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-host/src/card.rs#L553-L558)). `tensor` is the x86-64-v4 build where the CPU has its AVX-512 flags, else the x86-64-v3 build (see [Deviations](#deviations-from-upstreams-measuring-setup)); the command log names the one that ran. It sets no SP1 variable. `TMPDIR` is `/io/work/tmp` for `card-session` (see [Machine needs](#machine-needs)). The phases are the session's set-up, its requests and the rest of the call, which sum to the call; with `CARD_SP1=overlap` one request's SP1 proof runs beside the next one's tensor proof, so their times are parts of the requests' phase (`session_requests__tensor_proof`, `session_requests__sp1_proof`) |
| `verify` | `tensor-model-verify --proof <proof_dir>/full.sp1 --request /io/verify/request.txt --root <commitment_id> --description /src/descriptions/llama-3.1-8b-instruct.txt` ([INTEGRATION.md L143-L149](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L143-L149), [L197-L198](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L197-L198)). The request file is written from the harness's prompt and claimed reply, with `H` from `commitment.txt` on its `commitment` line. The verifier prints that line and does not compare it ([main.rs L10-L14](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-model-verifier/src/main.rs#L10-L14)); `R` is what binds the weights, and the description's SHA-256, which the verifier compares with the file it is given, binds the model's shape |
| `perturb` (§6.2) | none: it writes one BF16 value into a copy of `/models`. See [The MODEL check's weight change](#the-model-checks-weight-change-perturb) |

Not built:
- `logprobs`. llama.cpp cannot load the committed file, so KL prints "not measured".
- `mutate_reply` (§6.2). Not needed: the verifier takes the claimed reply as an input.

## Verdict mapping

The verifier's last line is `VERIFIED`, or `REFUSED` with a word and the reason. It exits 0 on `VERIFIED`, 1 on
`REFUSED`, and 2 if it could not start
([main.rs L22-L24](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-model-verifier/src/main.rs#L22-L24)).
The adapter reads the verdict from the first line of standard output that is `VERIFIED` or starts with `REFUSED `.
Nothing before it comes from the proof file, and a reason can quote the file over more than one line.
`raw_last_line` is the last line, cut to the schema's 4,096 characters.

| Exit | Verdict line | Verdict |
|---|---|---|
| 0 | `VERIFIED` | `accept` |
| 1 | `REFUSED <word>: ...`, where the word is `file`, `version`, `kind`, `shape`, `program`, `exit-code`, `public-values`, `proof`, `not-a-claim`, `claim-version`, `claim-mode`, `claim-root`, `claim-semantics`, `claim-requests`, `claim-prompt`, `claim-reply` or `description` ([lib.rs L136-L160](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-model-verifier/src/lib.rs#L136-L160)) | `reject` |
| 2 | could not start (for example, no proof file) | `invalid_call` |
| other | anything else | the adapter exits non-zero (no verdict guessed) |

The mapping is GPT-2's row's: the verifier, its words and its exit codes are the same at this pin, and
`systems/zkvm-inference/tests/fixtures/verifier` holds the real verifier's output for each row but the last, on a
GPT-2 proof. This folder's tests run the mapping through the stub.

## Commitment, verifier files and prover files

- **`commitment_id`.** `R`, the 64 hex digits `tensor model-root` prints: the root of the tensor commitment to the
  integer weights file
  ([SPEC-0001 L165-L174](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/specs/SPEC-0001-claim.md#L165-L174)).
  For upstream's Llama 3.1 8B Instruct file it is `611d9569…ac0541`, and `H` is `160e55c9…bfa5d5`
  (measured upstream on a laptop, [INTEGRATION.md L201-L205](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L201-L205)).
- **`verifier_files`.** `commitment.txt`, which holds `R`, `H`, the semantics identifier `intllama3-v1` and the
  description's SHA-256. `verify` checks the file against `commitment_id`. The verifier needs one more file, the
  description, which the image holds at `/src/descriptions/llama-3.1-8b-instruct.txt` (its SHA-256 is checked when
  the image is built).
- **`prover_files`.** The integer weights file, 8,038,383,436 bytes, and `R`'s tree beside it, 1,073,742,136 bytes.
- **Proof directory.** One part, `full.sp1`, read whole by the verifier: 1,276,797 bytes for each of M43's proofs of
  Llama 3.1 8B (measured upstream,
  [M43-h200.md L323](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M43-h200.md#L323)).

The converter uses floating point, so another machine may write a file that differs in a few integers, with
another `H` and another `R`. Two conversions on upstream's laptop gave the same bytes (INTEGRATION.md L203-L204).
Every step of a session reads the file `commit` wrote, so a session is consistent with itself.

## Values for `system.yaml`

- `granularity: request`, `tokens_covered: prompt_plus_output`. One proof per request, covering its prompt and its
  512 reply tokens ([SPEC-0001 L28-L37](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/specs/SPEC-0001-claim.md#L28-L37)).
- `incremental_proofs: true`. Requests are proved one after another, and each proof is released when the session
  prints its line.
- `deterministic_proofs: false`. Upstream does not state whether two proofs of one request are equal.
- `verify_reads: all`. The one part is read whole.
- `w_prime`. The harness's digest of the model files `perturb` writes (see below).
- `forbidden_flags: --any-program, --unchecked`. These are the first design's options that exist only for the
  verifier's tests
  ([crates/README.md L414-L416](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/README.md#L414-L416)).
  Build B's commands have none. `tensor-model-verify` takes `--proof`, `--request`, `--root` and `--description`
  ([main.rs L33](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-model-verifier/src/main.rs#L33)),
  and the adapter passes `--description` with this model's file only. The adapter still refuses a call that
  carries one of the two flags.
- `image`. A placeholder: the maintainers build the image and set its digest, base and the row's identity.

### One proof per request

Build B's guest takes a batch of one
([INTEGRATION.md L148-L149](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/INTEGRATION.md#L148-L149)).
`prove` refuses a batch size other than 1.

## Image and toolchain versions

The Dockerfile is GPT-2's row's, with the pin moved. Between the two pins the toolchains are the same; the tracked
guest program is M37's, and `crates/tensor-host` uses two more crates, `rayon` 1.12.0 and `slop-koala-bear` 6.10.0,
both already in its `Cargo.lock` at those versions.
- Rust 1.99.0.
- SP1's toolchain `succinct-1.96.0-64bit-v3`, the one SP1 6.10.0 installs, to build the two guests the image does
  not take from `programs/`: `tensor-guest` and `tensor-full-guest`. `tensor-host` embeds all three at compile
  time. The third guest, `tensor-model-guest`, the one a proof is about, is upstream's tracked
  `programs/tensor-model-guest`, checked against `program.txt` by `scripts/place-programs.sh --check`. After the
  build, `tensor model-program` must print `program.txt`'s bytes, SHA-256 and verifying key hash, and
  `tensor-model-verify program` must print `program.txt` itself.
- protoc 29.4.
- SP1's GPU server 6.10.0, with its SHA-256 checked.
- SP1 6.10.0, through the crates' `Cargo.lock`.
- NumPy 2.5.5 and safetensors 0.8.0, from `convert/uv.lock`.
- CUDA 12.9's base, with the card's code built for `sm_90`, the H200's.
- The build checks `descriptions/llama-3.1-8b-instruct.txt`'s SHA-256 and that `intgpt2.llama3.convert` imports.

Every download is pinned: by SHA-256 in `inputs.lock`, through a `Cargo.lock`, or, for the Ubuntu packages, at an
exact version (PIN-5). The build runs with no network.

## Deviations from upstream's measuring setup

- **The CPU target.** Upstream builds `tensor` on the proving machine for its own CPU (`-C target-cpu=native`), so
  that SP1's field has its packed form there
  ([BUILDING.md L635-L638](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/BUILDING.md#L635-L638)).
  The image is built once, on the images workflow's runner, so it holds two builds of `tensor` from the same
  source: `tensor` for `x86-64-v3`, which runs on every hosted CPU and on the runner, where the build runs its own
  checks with it, and `tensor-v4` for `x86-64-v4`. The entrypoint runs `tensor-v4` when the first CPU of
  `/proc/cpuinfo` has `avx512f`, `avx512bw`, `avx512cd`, `avx512dq` and `avx512vl`, as the hosted H200s' Xeons do.
  The tensor proof is the CPU prover's word for word whichever build makes it.
- **The guest programs.** `tensor-model-guest` is upstream's tracked file. The two smaller guests are built in the
  image with SP1's toolchain. Only `tensor-model-guest`'s hash is in a proof.
- **The converter's Python.** Python 3.12, with the NumPy and safetensors wheels unpacked beside it.
- **`TMPDIR`.** `/io/work/tmp` (see [Machine needs](#machine-needs)).

## Machine needs

- **The GPU.** SP1 6.10.0 starts its GPU server with `CUDA_VISIBLE_DEVICES=0`, whatever the prover inherits. So
  `prove` refuses to start when another GPU is bound: a hosted run binds GPU 0. In a container, the bound GPU is
  device 0.
- **`/dev/shm` and `/tmp`.** As GPT-2's row: SP1's executor keeps the guest's memory in `/dev/shm`, and SP1 6.10.0
  writes its native executor into the temporary folder and runs it from there, so `card-session` gets
  `TMPDIR=/io/work/tmp`.
- **Memory.** At its highest sample, a session of Llama 3.1 8B held 121,918 MiB of the H200's 143,771 (95,742 MiB
  for `tensor` and 26,176 MiB for SP1's server), and the host's highest resident memory was 13.8 GiB (measured
  upstream, [M43-h200.md L717](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M43-h200.md#L717)).
  The converter took 10.6 GB of resident memory on a laptop (measured). `CARD_MEMORY=21` holds 21 of the 32 blocks
  on the card, so that the engine and SP1's server fit (INTEGRATION.md L212-L217).
- **Disk.** A session job holds the model files (16 GB), W′'s copy (16 GB), two integer files (8 GB each) and two
  trees (1 GiB each): about 50 GB (derived).
- **The verifier** needs no GPU and no weights: 0.046 s for one of M43's proofs on the H200 machine (measured
  upstream, [M43-h200.md L639](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M43-h200.md#L639)).

## Expected run times

**What upstream measured for a session of Llama 3.1 8B** (M43: one H200, 20 Dec 2026, five requests of 512 + 512
with the base model's weights, at 21 blocks held; not a benchmark session):
- the session, `card-session` from start to end: 1,268.535 s, of which the set-up took 18.750 s
  ([M43-h200.md L623](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M43-h200.md#L623));
- a reply of the session: 250.0 s with the set-up marked, 253.7 s with it divided (derived there, L694).

**What upstream measured for a session of this entrypoint** (M44: one H200, 16 CPUs, 21 Dec 2026, one session of
five requests run the way the benchmark's hosted run starts it, the image built on the machine by `images.yml`'s
command, at the previous pin `7f02672`; not a benchmark session;
[M44-instruct-8b.md L322-L353](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M44-instruct-8b.md#L322-L353)):
- `commit`: 1,228.2 s, of which the conversion took 585.1 s and `R` 643.1 s;
- the prove call: 2,396.0 s, of which the five replies, written at once between the marks, took 1,098.0 s;
- proving a reply, from the call's start to the last proof's release less the replies, over five: 259.5 s, which
  holds the session's set-up and the loading of the weights;
- the card's memory at most 120,393 MiB; `verify` through this entrypoint, 0.054 s a proof.

All are measured upstream, the per-reply time derived there by the harness's formulas. The machine had fewer CPUs
and less memory than the standard asks (23 CPUs, 200 GiB), so the harness marked the run non-conforming.

One reply written by `model-request`, 512 + 512 on one core: 552.115 s (measured upstream on another machine,
[M31-llama3-8b.md L709](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/research/runs/M31-llama3-8b.md#L709)).
The five replies are written at once. Converting the
model took 522 s on a laptop (measured). The Instruct model and the base model have one statement and differ in
their weights, which `R` names (INTEGRATION.md L206-L208). The held time between calls is not in these. The
benchmark's own run decides the row's figures.

## Level 1

### The reply (§2)

`model-request` writes the integer model's own greedy reply. The statement covers every reply token, and an
end-of-sequence token does not shorten it
([SPEC-0001 L36-L37](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/specs/SPEC-0001-claim.md#L36-L37)).
`prove` makes every reply before the first proof, between the marks `generation.start` and `generation.end`
(§4.3), so the harness times generation itself. Each release after the marks is one request's SP1 proof.

`card-session` loads the weights, `R` and SP1's key once, whatever the number of requests, and prints the session's
set-up, nothing of its requests, as `setup_s` on its line `card_session_setup`
([card.rs L567-L576](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-host/src/card.rs#L567-L576), [L815-L835](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/crates/tensor-host/src/card.rs#L815-L835)).
The adapter reports it as the prove phase `session_setup`, which `system.yaml` names in `fixed_phases`: it is the
fixed work of the prover's start and moves from `c` to `F` (§4.3).

### P1 (§6.2)

The harness hands `prove` the honest state of `commit` with `/models` = W′.
1. `prove` hashes `/models` and finds it is not what `commit` converted.
2. It converts W′ into `/io/work/other-llama3-int.bin` and proves with that file; the session makes its `R′`.
3. The proof's claim holds `R′`, so `verify` against W's `R` refuses it (`claim-root`).

`prove` warns of both steps; it does not refuse. Each trial converts W′ again, as GPT-2's row does.

### The MODEL check's weight change (`perturb`)

The level's change (`levels/L1.yaml`, `systems.zkvm-inference-8b.model_change`) is one BF16 weight of the pinned
model, chosen so that upstream's converter changes exactly one int8 of the integer weights file. The converter
quantises each row of a matrix by its own scale, the row's largest magnitude over 127, rounding to the nearest
integer
([convert.py L27-L32](https://github.com/darshankabariya/zkvm-inference/blob/d39235e372b84e169586e647530b1fdd5039d97a/convert/intgpt2/convert.py#L27-L32)),
and it quantises `o_proj` as stored, a row an output channel.
1. Take row 0 of `model.layers.0.self_attn.o_proj.weight`, block 0's integer output projection. The model's index
   must place it in `model-00001-of-00004.safetensors`, and it must be BF16.
2. In that row, find the entry whose int8 code moves by one, toward zero, in the fewest BF16 steps. The row's
   largest entries are never moved, so the row's scale stays.
3. Write that one BF16 value, two bytes, into a copy of `/models`; every other file is the same.
4. The record names the tensor, the entry, its old and new bytes, and the SHA-256 of the shard before and after.

`perturb` converts nothing: a conversion of 8 billion weights takes minutes, and its file would stay in
`perturb`'s own folder. The one-int8 property was checked once, on a laptop, with upstream's converter at the pin
(20 Dec 2026, measured): `perturb` moved entry (0, 18) by one BF16 step (`b4bb` to `b3bb`), its code from -20 to
-19 at the row's scale 0.000280666, and the two integer files differ in exactly one byte, byte 33,554,270 (-20 and
-19). The digests:

| | W | W′ |
|---|---|---|
| `model-00001-of-00004.safetensors` | `2b1879f3…07668` | `8a1e376b…0a841` |
| the integer weights file (`H`) | `160e55c9…bfa5d5` | `e16e80db…404793` |
| the model files, as the harness digests them | the workload's | `85ed6056…58dd562` (`w_prime`) |

When the record's two shard digests are these, its unit text also names the two integer files' SHA-256, and C3's
`commit` of W′ refuses a converted file whose SHA-256 is not W′'s; the record holds the schema's fields only, so the
check is keyed on the shard digests. The harness checks the model files `perturb` wrote against `w_prime` (§6.2).

### Fidelity

The integer model is upstream's conversion of the pinned Llama 3.1 8B Instruct, proved under the semantics
`intllama3-v1`. The new run's replies decide the row's Fidelity.

## Open items

- **The image.** Its digest, base and the row's identity are the maintainers' to set (`system.yaml`, `plan.yaml`).
- **The CPU target** (see [Deviations](#deviations-from-upstreams-measuring-setup)).

## Tests

`uv run pytest systems/zkvm-inference-8b/tests` runs on a CPU. Every upstream process is
`tests/zkvm8b_stub.py`, and the model files are small synthetic ones.

## Plan

[`plan.yaml`](plan.yaml) is this system's plan (STANDARD.md §10). It holds:
- for each of the 20 figures of §4.2 and each of the six checks: the upstream command at the pin, the record field
  it fills and the evidence (a test, or null until a stored run exists);
- the time limit of every call per profile (§10.2);
- the campaign's jobs: the probe, three counted sessions, their re-verifies, and session 1's control suite (P1's
  proofs are made in session 1's own job, since only the proofs leave the host).

`uv run iproofs plan check systems/zkvm-inference-8b/plan.yaml --job JOB` names what still keeps a job from
launching (§13). The sessions wait for the probe's record, which figures 1, 6, 12 and 14 and the RUN check rest on.

- Sessions run on `prover-h200-hosted`; every timed verify runs on `verifier-cpu-hosted` (§6.4).
- Generation is timed by the harness between the adapter's generation marks (§4.3).
- Setup makes nothing. `R` is a Merkle root of the weights file, with no secret and no randomness, so setup output
  is deterministic.
- Each counted session keeps its proofs and commits W′ in the same job for P1.
