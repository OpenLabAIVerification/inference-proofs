# zkvm-inference adapter

[zkvm-inference](https://github.com/darshankabariya/zkvm-inference) proves that the integer version of a model
gave this reply to this prompt under greedy decoding. This adapter runs its build B, the design of upstream's
`v0.2.0`, on Level 1's GPT-2 rung, workload `l1-gpt2-p512-o512`. In build B, upstream's own prover commits to every
value of the model's forward pass and proves its tensor work on a GPU; a program inside SP1 6.10.0 verifies that
tensor proof; and SP1 proves the program's run. A verifier with no GPU and no weights checks the one SP1 proof
([README.md L5-L8](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/README.md#L5-L8)).
Upstream is licensed MIT or Apache-2.0
([`LICENSE-MIT`](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/LICENSE-MIT),
[`LICENSE-APACHE`](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/LICENSE-APACHE)).

Upstream is pinned at `cc176ff8f9d024508f1849c0fd0a8cddcad2a100`, the commit of its tag `v0.2.0`. Every link below
is at the pin. The program it proves is the one `crates/tensor-model-verifier/program.txt` records, M33's: 1,609,104 bytes, SHA-256
`cfcd7e44bc340490cee9daffe626df9312637825541123dbccf5200355706052`, verifying key hash
`0x0010a84d68c8c0610a48cdcc2e4c2a20bf4a1e4bfde1d0303bca4450fbeef3d3`. The adapter for v0.1.0, pin `b428baf`, was
audited on 2026-12-03 ([`AUDIT.md`](AUDIT.md)), and that file lists what changed since then.

## Subcommands and upstream calls

| Subcommand | Upstream tools and every argument (at the pin) |
|---|---|
| `info` | none |
| `setup` | none. Everything the steps need depends on the weights, so `commit` makes it. A session that reuses a setup restores `/io/state` after `setup` and refuses one that holds files (`harness/src/iproofs/setups.py`) |
| `commit` | `python3 -m intgpt2.convert --model /models/model.safetensors --config /models/config.json --calibration <convert>/calibration/calibration.tokens.txt --out /io/state/gpt2-int.bin --report /io/state/gpt2-int.bin.report.json`, upstream's converter, unchanged since v0.1.0; then `tensor model-root /io/state/gpt2-int.bin`, which checks the file against GPT-2 124M's description, prints `R` and the file's SHA-256 `H`, and saves `R`'s tree beside the file as `gpt2-int.bin.r`, about 1 GiB, where each request reads it back ([INTEGRATION.md L54-L63](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L54-L63)). The adapter requires the printed description to be GPT-2 124M's (SHA-256 `0f71adab…0e426`) and `H` to equal the file's own SHA-256. With `setup_state` (a reused setup), the restored file's `R` must be the setup's commitment; nothing is converted |
| `prove` | first, for every request `i`, between the marks `generation.start` and `generation.end` (§4.3): `tensor model-request W /io/work/prompt-i.txt ri 512 512`, which writes the integer model's greedy reply into a request file, one process a reply, all at once up to the host's cores ([INTEGRATION.md L91-L96](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L91-L96)); then one `tensor card-session W 28 /io/work/session cuda /io/work/request-0.txt …` ([INTEGRATION.md L74-L89](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L74-L89)). It loads `W` and the saved `R` and sets SP1's key up once, then makes each request's tensor proof on the card and SP1's compressed proof of the guest's run, writing `K.proof`, `K.claim` and `K.sp1` under temporary names and renaming them. On its line `card_session_request index=K`, `prove` moves `K.sp1` into `/io/proofs/.tmp-req-K/full.sp1`, renames that folder to `req-K`, and deletes the tensor proof and the claim, which stay with the prover (INTEGRATION.md L98). `prove` stops unless each `card_sp1_prove` line says `public_values_equal_claim_C_description=yes` ([card.rs L334-L344](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-host/src/card.rs#L334-L344)). `tensor` is the x86-64-v4 build where the CPU has its AVX-512 flags, else the x86-64-v3 build (see [Deviations](#deviations-from-upstreams-measuring-setup)); the command log names the one that ran. It sets no SP1 variable. `TMPDIR` is `/io/work/tmp` for `card-session` (see [Machine needs](#machine-needs)) |
| `verify` | `tensor-model-verify --proof <proof_dir>/full.sp1 --request /io/verify/request.txt --root <commitment_id>` ([INTEGRATION.md L103-L113](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L103-L113)). The request file is written from the harness's prompt and claimed reply, with `H` from `commitment.txt` on its `commitment` line. The verifier prints that line and does not compare it ([main.rs L10-L14](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-model-verifier/src/main.rs#L10-L14)); `R` is what binds the weights |
| `perturb` (§6.2) | the converter (as in `commit`) on W and on W′. See [The MODEL check's weight change](#the-model-checks-weight-change-perturb) |

Not built:
- `logprobs`. llama.cpp cannot load the committed file, so KL prints "not measured".
- `mutate_reply` (§6.2). Not needed: the verifier takes the claimed reply as an input.

## Verdict mapping

The verifier's last line is `VERIFIED`, or `REFUSED` with a word and the reason. It exits 0 on `VERIFIED`, 1 on
`REFUSED`, and 2 if it could not start
([main.rs L22-L24](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-model-verifier/src/main.rs#L22-L24)).
The adapter reads the verdict from the first line of standard output that is `VERIFIED` or starts with `REFUSED `.
Nothing before it comes from the proof file, and a reason can quote the file over more than one line.
`raw_last_line` is the last line, cut to the schema's 4,096 characters.

| Exit | Verdict line | Verdict |
|---|---|---|
| 0 | `VERIFIED` | `accept` |
| 1 | `REFUSED <word>: ...`, where the word is `file`, `version`, `kind`, `shape`, `program`, `exit-code`, `public-values`, `proof`, `not-a-claim`, `claim-version`, `claim-mode`, `claim-root`, `claim-semantics`, `claim-requests`, `claim-prompt`, `claim-reply` or `description` ([lib.rs L136-L160](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-model-verifier/src/lib.rs#L136-L160)) | `reject` |
| 2 | could not start (for example, no proof file) | `invalid_call` |
| other | anything else | the adapter exits non-zero (no verdict guessed) |

Build B's verifier has no `request` word: the first design's `REFUSED request`, which the adapter read as
`invalid_call`, is gone, because `H` is not compared. `tests/fixtures/verifier` holds the real verifier's output for
each row but the last. It was captured on 14 Dec 2026 on M34's proof, the proof `INTEGRATION.md` gives (L106), with
`tensor-model-verify` built at the pin. Its README has the commands.

## Commitment, verifier files and prover files

- **`commitment_id`.** `R`, the 64 hex digits `tensor model-root` prints: the root of the tensor commitment to the
  integer weights file
  ([SPEC-0001 L165-L174](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/specs/SPEC-0001-claim.md#L165-L174)).
  For upstream's GPT-2 124M file it is `96361072…5e687777`, and `H` is `9143b1e2…d93500a`, v0.1.0's commitment
  (measured on the laptop with `tensor model-root`, 14 Dec 2026).
- **`verifier_files`.** `commitment.txt`, which holds `R`, `H`, the semantics identifier `intgpt2-v1` and the
  description's SHA-256. `verify` checks the file against `commitment_id`. The verifier needs nothing else: it
  holds GPT-2 124M's description itself.
- **`prover_files`.** The integer weights file, 128,057,104 bytes, and `R`'s tree beside it, about 1 GiB
  (INTEGRATION.md L63).
- **Proof directory.** One part, `full.sp1`, read whole by the verifier: 1,276,795 bytes for M34's proof (measured
  upstream, INTEGRATION.md L130).

The converter uses floating point, so another machine may write a file that differs in a few integers, with
another `H` and another `R`. Every step of a session reads the file `commit` wrote, so a session is consistent with
itself.

## Values for `system.yaml`

- `granularity: request`, `tokens_covered: prompt_plus_output`. One proof per request, covering its prompt and its
  512 reply tokens ([SPEC-0001 L28-L37](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/specs/SPEC-0001-claim.md#L28-L37)).
- `incremental_proofs: true`, `steady_boundary: first_proof`, `steady_approximate: false`. Requests are proved one
  after another, and each proof is released when its two calls end.
- `deterministic_proofs: false`. Upstream does not state whether two proofs of one request are equal.
- `verify_reads: all`. The one part is read whole.
- `forbidden_flags: --any-program, --unchecked`. These are the first design's options that exist only for the
  verifier's tests
  ([crates/README.md L414-L416](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/README.md#L414-L416)).
  Build B's commands have none. `tensor-model-verify` takes `--proof`, `--request`, `--root` and `--description`
  ([main.rs L33](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-model-verifier/src/main.rs#L33)),
  and the adapter never passes `--description`. The adapter still refuses a call that carries one of the two flags.

### One proof per request

Build B's guest takes a batch of one
([INTEGRATION.md L112-L113](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L112-L113)).
`prove` refuses a batch size other than 1.

## Image and toolchain versions

- Rust 1.99.0, as v0.1.0's image had it.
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

Every download is pinned: by SHA-256 in `inputs.lock`, through a `Cargo.lock`, or, for the Ubuntu packages, at an
exact version (PIN-5). The build runs with no network.

## Deviations from upstream's measuring setup

- **The CPU target.** Upstream's `scripts/m20-gpu.sh` builds `tensor` on the proving machine for its own CPU
  (`-C target-cpu=native`), so that SP1's field has its packed form there
  ([BUILDING.md L605-L608](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/BUILDING.md#L605-L608)).
  The image is built once, on the images workflow's runner, so it holds two builds of `tensor` from the same
  source: `tensor` for `x86-64-v3`, which runs on every hosted CPU and on the runner, where the build runs its own
  checks with it, and `tensor-v4` for `x86-64-v4`. The entrypoint runs `tensor-v4` when the first CPU of
  `/proc/cpuinfo` has `avx512f`, `avx512bw`, `avx512cd`, `avx512dq` and `avx512vl`, as the hosted H200s' Xeons do:
  SP1's field is then packed 16 to a vector, as upstream's native build packs it there, not 8 as with AVX2. The
  tensor proof is the CPU prover's word for word whichever build makes it.
- **The guest programs.** `tensor-model-guest` is upstream's tracked file, as `m20-gpu.sh` places it from a bundle.
  The two smaller guests are built in the image with SP1's toolchain, as upstream's `scripts/m20-bundle.sh` builds
  them. Only `tensor-model-guest`'s hash is in a proof.
- **The converter's Python.** As in v0.1.0's image: Python 3.12, with the NumPy and safetensors wheels unpacked
  beside it.
- **`TMPDIR`.** `/io/work/tmp` (see [Machine needs](#machine-needs)).

## Machine needs

- **The GPU.** SP1 6.10.0 starts its GPU server with `CUDA_VISIBLE_DEVICES=0`, whatever the prover inherits. So
  `prove` refuses to start when another GPU is bound: a hosted run binds GPU 0. In a container, the bound GPU is
  device 0.
- **`/dev/shm`.** SP1's executor keeps the guest's memory in `/dev/shm`. The hosted H200 machines of 4 Dec 2026 had
  2,144,787,095,552 to 3,117,615,976,448 bytes there (measured, `preview/zkvm-inference/slot-*/manifest.json`).
- **`/tmp`.** SP1 6.10.0 writes its native executor into the temporary folder and runs it from there. So
  `card-session` gets `TMPDIR=/io/work/tmp`, as v0.1.0's `prove` did on the hosted machines.
- **Memory.** M34's request peaked at 33,417 MB on the card and 38,289 MB resident on the host (measured upstream,
  [M34-h200.md L52](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/research/runs/M34-h200.md#L52)).
- **The verifier** needs no GPU and no weights: 0.026 s for M34's proof on upstream's laptop (measured upstream,
  INTEGRATION.md L131).

## Expected run times

**What upstream measured, for one request of 512 + 512 on GPT-2 124M** (M34: one H200, 15 CPUs of a Xeon Platinum
8468, 13 Dec 2026, one proof;
[INTEGRATION.md L117-L142](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L117-L142)):
- the tensor proof, its witness included: 39.508 s. Of that, the witness took 12.515 s, and making `R` took 17.149 s;
- SP1's compressed proof: 27.048 s;
- in all: 66.556 s;
- SP1's set-up of the key: 12.313 s more, outside the 66.556 s.

All are measured upstream. INTEGRATION.md derives 4,821 times the benchmark's serving time of 9 Dec 2026, asserted
there as 0.013806 GPU-seconds a reply.

**What upstream measured for a session of this entrypoint** (M35: one H200, 16 CPUs of a Xeon Platinum 8468 with
AVX-512, 15 Dec 2026, one session of five requests through this repository's harness and job script, the image built
on the machine; not a benchmark session;
[M35-h200.md L40-L50](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/research/runs/M35-h200.md#L40-L50)):
- the prove call: 387.977 s, of which the five replies, written at once between the marks, took 17.705 s;
- proving a reply, (the call less the replies) over five: 74.054 s, which holds the session's set-up once;
- once a session: the weights, `R` read back from the tree `commit` saved, SP1's client and key: 14.874 s;
- a request, the mean of five: the witness 13.581 s, the tensor proof 28.340 s, SP1's proof 27.789 s.

All are measured upstream, the per-reply time derived there. Against the 0.013806 GPU-seconds above, upstream derives
a proving multiple of 5,364 times. The held time between calls is not in these. The benchmark's own run decides the
row's figures.

## Level 1

### The reply (§2)

`model-request` writes the integer model's own greedy reply. The statement covers every reply token, and an end
token (50256) does not shorten it
([SPEC-0001 L36-L37](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/specs/SPEC-0001-claim.md#L36-L37)).
`prove` makes every reply before the first proof, between the marks `generation.start` and `generation.end`
(§4.3), so the harness times generation itself. Each release after the marks is one request's tensor proof and SP1
proof.

`card-session` loads the weights, `R` and SP1's key once, whatever the number of requests, and prints the time to
its end as `setup_s` on its line `card_session_setup`
([card.rs L347-L428](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/crates/tensor-host/src/card.rs#L347-L428)).
The adapter reports it as the prove phase `session_setup`, which `system.yaml` names in `fixed_phases`: it is the
fixed work of the prover's start and moves from `c` to `F` (§4.3).

### P1 (§6.2)

The harness hands `prove` the honest state of `commit` with `/models` = W′.
1. `prove` hashes `/models` and finds it is not what `commit` converted.
2. It converts W′ into `/io/work/other-gpt2-int.bin`, makes its `R′` with `card-session`, and proves with that file.
3. The proof's claim holds `R′`, so `verify` against W's `R` refuses it (`claim-root`).

`prove` warns of both steps; it does not refuse.

### The MODEL check's weight change (`perturb`)

The level's change (`levels/L1.yaml`, `systems.zkvm-inference.model_change`) is v0.1.0's, on a CPU. The converter
is unchanged since then.
1. Take row 0 of block 0's integer attention matrix: column 0 of `h.0.attn.c_attn.weight`, since the converter
   quantises the transpose.
2. In that row, find the entry whose int8 code moves by one, toward zero, in the fewest F32 steps. The row's
   largest entry is never moved, so the row's scale (its largest magnitude over 127) stays.
3. Write that one F32 value into a copy of `/models`.
4. Convert W and W′ with upstream's converter. Exactly one byte of the two integer files may differ, by that code;
   otherwise `perturb` stops.
5. The digests are the two files' SHA-256 (`H`), which `tensor model-root` prints beside `R`.

### Fidelity

The integer model is v0.1.0's: the same converter and the same file, whose `H` is v0.1.0's commitment. Build B
proves it under the same semantics, `intgpt2-v1`
([INTEGRATION.md L24-L26](https://github.com/darshankabariya/zkvm-inference/blob/cc176ff8f9d024508f1849c0fd0a8cddcad2a100/INTEGRATION.md#L24-L26)).
The new run's replies decide the row's Fidelity.

## Open items

- **The CPU target** (see [Deviations](#deviations-from-upstreams-measuring-setup)).

## Tests

`uv run pytest systems/zkvm-inference/tests` runs on a CPU. Every upstream process is `tests/zkvm_stub.py`, and
`tests/fixtures/verifier` holds the real verifier's own output on M34's proof (see
[Verdict mapping](#verdict-mapping)).

## Plan

[`plan.yaml`](plan.yaml) is this system's plan (STANDARD.md §10). It holds:
- for each of the 20 figures of §4.2 and each of the six checks: the upstream command at the pin, the record field
  it fills and the evidence (a test or a stored run);
- the time limit of every call per profile (§10.2);
- the campaign's jobs: the probe, three counted sessions, their re-verifies, and session 1's control suite (P1's
  proofs are made in session 1's own job, since only the proofs leave the host).

`uv run iproofs plan check systems/zkvm-inference/plan.yaml --job JOB` names what still keeps a job from launching
(§13). The sessions wait for the probe's record, which figures 1, 6, 12 and 14 and the RUN check rest on.

- Sessions run on `prover-h200-hosted`; every timed verify runs on `verifier-cpu-hosted` (§6.4).
- Generation is timed by the harness between the adapter's generation marks (§4.3).
- Setup makes nothing. `R` is a Merkle root of the weights file, with no secret and no randomness, so setup output
  is deterministic.
- Each counted session keeps its proofs and commits W′ in the same job for P1.
