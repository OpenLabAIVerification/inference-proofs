# ref-fidelity-cpu: the fidelity reference, built for CPUs

The fidelity reference of [STANDARD.md §7.1](../../STANDARD.md#71-reference-and-controls) in llama.cpp at the level's pinned commit, compiled without CUDA, running [`systems/ref-fidelity/entrypoint`](../ref-fidelity/entrypoint) unchanged. Its first use is top-token agreement (§7.4): `iproofs top-token run --engine llama.cpp-cpu` sends it the rung's proved replies and the controls' replies and stores the reference's top token at every reply position. `iproofs fidelity run --engine llama.cpp-cpu` drives it the same way as the CUDA image. A reference job, not a row.

## Engine

- llama.cpp v0.9.0 at commit `cd959bae99ff4bed22bef2604f45241c09bbb8c8`, the commit of `ref-fidelity` and of the level file. `inputs.lock` pins the sha256 of `git archive --format=tar HEAD` at that commit; the image build checks it.
- The build follows upstream's [.devops/cpu.Dockerfile](https://github.com/ggml-org/llama.cpp/blob/cd959bae99ff4bed22bef2604f45241c09bbb8c8/.devops/cpu.Dockerfile) at the pin on digest-pinned `ubuntu:24.04`, with `GGML_CUDA=OFF`, static libraries, the three binaries the entrypoint runs, and no web UI or HTTPS (the same build scope as `ref-fidelity`).
- **One kernel set on every host.** `GGML_NATIVE=OFF` and the x86 ISA fixed at SSE4.2 (`GGML_SSE42=ON`, AVX, AVX2, AVX-512, FMA, F16C and BMI2 off). ggml picks its matrix kernels from these flags at compile time, and a native build would pick them from the build host, so two hosts could compute other sums from one image and pin. SSE4.2 runs on every x86-64 host and under emulation (Rosetta 2 offers no AVX). The flags are recorded in the image's `inputs.json` as `ggml_isa`. The cost is speed: wider vector units are not used.
- Conversion dependencies: `systems/ref-fidelity/convert-requirements.txt`, installed by hash.
- No upstream source file is changed (AGENTS.md rule 1).

## Top-token call (§7.4)

The job `{"subcommand": "prove", "call": "top-token", "requests_file": ..., "dtype": ..., "slots": N}` converts `/models` to `/io/work/reference.gguf` and writes its sha256 to `/io/top-token/status.json`. With `expect_reference_gguf` in the job (the converted file earlier runs of the same reference identity recorded), another file stops the call. It then starts one `llama-server` with `N` slots and, for each request `{"key", "prompt", "reply"}`, asks for the top token after the prompt and each prefix of the reply (`n_predict` 1, greedy, `cache_prompt` on a pinned slot, as the teacher-forced pass of `systems/ref-fidelity/README.md`). Each finished request appends `{"key", "top"}` to `/io/top-token/scores.jsonl`, so a call stopped at its deadline keeps every finished line (§10.5). Ties go to the lowest token id: the entrypoint's `score_requests` cites the llama.cpp lines.

On this tree's development host (Apple silicon, linux/amd64 under Rosetta 2, 2026-12-09, n = 1 run), GPT-2 at F32 scored two 512-token replies in one call of 54 s including conversion and load; the reference's own reply agreed with its top token at 512 of 512 positions.

## Plan

[`plan.yaml`](plan.yaml) (STANDARD.md §10, §7) lists no call: `iproofs top-token run` and `iproofs fidelity run` drive this reference, and each of their calls takes the rung job's `call_limit_s` in `reference/<release>-plan.yaml`, checked there against the slowest stored call of the rung (§10.2).
