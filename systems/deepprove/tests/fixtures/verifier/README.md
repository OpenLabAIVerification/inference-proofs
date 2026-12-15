# The verifier's own output, captured

Each case is one call of upstream's verifier, `deep-prove-cli verify`, with its standard output (`<case>.stdout`),
standard error (`<case>.stderr`) and exit code (`<case>.exit`), kept as it printed them (ANSI colours included).
`tests/test_deepprove_level1.py` maps each onto a verdict (INV-ADAPTER-9: every documented exit code).

- **Upstream:** Lagrange-Labs/deep-prove at `099797630784ee3868d5755de439c2826439f4ff`, dp-crypto at `22e8e93`.
  That is the adapter's previous pin; at `f79de4324971855517f98f1bad96be33ed87d058` these cases are
  recaptured from the first session's proof.
- **Binary:** `/usr/local/bin/deep-prove-cli` of the adapter's image
  `ghcr.io/ai-verification-observatory/deepprove@sha256:d8a5673e6399e0a12038302b9ae9f8129de74dae8469703ae65fbb2471da4333`
  (the CPU build, default features), taken from the image's layer that holds it, run in `ubuntu:24.04` (linux/amd64,
  emulated). The verifier needs no GPU.
- **Captured:** 8 Dec 2026.
- **The proof:** req-0 of the first of the 2026-12-08 sessions on the GPT-2 rung with run 47869755657's image (its record was
  `preview/deepprove/slot-1` until the sessions with the step split replaced it), 14,575,818 bytes,
  SHA-256 `62732e22f6e40103102822d072debd2375519f71ca84f00331bc353dc803e0e5`; its key is that session's setup's
  `gpt2.vk`. Neither is stored here.
- **The command:** `deep-prove-cli verify proof.bin --vk gpt2.vk --max-context 1024 --ignore-eos true`, per case:

| Case | What was changed | Exit | Verdict |
|---|---|---|---|
| `accept` | nothing | 0 | accept |
| `reply-changed` | reply token 200, plus one, where the verifier reads it (the adapter's `mutate_reply`) | 1 | reject |
| `prompt-changed` | prompt token 100 of the head's `tokens`, plus one (what `verify` writes when the request differs) | 1 | reject |
| `other-setup` | the key of the other weights W′ (the session's C3 control) | 1 | reject |
| `truncated` | the proof cut to its first 7,287,909 bytes (the session's C5 control) | 1 | invalid_call |
| `missing` | no proof file | 1 | invalid_call |
| `bitflip-rejected` | bit 53,048,716 flipped, in a Softmax LogUp round evaluation (the session's C6 trial 1) | 1 | reject |
| `bitflip-panic` | bit 39,523,569 flipped, in a Requant LogUp sumcheck message: dp-crypto panics | 101 | no_verdict |
| `bitflip-unread` | bit 17,930,286 flipped, in `output_claims[44].point` of a Requant LogUp proof, which the verifier does not read (the session's C6 trial 0) | 0 | accept |
