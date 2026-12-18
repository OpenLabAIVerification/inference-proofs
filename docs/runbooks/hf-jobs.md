# Hugging Face Jobs

Every paid job of this project runs on Hugging Face Jobs, launched by [`hf-job.sh launch`](hf-job.sh) from a laptop. This page covers the one-time setup, launching, reading a job, and bringing its records home. The order of a campaign is in [`level-1.md`](level-1.md); what a job may do is in [STANDARD.md §10](../../STANDARD.md#10-before-any-paid-run) and [§13](../../STANDARD.md#13-what-the-repository-enforces).

Hugging Face Jobs starts one container from a named image, with no inner Docker engine, and bills per minute from the image pull on ([jobs-pricing](https://huggingface.co/docs/hub/jobs-pricing)). The harness's hosted mode (`iproofs run --hosted --gpu <index>`, or `--gpus <list>` for a profile of several GPUs) is built for it. Each job clones this repository at the launched commit and runs `hf-job.sh` inside the container.

## Flavors

Provider list prices and hardware from `hf jobs hardware` and [jobs-configuration](https://huggingface.co/docs/hub/jobs-configuration) (read 2026-11-09). These are what a job is billed. `iproofs plan check` reads the `USD per hour` column to estimate each job's cost before launch (§10.2): a planning number, never a figure. Figures are held GPU-seconds (§4.6).

| Flavor | GPUs | vCPU | RAM | Disk | USD per hour | Used for |
|---|---|---|---|---|---|---|
| `cpu-basic` | none | 2 | 16 GB | 50 GB | 0.01 | `seed`, `merge`, smoke jobs |
| `cpu-xl` | none | 16 | 124 GB | 1,000 GB | 1.00 | `verifier-cpu-hosted`: verify again, verifier-side controls |
| `cpu-performance` | none | 32 | 256 GB | 1,024 GB | 1.90 | proof builds |
| `h200` | 1x H200 141 GB | 23 | 256 GB | 3,000 GB | 5.00 | `prover-h200-hosted`, `serving-h200x1-hosted` |
| `h200x2` | 2x H200 | 46 | 512 GB | 6,000 GB | 10.00 | FlashProve 0.16.0, the v1.0 runs (its `commit` needs more than 256 GB of host memory) |
| `h200x4` | 4x H200 | 92 | 1,024 GB | | 20.00 | `serving-h200x4-hosted` |
| `h200x8` | 8x H200 | 184 | 2,048 GB | 24,000 GB | 40.00 | `fidelity-h200x8-hosted`; `prover-h200x8-hosted` (FlashProve 2: setup in place and its three sessions in one job, W′ in its own, §10.5; the one-time build of Lean's programs) |

A job binds the GPUs its profile names; any other GPU on the host is listed in the machine record and never counted (§2, held hardware).

## One-time setup

**The hf CLI and the bucket** (no cost):

```sh
uv tool install --upgrade huggingface_hub    # this page was checked with hf 2.4.0
hf auth login                                 # a token that may start and manage Jobs
hf jobs hardware                              # check the flavors and prices again
hf buckets create <namespace>/iproofs-dev-runs --private
```

Jobs needs a positive credit balance on the account ([jobs-pricing](https://huggingface.co/docs/hub/jobs-pricing)).

**The upload token.** Jobs upload through the bucket API with a dedicated, revocable token that may write to the bucket, kept in a private secrets file and passed to the job as an encrypted secret (`--secrets-file`). It never enters a command line or a tracked file:

```sh
mkdir -p ~/.config/iproofs && chmod 700 ~/.config/iproofs
( umask 077; read -rs T && printf 'HF_TOKEN=%s\n' "$T" > ~/.config/iproofs/hf-job.secrets; unset T )
```

The hosted runner strips every variable containing `TOKEN` from the adapter's environment. Where the container already runs as the image's user 10001, the adapter and the prover share the job script's uid and could read the token from `/proc/1/environ`; the token's write scope to one bucket is then the only boundary, so delete it when the campaign ends.

**Public images.** Jobs pulls only public images ([jobs-images](https://huggingface.co/docs/hub/jobs-images)). Every base and adapter image a plan names is public on `ghcr.io/ai-verification-observatory/` before its first job (§10.5). Check a package from any machine:

```sh
curl -s "https://ghcr.io/token?scope=repository:openlabaiverification/<name>:pull" | head -c 60; echo
# {"token":... means public; {"errors":... means private or missing
```

## Launching a job

```sh
docs/runbooks/hf-job.sh launch <system> <job id>                         # a job of systems/<system>/plan.yaml
docs/runbooks/hf-job.sh launch reference/<release>-plan.yaml <job id>    # a rung job
```

`launch` runs on the laptop and calls `hf jobs run` only when, in order: `iproofs plan check --job` finds no empty entry in the plan; the harness, adapter, schema, level and reference trees are clean and `HEAD` is pushed (the job clones that commit); and the job's self-test runs first, a counted session keeps its proofs, every call's time limit comes from the plan, and the bucket has room for the job's expected bytes (§13). It then starts the job with the plan's flavor, timeout and image, `IPROOFS_COMMIT` set to `HEAD`, and `IPROOFS_JOB_BUDGET_S` set to the plan's timeout less its upload reserve. A job that repeats stored work names the row of §11.3 that forces it, or `launch` refuses it (§10.3).

Inside the container, `hf-job.sh` checks out `IPROOFS_COMMIT` and stops if `HEAD` differs, probes the host (`host-probe.py`, written to `out/probe.json`), installs the harness from `uv.lock`, checks the CPU and GPU binding, runs the hosted self-test and stops before any weights if it fails (§5.2), fetches the workload's weights and checks every sha256 and the model digest, then runs the job's steps. The modes and step fields are listed at the head of [`hf-job.sh`](hf-job.sh). A row whose upstream forbids moving its secret setup state (FlashProve 2) makes its setup and its counted sessions in one job on one host's local disk, W′'s site in its own job, and stores only public outputs ([STANDARD.md §10.5](../../STANDARD.md#105-the-campaign)); programs it needs that hold no secret and take hours to build (FlashProve 2's Lean programs) are built once in a job of their own (`lean-build`, on an `h200x8` for its 184 cores, the GPUs idle) and loaded from the bucket by digest.

A plan whose `campaign.stop_factor` is set (FlashProve 2: 1.5) holds every job's timeout between its estimate and that many times it, so the platform stops a job past 1.5 times its estimate; a job that saves partial results keeps each unit that finished, and one that saves none (`lean-build`) stores nothing when stopped. A job that needs less than the default upload reserve (900 s, 3,600 s for a job that keeps proofs) sets `IPROOFS_UPLOAD_RESERVE_S` in its plan entry.

### W′ beside a campaign (STANDARD.md §10.5)

The campaign and its `w-prime` job run side by side on two hosts of the profile, launched together. They meet in the bucket:

1. As it starts, the campaign writes `handoff/<label>.json` at the bucket's top (`<label>` is `<system>-<job id>`, as `launch` names jobs): its upload folder and its commit.
2. As each level session completes, the campaign sends the files that session keeps (its proofs, prompts, commit and prove outputs, the verifier side of its commitment and its records; never `io/state` or the prover side), checks them against the bucket listing, then writes `<folder>/sessions/slot-<K>.json` with each file's sha256.
3. The `w-prime` job sets W′ up in place and uploads W′'s perturbed commitment at once (C3 needs nothing more from it). It then reads the pointer of the campaign its step names (`campaign=JOB_ID`), takes only a campaign of its own commit, and polls every `IPROOFS_HANDOFF_POLL_S` (60 s) for the lowest slot's record, at most `IPROOFS_HANDOFF_WAIT_S`. It copies that run, checks every file against the record (`iproofs handoff check`, which also removes what the record does not list), proves P1's trials on W′'s state against it, and uploads them as `dev-results/<release>/<system>/<run id>/controls-p1/` in its own folder. It never writes into the campaign's folder.
4. `seed`, `reverify` and `controls` take a session that has a `sessions/slot-<K>.json` record as stored before its campaign's `upload.done`, so each session is verified while later ones run. `controls` with `IPROOFS_W_PRIME=runs/<w-prime folder>` reads W′'s perturbed commitment (C3) and the trials (P1) from the `w-prime` job's folder.

Probe a single prompt with `probe:prompt=I` in a campaign's step (the slot's 0-based prompt `I`, alone in the session's batch shape). A campaign step without `level=` runs one plain run of its workload per slot on the setup's state, with no hand-off: a trial, such as a toy model's.

### Upstream's toy (a trial)

`upstream-toy SYSTEM` runs, after the probe, the binding check and the self-test, the system's `upstream-toy.sh OUT GPUS` on the bound GPUs from the prover base (no adapter call). The toy's folder, its log (`out/upstream-toy.log`) and `out/upstream-toy.json` (exit code, seconds, GPUs, last lines) go to the bucket, whatever the toy ends with. Nothing of it is a run record.

## Reading a job

```sh
hf jobs logs -f <job id>       # stream the log
hf jobs inspect <job id>       # status, flavor, timestamps
hf jobs ps -a                  # every job of the account
hf jobs cancel <job id>        # stop a job
```

Each completed call prints a progress line in the log, and each finished unit (a proof, a control trial, a scored prompt) is saved as it completes (§10.5). A job killed at its deadline keeps what finished. Check actual spend under Compute Usage at [huggingface.co/settings/billing](https://huggingface.co/settings/billing).

## Uploads

Every job uploads `out/` (job log, probe, self-test, run directories) to `runs/<UTC time>-<label>/` in the bucket through the bucket API: small records first, then the large files, each checked against the bucket listing by size. `upload.done` is written only after every file checks. A failed sync is retried every 10 minutes (`IPROOFS_UPLOAD_RETRY_S`) until 30 minutes before the job budget ends (`IPROOFS_UPLOAD_RETRY_STOP_S`), which leaves time to raise a storage quota. A proof released during a run goes up at once, into the job's folder under its final run id. Bucket storage beyond the free allowance is billed by volume ([hf.co/storage](https://huggingface.co/storage)).

## Stored-run modes: seed, controls, merge, reverify

These modes work on a stored run at `RUN_PATH` = `runs/<folder>/dev-results/<release>/SYSTEM/<run id>` in the mounted bucket. Before the probe, each refuses a missing bucket mount, a malformed `RUN_PATH`, a run without `run.json` or `manifest.json`, or a folder without `upload.done` unless its campaign handed that run off (`sessions/slot-<K>.json`, above).

- `seed SYSTEM RUN_PATH`: installs only the harness, runs `iproofs controls --draw-seed`, and writes `controls-seed.json` into the stored run, once; a run with a seed is refused.
- `controls SYSTEM RUN_PATH ID[,ID...]`: copies the stored run onto local disk (from `IPROOFS_STORED_DIR`, a read-only mount of it, if set) and runs `iproofs controls <copy> --hosted --only ID[,ID...]` with the recorded seed. The part and its logs go up under `controls/`. A prover-side id on a host with no GPU is refused before any copy. Exit 0 writes the part; exit 2 is a refusal; exit 124 or 137 means the job hit its deadline and wrote no part.
- `merge SYSTEM RUN_PATH`: gathers every part of the recorded seed under `runs/*/controls/`, runs `iproofs controls --merge`, and writes `controls.json` into the stored run, with the parts under `controls-parts/<job folder>/`. It writes nothing if a part does not match the run or its seed, if a control appears twice, or if an expected control is missing. Move a part from a failed attempt into a `void-<reason>/` folder beside `controls/`; never delete it.
- `reverify SYSTEM RUN_PATH [PROOF_ID]`: on a host with no GPU (§6.4), verifies every kept proof again under the file-open trace and writes `reverify/` beside the stored run. With `PROOF_ID` it verifies only that proof into `out/reverify-parts/`; join the parts with `iproofs reverify RUN_DIR --merge PART...`.

## Bringing records home

List and download a job's folder outside the checkout, then import it:

```sh
hf buckets list <namespace>/iproofs-dev-runs/runs -h
hf buckets sync hf://buckets/<namespace>/iproofs-dev-runs/runs/<folder> <a directory outside the checkout>
uv run iproofs results import <that directory>/dev-results/<release>/<system>/<run id> --release <release>
uv run iproofs results import <later job's run> --release <release> --add-to results/<release>/<system>/<run id>
```

A run enters `results/` only by a results pull request. `--add-to` adds a stored run's later records (`controls.json`, `reverify/`) to the run already imported, once each.

## Publishing a run's proofs (STANDARD.md §5.1)

Every level session's proofs and its commitment's verifier files go to the project's public dataset, and its `published.json` comes back beside its manifest; `iproofs validate` (G2 `PUBLISHED`) refuses a level session in `results/` with proofs and no `published.json`. The dataset lives under the project's own organization, the one namespace a record may name: never a personal account (AGENTS.md rule 7).

- **Once:** a token that can write to the public dataset, in the secrets file (`HF_TOKEN`), and the dataset's id, `ORG/NAME`, for `IPROOFS_PUBLISH_REPO`. The first publish creates the dataset, public, with [`proofs-dataset.md`](proofs-dataset.md) as its card.
- **Per stored run, on a CPU flavor:** `hf-job.sh publish SYSTEM RUN_PATH`, with the bucket mounted (`IPROOFS_UPLOAD_DIR`) and `-e IPROOFS_PUBLISH_REPO=ORG/NAME`. It reads the run's `io/proofs`, `commitment/verifier` and `verify/` and its job's `.archive/`, sends what the manifest records (found by content, never a prover file) to `runs/<job folder>/<system>/<run id>`, checks every file at the new revision against the manifest's sha256, and writes `published.json` beside the stored run. Then `iproofs results import JOB_RUN --add-to results/<release>/<system>/<run id>` takes it into an imported run, or the import takes it with the run.
- **From this machine:** `uv run --extra fetch python docs/runbooks/publish-proofs.py RUN_DIR --repo ORG/NAME --path FOLDER --from SOURCE...` does the same for a run whose bytes are on this disk (add `--dry-run` to see what it finds first). A proof no source holds is listed in the record's `not_kept`; a run whose bytes were all lost still gets its record.

## What never to post

- **Tokens:** never in command lines, tracked files, issues or logs. `HF_TOKEN` stays in `~/.config/iproofs/hf-job.secrets` and reaches the job encrypted through `--secrets-file`.
- **Job ids and account identifiers:** never in the repository (AGENTS.md rule 7), and no link to a job's page, which embeds the namespace and job id. A run's `manifest.json` and public sources alone suffice to reproduce it. The probe and machine record omit host names, addresses and serials, but read them before pasting an excerpt into an issue.
- **Weights and proofs:** never in the repository (AGENTS.md rule 8). Proof bytes go to the public dataset only (§Publishing a run's proofs), and a prover's files never leave the bucket.
