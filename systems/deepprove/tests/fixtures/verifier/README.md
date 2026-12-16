# The verifier's own output, captured

Each case is one call of upstream's verifier, `deep-prove-cli verify`, with its standard output (`<case>.stdout`),
standard error (`<case>.stderr`) and exit code (`<case>.exit`), kept as it printed them (ANSI colours included).
`tests/test_deepprove_level1.py` maps each onto a verdict (INV-ADAPTER-9: every documented exit code).

- **Upstream:** Lagrange-Labs/deep-prove at `f79de4324971855517f98f1bad96be33ed87d058`, dp-crypto at `56d8fe9`.
- **Binary:** `/usr/local/bin/deep-prove-cli` (the CPU build, default features, SHA-256
  `73a429225ee7e2708c3b9a08022924d11c37224d01f7e9d52d5d72ae0929bb20`) in the adapter's image
  `ghcr.io/ai-verification-observatory/deepprove@sha256:bbd2fff878aae8f09108f41003cdb14924e48d301290f9fd17fed6924bcbb303`,
  run in that image on verifier-cpu-hosted (no GPU), in a folder holding `proof.bin` and `gpt2.vk`.
- **Captured:** 15 Dec 2026.
- **The proof:** req-0 of the first of the 2026-12-15 sessions on the GPT-2 rung (`preview/deepprove/2026-12-15/slot-1`), 13,477,185
  bytes, SHA-256 `275c6b752a71704dffeb4678e5f5ac9c01d2b338ec74adb057793baa9a3f4dbd` (its manifest's `proof.bin` part); its
  key is that session's `gpt2.vk` (SHA-256 `39512db7…187f`), the key of W′ its `_controls` commit's (`2a703ba0…6248`).
  Neither is stored here.
- **The bit flips:** this pin's control suite flips no proof bits, so the three cases come from seeded flips
  (`random.Random(20261215)`, a bit drawn uniformly from the zkml Proof, bytes 7,090 to 13,409,261, between the head and the
  IO), each the first flip with its outcome; the first 4 flips gave all three.
- **The command:** `deep-prove-cli verify proof.bin --vk gpt2.vk --max-context 1024 --ignore-eos true`, per case:

| Case | What was changed | Exit | Verdict |
|---|---|---|---|
| `accept` | nothing | 0 | accept |
| `reply-changed` | reply token 200, plus one, where the verifier reads it (the adapter's `mutate_reply`) | 1 | reject |
| `prompt-changed` | prompt token 100 of the head's `tokens`, plus one (what `verify` writes when the request differs) | 1 | reject |
| `other-setup` | the key of the other weights W′ (the session's C3 control) | 1 | reject |
| `truncated` | the proof cut to its first 6,738,592 bytes (half) | 1 | invalid_call |
| `missing` | no proof file | 1 | invalid_call |
| `bitflip-rejected` | bit 47,890,393 flipped (flip 0): a LogUp sumcheck claim fails | 1 | reject |
| `bitflip-panic` | bit 35,994,070 flipped (flip 3): dp-crypto's sumcheck verifier panics | 101 | no_verdict |
| `bitflip-unread` | bit 65,169,298 flipped (flip 2): the verifier accepts the proof all the same | 0 | accept |
