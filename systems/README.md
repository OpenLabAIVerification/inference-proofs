# Writing an adapter

This guide is for anyone adding a system to the benchmark. An adapter is a thin wrapper around upstream tools pinned to a full commit hash. It never patches upstream source code or passes undocumented options (AGENTS.md rule 1). [STANDARD.md](../STANDARD.md) decides what is measured; where this guide and it disagree, it wins.

`systems/fake` is a complete worked example in a single standard-library Python file that CI runs end to end (see [Walkthrough](#walkthrough-systemsfake)).

## 1. Ask first

Open an issue that names the upstream repository, the full commit hash, and the model the system proves. The adapter, `system.yaml`, `claim.yaml`, `properties.yaml` and `plan.yaml` then come by pull request.

## 2. From an adapter to a row on Level 1

Merging an adapter does not create a row on the ladder. The rules are in [STANDARD.md](../STANDARD.md) and their machine copy in [`levels/L1.yaml`](../levels/L1.yaml):

- **Rungs.** We choose each rung's model and release, never an entrant ([§3.1](../STANDARD.md#31-request-and-rungs)). A system commits to the copy its publisher documents for that model; we never quantize, convert or tune a copy for it.
- **The request.** Every rung uses the same request: 512 prompt tokens, then a 512-token greedy reply, every reply token checked ([§2](../STANDARD.md#2-terms)). A system whose verifier requires a documented start token is proved on that token followed by the 512 ids ([§3.2](../STANDARD.md#32-prompts)). Each rung sets how many requests a session proves (`N`).
- **Who runs.** Only we run counted sessions. A run of your own, shared in an issue, is evidence for the plan, not a session.
- **Required files for a row:**
  - `systems/<name>/claim.yaml`, the claim card: what the proof states, quoted at the pin ([§4.4](../STANDARD.md#44-statements)).
  - `systems/<name>/properties.yaml` (schema `properties/2`): the publisher's facts the four statement criteria are graded from ([§8](../STANDARD.md#8-the-five-criteria)).
  - `systems/<name>/plan.yaml`: how each required figure and check is produced, before any paid job ([§10](../STANDARD.md#10-before-any-paid-run), [section 8](#8-the-plan) below).
  - In `levels/L1.yaml`: the system's workload under its rung's `workloads`, and a `systems.<name>` block with its `model_change` (the weight change W′ the Model check uses, [§6.2](../STANDARD.md#62-controls-model-prompt-reply)) and any `limits`.
  - The workload in `workloads/`, with the system in its `systems` list. `uv run iproofs level check` flags a rung workload whose prompts, shape or decoding differ from the level, or whose `systems` list omits the system.
- **Sessions and checks.** A row has 3 counted sessions, one per slot, at one prover identity ([§5.1](../STANDARD.md#51-sessions), [§11.1](../STANDARD.md#111-prover-identity)). The six checks are computed from stored records only ([§6](../STANDARD.md#6-the-six-checks)).
- **Ranking.** A row that passes the six checks and carries every figure of [§4.2](../STANDARD.md#42-table-of-required-figures) is ranked inside its rung by its proving multiple ([§9](../STANDARD.md#9-ranking)). A row with a figure missing is listed as incomplete, with the figure and the reason.
- **Before a run.** A system not run is listed below the ladder with one reason, chosen by the order of [§1.4](../STANDARD.md#14-which-systems-are-run).

## 3. Directory layout

`Dockerfile`, `entrypoint`, `system.yaml`, `claim.yaml`, `properties.yaml`, `plan.yaml`, `inputs.lock`, `README.md` and `tests/`, plus `policy-allow.txt` when the adapter source names a forbidden flag. System names match `^[a-z][a-z0-9-]{1,31}$`.

## 4. The adapter interface

The interface is two schemas: [`adapter-job/1`](../schema/adapter-job/1.schema.json), the job the harness writes, and [`adapter-out/1`](../schema/adapter-out/1.schema.json), the answer the adapter writes ([§2](../STANDARD.md#2-terms)). The harness invokes the container as `entrypoint <subcommand> /io/job.json /io/out.json`.

| Subcommand | What it does |
|---|---|
| `info` | names the adapter commit, the image inputs and the optional subcommands it implements |
| `setup` | one-time work that needs no prompt (kernel builds, key generation); its output can be stored and restored ([§11.2](../STANDARD.md#112-what-stays-valid)) |
| `commit` | commits to the model; the harness records the commitment |
| `prove` | receives all `N` requests at once and releases one proof per request |
| `verify` | checks one proof against the commitment, prompt and reply from the harness's record |
| `perturb` (optional) | writes W′ and logs tensor, index, old and new values; sees the job's GPUs, as `commit` does ([§6.2](../STANDARD.md#62-controls-model-prompt-reply)) |
| `mutate_reply` (optional) | changes one reply token inside a proof, where the verifier reads the reply from the proof; the change lives in `mutate_reply.py`, whose sha256 `info` reports as `mutate_reply_digest` (C1 keys on it, [§11.1](../STANDARD.md#111-prover-identity)) |
| `verifier_setup` (optional, CPU) | the verifier's one-time work for one commitment, without weights: it gets the verifier files and `/io/verifier-home`, a folder every `verify` of that commitment in the job then gets too; called once per commitment in a verify job and timed apart ([§6.4](../STANDARD.md#64-verify-without-weights)) |

Always exit 0 when the subcommand completed normally, whatever the verdict: a rejected proof exits 0 with `verdict: "reject"`. An optional subcommand that `info` does not list is never called.

**What the container may do.** The harness is the only caller of the container:

- No download during any subcommand, `setup` included. Everything needed at run time is in the image or mounted under `/models`; a file upstream would download is fetched beforehand and keyed by digest ([§11.1](../STANDARD.md#111-prover-identity)). Under Docker the container has no network; a hosted job cannot cut it, and its record says so.
- Read-only root filesystem. Write only to `/io` and `/tmp`. State kept across the steps of one job goes in `/io/state/`.
- Non-root user, uid 10001 by convention, set with `USER` in the Dockerfile.
- `verify` runs with no GPU, no `/models` mount, a memory limit and a file-open trace ([§6.4](../STANDARD.md#64-verify-without-weights)).
- Recorded commitment files are mounted read-only. The commitment passed to `verify` always comes from the harness's record of `commit`, never from files emitted by `prove` (AGENTS.md rule 6).

**Paths.** Every path written to `out.json` is absolute under `/io` or `/models`, or a plain filename inside a named directory. A path escaping the job directory, a symlink or device file under `/io/proofs/`, or a proof over the part limits is an `adapter` failure.

**Releasing proofs.** Write all parts of a proof into `/io/proofs/.tmp-<proof_id>/`, then atomically rename that directory to `/io/proofs/<proof_id>`; the harness times the rename ([§4.2](../STANDARD.md#42-table-of-required-figures)). Never change a proof directory after the rename. The `proof_id` entries in `out.json` match the released directories one to one.

**Generation.** Where the adapter generates the reply in a phase of its own, it renames empty files to `/io/marks/generation.start` and `/io/marks/generation.end`. Where generation happens inside `prove`, it reports its prove phases from upstream's own output lines, and `system.yaml` names the generation phase (`generation_phase`). The reported phases must sum to the timed `prove` call within 1 % ([§4.3](../STANDARD.md#43-generation-and-proving)). Work a prover start does once, whatever the number of replies it then proves (loading weights or keys, a key set-up), is reported the same way, as prove phases read from upstream's own lines, and `system.yaml` names them (`fixed_phases`); under the same 1 % rule it moves from `c` to `F`. Where upstream starts the prover once per reply, that start stays in `c`.

**The command log and raw output.** For every upstream subprocess, write upstream's whole stdout and stderr to `/io/raw/<call>.out` and `/io/raw/<call>.err`, where `<call>` is `<subcommand>-<NNN>-<program>` and `NNN` the line's index in `/io/commands.jsonl`, and append one JSON line there with `argv`, `cwd`, `started_mono_ns`, `exit_code`, `raw` (the call), `env` (the variables the adapter sets), `inputs` (each configuration file the adapter wrote for the call, `{path: sha256}`) and `request_args` (the indices of the arguments that carry prompt text, a prompt file, a request id or a request's own path) ([§4.3](../STANDARD.md#43-generation-and-proving), [§5.2](../STANDARD.md#52-records)). The harness moves the raw files after each call, redacted, with the digest of the bytes upstream wrote; a call that exits 0 and leaves a file no line names, or a named file missing, fails as `adapter`. The prover identity is computed from these lines ([§11.1](../STANDARD.md#111-prover-identity)). The policy gate reads the log to check that no forbidden flag reached a measured run. A line of adapter source that names a forbidden flag is guarded by a `control` check and listed in `systems/<name>/policy-allow.txt`.

**Verdicts.** Map the upstream verifier's documented exit codes and output onto `accept`, `reject`, `no_verdict` and `invalid_call`, and exit non-zero for any signal you did not map; never guess a verdict. Pass upstream the ranges that check every reply token ([§6.1](../STANDARD.md#61-states)). Document the mapping table in the adapter README with links to the pinned upstream commit.

## 5. `system.yaml`

Validated by [`schema/system/1.schema.json`](../schema/system/1.schema.json). The fields that need care:

- `upstream.commit`: a full 40-character lowercase commit hash, which the Dockerfile checks out and verifies.
- `image`: the published adapter image by manifest digest.
- `base`, `identity`, `w_prime`: the prover base image, the row's prover identity (printed by `iproofs identity RUN_DIR`), and the digest W′ must reach ([§11.1](../STANDARD.md#111-prover-identity), [§6.2](../STANDARD.md#62-controls-model-prompt-reply)).
- `generation_phase`: the prove phase that writes the reply, where generation happens inside `prove` ([§4.3](../STANDARD.md#43-generation-and-proving)).
- `fixed_phases`: the prove phases that are the fixed work of the prover's start, done once whatever the number of replies ([§4.3](../STANDARD.md#43-generation-and-proving)).
- `earlier_version_of`: on an earlier version kept on the board, the system that holds the current one ([section 10](#10-a-new-version-of-a-prover)).
- `proofs.granularity`, `proofs.tokens_covered`: what each proof directory holds and how its tokens are counted.
- `forbidden_flags`: flag prefixes that weaken the system's statement. No job passes one: the harness sends no flag, and a measured run whose command log holds one fails (AGENTS.md rule 4).
- `p1_refusals`: upstream's documented stops that count as a refused P1 trial ([§6.2](../STANDARD.md#62-controls-model-prompt-reply)).
- `start_token`: a start token the system's verifier requires, with the upstream file, line and quote at the pin that fix it; the harness puts it before the level's ids in every request it sends the adapter, and the adapter reports each proof's `proved_prompt` from upstream's own record ([§3.2](../STANDARD.md#32-prompts)).
- `end_tokens`: the model's end tokens at which the system's documented reply writer ends a reply, where no documented call continues past them, with the upstream file, line and quote at the pin that name them; the system is then proved on the replies it writes, each at most the request's reply tokens, a shorter one ending at one of these ids, and the harness refuses any other (INV-REQ-2, [§3.1](../STANDARD.md#31-request-and-rungs)). Without it, every reply holds exactly the request's tokens.

Run `uv run iproofs validate systems/<name>` to check the file.

## 6. The Dockerfile

The adapter image is `FROM <base>@sha256:<digest>` plus files under the adapter path only; CI checks that no other path changes ([§11.1](../STANDARD.md#111-prover-identity), [§13](../STANDARD.md#13-what-the-repository-enforces)). The base image holds upstream's build and every runtime dependency, is public, and is pinned by digest. In the base build, every `FROM` names a digest, every downloaded input sits in one stage named `fetch` with `ADD --checksum=sha256:<hex> <url>` and is listed in `systems/<name>/inputs.lock` (`<name>\t<url>\tsha256:<hex>`, one per line), and upstream source is never patched or `sed`-edited. Pass the adapter commit and dirty flag as build arguments so `info` can report `adapter_commit` and `adapter_dirty`, and write `/opt/iproofs/inputs.json` for `info` to return. Each adapter's `tests/test_dockerfile_rules.py` calls `iproofs.provenance.dockerfile_problems(dockerfile, inputs_lock)`. The `images` workflow (`.github/workflows/images.yml`, run by hand on `main`) builds `systems/<name>` from a clean checkout, pushes it to `ghcr.io/openlabaiverification/`, and prints the manifest digest to pin in `system.yaml`. A local build records `digest_kind: config` and never counts.

## 7. Fixture tests and the stub session

Every adapter has CPU-only tests in `systems/<name>/tests/` that exercise the entrypoint against stored fixtures, covering the verdict mapping for every documented exit code, and a stub session that replays upstream output lines stored by the probe through `run`, `validate`, import and `release board` and shows every figure of §4.2 for the row ([§10.1](../STANDARD.md#101-figures-and-checks-how-each-one-is-produced)). Capture fixtures once on a GPU host:

- Store small text artifacts: upstream verifier stdout and stderr lines, exit codes, last output lines, and the structure of any JSON or log file the adapter parses.
- Never commit model weights, prompts beyond the workload's test prompts, or large proofs. A file over 5 MiB fails the size gate.
- Redact host names, IP addresses, user names and home paths before committing (AGENTS.md rule 7); the secrets gate rejects them.
- Document the upstream commit, image digest and exact command that made each fixture beside it.

`uv run pytest systems/<name>/tests` passes on any laptop without a GPU; CI runs it on every pull request.

## 8. The plan

`systems/<name>/plan.yaml` (schema `plan/1`) lists, for each figure of [§4.2](../STANDARD.md#42-table-of-required-figures) and each check of [§6](../STANDARD.md#6-the-six-checks), the upstream command at the pin, the record field it fills, and the evidence (a test name or the probe's run id). It also states the prover identity the campaign runs at, whether setup is deterministic, what a later change would void, the time limit of every call per profile (each at least 3 times the slowest measured call, [§10.2](../STANDARD.md#102-cost-estimate-and-time-limits)), and each job with its flavor, timeout and expected bytes. `uv run iproofs plan check systems/<name>/plan.yaml` reports any empty entry and prints each job's cost from the reference prices; `docs/runbooks/hf-job.sh launch` refuses a job until the check passes. The adapter README summarises the plan in a short "Plan" section.

## 9. The adapter README

`systems/<name>/README.md` documents the items below, each linked to upstream documentation at the pinned commit. Copy the checklist into the pull request description and note which section covers each item:

```
- [ ] 1. Upstream tools each subcommand calls, and every argument passed
- [ ] 2. Verdict mapping table
- [ ] 3. How commitment_id, verifier_files and prover_files map onto upstream artefacts
- [ ] 4. The values under `proofs` in system.yaml, and why
- [ ] 5. Toolchain versions, and why they match upstream
- [ ] 6. Upstream CPU binding advice, and how the harness binding satisfies it
- [ ] 7. Known deviations from upstream's own measuring setup
- [ ] 8. Plan: a summary of plan.yaml
```

The claim card reflects what upstream documentation states at the pinned commit and records "not stated" wherever it is silent (AGENTS.md rule 9). For run instructions, follow [`docs/runbooks/level-1.md`](../docs/runbooks/level-1.md) and add only what is specific to the adapter (its machine needs, setup time, and resource requirements).

## 10. A new version of a prover

`systems/<name>` always holds the current version, so its address on the site never changes. To keep the version it replaces on the board ([§9](../STANDARD.md#9-ranking)), in the pull request that moves the pin:

1. `systems/<name>-<version>/`: the old `system.yaml` with its new `name` and `earlier_version_of: "<name>"`, the old `claim.yaml` and `properties.yaml` with their new `system`, and a short README that names the commit holding the adapter. Keep `upstream`, `identity` and `w_prime` as they were: they select its stored records, which stay where they are, under `<name>`.
2. `levels/L1.yaml`: `<name>-<version>` under its rung's `workloads`, with the workload its sessions ran, and under `systems`. Add it to that workload's `systems`.
3. `web/content/facts.json`: a row for it, and each version's name (`FlashProve 1`, `FlashProve 2`).
4. `uv run python preview/build.py OUT`, then the site's share pictures (`npm run cards:og` from `web/`).

The board, the cards, the pages and the links between versions follow from `earlier_version_of`. No code names a prover. `iproofs validate` checks that the field names the current version, in the same repository at another commit.

## Walkthrough: `systems/fake`

The `fake` system implements the whole interface on CPU with a keyed hash in place of a real proof system. Reading its files beside the sections above is the quickest way to see how the interface fits together:

| File | What it shows |
|---|---|
| [`fake/system.yaml`](fake/system.yaml) | A minimal manifest: `kind: test`, one workload, `proofs` settings and `forbidden_flags`. |
| [`fake/entrypoint`](fake/entrypoint) | The five subcommands: `prove` releases proofs atomically via `.tmp-<id>` and logs to `/io/commands.jsonl`; `verify` maps outcomes onto the four verdicts. |
| [`fake/Dockerfile`](fake/Dockerfile) | A digest-pinned base image, the upstream commit passed as a build argument, and `USER 10001`. |
| [`fake/tests/test_fake.py`](fake/tests/test_fake.py) | CPU unit tests of the entrypoint. |
| [`fake/README.md`](fake/README.md) | The subcommand mapping table and the reasons for the `proofs` settings. |

Because `fake` downloads nothing at build time, its Dockerfile shows a digest-pinned `FROM` but no `fetch` stage. Its proofs attest to no model computation: it passes all six checks and is kept off the ladder by [§1.4](../STANDARD.md#14-which-systems-are-run) reason 2.

To run it locally without Docker: `uv run iproofs run --system fake --workload fake-tiny-ci --profile ci-cpu --repetitions 1 --results "$(mktemp -d)" --in-process`, which calls the entrypoint in-process and writes results outside the repository. With Docker, `make e2e` builds the image and runs every step inside a hardened container, the control suite included. See [`fake-broken`](fake-broken/README.md) for what the control suite reports when a verifier accepts every proof.
