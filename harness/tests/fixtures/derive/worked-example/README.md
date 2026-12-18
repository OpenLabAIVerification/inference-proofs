# Worked example (test fixture, not a result)

A hand-computed case. The inputs are invented round numbers and describe no system. `inputs.json` holds the events, release times and recorded metrics; `expected.json` holds the values computed by hand. `run.json` is the same case as a run record stored before STANDARD.md, whose derived values `iproofs derive --check` recomputes from their stored inputs (it keeps the scopes it was written with), with `reference.yaml` (price 3.6 USD/gpu_hour, 1 GPU) as a fixture input and the workload's asserted inputs (8e9 active parameters, 8 weight bits) in its own `inputs` object, as the runner copies them. `workload.yaml` holds the parameter count for the G4 gate fixture, a run recorded before run.json carried `inputs`. Tests compare with `math.isclose(rel_tol=1e-12)` because a decimal such as 0.0125 has no exact binary64 form.

By hand, at `prove.session` (prove start 62.5 s to the last release at 125 s, 62.5 s, 5 proofs of 1,000 tokens, 5 requests):

- `rate_prove.session` = 5,000 / 62.5 = 80 token/s; `seconds_per_token_prove.session` = 0.0125 s/token;
- in `run.json` only (a run no longer prices itself, STANDARD.md §4.6): `cost_per_1k_tokens_prove.session` = 0.0125 × 1,000 × 3.6 / 3,600 = 0.0125 USD; `cost_per_request_prove.session` = 12.5 × 3.6 / 3,600 = 0.0125 USD;
- `seconds_per_active_weight_bit_token_prove.session` = 0.0125 / (8e9 × 8) = 1.953125e-13 s/bit_token;
- `tokens_covered_per_proof` = 5,000 / 5 = 1,000 token; 2,000,000 B/request and 5 s/request to verify.

`run.json` holds no GPU count, so it has no D-GSPR-S; `expected.json` holds its value (12.5 gpu_s/request) for the test that passes one.
