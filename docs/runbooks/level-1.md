# Level 1 campaign

This runbook gives the order of a Level 1 campaign ([STANDARD.md §10](../../STANDARD.md#10-before-any-paid-run), [`levels/L1.yaml`](../../levels/L1.yaml)) on Hugging Face Jobs. Every paid job starts from `hf-job.sh launch`, which refuses it unless the plan is complete ([§13](../../STANDARD.md#13-what-the-repository-enforces)); [`hf-jobs.md`](hf-jobs.md) covers the account, the bucket, launching, logs and import. The release v1.0 runs live in [`results/v1.0/`](../../results/v1.0/), and its published board is [`releases/v1.0/board.json`](../../releases/v1.0/board.json).

Each step names what it needs before it starts. Nothing is skipped: a figure found missing after a paid run is a failure of the plan, not of the run ([§4.1](../../STANDARD.md#41-the-rule)).

## 1. Plan complete (free)

1. `systems/<name>/plan.yaml` has an entry for every figure of §4.2 and every check of §6: the upstream command at the pin, the record field, and the evidence (a test, or the probe's run id once it exists). A figure the system cannot produce is decided by the owner and written in the plan before any session (§4.1).
2. The CPU tests of §10.1 pass: the adapter's fixture tests, `perturb` on CPU, the controls against a stored proof, and a stub session that reaches `release board` with every figure.
3. The plan states the prover identity, whether setup is deterministic, and what a change of image, adapter or harness would void (§10.3). Adapter review and CPU tests are finished before the image is built, so one image serves the whole campaign.
4. `uv run iproofs plan check systems/<name>/plan.yaml` passes and prints each job's cost estimate from the flavors' list rates (`hf-jobs.md`).
5. `uv run iproofs level check` passes, and the level file holds the system's workload under its rung and its `model_change`.

## 2. Probe (a few dollars)

One request on the cheapest host that fits, launched like any other job. It keeps its proof, its command log and upstream's raw output, and records device use, throughput per position, a CPU-only verify of its proof, and the input checks of every counted prompt (§10.4). It runs on the row's prover profile: `prover-h200-hosted`, or for a publisher that documents the model only on several GPUs the fewest H200 that hold its documented setup (`prover-h200x8-hosted` for FlashProve 2, §4.6). The probe's figures set the time limits and expected bytes in the plan (§10.2).

## 3. Setup

One setup job per prover identity: `info`, `setup` and `commit` with no prompt (`iproofs run --make-setup`). Its record and its state archive go to the bucket; every session and control of the identity restores it (§11.2). A system whose state holds a secret makes no stored setup: FlashProve 0.16.0 committed in each session, and where upstream forbids moving the state (FlashProve 2) one job on one host makes the setup, timed as its own call, then runs the three counted sessions, the state deleted when the job ends; W′'s setup and P1 proves need only the public commitment and may run in their own job (§10.5).

## 4. Sessions

Three counted sessions per row, one per slot, each a cold start on a fresh container (§5.1), or, under a setup in place, each with its own record and fresh prover processes inside the setup's job (§10.5). Each session keeps its proofs, and a session of a system that needs W′ commits it on the session's host (`perturbed`). A failed session is recorded and the slot takes the next complete one; five failures of the system's own code in one slot fail RUN.

## 5. Controls

C1, C2, C3 and P1 run against the kept proofs of complete sessions of the row's identity (§6.2): `seed` draws the control seed once, each `controls` job writes one part, and `merge` joins the parts into `controls.json`. P1's prove trials run on the session's hardware from its stored setup, or inside the session job after its last counted reply where the state holds a secret; their proofs are verified on `verifier-cpu-hosted`.

## 6. Verify again

A session on a GPU host verifies nothing while the GPU is held. `hf-job.sh reverify SYSTEM RUN_PATH` verifies every kept proof on `verifier-cpu-hosted`, with no GPU and no model file, under a file-open trace (§6.4), and writes `reverify/` beside the stored run. Its time per reply is figure 13.

## 7. Rung jobs

Each rung's serving ladder (§4.5), fidelity reference and controls (§7.1), and top-token scoring (§7.4) have their entries in `reference/<release>-plan.yaml`. Each runs one prompt or one ladder step first; if its rate is more than 2 times below the estimate, the work stops until the cause is found (§10). A publisher's machine-checked proof is rebuilt once at the pin ([`proof-build.md`](proof-build.md), §8.5). The variables `hf-job.sh fidelity RUNG` takes (engine, part, slots, shards) are listed at the head of [`hf-job.sh`](hf-job.sh).

## 8. Import and board

Each session is published before it is imported: `hf-job.sh publish SYSTEM RUN_PATH` sends its proofs and its commitment's verifier files to the public dataset and writes `published.json` beside the stored run (§5.1, [`hf-jobs.md`](hf-jobs.md) §Publishing a run's proofs). `iproofs validate` refuses a level session in `results/` without it.

On a laptop, from the downloaded bucket folders:

```sh
uv run iproofs results import JOB_RUN --release <release>      # a session, into results/<release>/<system>/
uv run iproofs results import JOB_RUN --release <release> \
  --add-to results/<release>/<system>/<run id>                  # its later controls and reverify/
uv run iproofs release board <release>
uv run iproofs site data --board releases/<release>/board.json
uv run iproofs validate --all
```

Then build the site (`cd web && npm run cards:build`), preview it on port 4440, share each team's records with them for review, and deploy once the owner approves.
