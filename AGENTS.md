# AGENTS.md

Instructions for coding agents (and humans) working in this repository. Read this file, then the sections of `STANDARD.md` your task touches.

## What this project is

An open benchmark for provable inference. Level 1 (`levels/L1.yaml`) is a ladder of open-weights models. On each rung, every system we can run at a public pin, with no source change of ours, gets one fixed request, six checks we run ourselves and one figure: the cost of proving a reply as a multiple of serving it. Rows that pass the six checks and carry every required figure are ranked by that multiple inside their rung, never across rungs (STANDARD.md §9). It runs provers; it does not build or certify them.

## Source of truth

`STANDARD.md` is the only source of truth. Code, `levels/`, `schema/` and the site follow it; where they disagree, fix them or change `STANDARD.md` in the same pull request. Cite a rule as `STANDARD.md §n.m`, or `§n.m` inside a file that already names it. Git holds the history of every rule.

## Hard rules

These protect the figures. Everything outside this list is practice, and practice gives way when it blocks the work: take the smallest clean change, and say what changed.

1. **Never patch a prover.** Adapters wrap upstream tools at a full commit hash. No source change, no undocumented parameter. If an adapter cannot work without a change, stop and open an issue.
2. **No published number without its labels** (§12). Every number in `results/`, `releases/` and on the site carries unit, timing scope, grade and source, and a system's page shows the scope and n with it. The ladder, Compare and a share card print a figure with its unit alone, its labels in its title (`web/DEPTH.md`).
3. **Derived numbers are computed, not typed.** A ratio goes into `iproofs.derive` so CI recomputes it.
4. **Weakening flags only in control jobs** (§6.2, §13). A flag that weakens a system's statement (for example SASH's `--unsound-skip-*`) is never used outside a negative-control job, never to make a run pass.
5. **Never fabricate or round away results.** A failed run is recorded with its exit code and last lines. Report ranges and sample sizes, never a single best run.
6. **The commitment the verifier checks comes from the harness record**, never from files sent with a proof.
7. **No secrets, hosts or personal data.** No API keys, SSH aliases, IP addresses, account names or machine identifiers beyond the machine record (§5.2).
8. **No weights in the repository.** Models are referenced by public source and content hash.
9. **Claims follow the systems' own documentation** (§4.4, §8.1). On a claim card, copy what the system states at the pinned commit, link it, and write "not stated" where it is silent. Do not infer security properties. A value that rests on our reading of the publisher's words, not on a sentence that says it, is marked "read as" with the quotes it rests on and is graded Mostly met at most, for every system alike; the name of a construction is never read as a claim. A quote is printed as the publisher's words; it never sets a check state.
10. **Neutral language.** Rank only by §9, inside one rung; nothing is ranked across rungs. No superlatives ("best", "fastest", "secure") and no self-description ("neutral", "independent") on the site. Describe what was measured. Say "proved", "bound", "attested" or "sampled" precisely; never "provably safe".
11. **Pin everything and check pins against content** (§11.1, §12): full commit hashes, image digests, toolchain versions, weights sha256 and model digest at fetch. The manifest records the adapter commit and image digest. Ubuntu packages need no version pin: the base image's digest anchors them.
12. **No paid job without a complete plan** (§10, §13). `systems/<name>/plan.yaml` has an entry for every figure of §4.2 and every check of §6; `docs/runbooks/hf-job.sh launch` refuses a job otherwise. Time limits come from the plan.
13. **Stored records are never edited** (§12). `results/`, `releases/` and the records under `preview/` change only by a new record.

## Working practice

- Slow work (prover builds, GPU runs) runs on a GPU host, launched by `docs/runbooks/hf-job.sh launch`. CPU-only steps (schema checks, the verifier on stored proofs, adapter tests on fixtures) run anywhere.
- Every derived figure ships a test against a hand-computed case. Every adapter ships a CPU-only test against stored fixtures and a stub session that reaches the board with every figure (§10.1). A new schema ships one valid example.
- Tests check results (numbers, states, records, exit codes), never wording, markup or links.
- Before pushing: `ruff check`, `ruff format --check`, and the tests of what you touched. CI runs the rest (`make ci` runs it locally). A red check on `main` is fixed or deleted, not left.
- A line added to the site is placed by depth: the surface shows results, each step down shows more of how they were taken (`web/DEPTH.md`, a guide).

## Writing style

A preference, not a gate: plain, dense, active voice, short sentences. Define a term once (`STANDARD.md §2` holds the vocabulary). Numbers carry units and conditions. Use commas, colons or parentheses rather than dashes in prose.

## Layout

| Path | What |
|---|---|
| `STANDARD.md` | what is measured, why and how |
| `levels/` | level definitions (`L1.yaml`), their beacon records, and archived level files by digest |
| `schema/` | JSON Schemas with valid examples |
| `harness/` | the `iproofs` package and its tests |
| `systems/<name>/` | one adapter per system, with its plan (`plan.yaml`, §10) |
| `workloads/`, `reference/` | inputs; hardware profiles and rung plans (`reference/<release>-plan.yaml`) |
| `results/`, `releases/` | run records, frozen releases (never edited) |
| `docs/` | `REPRODUCE.md` and runbooks (`docs/runbooks/hf-job.sh` launches every paid job) |
| `web/` | the site: `app/` the application (prerendered, served at `/` by Vercel from `vercel.json`), `app/data/` its data written by `iproofs site data` (committed), `content/` the authored words |
| `whatis/` | standalone explainer page (`index.html`), served at `whatis.inferenceproofs.ai` by Vercel from `whatis/vercel.json` |
| `preview/` | development records for the release after v1.0 and `preview/build.py`, which builds their board in a copy of the tree and writes the site's data from it; not results |
| `paper/` | the methodology paper: `build.py` writes its figures from the site's data, then its `.tex` and `.pdf` from its `.md` |
