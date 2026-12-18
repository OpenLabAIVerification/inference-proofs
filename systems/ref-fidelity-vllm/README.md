# ref-fidelity-vllm: the fidelity reference in vLLM

Under [STANDARD.md §7.1](../../STANDARD.md#71-reference-and-controls), whenever llama.cpp at the level's pinned commit cannot run a rung's 16-bit reference model, the reference, its rerun control, and the smaller comparison model run in vLLM instead. Llama 4 Maverick triggers this fallback: llama.cpp v0.9.0 (`cd959bae`) loads the 16-bit GGUF on 8 H200 GPUs but crashes on its first forward operation with `ggml_cuda_compute_forward: MUL_MAT_ID failed ... an illegal memory access was encountered` (verified under `CUDA_LAUNCH_BLOCKING=1`). The crash persisted across `GGML_CUDA_PDL=0`, `GGML_CUDA_DISABLE_GRAPHS=1`, both combined, disabled flash attention, disabled warm-up, batch size 256, and single-slot mode across two different machines, affecting both our own BF16 conversion and Unsloth's BF16 GGUF. By contrast, the 8-bit `Q8_0` file runs cleanly at 16 slots (325 tokens/s). Each merged expert tensor contains 128 × 8,192 × 5,120 elements, overflowing a 32-bit index, which is the likely (though unconfirmed) cause.

## Engine

Uses vLLM 0.32.0 from the same digest-pinned image as the serving baselines (`docker.io/vllm/vllm-openai@sha256:befccf0e…`, build commit `5df63a72`). The entrypoint loads each model once via vLLM's offline engine (`vllm.LLM`) with `dtype="bfloat16"`, `tensor_parallel_size` matching the job's GPU count, `max_model_len` set to the longest prompt plus 512 plus 64, prefix caching disabled, image inputs disabled, and seed 0. Prompts are passed as raw token IDs (with no BOS token prepended, matching llama.cpp's server behavior) with `temperature=0`, `max_tokens=512`, and `ignore_eos=True` so greedily selected end tokens remain in the reply and generation continues to 512 tokens (STANDARD.md §2). `min_tokens` is not set: vLLM masks end tokens while a reply is shorter than it, which would keep a greedy end token out of the reply. The `rerun` control submits prompts in reverse order and restores prompt order when writing replies, measuring how sensitive outputs are to batching order.

## Calls

`iproofs fidelity run --engine vllm` issues three calls: `info`, `prove` with `call: reference` (loading the publisher's 16-bit safetensors from `/models` to produce both the reference and `rerun` control), and `prove` with `call: other_model` (loading the smaller comparison model). Any control recipe not handled by this image is recorded as failed with its reason. Quantized controls are generated separately via `iproofs fidelity run --part controls` using the `ref-fidelity` image. KL divergence is not computed here because the KL (STANDARD.md §7.5) requires llama.cpp's base logits on the 16-bit model.

## Top-token call (STANDARD.md §7.4)

A job with `"call": "top-token"` (`iproofs top-token run`) loads the reference once and generates nothing. Each keyed request `{"key", "prompt", "reply"}` goes in as one token-id sequence with `prompt_logprobs` ("Number of log probabilities to return per prompt token", [sampling_params.py](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/sampling_params.py#L347-L349)) and `max_tokens=1`. Entry `j` of `prompt_logprobs` is the next-token distribution after tokens `0` through `j − 1`, so the entries from the prompt's length on are the reply's positions. Because vLLM lists the sequence's own token first, then the most probable tokens, the adapter sorts each position's entries by probability (ties to the lower token id) and takes the first. The engine starts with `max_logprobs` at `MIN_LISTED` (5), enough to see every token that shares the largest value. Each chunk of 32 requests appends its `{"key", "top"}` lines to `/io/top-token/scores.jsonl` as it finishes (§10.5).

### Stored teacher-forced pass (v1.0)

`results/v1.0/teacher-forced/llama-4-maverick/run-vllm.json` holds a pass of an earlier adapter commit that scored the reference reply with 256 listed tokens per position, for the definition of §7.4 that STANDARD.md replaced and the KL detail of §7.5. The adapter no longer runs it; the record stays. On Llama 4 Maverick (8 H200 GPUs, n = 1 run), scoring all 360 prompts took 40 s after a 291 s model load. Because that pass evaluates the entire sequence as a single prefill whereas the stored reference reply was generated token-by-token during decode, 16-bit floating-point arithmetic can order near-tied logits differently between the two paths: the reference's own pass matches its stored reply at a mean of 506.8 out of 512 positions (median 508, n = 360). Among differing positions, an average of 4.4 per prompt differ in both the pass and its rerun, while 1.6 differ in only one.

## Tests

`tests/test_ref_fidelity_vllm.py` exercises both call types and the top-token call on CPU using a mock vLLM interface.

## Plan

[`plan.yaml`](plan.yaml) (STANDARD.md §10, §7) lists no call: `iproofs fidelity run` drives this reference, and each of its calls takes the rung job's `call_limit_s` in `reference/<release>-plan.yaml`, checked there against the slowest stored fidelity call of the rung (§10.2).
