# DeepProve adapter

DeepProve (Lagrange Labs) proves inference for quantized language models. This adapter targets the Level 1 GPT-2 rung (`l1-gpt2-p512-o512`, STANDARD.md §3.1): 512 prompt tokens, a 512-token greedy reply, and five requests per session. Upstream is pinned at [`099797630784ee3868d5755de439c2826439f4ff`][pin] (the `master` branch head on 2026-12-07). Every detail below comes from reading the source at that commit; "read, not run" marks behaviour no execution has confirmed yet.

**Status at this commit: three sessions have run.** `commit` runs upstream's `setup` once and commits to the verifying key it writes; `prove` proves each request under that key; `verify` checks each proof against the key from the commit record. On 2026-12-08, with the image of images workflow run 48129683722 (`Dockerfile.adapter`: run 47869755657's build with this adapter's files), one setup job and three sessions on `prover-h200-hosted` loaded it, five requests each; every proof was accepted, and again on a CPU host with no GPU (STANDARD.md §6.4). Session 1 ran the control suite. Every call's steps were cut ([below](#the-steps-of-a-prove-call)). Three earlier sessions that day, with run 47869755657's image and a setup of their own, ran the same way and reported `prove` whole; the records here replaced theirs. The records are in `preview/deepprove/` (development records, not a release's).

[pin]: https://github.com/Lagrange-Labs/deep-prove/tree/099797630784ee3868d5755de439c2826439f4ff

## Licence

- DeepProve is distributed under Lagrange's proprietary licence agreement rather than an open-source licence ([`LICENSE`][U-lic], [`README.md` L43-L45](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/README.md#L43-L45)). The workspace manifest says `license = "MIT OR Apache-2.0"` ([`Cargo.toml` L9](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/Cargo.toml#L9)), but that is package metadata; the README names `LICENSE` as governing, so we follow `LICENSE`.
- Section 2 ([L12][U-lic12]) grants "a personal, non-exclusive, non-sublicenseable, non-transferable, revocable, limited license ... (i) to download, install, and internally use the Software solely for the purpose of testing and evaluating it".
- Section 4 ([L16][U-lic16]): "You must not reproduce, distribute, publicly perform, publicly display, or create derivative works of or based on the Software, or disclose, rent, lease, loan, provide, or otherwise transfer, in any manner, to any third party the Software, Documentation or any portion thereof".
- Section 7 ([L25][U-lic25]): the licence terminates "immediately and automatically" upon any breach, and Lagrange may revoke it at any time with notice.
- The `dp-crypto` dependency fetched during build (`Cargo.lock`, commit `22e8e93`, the same at both pins) uses the same agreement ([`LICENSE` L35-L46, L72](https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/LICENSE#L35-L72)).

Practical implications for this benchmark (our reading, not legal advice):

- Building and running DeepProve internally to benchmark it falls under "testing and evaluating".
- The `images` workflow builds the container image and pushes it to the project registry like other adapters; hosted runners pull it.
- No upstream code is vendored into this repository: the adapter, tests, and stand-in proof files contain no upstream source.

[U-lic]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/LICENSE
[U-lic12]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/LICENSE#L12
[U-lic16]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/LICENSE#L16
[U-lic25]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/LICENSE#L25

## What upstream documents

- The quickstart runs `bench-llm` ([`zkml/README.md` L113-L275][U-zr]), which proves **random** prompts ([`zkml/src/bin/bench/llm.rs` L316][U-b316]) and verifies in process. Its `--sequence n` generates 2 tokens each time (L78-L81), so the published "GPT-2, 512 tokens" figure is 510 + 2. `bench-llm` cannot prove a given prompt, so this adapter does not use it.
- The worker documents three steps: `setup` "Generate[s] reusable proving parameters for a model, without proving anything" and "Writes `<out>.pk` (kept by the prover) and `<out>.vk` (handed to whoever verifies)" ([`deep-prove/src/bin/worker/main.rs` L280-L326][U-wsetup]); `one-shot` proves inference on local files, and with `--params` "Reuses them instead of generating a context, and leaves the verifying key out of the proof: verify with `deep-prove-cli verify <proof> --vk <params>.vk`" ([L327-L413][U-wos]); `deep-prove-cli verify` takes `--vk`, `--max-context` and `--ignore-eos` ([`deep-prove/src/verify.rs` L25-L45][U-vopts]). The adapter passes only arguments documented there (AGENTS.md rule 1).
- The ceremony route is documented in [`zkml/README.md` L185-L205][U-zr185]: "load the SRS from a public powers-of-tau ceremony, whose trapdoor nobody knows as long as one participant was honest"; "GPT-2 needs `k = 20`"; "The worker's `setup` and `one-shot` take the same flags."
- What a proof certifies ([`zkml/README.md` L17-L21][U-zr17]): "concatenates the input tokens and the claimed output tokens into a single sequence, and runs the model on that sequence **once** ... the model's prediction at position `t` certifies the token at position `t+1`."
- GPU builds: "CUDA 12.x toolkit + NVIDIA driver, only required for the GPU build" ([`zkml/README.md` L84][U-zr84]); `cuda` "runs inference on burn's CUDA backend" ([L94-L108][U-zr94]); "GPU builds (`--features cuda`) accelerate both inference and PCS opening" ([L294][U-zr294]). The README shows the build on `bench-llm`. This adapter builds the worker that way ([§5](#5-toolchain)).
- Quantization defaults to 12-bit symmetric and `ZKML_BIT_LEN` overrides it ([`zkml/README.md` L11][U-zr11]); the adapter leaves it unset.

[U-zr]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L113-L275
[U-zr11]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L11
[U-zr17]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L17-L21
[U-zr185]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L185-L205
[U-b316]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/bin/bench/llm.rs#L316
[U-wsetup]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/main.rs#L280-L326
[U-wos]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/main.rs#L327-L413
[U-vopts]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L25-L45

## 1. Subcommands and the arguments passed

| Subcommand | What runs | Arguments and source |
|---|---|---|
| `info`, `setup` | No upstream command | |
| `commit` | `deep-prove-worker setup --model /models/model.safetensors --model-format safetensors --tokenizer /models/tokenizer.json --config /models/config.json --max-context 1024 --out /io/state/params/gpt2 --quantization-seed 0 --srs-ceremony /opt/deepprove/ppot_0080_20.ptau --srs-ceremony-digest <BLAKE2b-512>`, once, cwd `/io/state`, `TMPDIR=/io/state/tmp` | [worker/main.rs L280-L326][U-wsetup], [`immediate.rs` L115-L186][U-imsetup]; SRS flags [`zkml/src/srs.rs` L116-L138][U-srsargs]. No `--tensor-store`: setup runs no inference ([main.rs L206-L208, L451-L477][U-ts]) |
| `prove` | `deep-prove-worker --tensor-store temporary one-shot --model /models/model.safetensors --model-format safetensors --tokenizer /models/tokenizer.json --config /models/config.json --max-new-tokens 512 --ignore-eos --params /io/state/params/gpt2 --prompt=<text>`, once per request, cwd `/io/state` (§7), `TMPDIR=/io/state/tmp` | [main.rs L202-L221, L327-L413][U-wos]; `--ignore-eos` is a bare switch here (L391-L398); `--prompt=` keeps a prompt that begins with `-` a value |
| `verify` | `deep-prove-cli verify /io/verify/proof.bin --vk /io/verifier/gpt2.vk --max-context 1024 --ignore-eos true` (a proof the adapter cannot read is passed as it is) | [`cli/main.rs` L58-L66, L167-L170][U-cm]; options [`verify.rs` L25-L45][U-vopts]; `--ignore-eos` takes a value here |
| `perturb` | No upstream command: `weight_change.py`'s `perturbation(model_dir, out_dir, change)` (STANDARD.md §6.2) | `weight_change.py` |
| `mutate_reply` | No upstream command: `mutate_reply.py`'s `mutate`, on the proof as the entrypoint's `read_proof` decodes it (STANDARD.md §6.2). `info` reports the file's SHA-256 as `mutate_reply_digest`, which C1 keys on (§11.1) | [§Proof file](#proof-file) |

Every upstream process writes its whole stdout and stderr to `/io/raw/<call>.out` and `.err`, `<call>` being `<subcommand>-<NNN>-<program>` with `NNN` its line's index in `/io/commands.jsonl` (STANDARD.md §4.3, §5.2). That line carries `raw` (the call), `env` (`TMPDIR=/io/state/tmp` for setup and one-shot, none for verify), `inputs` (none: the adapter writes no configuration file an upstream call reads) and `request_args`: the `--prompt=<text>` argument of a one-shot call, since DeepProve takes the prompt as text in argv, and the proof path of a verify (§11.1). The prover identity leaves those arguments out.

`commit` step by step:

1. Upstream checks the ceremony file against the digest before any work ([`srs.rs` L141-L146][U-srssrc]; [`ceremony.rs` L71-L94][U-cer]), reads the powers it needs ([L208-L235][U-cer208]), quantizes the model at a capacity of 1,024 with seed 0, generates the proving and verifier contexts and writes `gpt2.pk` and `gpt2.vk` ([`immediate.rs` L115-L186][U-imsetup]).
2. The adapter decodes the setup identity each key leads with ([`zkml/src/params.rs` L304-L340, L436-L461][U-pfile]), requires the two to agree and to name capacity 1,024, seed 0, the ceremony `ppot_0080_20.ptau` with our digest, the model file name `model.safetensors` and DeepProve's own model digest (SHA-256 of `model.safetensors` then `config.json`, [`immediate.rs` L433-L468][U-mid]), and writes `commit.json` ([§3](#3-commitment_id-verifier_files-prover_files)).
3. With `setup_state` (a session that restores a setup run's state), it runs nothing: it checks the restored `gpt2.vk` and `commit.json` against the setup's commitment id, the `gpt2.pk` against the record's SHA-256, both keys' identities, and the model files against the record. Any difference stops the run. A MODEL control's commit (C3, W' at `/models`, STANDARD.md §6.2) runs the same setup on W' and is never a restored setup.

`prove` step by step (one worker process per request, since `one-shot` handles one prompt per call, [`immediate.rs` L281-L420][U-im281]):

1. The adapter reads the pk's setup identity and refuses a pk that is not the one commit asks for (the model digest aside: whether the pk serves the model at `/models` is upstream's own check, the one P1 meets (STANDARD.md §6.2)).
2. The request's ids are turned back into text through `vocab.json` and GPT-2's byte alphabet. The worker takes text, not ids, and tokenizes it with `tokenizer.json` ([`immediate.rs` L576-L578][U-tok]). A request whose bytes are not UTF-8 (a window that cuts a character) or hold a NUL is refused.
3. The worker reads the capacity and seed from the pk header ([`immediate.rs` L294-L315][U-im294]), re-derives the quantized model, checks that the pk serves this run ([L340-L352][U-im340]; [`params.rs` L215-L291][U-compat]), generates 512 tokens past any end token, proves one forward pass over prompt and reply, and writes `llm-proof-<random>.bin` in its working directory ([L366-L420][U-im366]). Generation happens inside the proving call, so no separate generation marks are needed (STANDARD.md §4.3), and upstream code produces the reply (§2).
4. The adapter requires exactly one `llm-proof-*.bin` in `/io/state`, moves it into `/io/proofs/.tmp-req-<i>/` as `proof.bin` (the verifier picks its reader by the `.bin` extension, [`verify.rs` L56-L76][U-vfmt]), checks that the file's `tokens` are the request's ids, decodes the whole file ([§Proof file](#proof-file)), and requires: a reply of exactly 512 tokens, `max_context` 1,024, `ignore_eos` true, no verifying key in the file, and a setup identity equal to the pk's and to the one commit asks for, model digest included. Only then does it rename the directory into place; any mismatch fails `prove` with every reason named.

[U-imsetup]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L115-L186
[U-srsargs]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs.rs#L116-L138
[U-srssrc]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs.rs#L141-L146
[U-cer]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs/ceremony.rs#L71-L94
[U-cer208]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs/ceremony.rs#L208-L235
[U-ts]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/main.rs#L206-L208
[U-cm]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/cli/main.rs#L58-L66
[U-pfile]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L304-L340
[U-mid]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L433-L468
[U-im281]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L281-L420
[U-tok]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L576-L578
[U-im294]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L294-L315
[U-im340]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L340-L352
[U-compat]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L215-L291
[U-im366]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L366-L420
[U-vfmt]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L56-L76

## Weights binding

AGENTS.md rule 6 requires that the commitment the verifier checks come from the harness's commit record, never from files sent with the proof. At this pin upstream offers that route, and the adapter takes it:

- `setup` writes the proving key and the verifying key from the weights alone ([worker/main.rs L280-L326][U-wsetup]; [`immediate.rs` L115-L186][U-imsetup]). The vk holds the verifier context with the model commitments ([`zkml/src/model/llm.rs` L71-L81][U-llmvk]; [`zkml/src/iop/context.rs` L77-L92][U-vctx]) and leads with a setup identity: the build, the commitment scheme, the model file name and digest, the capacity, the bit length, the quantization seed and the SRS's origin ([`params.rs` L117-L157][U-setupid]).
- `one-shot --params` proves under the pk and leaves the vk out of the proof (`verifier: None`, [`deep-prove/src/middleware/llm.rs` L37-L42][U-mwkey]; [`immediate.rs` L386-L396][U-im386]).
- `deep-prove-cli verify --vk` takes the key from the file it names and refuses a proof whose recorded setup identity is not the key's ([`verify.rs` L132-L154][U-vkey]). The adapter's `--vk` is `gpt2.vk` from the commit record; the harness copies it into the verify directory from its own record ([§3](#3-commitment_id-verifier_files-prover_files)).
- The SRS comes from a public ceremony: `--srs-ceremony` loads a snarkjs `.ptau` transcript and `--srs-ceremony-digest` ties it to the expected BLAKE2b-512, checked before any work ([`srs.rs` L116-L146][U-srsargs]; [`ceremony.rs` L71-L94][U-cer]). Upstream calls the other route, `--kzg-trapdoor-file`, "INSECURE, for development only ... Anyone holding it can forge proofs" ([`srs.rs` L134-L137][U-trap]); the adapter never passes it, and `system.yaml` lists it as forbidden.
- Upstream on the setup identity ([`params.rs` L127-L129][U-notsec]): "This is a compatibility check, not a security boundary: the model commitments are absorbed into the transcript by prover and verifier alike, so a proof produced under other parameters fails to verify regardless of what this says."

[U-llmvk]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L71-L81
[U-vctx]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/iop/context.rs#L77-L92
[U-setupid]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L117-L157
[U-ids]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L84-L157
[U-mwkey]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/middleware/llm.rs#L37-L42
[U-mw]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/middleware/llm.rs#L14-L72
[U-im386]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L386-L396
[U-vkey]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L132-L154
[U-trap]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs.rs#L134-L137
[U-notsec]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L127-L129

## The end token

- `one-shot --ignore-eos` will "Ignore the model's EOS token and always generate `--max-new-tokens` tokens" ([main.rs L391-L398][U-ieos]); the generation loop stops at the end token only without it ([`llm.rs` L537-L557][U-gen]). Level 1 keeps any generated end token and goes on to 512 tokens (STANDARD.md §2, `ignore_eos: true`), so `prove` passes it and requires a reply of 512 tokens.
- The verifier with `ignore_eos` true takes the whole window as the reply's end (`unpadded_output_len = max_window`, [`llm.rs` L935-L936][U-eos935]) and checks `input[i + 1] == output[i]` for i from 511 to 1,022 ([L969-L978][U-shift]): all 512 reply positions. `verify` states `--ignore-eos true` and `--max-context 1024`, so a proof that claims other values is rejected ([`verify.rs` L174-L198][U-agreed]) rather than checked on its own terms.
- The concern this README raised at the previous pin still holds when `ignore_eos` is false (read, not run): the end-token search runs after `.skip(user_input.len() - 1)` and its index becomes the absolute end ([`llm.rs` L937-L950][U-eos937]), so a 50256 anywhere in output rows 511 to 1,023 leaves zero reply positions checked, and one at row 511 underflows `p - 1` and panics. No proof this adapter accepts takes that path, since its verify call states `true`.

[U-ieos]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/main.rs#L391-L398
[U-gen]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L537-L557
[U-eos935]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L935-L936
[U-shift]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L969-L978
[U-agreed]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L174-L198
[U-eos937]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L937-L950

## Proof file

The worker writes the 8-byte magic `DPLLMPF1` and then `LlmOneShotOutput` in bincode 2 through serde with `config::standard()`: little-endian, variable-length integers, u8, bool and Option tags one byte each, enum variants as a varint ([`deep-prove/src/middleware/llm.rs` L14-L72][U-mw]). Read from the source, and checked against the 15 files the 2026-12-08 sessions wrote (`prove` decodes each to its last byte):

| Field | Encoding | Used for |
|---|---|---|
| magic | `DPLLMPF1` | Checked first |
| `model_name`, `prompt` | varint length, UTF-8 | Kept |
| `tokens` | varint count, varint ids (`Token(usize)`, [`parser/llm/mod.rs` L50][U-tokty]) | The verifier's `user_input` ([`verify.rs` L180-L182][U-vcall]); `prove` checks it is the request; `verify` passes the request in its place ([§2](#2-verdict-mapping)) |
| `llm_response` | Option tag, string; "for logging only" (L20) | Kept |
| `proof.proof` | zkml's `Proof`, opaque to the adapter; its length varies | Kept |
| `proof.io` | `IO { input, output: Vec<Tensor>, splitted_inputs, splitted_outputs: Option<HashMap<usize, Vec<Tensor>>> }` ([`iop/verifier.rs` L39, L63-L75][U-io]); each tensor is `data`, `shape`, `unpadded_shape` ([`tensor/mod.rs` L108-L116][U-ten]); each element is serde bytes of a compressed BN254 scalar, `0x20` and 32 bytes little-endian ([`zkml/src/lib.rs` L56-L61][U-sf]) | `claimed_output` is input elements 512 to the unpadded length; C1's mutation |
| `max_context` | varint (1,024 is `FB 00 04`) | `prove` requires 1,024 |
| `ignore_eos` | one byte | `prove` requires true |
| `setup` | `SetupId`: version and scheme strings, `ModelId { label, digest: Option<[u8; 32]> }`, input shapes, `capacity: Option<usize>`, `bit_len`, `quantization_seed: Option<u64>`, `srs: Option<SrsKind>` with `Ceremony { name, digest }` as variant 2 ([`params.rs` L84-L157][U-ids]; [`srs.rs` L46-L56][U-srskind]) | `prove` requires the pk's identity |
| `verifier` | `Option<LLMVerifierContext>` | `prove` requires `None`, the file's last byte |

`proof.io` follows the opaque proof, so the adapter finds it by content: the 512 prompt elements occur exactly once after the head, preceded by the input vector's count (1) and the data length. From there it decodes every field to the end, the split maps whatever they hold, and requires that decoding end at the file's last byte (upstream's own decode ignores trailing bytes, [`middleware/llm.rs` L67-L69][U-mw]). Any mismatch makes `prove` or `mutate_reply` exit non-zero before writing or releasing anything.

[U-tokty]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/parser/llm/mod.rs#L50
[U-vcall]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L180-L182
[U-io]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/iop/verifier.rs#L63-L75
[U-ten]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/tensor/mod.rs#L108-L116
[U-sf]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/lib.rs#L56-L61
[U-srskind]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs.rs#L46-L56

## The steps of a prove call

One `one-shot` call generates the reply and proves it. STANDARD.md §4.3 splits a reply's cost into generation and proving (§4.2, figures 2 and 3) when the adapter reports the generation as a phase of `prove`, named in `system.yaml` `generation_phase`, and the phases it reports sum to the harness-timed call within 1 %. `prove` cuts each worker call at four lines upstream logs, each with its UTC time, into five steps; it times the call itself with the same clock (`time.time()`), so the steps sum to the call:

| Step | From | To |
|---|---|---|
| `load` | the call's start | "LLM: running model with initial shape" ([`llm.rs` L527](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L527-L530)): the model loaded and quantized at capacity 1,024, the 9 GiB pk loaded and checked |
| `generate` | that line | "Running last iteration (heavy)" ([L635](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L615-L637)), logged after the loop's results thread has returned every generated token: the token loop that writes the reply's 512 tokens |
| `trace` | that line | "Proving the trace" ([L832](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L832)): the whole sequence run once more, the trace the proof is of |
| `prove` | that line | "Proof generated" ([L842](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L842)) |
| `write` | that line | the call's end: the proof file encoded and written, and the process's teardown (its ~190 GiB of host memory, the pk and the temporary tensor store freed) |

The board reads `generate`, the phase `system.yaml` names in `generation_phase`, as the reply's generation; `load`, `trace`, `prove` and `write` are the proving part, as SASH's witness and proof are. `trace` is the model run once more over the reply already generated, to record what the proof checks; it produces no token. `prove` logs each call's steps to stderr. When any call's four lines are not each logged once under `zkml::model::llm`, with a time and in order inside the call, or the wall clock stepped during the call (its span differs from the monotonic one), the session reports one `prove` phase and a warning, and the board shows no split: the proofs are kept.

In the three sessions every call was cut, and each session's steps sum to its harness-timed prove call within 0.015 %. A session's first call generates slower than the rest (`generate` 135.5 to 155.2 s against 78.0 to 88.6 s for calls 2 to 5, `trace` 41.7 to 49.5 s against 12.0 to 15.1 s): each call is a new process, and the first one on a host is the one that finds no autotune cache in `/io/state` ([§7](#7-deviations-from-upstreams-own-measuring-setup)); the records do not show how much of the difference that is. `logs/prove.stderr` of each record lists the steps of every call.

## Level 1 checks: how each control reaches the verifier

- **REPLY, C1.** The verifier takes no separate claimed reply: it reads the reply from `proof.io.input` and checks each reply token against the argmax of the row before ([`llm.rs` L969-L978][U-shift]). `mutate_reply` (STANDARD.md §6.2) overwrites IO input element `512 + k` and IO output element `511 + k` (32 bytes each, in place) and leaves every other byte, the head and the fields after IO included. The two stay consistent with each other, so only the cryptographic check ([`llm.rs` L955][U-zkv]) can reject the result. `mutate_reply` decides nothing.
- **PROMPT, C2.** The verifier compares `io.input[0][..512]` with the file's own `tokens` ([`llm.rs` L960-L966][U-uin]). `verify` writes a copy of the proof whose `tokens` field is the job's `request` (the head re-encoded, every byte after it unchanged), so upstream's check compares the proved prompt with the harness's request and a changed request ends in "user input not the same". This mirrors SASH writing `prompt.json` from the job. Upstream runs the cryptographic check first (L955), then this one.
- **MODEL, C3.** The vk of W' (a control commit runs `setup` on W') and an honest proof: the verifier compares the two setup identities, whose model digests differ, and refuses before any cryptography ([`verify.rs` L144-L151][U-vkey]). That is a metadata check. Upstream states that the identity is "a compatibility check, not a security boundary" and that the model commitments are absorbed into the transcript ([`params.rs` L127-L129][U-notsec]); a proof whose `setup` field were edited to the vk's would then fail the transcript (read, not run).
- **MODEL, P1.** W' at `/models` with the honest pk: `one-shot --params` refuses before proving, naming the model file's digest ([`params.rs` L215-L274][U-compat]; [`immediate.rs` L340-L352][U-im340]). That is also a metadata check, made by upstream; the adapter's own pre-check leaves the model digest to it. The adapter ends its stderr with upstream's `Error:` chain, after upstream's log, so the trial's last line is the "model file: parameters were generated from" line that `system.yaml` declares under `p1_refusals` (STANDARD.md §6.2).
- **NO WEIGHT FILE.** `verify` opens the proof copy, `gpt2.vk` and `commit.json`, and nothing under `/models`. The image includes `strace` for the file-open trace of STANDARD.md §6.4.

[U-zkv]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L955
[U-uin]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L960-L966

## 2. Verdict mapping

`deep-prove-cli verify` returns `anyhow::Result` from `main` ([`cli/main.rs` L148-L171][U-cmain]): exit 0 on success, and exit 1 with `Error: <message>` and its causes on stderr for every error, a rejection or not. A Rust panic exits 101 and a usage error 2. Logs go to stdout ([`telemetry/src/lib.rs` L13-L43][U-tel]); the adapter strips their colour codes. Before calling, `verify` checks that the verifier files are `gpt2.vk` and `commit.json`, that they hash to `commitment_id`, and that `commit.json` is this pin's record of this vk.

| Upstream outcome | Verdict | Source |
|---|---|---|
| Exit 0, `Proof verified successfully` on stdout, no `Error:` | `accept` | [`verify.rs` L114-L116][U-vok] |
| Exit 1, `failed to read proof file`, `unknown proof file extension` or `proof file has no extension` | `invalid_call` | [`verify.rs` L67-L81][U-vread] |
| Exit 1, `reading` the proof with cause `too short to be a one-shot proof file`, `not a one-shot proof file written by this version` or `decoding proof` | `invalid_call` | [`verify.rs` L102-L103][U-vdec]; [`middleware/llm.rs` L55-L71][U-mw] |
| Exit 1, the vk `does not belong to the setup this proof was produced under` | `reject` | [`verify.rs` L144-L151][U-vkey] |
| Exit 1, `proof claims a context window of` or `proof claims EOS handling` | `reject` | [`verify.rs` L174-L198][U-agreed] |
| Exit 1, `Expected 1 output tensor`, `output length is greater than the padded maximum context length`, `user input not the same`, `next input token is not the one generated by this row` | `reject` | [`llm.rs` L917-L931, L960-L978][U-llmv] |
| Exit 1 with any other message after the `SRS:` line, but `this run needs a context window` | `reject`: zkml's own verification failed after the key loaded and matched ([`llm.rs` L955][U-zkv]) | [`verify.rs` L165-L182][U-vsrs] |
| Exit 101 | `no_verdict` | a panic |
| Exit 0 without the success line; exit 1 with `loading` the vk, `this run needs a context window` ([`params.rs` L281-L291][U-compat]), or any message before the `SRS:` line not listed above; exit 2; any other exit status | the adapter exits non-zero | |

Choices made here:
- **A panic is `no_verdict`.** STANDARD.md §6.1 has four verdicts, and the control suite counts every `no_verdict` apart and lists each one. A panic ends the call with no decision on a call that was made correctly, so it is neither a rejection nor an invalid call. Mapping it to `reject` would credit a crash as a rejection; an adapter failure would make the control `error`, which is tallied but neither passes nor fails. `no_verdict` fails a control that expects a rejection, and is shown.
- **`this run needs a context window` is not a verdict.** It means the recorded vk's capacity cannot serve the window this adapter states (1,024): a fault of our record, not of the proof.
- **A proof whose head the adapter cannot read** is passed to upstream unchanged, so upstream decides. Such a file has no request bound to it, so an `accept` of it makes the adapter exit non-zero.
- **Notes, never verdicts.** A `claimed_output` other than the reply in the proof's IO, and a proof whose own `tokens` differ from the request, each add a note to `warnings`; upstream's verifier takes no claimed output (STANDARD.md §6.2). An `SRS:` line naming another file or digest than `ppot_0080_20.ptau` with our BLAKE2b-512 adds a warning.
- `raw_last_line` is the last non-empty line of stderr, else of stdout, cut to its last 4,096 bytes.

[U-cmain]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/cli/main.rs#L148-L171
[U-tel]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/telemetry/src/lib.rs#L13-L43
[U-vok]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L114-L116
[U-vread]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L67-L81
[U-vdec]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L102-L103
[U-llmv]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L917-L978
[U-vsrs]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L165-L182

## 3. commitment_id, verifier_files, prover_files

- `verifier_files`: `/io/state/params/gpt2.vk`, upstream's verifying key, and `/io/state/commit.json`, the adapter's record of the setup: the upstream commit, the SHA-256 of `model.safetensors`, `config.json`, `tokenizer.json` and `vocab.json`, DeepProve's own model digest, the ceremony file's name, URL, SHA-256 and BLAKE2b-512, the quantization seed (0), the capacity (1,024), the vk's setup identity, the setup's `Reading <n> powers of tau` and `Wrote proving key to ...` log lines, and the vk's and pk's SHA-256 and sizes. Upstream's verifier reads `gpt2.vk`; the adapter reads `commit.json`.
- `commitment_id`: SHA-256 over one `<file name><TAB>sha256:<hex>` line per verifier file, in path order (the convention SASH's adapter uses).
- `prover_files`: `/io/state/params/gpt2.pk`, upstream's proving key, about 8.5 GiB for GPT-2 by upstream's own comment ([`params.rs` L3-L7][U-pk85]). `prove` passes its basename as `--params`.

[U-pk85]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L3-L7

## 4. Values for system.yaml

- `granularity: request`, `incremental_proofs: true`: one worker process proves one request and releases its proof when it ends.
- `tokens_covered: prompt_plus_output`: each proof covers one forward pass over prompt and reply ([`zkml/README.md` L17-L21][U-zr17]).
- `deterministic_proofs: false`: under `--params` a proving call draws no randomness, but zkml's `ChunkProof` holds std `HashMap`s ([`zkml/src/iop/mod.rs` L8, L64-L80][U-iopmod]), which serialize in a per-process random order, so the proof's bytes differ between runs (read, not run).
- `verify_reads: all`: the verifier reads `proof.bin` whole.
- `forbidden_flags: ["--kzg-trapdoor-file"]` ([`srs.rs` L134-L137][U-trap]). The adapter never passes it.
- `image`: `ghcr.io/openlabaiverification/deepprove`, at the manifest digest the `images` workflow emits. The pinned image (`868f22e8…`, run 48336980463) is `Dockerfile.adapter` built at commit `ceaf92ed`, with the raw output, the command-log fields and `mutate_reply.py` above. The stored sessions ran its base (`837aa45b…`) with their own adapter; their records do not change.
- `base`: the image the 2026-12-08 sessions ran (`837aa45b…`), which `Dockerfile.adapter` layers this checkout's adapter files over (STANDARD.md §11.1, §11.4); `identity`: the legacy prover identity of the 2026-12-08 sessions (§11.4); `w_prime`: the W' digest of their control suite (§6.2); `generation_phase: generate` ([§The steps of a prove call](#the-steps-of-a-prove-call)).
- Time limits: per call and profile in [`plan.yaml`](plan.yaml) (STANDARD.md §10.2, [§Plan](#plan)).

[U-iopmod]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/iop/mod.rs#L64-L80

## 5. Toolchain

- Rust `nightly-2026-01-27`, the channel of upstream's `rust-toolchain.toml` ([L2](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/rust-toolchain.toml#L2)), installed from the standalone checksummed tarball in `inputs.lock`. Between the previous pin and this one, `Cargo.lock` moves its one other git source (`a16z/arkworks-algebra`, `76bb3a4` to `b8f0f51`) and adds registry crates; `cargo fetch --locked` in the fetch stage and `cargo build --locked --offline` after it cover both.
- CUDA 13.0: NVIDIA's `nvidia/cuda:13.0.3-devel-ubuntu24.04`, pinned by its index digest, is the base and the run image. Upstream's README asks for a "CUDA 12.x toolkit + NVIDIA driver, only required for the GPU build" ([`zkml/README.md` L84][U-zr84]). Its CI type-checks every target with all features under `CUDARC_CUDA_VERSION=13000` ([`tests.yml` L145][U-ci145]: `cargo clippy`, under which ec-gpu-gen skips its kernel compile, [`source.rs` L633-L637][E-clippy]), and builds and runs zkml's own tests with `--features cuda` and the same variable on a GPU runner ([`gpu-tests.yml` L80-L125][U-gpuci]). No upstream job builds `deep-prove-worker` with `cuda`. The variable fixes cudarc's bindings at CUDA 13.0 ([cudarc `build.rs` L30-L43][R-build]); it does not pick the toolkit. Both CI jobs run in `devenv shell`, whose toolkit is `pkgs.cudatoolkit` ([`devenv.nix` L20][U-devenv]), and `devenv.lock` pins a nixpkgs ([L71-L105][U-devlock]) in which that is CUDA 13.4 (read, not run). The image takes CUDA 13.0 for its own reasons: it matches the bindings upstream pins, and it does not exceed the H200 hosts' driver (595.112, CUDA driver API 13.2), which loads the kernels cubecl compiles with NVRTC at run time. It departs from upstream's README there ([§7](#7-deviations-from-upstreams-own-measuring-setup)).
- Build packages match upstream's Dockerfile (`git`, `protobuf-compiler`, `libssl-dev`, `pkg-config`, `cmake`, `build-essential`, `g++`, `libclang-dev`, [`docker/deep-prove-worker.dockerfile` L1-L11][U-df]), at exact Ubuntu 24.04 versions; NVIDIA's apt source is dropped, since the toolkit comes with the base image. Upstream builds on the unpinned `rustlang/rust:nightly-slim` tag; this adapter pins the nightly of `rust-toolchain.toml`.
- **Two builds from one checkout.** `deep-prove-worker` is built with `--features cuda` (`cuda = ["zkml/cuda"]`, [`deep-prove/Cargo.toml` L16][U-dpfeat]; `cuda = ["burn/cuda", "gpu", "dp-crypto/cuda"]`, [`zkml/Cargo.toml` L33][U-zkfeat]): tensors, inference and quantization run on burn's CUDA backend ([`zkml/src/backend/mod.rs` L14-L21][U-backend]). `deep-prove-cli` is built with default features, CPU and ndarray ([`zkml/README.md` L111][U-zr111]), because `verify` runs with no GPU (STANDARD.md §6.4). They are two `cargo build` calls, since Cargo unifies features within one call; the build checks that the cli does not link `libcuda`.
- **The commitment scheme.** The worker fixes `HyperKZG<Bn254>` whatever the features ([`immediate.rs` L52-L53][U-im52]); upstream's README table says `cuda` "Replaces the CPU PCS with `HyperKZGGpu`" ([`zkml/README.md` L94-L108][U-zr94]), which is `bench-llm`'s choice ([`bench/llm.rs` L36-L39][U-b36]), not the worker's. dp-crypto (locked at `22e8e93`) sends every BN254 MSM of `HyperKZG`'s commit and open to the GPU when its `cuda` feature is on ([`arkyper/msm.rs` L19-L39][D-msm]; [`arkyper/mod.rs` L362, L467, L479][D-mod]), so the commitment work of setup and prove runs on the GPU too (read, not run). The verifier's MSM stays on the CPU ([`arkyper/mod.rs` L297][D-mod297]).
- **Keys and proofs agree across the two builds.** All 15 GPU-made proofs of the 2026-12-08 sessions verify on the CPU cli. `verify` compares the vk's setup identity with the proof's ([`verify.rs` L144-L151][U-vkey]); the GPU worker wrote both, so that check holds whatever the cli's build, and the cli computes no identity of its own. What lets the CPU cli read and check them is that its PCS type is `HyperKZG<Bn254>` as in the worker ([`middleware/v2.rs` L11][U-v2pcs]) and that no serialized type depends on a feature: the `cuda` and `gpu` cfgs in `zkml/src` pick the backend, add `HyperKZGGpu`'s SRS impl ([`srs.rs` L206-L216][U-srsgpu]) and set test tolerances. Field elements are exact on either device; dp-crypto's own GPU tests compare GPU and CPU MSMs for equality ([`arkyper/mod.rs` L647-L760][D-gputest]).
- The ceremony file `ppot_0080_20.ptau` is an image input (`inputs.lock` `ppot-0080-20`): fetched with `ADD --checksum` at its SHA-256 and checked with `b2sum` at build against the BLAKE2b-512 upstream checks at setup.
- No container image has been built at this pin and no step has run on a host.

What the `cuda` build needs, from the locked crates' sources:

| Need | When | Source |
|---|---|---|
| `nvcc` (no GPU) | Build: dp-crypto's `build.rs` calls `ec_gpu_gen::generate`, which runs `nvcc --fatbin` on the generated MSM and polynomial kernels and embeds the fatbin in the worker | [dp-crypto `build.rs` L1-L11][D-build]; [ec-gpu-gen `source.rs` L629-L708][E-gen]; [`program.rs` L43-L48][E-prog] |
| `EC_GPU_CUDA_NVCC_ARGS` set to the crate's default arguments with `sm_90` | Build: the default arguments name `sm_86`, `sm_80` and `sm_75` ([`source.rs` L645-L659][E-args]); with the image's nvcc they give machine code for those three and PTX for `compute_86` (checked on a one-line kernel), which the driver would compile for the H200's `sm_90` in each new process. The crate documents this variable to override them ([ec-gpu `README.md` L78-L87][E-readme]); the image's arguments give `sm_90` machine code and `compute_90` PTX | the Dockerfile |
| `CUDARC_CUDA_VERSION=13000` | Build: cudarc 0.18.2 (through cubecl-cuda, features `driver`, `nvrtc`, `dynamic-loading`, `cuda-version-from-build-system`, `fallback-latest`, [cubecl `Cargo.toml` L119-L126][C-ws]) picks its bindings' CUDA version from this variable before it would parse `nvcc --version` ([cudarc `build.rs` L30-L43, L74-L92][R-build]); upstream's CI sets it | [`tests.yml` L145][U-ci145] |
| `libcuda.so` at link, the driver's `libcuda.so.1` at run time | rust-gpu-tools 0.7.2 uses fil-rustacuda 0.1.4, whose cuda-driver-sys 0.3.0 links `-lcuda` from `/usr/local/cuda/lib64/stubs` ([`build.rs`][R-cds]; [cuda-config `lib.rs` L19-L47][R-cc]); the devel image's stub serves the link, and the container runtime mounts the host driver's library | |
| `libnvrtc` and the toolkit headers at run time | cudarc loads `libcuda` and `libnvrtc` with `dlopen` ([cudarc `lib.rs` L185-L221][R-lib]); cubecl compiles its kernels with NVRTC for `sm_90a`, with `--include-path=/usr/local/cuda/include` ([cubecl-cuda `context.rs` L125-L138][C-ctx]; [`lib.rs` L18-L66][C-lib]), and each kernel includes `<cuda_runtime.h>` and CCCL headers ([cubecl-cpp `dialect.rs` L38-L70][C-dialect]). NVIDIA's runtime image ships `libnvrtc` but no headers, so the devel image is the run image | |

[U-zr84]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L84
[U-zr94]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L94-L108
[U-zr111]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L111
[U-zr294]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L294
[U-ci145]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/.github/workflows/tests.yml#L145
[U-gpuci]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/.github/workflows/gpu-tests.yml#L80-L125
[U-dpfeat]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/Cargo.toml#L16
[U-zkfeat]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/Cargo.toml#L33
[U-backend]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/backend/mod.rs#L14-L21
[U-b36]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/bin/bench/llm.rs#L36-L39
[U-v2pcs]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/middleware/v2.rs#L11
[U-devenv]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/devenv.nix#L20
[U-devlock]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/devenv.lock#L71-L105
[U-srsgpu]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/srs.rs#L206-L216
[U-df]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/docker/deep-prove-worker.dockerfile#L1-L11
[U-im52]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L52-L53
[D-msm]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/src/arkyper/msm.rs#L19-L39
[D-mod]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/src/arkyper/mod.rs#L362-L479
[D-mod297]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/src/arkyper/mod.rs#L297
[D-gputest]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/src/arkyper/mod.rs#L647-L760
[D-gpumsm]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/src/arkyper/gpu_msm.rs#L13-L27
[D-build]: https://github.com/Lagrange-Labs/dp-crypto/blob/22e8e93cd0f94a7638616a1ae22190feb0a6b275/dp-crypto/build.rs#L1-L11
[E-gen]: https://github.com/Lagrange-Labs/ec-gpu/blob/2606f2c5eb9c3068b36778e5fdab2b1f374a6cdc/ec-gpu-gen/src/source.rs#L629-L708
[E-clippy]: https://github.com/Lagrange-Labs/ec-gpu/blob/2606f2c5eb9c3068b36778e5fdab2b1f374a6cdc/ec-gpu-gen/src/source.rs#L633-L637
[E-args]: https://github.com/Lagrange-Labs/ec-gpu/blob/2606f2c5eb9c3068b36778e5fdab2b1f374a6cdc/ec-gpu-gen/src/source.rs#L645-L659
[E-prog]: https://github.com/Lagrange-Labs/ec-gpu/blob/2606f2c5eb9c3068b36778e5fdab2b1f374a6cdc/ec-gpu-gen/src/program.rs#L43-L48
[E-readme]: https://github.com/Lagrange-Labs/ec-gpu/blob/2606f2c5eb9c3068b36778e5fdab2b1f374a6cdc/README.md#L78-L87
[C-ws]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/Cargo.toml#L119-L126
[C-ctx]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-cuda/src/compute/context.rs#L125-L138
[C-lib]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-cuda/src/lib.rs#L18-L66
[C-dialect]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-cpp/src/cuda/dialect.rs#L38-L70
[R-build]: https://docs.rs/crate/cudarc/0.18.2/source/build.rs
[R-lib]: https://docs.rs/crate/cudarc/0.18.2/source/src/lib.rs
[R-cds]: https://docs.rs/crate/cuda-driver-sys/0.3.0/source/build.rs
[R-cc]: https://docs.rs/crate/cuda-config/0.1.0/source/src/lib.rs

## 6. CPU and GPU binding

Upstream gives no binding guidance for `deep-prove-worker` or `deep-prove-cli`. `bench-llm` takes `--num_threads` for Rayon ([`bench/llm.rs` L109-L113, L174-L186][U-b109]); the worker has no such flag, so the adapter passes none. On `prover-h200-hosted` the harness binds one H200 and 15 CPUs on its NUMA node (`reference/v1.0.yaml`); the worker sees that one GPU and runs on those CPUs. dp-crypto opens every GPU it sees for its MSM kernels ([`gpu_msm.rs` L13-L27][D-gpumsm]), which on a bound container is the one. `verify` runs the CPU cli with no GPU on `verifier-cpu-hosted` (STANDARD.md §6.4).

[U-b109]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/bin/bench/llm.rs#L109-L186

## Machine

- Every prover row runs on `prover-h200-hosted` (STANDARD.md §4.6), whatever hardware its publisher measures on: one H200 SXM, 15 CPUs on its NUMA node out of at least 23, at least 200 GiB of host memory, 500 GiB of free disk. Verification uses `verifier-cpu-hosted`.
- Upstream's published figures are on CPU: "24-core / 504 GB CPU machine (AMD EPYC 9254, 2.9 GHz), HyperKZG PCS, default quantization". For GPT-2 at sequence 512 (510 + 2) it reports 7.64 min proving, 1.33 s verification and a 10.71 MiB proof ([`zkml/README.md` L277-L296][U-zr277]), and says GPU builds "accelerate both inference and PCS opening; the relative speedup depends on hardware" ([L294][U-zr294]). It publishes no GPU figure, and no figure for 1,024 positions, 512 generated tokens, setup time or peak memory. On the profile, setup took 175 s; each prove call's peak anonymous host memory was 187 to 194 GiB across the three sessions, under the profile's 200 GiB floor by 6 to 13 GiB, and its peak GPU memory about 9 GiB of the H200's 141 GiB (`preview/deepprove/*/run.json`).
- Cost: held GPU-seconds of the bound H200, like every prover row (STANDARD.md §4.6). Most of DeepProve's work runs on the CPUs ([§7](#7-deviations-from-upstreams-own-measuring-setup)); it still holds the H200, and device use (§4.2, figure 12) shows how much of it the prover uses.
- Setup runs inside `commit`, so its time lands in the one-time work F (STANDARD.md §4.2); each prove call still re-hashes the model, re-derives the quantized model at capacity 1,024 and maps the pk ([`immediate.rs` L294-L352][U-im294]), and that time lands in each reply's cost (STANDARD.md §4.2, figure 1).

[U-zr277]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/README.md#L277-L296

## 7. Deviations from upstream's own measuring setup

- Upstream benchmarks `bench-llm` on random prompts with 2 generated tokens; this adapter runs the worker on Level 1's fixed prompts with 512 generated tokens.
- **The worker is built with `cuda`.** Where the publisher documents a GPU build the row uses it, since the H200 is held either way (STANDARD.md §4.7; the plan's `configuration`). Upstream documents GPU builds ([`zkml/README.md` L84, L94-L108][U-zr94]) and its CI builds and runs zkml's own tests with `--features cuda` ([`gpu-tests.yml` L80-L125][U-gpuci]), but no upstream job builds `deep-prove-worker` with `cuda` ([§5](#5-toolchain)), its README demonstrates the feature on `bench-llm`, and its published figures are from a CPU build. Our reading that the worker's HyperKZG MSMs run on the GPU rests on dp-crypto's dispatch ([§5](#5-toolchain)), not on a sentence of upstream's. Measured: the bound GPU was busy about 4 % of each session's proving time on average (20 % at the 95th percentile), and each prove call used about 5 of its 15 CPUs on average; most of the work runs on the CPU.
- **CUDA 13.0, where upstream's README asks for 12.x.** Upstream asks for a "CUDA 12.x toolkit" ([`zkml/README.md` L84][U-zr84]). The image uses CUDA 13.0, the version of the bindings upstream's CI pins with `CUDARC_CUDA_VERSION=13000`, within the hosts' CUDA 13.2 driver API ([§5](#5-toolchain)). No upstream text states the toolkit its CI builds with.
- **GPU calibration differs from CPU.** Upstream's GPU CI skips `test_gpt2_replace` "as it doesn't pass due to precision loss on GPU" ([`gpu-tests.yml` L86-L88][U-gpuskip]), and its GPU test tolerances are looser than its CPU ones. Calibration runs float inference on the backend, so a GPU-quantized model may differ from a CPU-quantized one. Setup and prove both run the GPU worker, so the keys and the proofs come from the same build. Whether each `one-shot --params` call re-derives the exact quantized model setup committed to on the GPU (burn's `autotune` may pick other kernels in another process) was the first run's question: upstream's compatibility check compares the setup identity, not the weights ([`params.rs` L215-L274][U-compat]), so a difference would surface as a failed prove or as honest proofs `verify` rejects, never as an accepted proof of another model. In the 2026-12-08 sessions all 15 honest proofs were accepted, by the GPU host's verifier and by a CPU host's.
- **The ec-gpu kernels are compiled for `sm_90`.** The crate's default architectures (`sm_86`, `sm_80`, `sm_75`) do not include the H200's, so its driver would compile the `compute_86` PTX at each worker's first MSM; `EC_GPU_CUDA_NVCC_ARGS`, which the crate documents for this, names `sm_90` and keeps the other default arguments ([§5](#5-toolchain)).
- **The quantization seed is fixed at 0.** Upstream draws one at random when `--quantization-seed` is absent ([`params.rs` L159-L168][U-qseed]) and records it either way. A fixed seed makes the setups of W and W' share their calibration input, and makes a rerun reproducible; it is our choice, recorded in `commit.json` and in the keys.
- **The ceremony file's digests are ours.** PSE publishes no digest for the truncated `ppot_0080_<k>.ptau` files; its `prepare-phase-2.md` says the ptau format embeds a verifiable contribution history. The SHA-256 in `inputs.lock` and the BLAKE2b-512 the adapter passes as `--srs-ceremony-digest` were computed by us on 2026-12-07 from the file at its PSE URL. Upstream's own check ([`ceremony.rs` L71-L94][U-cer]) then ties the setup to that file, and its pairing checks to a consistent set of powers ([L208-L235][U-cer208]); nothing here checks the contribution history.
- Prompts go to upstream as text and are tokenized there ([§1](#1-subcommands-and-the-arguments-passed)); a Level 1 prompt that does not tokenize back to its ids fails that request.
- Built without upstream's `otel` OpenTelemetry feature ([`deep-prove/Cargo.toml` L12-L18](https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/Cargo.toml#L12-L18)): a container without network has nothing to export to.
- `TMPDIR` puts the temporary tensor store and zkml's file-backed polynomial store ([`zkml/src/mapped.rs` L144-L207][U-mapped]) on `/io/state/tmp` instead of the container's small `/tmp` tmpfs.
- **Both worker calls run in `/io/state`.** The `cuda` build turns on burn's `autotune` ([`zkml/Cargo.toml` L33-L39][U-zkgpu]), and CubeCL writes the kernel choices it times to a persistent cache at `<cwd>/target/autotune/...` when no `Cargo.toml` lies above the working directory ([`config/cache.rs` L27-L42][C-cache]; [`tune_cache.rs` L108-L119][C-tcache]); no environment variable moves it ([`config/base.rs` L53-L215][C-base]). In a fresh `/io/proofs/.tmp-req-<i>/` that cache would sit beside the proof, and each call would start from an empty one. Run in `/io/state`, setup and every prove call share one cache at `/io/state/target`, a restored setup brings it along, and `prove` takes the one `llm-proof-*.bin` from `/io/state` into the request's directory (as it did for each of the 15 requests). A shared cache lets a prove call reuse setup's kernel choices.
- **The MODEL check's weight change** (`weight_change.py`) reproduces the quantizer from its source. Weight quantization now runs on burn's CUDA backend, whose division and rounding were not read; the changed weight sits about half a step from any rounding tie, so the chosen code holds under any round-to-nearest rule and a quotient a few units in the last place off (read, not run).

[U-gpuskip]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/.github/workflows/gpu-tests.yml#L86-L88
[U-qseed]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/params.rs#L159-L168
[U-zkgpu]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/Cargo.toml#L33-L39
[C-cache]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-runtime/src/config/cache.rs#L27-L42
[C-tcache]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-runtime/src/tune/tune_cache.rs#L108-L119
[C-base]: https://github.com/tracel-ai/cubecl/blob/7cd8e9c869d363edcbf989fd905eb4b28df938ab/crates/cubecl-runtime/src/config/base.rs#L53-L215
[U-mapped]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/mapped.rs#L144-L207

## Open items

1. **Setup bytes.** The first host runs settled the rest of the first run's probes: power 20 covers capacity 1,024 (setup read 1,048,577 powers); `one-shot --params` reuse holds on the GPU; a GPU-made proof verifies on the CPU cli with no GPU. Two setups of one build write different keys. The setups of run 47869755657's image (`d8a5673e…`) and of `Dockerfile.adapter` over it (`837aa45b…`, which adds only the adapter's Python files, so the same `deep-prove-worker`) wrote vks of 48,638 and 48,633 bytes (SHA-256 `3bcdf63d…` and `64f2c094…`), and different pks; an earlier build (`e9767dc5…`) wrote `8fd88132…`. Each session loads one setup's record and the harness commits to that setup's vk, so nothing here depends on the bytes being reproducible; a reader who reruns `setup` gets a key of their own, not ours.
2. **C3's commitment copy.** The harness stores a control commit's verifier files under `results/<release>/<system>/_controls/` and keeps only the prover files' names and digests (`prepare_perturbed` in `harness/src/iproofs/runner.py`), so the 8.6 GiB pk of W' stays out of `results/`. `gpt2.vk` is 48,638 bytes, far under SIZE-1's 5 MiB.
3. **C6: bytes the verifier does not read.** `verify_reads` is declared per part (`system.yaml` `proofs.verify_reads`), so it names the whole `proof.bin`, but the verifier does not check every byte of it. In the session 1 of the earlier sessions ([Status](#deepprove-adapter)), two of C6's five bit flips were accepted. Both land in `output_claims[k].point` (k ≥ 1) of a Requant LogUp proof: the verifier computes those points itself from its own challenges, absorbs none of them into the transcript, and reads only claim 0's point from the file (`zkml/src/lookup/logup_gkr/verifier.rs` L232-L252, `lookup/operation/generic_verify.rs` L130, L145, `structs.rs` L581-L585, L625-L627 at the pin). These elements are about 16 % of the file; zeroing all of them (72,260 elements, 1,151,786 bytes) still verifies, while a flip in claim 0's point is rejected. A flip there changes no check and nothing the proof states (the reply, the tokens, the IO tensors). One more C6 flip, in a sumcheck round message, ended in a panic (exit 101: dp-crypto's `sumcheck/verifier.rs` L149-L151 raises `panic!`, not an error), which the adapter maps to `no_verdict`; the other two were rejected. In the session 1 recorded here, one flip of five was accepted, again in an unread point (bit 85,312,293: `output_claims[39].point[3]` of a Softmax LogUp proof); two ended in exit 101 (a Logits sumcheck evaluation and a Requant `circuit_outputs` element) and two were rejected (LogUp round evaluations). The head's fields are treated as before: `verify` replaces the proof's `tokens` with the request, so a flip there is replaced too and the note in `warnings` says so; `model_name`, `prompt` and `llm_response` (about 4 KiB) are only logged or ignored ([`llm.rs` L20-L26][U-llmhead]; [`verify.rs` L105-L108, L122-L131][U-vhead]), so a flip there that leaves the string valid UTF-8 is accepted.
4. **End tokens and prompt round trips.** On CPU for the beacon round in `levels/L1-beacon.json` (33867489), greedy FP32 GPT-2 emits no 50256 in any of the 15 prompts' 512-token replies, and all 15 prompts tokenize back to their ids with `tokenizer.json` (`tokenizers` 0.23.3). With `--ignore-eos` an end token no longer shortens a reply.
5. **score (STANDARD.md §7.5)** is not wired: nothing at this pin gives each position's log-probabilities on the reference reply from the quantized model `gpt2.pk` commits to. `extract-logits` takes token ids but always quantizes through the DuQuant transform and a fixed calibration prompt cycled or cut to the input's length ([`extract_logits.rs` L333, L373-L374][U-xl]; [`llm.rs` L287-L306][U-adapt]), not the worker's `into_provable_llm(seed)` at capacity 1,024 ([`immediate.rs` L549-L551][U-im549]); `one-shot --params` takes text only and always proves ([main.rs L356-L362][U-wos]). The KL detail is not measured. Top-token agreement (§7.4) needs nothing from the adapter: the reference engine scores the row's proved replies, which no job has done for this row yet.

## Tests

The CPU tests in `systems/deepprove/tests/` run the entrypoint in process with `deepprove_stub.py` in place of both upstream programs. The stub's keys and proof files follow the layouts above and its verifier prints upstream's strings. `tests/fixtures/verifier/` holds the real `deep-prove-cli verify`'s own output for nine cases (exit 0, 1 and 101) on a proof of the earlier 2026-12-08 session 1, and `test_verdicts_of_the_real_verifier` maps each (INV-ADAPTER-9; its README says how they were captured). `test_deepprove_weight_change.py` runs `weight_change.py` on a small model it writes, against a hand-computed case.

[U-llmhead]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/middleware/llm.rs#L20-L26
[U-vhead]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/verify.rs#L105-L131
[U-xl]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/bin/extract_logits.rs#L333-L374
[U-adapt]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/zkml/src/model/llm.rs#L287-L306
[U-im549]: https://github.com/Lagrange-Labs/deep-prove/blob/099797630784ee3868d5755de439c2826439f4ff/deep-prove/src/bin/worker/immediate.rs#L549-L551

## Plan

[`plan.yaml`](plan.yaml) is this system's plan (STANDARD.md §10): for each of the 20 figures of §4.2 and each of the six checks, the upstream command at the pin, the record field it fills and the evidence (a test or a stored run); the time limit of every call per profile (§10.2); and the campaign's jobs. `uv run iproofs plan check systems/deepprove/plan.yaml` prints each limit beside the slowest stored call it guards and each job's cost estimate (a planning number, §10.2), and `--job ID` names every entry that job still rests on empty. No paid job launches while an entry it rests on is empty (§13).

- Sessions run on `prover-h200-hosted`; every timed verify runs on `verifier-cpu-hosted` from the kept proofs (§6.4).
- Limits are 3 times the slowest stored call of 2026-12-08, rounded up to 600 s: `prove` 16,200 s (session 1's five calls took 5,295.4 s), `commit` 1,200 s (the setup's, 201.9 s), `verify` 600 s on either profile (40.1 s on the CPU verifier). `perturb` and `mutate_reply` were not timed in those records, so their limits are empty.
- Upstream publishes its figures on a 24-core CPU machine and documents both a CPU-only build and a GPU build. The row runs on one H200 like every prover row (§4.6) and uses the GPU build (§4.7: the H200 is held either way); device use shows how much of it DeepProve uses (the stored sessions' mean GPU use over `prove` was 4.41, 4.45 and 3.88 %).
- Generation is the adapter-reported prove phase `generate` ([§The steps of a prove call](#the-steps-of-a-prove-call)); proving is the rest of the call.
- One setup job runs upstream's setup inside `commit` and stores the 9.2 GB pk; each session restores it. Two setups of one build wrote different keys ([§Open items](#open-items), 1), so `setup_deterministic` is false and a session keys on the setup it loaded (§11.2).
- Each counted session keeps its proofs and commits W′ in the same job for P1; a re-verify job per session verifies them on the CPU verifier.
- Each job's estimate, timeout and the §11.3 row that forces it (`estimate_s`, `timeout_s`, `repeats`) are empty until a new campaign has a reason to run, as is the stored run path a session's `setup=` and a re-verify take; `iproofs plan check --job ID` refuses each job until they are filled.
