# Fixtures

`statement-512.bin` is the file `ni-prove` wrote beside a 512 + 512 proof that `ni-verify` accepted, on 2026-12-30 on a rented machine, with upstream at `c395393ad472262ebd25b0dceaeb16b07b7b95ed` (AVX-512 build, F47, T = 2^-23). The prompt is a sample from zkvm-inference's tests, not one of the rung's; the reply is GPT-2's. It holds token ids and two constants, and nothing of the weights.

```sh
ni-prove --data-dir GEN --model F47 --out PROOF
```
