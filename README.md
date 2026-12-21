<div align="center">

<a href="https://www.inferenceproofs.ai"><img src="web/app/public/og/home.png" alt="INFERENCE ⊢ PROOFS in white on a night ground, the turnstile in blue. inferenceproofs.ai." width="100%"></a>

<h1>Inference Proofs</h1>

<p><strong>An open benchmark for provable inference.</strong><br>
Shared open-weights models, standardized hardware, consistent timing rules,<br>
and a claim card next to every number explaining what the proof actually establishes.</p>

<a href="https://github.com/OpenLabAIVerification/inference-proofs/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/OpenLabAIVerification/inference-proofs/ci.yml?branch=main&style=for-the-badge&label=CI&logo=githubactions&logoColor=white"></a>
<a href="releases/v1.0/board.json"><img alt="Level 1, release v1.0" src="https://img.shields.io/badge/Level%201-v1.0-5B7BFF?style=for-the-badge"></a>
<a href="https://www.inferenceproofs.ai"><img alt="Site" src="https://img.shields.io/badge/site-inferenceproofs.ai-0B0B0B?style=for-the-badge"></a>
<br>
<a href="pyproject.toml"><img alt="Python 3.12 | 3.13" src="https://img.shields.io/badge/python-3.12%20%7C%203.13-3776AB?style=for-the-badge&logo=python&logoColor=white"></a>
<a href="https://docs.astral.sh/uv/"><img alt="uv" src="https://img.shields.io/badge/managed%20by-uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white"></a>
<a href="CONTRIBUTING.md#tests-and-ci"><img alt="mypy strict" src="https://img.shields.io/badge/types-mypy%20strict-2A6DB2?style=for-the-badge"></a>
<a href="https://docs.astral.sh/ruff/"><img alt="Ruff" src="https://img.shields.io/badge/lint-ruff-D7FF64?style=for-the-badge&logo=ruff&logoColor=black"></a>
<br>
<a href="STANDARD.md"><img alt="Methodology: STANDARD.md" src="https://img.shields.io/badge/methodology-STANDARD.md-F2A900?style=for-the-badge"></a>
<a href="LICENSE"><img alt="Code: Apache-2.0" src="https://img.shields.io/badge/code-Apache--2.0-D22128?style=for-the-badge&logo=apache&logoColor=white"></a>
<a href="LICENSES/CC-BY-4.0.txt"><img alt="Data: CC BY 4.0" src="https://img.shields.io/badge/data-CC%20BY%204.0-EF9421?style=for-the-badge&logo=creativecommons&logoColor=white"></a>
<a href="CONTRIBUTING.md"><img alt="DCO" src="https://img.shields.io/badge/commits-DCO%20signed-2EA44F?style=for-the-badge"></a>

<p>
<a href="https://www.inferenceproofs.ai"><b>Results</b></a> ·
<a href="https://www.inferenceproofs.ai/learn"><b>Learn</b></a> ·
<a href="STANDARD.md"><b>The standard</b></a> ·
<a href="systems/README.md"><b>Add a system</b></a> ·
<a href="docs/REPRODUCE.md"><b>Reproduce</b></a>
</p>

</div>

---

## Contents

- [Why this exists](#why-this-exists)
- [What gets measured](#what-gets-measured)
- [Anatomy of a number](#anatomy-of-a-number)
- [The six checks](#the-six-checks)
- [The five criteria](#the-five-criteria)
- [How a run works](#how-a-run-works)
- [Level 1, release v1.0](#level-1-release-v10)
- [Quick start](#quick-start)
- [Repository layout](#repository-layout)
- [Principles and non-goals](#principles-and-non-goals)
- [Contributing](#contributing)
- [Licence](#licence)

---

## Why this exists

Several open-source systems can now cryptographically prove that a language model produced a given output. Each project publishes its own benchmarks, yet those numbers are almost impossible to compare side by side because four variables change at once:

| Variable | Why published results diverge | How this benchmark controls it |
|---|---|---|
| **Model** | An 8B dense model vs a 400B mixture-of-experts model at a different precision | One ladder of open-weights models chosen by us, each pinned by public source and content hash, and one fixed request on every rung |
| **Hardware** | Each team's own GPU, driver, and CPU setup | One H200 for every prover row (the fewest H200 that hold the publisher's setup where it documents only several GPUs), named hardware profiles with full machine records |
| **Timing rule** | "Proving time" may or may not include start-up, weight commitment, or batching | One timing rule, measured by our harness from outside the prover container |
| **Claim** | One proof binds the weights, another samples activations, a third checks a single layer | A claim card per system, copied from the system's own documentation |

The first three differences can be standardized away. The fourth cannot: two systems proving different statements are doing different work, not simply running faster or slower. Inference Proofs therefore standardizes what it can and **labels what it cannot**. It follows the spirit of [Ethproofs](https://ethproofs.org/) for zkVMs, with one addition for AI inference: the claim card.

> [!IMPORTANT]
> This project **runs** proof systems and ranks passing systems within each model rung by one measured figure: the cost of proving a reply as a multiple of serving it ([STANDARD.md §9](STANDARD.md#9-ranking)). It does not build or certify provers, and it never ranks systems across models.

## What gets measured

For one fixed request (512 prompt tokens, then a 512-token greedy reply, every reply token checked) on one open-weights model, [STANDARD.md](STANDARD.md) answers three questions:

1. **Cost.** How many times more proving a reply costs than serving the same reply without a proof, on the hardware each one holds, in held GPU-seconds; the whole proved reply, generation included, beside it.
2. **Checks.** Whether the proof stands up to six tests we run ourselves.
3. **Fidelity.** How close the proved replies are to the publisher's own model.

Every row carries the 20 figures of [§4.2](STANDARD.md#42-table-of-required-figures): the cost of a further reply and its generation and proving parts, the total and proving multiples, the one-time work and the replies after which it stops mattering, the serving baseline, proved and served rates, device use, verify time and proof size per reply, two fidelity figures, the six checks, the five criteria, the publisher's stated security level and the proved precision. A row with a figure missing is listed as incomplete, with the figure and the reason, and has no position.

The baseline is the same model served without proofs by vLLM at its release precision, on the fewest H200 that hold it, at the load where a reply is cheapest ([§4.5](STANDARD.md#45-baseline)). Each system runs through an [adapter](systems/README.md) pinned at a full Git commit hash with documented settings only:

```
info → setup → commit → prove → verify
```

The harness times every call and proof release from outside the container, samples GPU and host telemetry, tests every verifier with the same tampering controls, and recomputes every derived figure in CI from the stored records.

## Anatomy of a number

Every number stored in this repository is one `quantity/1` object, so none appears without its labels ([§12](STANDARD.md#12-publication)):

```jsonc
{
  "value": …,                 // null only with a reason
  "unit": "gpu_s/request",    // one unit per quantity on every row and page
  "scope": "prove.session",   // which harness clock events bound it
  "grade": "derived",         // measured, derived or asserted
  "null_reason": null,
  "source": {                 // the record, or the formula and its inputs
    "kind": "derivation",
    "ref": "derive:<formula id>@<harness version>",
    "inputs": ["…/run.json#/metrics/…"]
  }
}
```

| Grade | Meaning |
|---|---|
| `measured` | recorded directly by our harness |
| `derived` | computed in CI from a named formula |
| `asserted` | a fixed input (for example, a model's parameter count) with its source and date |

| Word | Use |
|---|---|
| **proved** | established by a sound verifier's acceptance |
| **bound** | a computation link constrained by verification |
| **sampled** | statistical check over a random subset |
| **attested** | vouched for by hardware or a signer |

Never say "provably safe". Derived figures are always **computed, never typed**: CI recomputes each from its inputs and fails on any difference.

## The six checks

A system is ranked only when it passes six checks our harness runs ([§6](STANDARD.md#6-the-six-checks)). Each is `held`, `failed` or `undecided` with its cause:

| Check | Holds when |
|---|---|
| **Run** | Three cold-start sessions, one per prompt slot, built from the public pin with no source change of ours, each with an accepted proof covering every request |
| **Model** | A prover committed to the weights and run with one weight changed (P1) never gives an accepted proof, and an honest proof is refused against the changed weights' commitment (C3) |
| **Prompt** | Changing one prompt token (C2) makes the verifier refuse the proof |
| **Reply** | Every proof covers all 512 reply tokens, and changing the first, the last, or an interior reply token (C1) makes the verifier refuse it |
| **Verify without weights** | Every verdict comes from a verify call with no GPU and no model file, shown by a file-open trace |
| **Fidelity** | On the fresh tokens of the proved replies, the original model picks the proved token more often than it picks the bar's, a deliberately damaged copy's |

Every control trial has an untouched **honest twin** that must be accepted; a refused twin voids the trial. An accepted tampered input prints `failed` only once upstream's own command, outside our adapter, accepts it too ([§6.5](STANDARD.md#65-accepted-tampering)). Flags that weaken a prover's guarantees (such as SASH's `--unsound-skip-*`) appear only in negative-control jobs. Controls C4 to C8 (replay, truncate, bit flip, swap, drop part) are optional details and set no check. None of the checks attempts a forgery: soundness and weight secrecy are not tested empirically.

## The five criteria

Beside the checks, five criteria show how far each system is from an ideal prover ([§8](STANDARD.md#8-the-five-criteria)). Each takes one step: `Met`, `Mostly met`, `Partly met`, `Not met` (or `Failed`, or `Not stated`), or `Not decided`.

| Criterion | What Met requires |
|---|---|
| **Integrity** | A proved soundness bound that covers the run, with every exponent at least 128 |
| **Confidentiality** | Zero knowledge proved for the configuration run, and a published list of visible values with none that depends on the weights |
| **Fidelity** | Proved replies shown above the midpoint between a rerun of the reference and its 8-bit copy |
| **Formally verified** | A machine-checked soundness theorem covering the verifier binary run, rebuilt by us with the publisher's pinned toolchain |
| **Trust assumptions** | Soundness rests on cryptography alone, with no setup secret |

Four criteria are computed from quoted facts in `systems/<name>/properties.yaml`; no step is typed by hand. A value that rests on our reading rather than a sentence is marked "read as" and is capped at `Mostly met`. Fidelity comes from our run, and a failed check can only lower a criterion. Criteria are never combined into one score and never move a position.

## How a run works

```mermaid
flowchart LR
    L["Plan<br/>systems/&lt;name&gt;/plan.yaml"] --> H
    W["Workload<br/>model hash · prompt digest"] --> H
    P["Hardware profile<br/>GPU · CPUs"] --> H
    H["iproofs run<br/>binds GPU and CPUs,<br/>checks the host"] --> A
    subgraph A["Adapter container · pinned commit"]
        direction LR
        s[setup] --> c[commit] --> p[prove]
    end
    A --> R["Run directory<br/>run.json · manifest · digests · raw output"]
    R --> V["iproofs reverify<br/>verifier-cpu-hosted, no weights"]
    R --> C["iproofs controls<br/>C1–C3, P1"]
    R --> D["iproofs derive<br/>named formulas"]
    V --> B["iproofs release board<br/>board.json"]
    C --> B
    D --> B
    K["Claim cards · properties"] --> B
    B --> S["iproofs site data<br/>inferenceproofs.ai"]
```

A paid job starts only from `docs/runbooks/hf-job.sh launch`, which refuses it unless the system's plan has an entry for every figure and check ([§10](STANDARD.md#10-before-any-paid-run), [§13](STANDARD.md#13-what-the-repository-enforces)). The verifier always checks against the commitment the harness recorded during `commit`, never against files sent with a proof. Proof bytes stay out of Git; each run directory records their SHA-256 hashes in `digests.txt`. See [docs/REPRODUCE.md](docs/REPRODUCE.md) for everything you can check offline without them.

## Level 1, release v1.0

Level 1 ([`levels/L1.yaml`](levels/L1.yaml)) is a three-model open-weights ladder: Llama 4 Maverick, Llama 3.1 8B, and GPT-2. Release v1.0's board ([`releases/v1.0/board.json`](releases/v1.0/board.json)) was built from the run records in [`results/v1.0/`](results/v1.0/), measured on hosted NVIDIA H200 141 GB GPUs. It is a fixed file: later code does not rebuild it.

| System | Pinned upstream | Model rung | Claim card |
|---|---|---|---|
| FlashProve | [`anthropics/FlashProve@9e2bdd8`](https://github.com/anthropics/FlashProve/tree/9e2bdd8ff5bf9c62f18263d7dac189b0400b260c) (v0.16.0) | Llama 4 Maverick (`l1-maverick-p512-o512`) | [`exact-match-cp-verify`](systems/flashprove/claim.yaml) |
| SASH zk-inference-prover | Commit [`4f41667`](https://github.com/sg-ai-safety-hub/zk-inference-prover/pull/36/commits/4f41667297430a598165c4a8604258fe37d952ae) from [pull request #36](https://github.com/sg-ai-safety-hub/zk-inference-prover/pull/36) (authored by this project's owner, unmerged upstream; upstream `eb95bfa` refused one Level 1 prompt) | Llama 3.1 8B, W8A8 (`l1-l31-8b-p512-o512`) | [`sound-defaults`](systems/sash/claim.yaml) |
| DeepProve | [`Lagrange-Labs/deep-prove@f79de43`](https://github.com/Lagrange-Labs/deep-prove/tree/f79de4324971855517f98f1bad96be33ed87d058) (`verify` checks each proof against the verifying key `commit` writes with upstream `setup` from a public powers-of-tau ceremony file; its three GPT-2 sessions are development records in [`preview/deepprove/`](preview/deepprove/), not v1.0 results; see [systems/deepprove/README.md](systems/deepprove/README.md)) | GPT-2 (`l1-gpt2-p512-o512`) | [`ceremony-setup-vk`](systems/deepprove/claim.yaml) |
| Production serving (reference) | vLLM | Each rung's model at publisher release precision | not a proof |

No two runnable systems share a rung yet, so no system is ranked against another. All numbers (with scopes, sample sizes, and ranges) live on **[inferenceproofs.ai](https://www.inferenceproofs.ai)** and in `releases/v1.0/board.json`; this README omits figures so it never drifts from them.

The earlier release `v0.1` stays in [`releases/v0.1/`](releases/v0.1/) as a record of native-workload runs; none of its figures appear on the site.

> [!NOTE]
> One `v0.1` control outcome falls outside its expected set and is preserved as recorded: a C6 bit flip on FlashProve run `2026-11-08-…-b1-prover-h200-hosted-3` landed in a proof file that the adapter's `verify` command does not read, so verification still succeeded. That reflects a flaw in the original control design rather than a bug in FlashProve; C5, C6 and C8 now act only on files the verifier declares it reads. Stored records are never edited; reruns produce new records.

## Quick start

The harness is a Python package (`iproofs`, Python 3.12 and 3.13) managed with [uv](https://docs.astral.sh/uv/). Everything below runs on a laptop without a GPU.

```bash
git clone https://github.com/OpenLabAIVerification/inference-proofs
cd inference-proofs
uv sync
uv run iproofs --version
```

**Validate the repository** with the offline gates CI runs: schemas, claim cards, derived figures, commit pins, secrets ([§13](STANDARD.md#13-what-the-repository-enforces)).

```bash
uv run iproofs validate --all
make ci          # lint, mypy --strict, tests, validate
```

**Recompute a stored run's derived figures** from its raw records:

```bash
uv run iproofs derive --check results/v0.1/sash/2026-11-09-sash-sash-l31-8b-c1024-prover-h200-hosted-1
```

**Build the site.** The harness writes the data the site is built from (`iproofs.site`), and the application in `web/app/` prerenders every page from it ([web/README.md](web/README.md)):

```bash
uv run python preview/build.py OUT   # the data of the development sessions, into web/app/data
uv run iproofs site data --board B   # the data of a board
cd web && npm ci && npm run cards:build   # the site, in web/app/dist
```

Install optional dependency groups only when needed: `--extra gpu` (NVML sampling on GPU hosts), `--extra fetch` (model downloads), and `--extra prompts` (tokenizers). For GPU runs, see [docs/runbooks/level-1.md](docs/runbooks/level-1.md).

<details>
<summary><b>Every command</b></summary>

| Command | Purpose |
|---|---|
| `iproofs validate` | Run the offline CI gates on given paths |
| `iproofs run` | Run jobs of one system on one workload |
| `iproofs reverify` | Verify stored proofs again on a CPU-only host |
| `iproofs derive` | Compute the derived figures of a run directory |
| `iproofs controls` | Run the tampering controls against a run |
| `iproofs identity` | Print the prover identity of a run |
| `iproofs plan` | Check a system's plan and print each job's cost |
| `iproofs machine-record` | Print the host's machine record as JSON |
| `iproofs fetch-model` | Download a workload's weights and check every SHA-256 hash |
| `iproofs prompts` | Build and inspect v0.1 prompt sets |
| `iproofs serving` | Pin and check the serving baseline's model records |
| `iproofs release board` | Build a release's board from stored records |
| `iproofs site data` | Write the data the site is built from |
| `iproofs level` | Check level files, record the drand beacon round, build rung prompts |
| `iproofs fidelity` | Run and score a rung's fidelity jobs |
| `iproofs results` | Import hosted run records into `results/` |
| `iproofs proof-build` | Record a rebuild of a publisher's machine-checked proof |

</details>

## Repository layout

```
inference-proofs/
├── STANDARD.md     what is measured, why and how (the source of truth)
├── AGENTS.md       hard rules for every contributor, human or agent
├── docs/           REPRODUCE.md and runbooks (hf-job.sh launches every paid job)
├── levels/         level definitions (L1.yaml) and their beacon records
├── schema/         JSON Schemas with valid examples
├── harness/        the iproofs Python package and its tests
├── systems/        one adapter per system (Dockerfile, system.yaml, claim.yaml, properties.yaml, plan.yaml)
├── workloads/      pinned models, prompt corpus, and serving records
├── reference/      hardware profiles and rung plans
├── results/        append-only run directories, one per run
├── releases/       frozen releases and their boards
├── preview/        development records for the next release and the script that builds their board
├── paper/          the v1.0 methodology paper
└── web/            the site, built from the data the harness writes
```

## Principles and non-goals

| What we do | What we do not do |
|---|---|
| Put a claim card beside every row | Publish any figure without its unit, scope, grade, and source |
| Run provers at pinned commits with documented settings only | Patch or tune provers (SASH's Level 1 pin is an unmerged owner-authored PR: [systems/sash/README.md](systems/sash/README.md)) |
| Report ranges and sample sizes across sessions | Pick a single lucky run |
| Record failed runs with exit codes and last lines | Drop or round away inconvenient results |
| Apply the same controls to every verifier | Let systems choose their own tests |
| Copy what publishers state and write `not stated` for gaps | Infer unstated cryptographic properties |
| Rank passing, complete rows within each model rung by cost | Rank across models, assign composite scores, or certify systems |

## Contributing

To report an issue or submit changes, see [CONTRIBUTING.md](CONTRIBUTING.md). To add a new proof system, follow [systems/README.md](systems/README.md), including [From an adapter to a row on Level 1](systems/README.md#2-from-an-adapter-to-a-row-on-level-1).

## Licence

Code is licensed under [Apache-2.0](LICENSE). Specifications, data, results, and reports are licensed under [CC BY 4.0](LICENSES/CC-BY-4.0.txt).

Specifically:

- **Code (Apache-2.0):** `harness/`, `systems/*/` (excluding `claim.yaml` and `claims/`), `schema/`, and CI configuration.
- **Documents and data (CC BY 4.0):** `STANDARD.md`, `docs/`, `workloads/`, `reference/`, `results/`, `releases/`, `reports/`, `web/content/`, and claim cards.
- Any file not matching either list defaults to code.

<div align="center">
<sub>Measured from outside the prover, ranked within each model rung, labelled without rounding.</sub>
</div>
