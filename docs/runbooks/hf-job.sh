#!/usr/bin/env bash
# One development job of the harness on Hugging Face Jobs, inside a container the provider
# started from a pinned adapter image, or from an engine image the job installs the adapter into
# (IPROOFS_DEV_IMAGE below) (docs/runbooks/hf-jobs.md, STANDARD.md §4.6).
#
#   hf-job.sh launch PLAN_OR_SYSTEM JOB_ID   on the laptop, not in a job (STANDARD.md §10, §13):
#                                            `iproofs plan check --job` on systems/SYSTEM/plan.yaml
#                                            or the plan file named; refused on a dirty harness,
#                                            adapter, schema, level or reference tree or an
#                                            unpushed HEAD; then `hf jobs run` with the plan's
#                                            flavor, timeout, image and arguments, at HEAD, with
#                                            the bucket's room checked (IPROOFS_UPLOAD_BUCKET, the
#                                            token in IPROOFS_SECRETS_FILE, default
#                                            ~/.config/iproofs/hf-job.secrets)
#
# The job's command clones this repository at IPROOFS_COMMIT and runs this script from it:
#
#   hf-job.sh probe                          host probe, harness install, binding check, self-test
#   hf-job.sh run SYSTEM STEP [STEP...]      the same, then each STEP in order
#   hf-job.sh setup SYSTEM WORKLOAD[:level=ID]
#                                            the same, then one setup run (iproofs run
#                                            --make-setup): info, setup and commit with no
#                                            prompt, the state commit left kept as state.tar
#                                            beside its setup record, uploaded with its archive
#   hf-job.sh campaign SYSTEM WORKLOAD[:level=ID][:sessions=K,K...][:probe[:prompt=I]][:perturbed]
#                                            the same, then one in-place campaign on this host's
#                                            disk (STANDARD.md §10.5): a setup run whose state
#                                            stays in $WORK/in-place (iproofs run --make-setup
#                                            --in-place), each session K (default 1,2,3) on that
#                                            state with its proofs kept, then with `perturbed`
#                                            W' set up in place and P1's prove trials on it; the
#                                            in-place state is deleted before the upload. `probe`
#                                            makes each session the probe of §10.4, `prompt=I`
#                                            that probe the slot's prompt I alone. Without level=
#                                            each K is one run of the workload, outside a level (a
#                                            trial, such as a toy model's). Each completed
#                                            session is handed off as it ends (W' below)
#   hf-job.sh w-prime SYSTEM WORKLOAD:level=ID:campaign=JOB_ID
#                                            the same, then W' on this host's disk, beside the
#                                            campaign of plan job JOB_ID on another host of the
#                                            profile (§10.5): W' set up in place (iproofs controls
#                                            --prepare-perturbed --in-place), then, once that
#                                            campaign hands off a completed session through the
#                                            bucket (below), P1's prove trials on W''s state
#                                            against it; uploads W''s perturbed commitment and
#                                            the trials, never its state
#   hf-job.sh lean-build SYSTEM              no probe and no GPU: systems/SYSTEM/lean-build.sh
#                                            builds the programs that system's adapter reads
#                                            (FlashProve 2's Lean programs), stored by digest under
#                                            out/inputs/lean/<hex>/ (iproofs inputs pack)
#   hf-job.sh upstream-toy SYSTEM            probe, install, binding check and self-test, then
#                                            systems/SYSTEM/upstream-toy.sh OUT GPUS: upstream's own
#                                            toy on the bound GPUs, no adapter and no harness run
#                                            (a trial), its folder, log and exit code uploaded
#                                            under out/upstream-toy/
#   hf-job.sh seed SYSTEM RUN_PATH           the harness only, then the seed record of a stored
#                                            run's split control suite, written once
#   hf-job.sh reverify SYSTEM RUN_PATH [PROOF_ID]
#                                            on verifier-cpu-hosted (no GPU): the verify of a
#                                            kept run, one job per counted session (§6.4)
#   hf-job.sh controls SYSTEM RUN_PATH ID[,ID...]
#                                            probe and install, then one part of that suite
#   hf-job.sh merge SYSTEM RUN_PATH          the harness only, then controls.json from the parts
#   hf-job.sh publish SYSTEM RUN_PATH        the harness only, then the stored run's proofs and
#                                            verifier files into the public dataset
#                                            IPROOFS_PUBLISH_REPO, and its published.json
#                                            beside its manifest (STANDARD.md §5.1), once
#   hf-job.sh fidelity RUNG                  Level 1: the rung's reference, controls and KL in the
#                                            ref-fidelity image (STANDARD.md §7.1, docs/runbooks/level-1.md)
#
# A STEP is WORKLOAD:REPETITIONS with options after further colons: `controls` (P1's prove
# trials, on this host from the first completed run's kept state, after the run and with no
# verify: `iproofs controls RUN --only P1 --prove`, STANDARD.md §6.2, §6.4; it needs keep-io or
# keep-proofs, and the rest of the suite runs in `controls` jobs on verifier-cpu-hosted),
# `keep-io` (the run directory keeps io/, with its proofs, and its
# commitment store, and both are uploaded, so that `controls` jobs can run from the bucket;
# the proof archive under .archive/ is then left out, since io/proofs holds the same proof),
# `keep-proofs` (as keep-io, but the upload keeps of io/ only the proofs, the prompts and the
# commit and prove outputs, and of the commitment store only its verifier side: what `reverify`
# and verifier-side `controls` read, and nothing of the prover's state, STANDARD.md §10.5),
# `high` (a production-serving job at high load, §4.5) and `from=DIR` (replay the prompts of
# the run directory DIR, relative to the mounted bucket, §3.2), for example
# `fp-maverick-w1024-b1:2:controls`, `sash-l31-8b-c1024:1:keep-io` or
# `fp-maverick-w1024-b24:1:high:from=runs/X/dev-results/v0.1/flashprove/R`. The ladder (STANDARD.md,
# docs/runbooks/level-1.md) adds `level=L1` (the run is one session of the level; REPETITIONS
# must be 1), `session=K` (its slot, 1 to 3) and `ladder` (a production-serving ladder run), for
# example `l1-l31-8b-p512-o512:1:level=L1:session=1:keep-proofs` or
# `l1-l31-8b-p512-o512:1:level=L1:ladder`, and `probe` (with `session=K`: the probe of STANDARD.md
# §10.4, the slot's first batch only, never a complete session), for example
# `l1-gpt2-p512-o512:1:level=L1:session=1:probe:keep-proofs`. A session step (`session=K`) needs keep-io or
# keep-proofs: a counted session verifies nothing in its job, its verify is a `reverify` job
# on verifier-cpu-hosted (§5.1, §6.4).
# `perturbed` first commits the level's changed weights
# on this host for the Model check (C3, P1), so a session with P1's prove trials is
# `l1-maverick-p512-o512:1:level=L1:session=1:perturbed:controls:keep-proofs`. `setup=PATH` reuses a setup
# a `setup` job uploaded, PATH = runs/<folder>/dev-results/<release>/SYSTEM/_setups/<setup id>
# in the mounted bucket: it is copied onto this disk before the step's weights, and the run
# checks its archive, restores it and commits nothing again (iproofs run --setup), for example
# `l1-l31-8b-p512-o512:1:level=L1:session=1:setup=runs/X/dev-results/v1.0/sash/_setups/S`.
# `keep-io` is refused for flashprove: its io/ holds a copy of the weights and its commitment
# store the prover's secret key, and so is `setup`, whose archive is that io/state; its counted
# sessions use `keep-proofs`. Every run is a development run on IPROOFS_PROFILE
# (--allow-nonconforming: the profile pins no driver), written outside the checkout and
# never copied into results/. An upload that copied everything ends with upload.done in
# its bucket folder; `seed`, `controls` and `merge` refuse a stored run whose folder has none.
# Every mode uploads the same way: through the bucket API, checked file by file, when HF_TOKEN
# and IPROOFS_UPLOAD_BUCKET are set (prover and production-serving jobs alike).
# A failed sync is tried again every 10 min until 30 min before the budget ends; with keep-io
# or keep-proofs each released proof goes up while the run goes on (proof_uploader).
#
# The hand-off (STANDARD.md §10.5, iproofs.handoff): a campaign writes handoff/<label>.json at
# the bucket's top as it starts, before its fetch (its upload folder, commit and start), and, as each level session
# completes, sends the files that session keeps (keep-proofs: never io/state nor the prover side
# of its commitment store), checks them in the bucket listing and writes
# <folder>/sessions/slot-<K>.json, each kept file with its sha256. A w-prime job reads the
# pointer of its campaign's label (<system>-<job id>, as launch names jobs) and takes only a
# campaign of its own commit (or of IPROOFS_HANDOFF_COMMIT) that started at most
# IPROOFS_HANDOFF_SKEW_S (3600) before it (an earlier launch of the same label is never taken), polls for the lowest slot's record until IPROOFS_HANDOFF_WAIT_S,
# copies the run through the bucket API and checks every file against the record (iproofs
# handoff check). seed, reverify and controls take a session with such a record as stored, before
# its campaign's upload.done.
#
# `seed`, `controls` and `merge` (STANDARD.md §10.5) work on a stored run, RUN_PATH =
# runs/<UTC>-<label>/dev-results/<release>/SYSTEM/<run id> in the mounted bucket. `seed` runs
# `iproofs controls --draw-seed` and writes controls-seed.json into the stored run, once.
# `controls` copies the stored run (from IPROOFS_STORED_DIR, a read-only mount of it, if set),
# runs `iproofs controls --hosted --only ID[,ID...]` against the copy with the recorded seed,
# and uploads the part and the logs under controls/. Without a GPU it is verifier-cpu-hosted,
# which runs every id, P1 included: it verifies the trials P1's prove step kept under
# controls-p1/ (§6.2, §6.4). With a GPU the job runs that prove step only (ID = P1): it binds
# the GPU, fetches the weights and W', proves P1's trials from the run's kept state with no
# verify, and writes controls-p1/ and their raw output into the stored run, once.
# `merge` merges every part of that seed found under runs/*/controls/ and writes
# controls.json, and the parts under controls-parts/, into the stored run, once.
#
# Environment (set with `hf jobs run -e`):
#   IPROOFS_COMMIT        the full commit hash the job command checked out (required)
#   IPROOFS_JOB_BUDGET_S  the seconds this script may use (required): the plan job's timeout_s
#                         less 600 s for the image pull, set by `launch`; fetches and runs stop
#                         RESERVE seconds before it, so the upload still happens
#   IPROOFS_UPLOAD_DIR    a writable storage bucket mounted in the job (`hf jobs run -v
#                         hf://buckets/<namespace>/<bucket>:/upload`); out/ is copied into it, and
#                         no token enters the container
#   IPROOFS_UPLOAD_BUCKET <namespace>/<bucket>: with the HF_TOKEN secret (--secrets-file), out/
#                         goes through the bucket API and is checked file by file (upload_api),
#                         for every mode and profile, in place of the copy to the mount
#   IPROOFS_UPLOAD_ARCHIVES  1: the API upload also sends the proof archives (*.tar)
#   IPROOFS_UPLOAD        fallback when no bucket is mounted: a private dataset repository id,
#                         written with the HF_TOKEN secret (--secrets-file); see hf-jobs.md for
#                         who can read that secret in the container
#   IPROOFS_LABEL         a short label for the upload folder (default: the mode)
#   IPROOFS_GPU           the bound GPU index (default: the probe's suggestion, else 0)
#   IPROOFS_PROFILE       the profile (default prover-h200-hosted); a serving profile
#                         (serving-h200x1-hosted, serving-h200x4-hosted, STANDARD.md §4.6) or a
#                         prover profile of several GPUs (prover-h200x8-hosted) binds IPROOFS_GPUS
#   IPROOFS_GPUS          such a profile's bound GPUs, comma-separated (default: 0 to its
#                         gpu.count - 1); the runner refuses another count than gpu.count
#   IPROOFS_LEAN          run, setup, campaign, w-prime, controls and reverify: a stored input a
#                         lean-build job uploaded, runs/<folder>/inputs/lean/<hex> in the mounted
#                         bucket; loaded before any weights, every file checked against its
#                         MANIFEST (iproofs inputs load), and given to every adapter call at
#                         /io/inputs/lean (--inputs)
#   IPROOFS_W_PRIME       controls only: the upload folder of the W' job of the stored run's
#                         campaign, runs/<folder>; its perturbed commitment (_controls/) goes
#                         beside the copy for C3, and for P1 its trials of that run (controls-p1/)
#                         into the copy (§10.5)
#   IPROOFS_HANDOFF_WAIT_S  w-prime only (required): the seconds the job waits, after W''s setup,
#                         for its campaign's first completed session; IPROOFS_HANDOFF_POLL_S the
#                         seconds between two looks (default 60)
#   IPROOFS_HANDOFF_COMMIT  w-prime only: the campaign's commit, where it is not this job's (a W'
#                         launched after its campaign, at a later commit). The job stops unless
#                         both commits hold the same adapter, schemas, levels, workloads and
#                         references; the harness may differ, as a plan's `voids.harness` says
#                         (its commit is recorded, never keyed), and the log lists its changes
#   IPROOFS_UPLOAD_RESERVE_S  the seconds kept for the upload at the end (default 900, 3600 for a
#                         job that keeps proofs): a short job, such as a toy's, keeps less
#   IPROOFS_DEV_IMAGE     a development run from the public engine image the job was started
#                         from, <repository>@sha256:<digest>: systems/SYSTEM/dev_install.py puts
#                         the adapter files from this checkout where the Dockerfile puts them and
#                         checks the engine on the bound GPU, and the runs pass `--image
#                         IPROOFS_DEV_IMAGE --keep-io` (recorded as local/<that image>,
#                         digest_kind config; the io directory, with the engine's raw responses,
#                         stays in the run directory and is uploaded if it holds no weights)
#   IPROOFS_IMAGE         a development run from an adapter image other than system.yaml's pin
#                         (an adapter image, Dockerfile.adapter: the base image with this
#                         commit's adapter files), <repository>@sha256:<digest>, the image the
#                         job was started from: the runs pass `--image IPROOFS_IMAGE`, so the
#                         record names it (local/<that image>, digest_kind config); refused
#                         unless the image's IPROOFS_ADAPTER_COMMIT is IPROOFS_COMMIT
#   IPROOFS_FIDELITY_SLOTS  fidelity only: llama-server slots, the prompts sent at once (default
#                         1); each control's replies are made the way the reference's are, and
#                         the reference rerun (§7.1) shows what batching changes
#   IPROOFS_FIDELITY_ENGINE fidelity only: vllm runs the reference, its rerun and the smaller
#                         model in the ref-fidelity-vllm image (§7.1); default llama.cpp
#   IPROOFS_FIDELITY_PART controls: only the quantized controls, in the ref-fidelity image, from
#                         the 16-bit GGUF IPROOFS_FIDELITY_GGUF=REPO@REVISION:PATTERN (§7.1)
#   IPROOFS_TOP_TOKEN     fidelity only: 1 runs `iproofs top-token run` (STANDARD.md §7.4) in
#                         place of replies and KL: the rung's reference, in the engine above
#                         (llama.cpp, llama.cpp-cpu with no GPU, or vllm), gives its top token at
#                         every position of the stored replies not scored before, with
#                         IPROOFS_FIDELITY_SLOTS slots. IPROOFS_TOP_TOKEN_SETS=ID[,ID] keeps those
#                         sets (control ids, row systems, reference), IPROOFS_TOP_TOKEN_LIMIT=N the
#                         first N keys. IPROOFS_RATE_LOAD_S and IPROOFS_RATE_UNIT_S (required, set by
#                         `launch` from the rung job's rate_check) hold the call to its estimate:
#                         it stops when its first replies come more than 2 times late (STANDARD.md
#                         §10, iproofs.rate_check). IPROOFS_TOP_TOKEN_TREE=preview
#                         reads the rows and earlier top-token runs from the copy preview/build.py
#                         writes (its development sessions placed as rows), built before any weights
#   IPROOFS_REVERIFY_AGAIN  reverify only: 1 verifies a run that has reverify/ again, when a row of
#                         STANDARD.md §11.3 forces it (the plan job's `repeats`: another verifier
#                         build or environment), into the stored run's next reverify-<k>/
#   IPROOFS_STORED_DIR    controls only: a read-only mount of the stored run (`hf jobs run -v
#                         hf://buckets/<namespace>/<bucket>/RUN_PATH:/stored:ro`)
#   IPROOFS_CALL_LIMIT_S  fidelity only (required): each `fidelity run` call's limit, the rung
#                         job's call_limit_s, set by `launch` (STANDARD.md §10.2)
#
# A failed self-test stops every mode but probe before any weights are fetched (exit 5): a timer
# that fails its self-test cannot time a session (STANDARD.md §5.2).
# shellcheck disable=SC2329  # finish and upload run from the EXIT trap
set -uo pipefail

START=$(date +%s)
REPO=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(dirname "$REPO")
OUT="$WORK/out"                      # what the upload sends: logs, probe, self-test, runs
DEV="$OUT/dev-results"               # the harness's --results, outside the checkout
RELEASE=${IPROOFS_RELEASE:-v0.1}  # v1.0 for Level 1 jobs (a step with level=L1 sets it too)
PROFILE=${IPROOFS_PROFILE:-prover-h200-hosted}
PROVIDER="Hugging Face Jobs"
BUDGET=${IPROOFS_JOB_BUDGET_S:-}        # checked once the log is open; launch sets it
RESERVE=${IPROOFS_UPLOAD_RESERVE_S:-900}  # seconds kept for the upload at the end
IO_KEEP_MAX_K=1048576                # a development run's io/ is uploaded only without a file
                                     # above 1 GiB or a weights file (prune)
KEEP_IO=0                            # a step keeps io/: .archive stays out of the upload
UPLOAD_FOLDER=""                     # keep-io: the bucket folder, fixed at the start (proofs go
                                     # up as they are released, the rest at the end)
RETRY_S=${IPROOFS_UPLOAD_RETRY_S:-600}  # a failed upload is tried again every 10 min, until
RETRY_STOP_S=${IPROOFS_UPLOAD_RETRY_STOP_S:-1800}  # 30 min before the budget ends
MODE=${1:-}
# the fidelity profiles: the plan's reference/<release>.yaml (fidelity-h200x1-hosted is v1.1's)
[ "$MODE" = fidelity ] && RELEASE=${IPROOFS_RELEASE:-v1.0}
[ $# -gt 0 ] && shift
has_opt() { case ":$1:" in *":$2:"*) return 0 ;; esac; return 1; }  # STEP options

if [ "$MODE" = launch ]; then  # on the laptop: the refusals of STANDARD.md §13, then the job
  if [ $# -ne 2 ]; then
    echo "usage: hf-job.sh launch PLAN_OR_SYSTEM JOB_ID" >&2
    exit 2
  fi
  plan=$1 job=$2
  case "$plan" in */*|*.yaml) ;; *) plan="systems/$plan/plan.yaml" ;; esac
  cd "$REPO" || exit 2
  uv run --quiet iproofs plan check "$plan" --job "$job" || exit 2
  dirty=$(git status --porcelain -- harness systems schema levels reference workloads docs/runbooks \
    pyproject.toml uv.lock)
  if [ -n "$dirty" ]; then
    printf 'launch: the job clones HEAD, and these files differ from it:\n%s\n' "$dirty" >&2
    exit 2
  fi
  head=$(git rev-parse HEAD)
  if [ -z "$(git branch -r --contains "$head" 2>/dev/null)" ]; then
    echo "launch: HEAD $head is on no remote branch; push it, the job clones it" >&2
    exit 2
  fi
  bucket=${IPROOFS_UPLOAD_BUCKET:?launch: IPROOFS_UPLOAD_BUCKET=<namespace>/<bucket> (the job uploads there)}
  secrets=${IPROOFS_SECRETS_FILE:-$HOME/.config/iproofs/hf-job.secrets}
  if [ ! -f "$secrets" ]; then
    echo "launch: no secrets file $secrets (HF_TOKEN for the upload, docs/runbooks/hf-jobs.md)" >&2
    exit 2
  fi
  if ! listing=$(hf buckets ls "$bucket" --recursive); then
    echo "launch: hf buckets ls $bucket failed: the bucket's room is unknown" >&2
    exit 2
  fi
  used=$(printf '%s\n' "$listing" | awk '$1 ~ /^[0-9]+$/ { n += $1 } END { printf "%d", n }')
  argv_file=$(mktemp)
  if ! uv run --quiet iproofs plan command "$plan" --job "$job" --commit "$head" \
    --bucket "$bucket" --secrets-file "$secrets" --used-bytes "$used" -z > "$argv_file"; then
    rm -f "$argv_file"
    exit 2
  fi
  argv=()
  while IFS= read -r -d '' arg; do argv+=("$arg"); done < "$argv_file"
  rm -f "$argv_file"
  echo "launch: job $job of $plan at $head"
  exec "${argv[@]}"
fi
mkdir -p "$OUT" "$DEV" "$WORK/home" "$WORK/hf-home"
exec > >(tee -a "$OUT/job.log") 2>&1
TEE=$!
# The images' user 10001 has no home directory; huggingface_hub keeps its cache and locks under
# HF_HOME. The hosted runner gives the adapter the image's own environment, not this one.
export HOME="$WORK/home" HF_HOME="$WORK/hf-home"
export UV_CACHE_DIR="$WORK/uv-cache" IPROOFS_CACHE="$WORK/cache"
PY="$REPO/.venv/bin/python"
IP="$REPO/.venv/bin/iproofs"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
left() { echo $((START + BUDGET - RESERVE - $(date +%s))); }
# A command under the seconds left before the reserve. Below STEP_FLOOR_S it is not started and
# the log says why: timeout reads 0 as no limit and refuses a negative one. 124 is what timeout
# returns at its deadline.
STEP_FLOOR_S=60
budgeted() {
  local s
  s=$(left)
  if [ "$s" -lt "$STEP_FLOOR_S" ]; then
    log "budget: $s s left before the reserve, below $STEP_FLOOR_S s; not started: $*"
    return 124
  fi
  timeout --kill-after=60 "$s" "$@"
}

# A workload's weights, under the job's budget. HF_TOKEN goes to fetch-model only when the
# workload's licence is gated (a repository that grants access on request answers no anonymous
# call); it never reaches an adapter, since `iproofs run` is started without it.
fetch_weights() {  # WORKLOAD
  if "$PY" -c 'import sys, yaml
sys.exit(0 if yaml.safe_load(open(sys.argv[1]))["model"]["licence"].get("gated") else 1)' \
    "$REPO/workloads/$1.yaml" 2>/dev/null; then
    log "fetch-model $1: a gated licence, fetched with HF_TOKEN"
    budgeted "$IP" fetch-model "$1"
  else
    budgeted env -u HF_TOKEN "$IP" fetch-model "$1"
  fi
}

prune() {  # what a run stopped at the deadline leaves in its staging directory (runner._write)
  local dir part
  drop_in_place
  for dir in "$DEV"/*/*/_setups/.staging-*; do  # a setup run stopped before its record
    [ -d "$dir" ] || continue
    for part in io prover-ro state.tar; do
      [ -e "$dir/$part" ] || continue
      log "prune: $(du -sh "$dir/$part" | cut -f1) $(basename "$dir")/$part (an unfinished setup's state)"
      rm -rf "${dir:?}/$part"
    done
  done
  for dir in "$DEV"/*/*/.staging-*; do
    [ -d "$dir" ] || continue
    for part in io prover-ro verify controls-io commitment; do
      [ -e "$dir/$part" ] || continue
      if [ "$part" = io ] && [ -n "${IPROOFS_DEV_IMAGE:-}" ]; then
        # a development install's io is the capture (the engine's responses and log): kept,
        # unless it holds a weights file or any file above 1 GiB (another system's io may hold
        # a copy of the weights or a key)
        local big
        big=$(find "$dir/io" -type f \( -size +"${IO_KEEP_MAX_K}k" -o -name '*.gguf' \
          -o -name '*.safetensors' \) -print -quit)
        if [ -z "$big" ]; then
          log "prune: keeping $(du -sh "$dir/$part" | cut -f1) $(basename "$dir")/io (development run)"
          continue
        fi
        log "prune: io of a development run holds ${big#"$dir/"}: not kept"
      fi
      log "prune: $(du -sh "$dir/$part" | cut -f1) $(basename "$dir")/$part (weights copy, scratch, prover key)"
      rm -rf "${dir:?}/$part"
    done
  done
}

INPLACE="$WORK/in-place"             # campaign: the prover's state, on this disk only (§10.5)
drop_in_place() {  # the in-place state never leaves the job: deleted, with every link to it
  local link
  [ -e "$INPLACE" ] || return 0
  log "in-place: $(du -sh "$INPLACE" | cut -f1) of prover state deleted, never uploaded"
  rm -rf "$INPLACE"
  for link in "$DEV"/*/*/*/io/state "$DEV"/*/*/*/io/inputs "$DEV"/*/*/_setups/*/io/state; do
    [ -L "$link" ] && rm -f "$link"
  done
  return 0
}

keep_proofs_only() {  # keep-proofs: each kept run's io/ and commitment store, down to what
  # reverify and verifier-side controls read (runner._kept_io); no prover state, no weights copy
  local run item
  for run in "$DEV/$RELEASE/$SYSTEM"/*/; do
    run=${run%/}
    for item in "$run"/io/* "$run"/io/.[!.]* "$run"/commitment/*; do
      [ -e "$item" ] || continue
      case "${item#"$run"/}" in
        io/proofs|io/prompts.jsonl|io/commit.out.json|io/prove.out.json|commitment/verifier) continue ;;
      esac
      log "keep-proofs: $(du -sh "$item" | cut -f1) $(basename "$run")/${item#"$run"/} not kept"
      rm -rf "$item"
    done
  done
}

dev_bytes() {  # the bytes copy_dev sends
  if [ "$KEEP_IO" = 1 ]; then
    du -sb --exclude=.archive "$DEV" | cut -f1
  else
    du -sb "$DEV" | cut -f1
  fi
}

copy_dev() {  # DEST: the self-test record, the run directories, then the proof archive
  local dest=$1 item failed=0
  mkdir -p "$dest" || return 1
  if [ -f "$DEV/.selftest.json" ]; then
    cp "$DEV/.selftest.json" "$dest/" || failed=1
  fi
  for item in "$DEV"/*; do
    [ -e "$item" ] || continue
    cp -R "$item" "$dest/" || failed=1
  done
  if [ -d "$DEV/.archive" ]; then
    if [ "$KEEP_IO" = 1 ]; then  # the same bytes as io/proofs/<first>; digests.txt keeps its digest
      log "upload: .archive left out ($(du -sh "$DEV/.archive" | cut -f1)): with keep-io, io/proofs holds that proof"
    else
      cp -R "$DEV/.archive" "$dest/" || failed=1
    fi
  fi
  return "$failed"
}

HFCLI_VERSION=2.4.0                  # the hf CLI the API upload runs (its bucket commands)
POINTERS=handoff                     # campaigns' pointers at the bucket's top (iproofs.handoff)
# a W' job is launched with its campaign: a pointer whose campaign started more than this before
# the W' job is an earlier launch's of the same label, and is never taken
HANDOFF_SKEW_S=${IPROOFS_HANDOFF_SKEW_S:-3600}
hfcli() { uv tool run --quiet --from "huggingface_hub==$HFCLI_VERSION" hf "$@"; }

verify_upload() {  # FOLDER: every file of out/ is in the bucket with its size (job.log excepted)
  local folder=$1
  hfcli buckets ls "$IPROOFS_UPLOAD_BUCKET" --recursive > "$WORK/remote.txt" 2>/dev/null || return 1
  python3 - "$OUT" "$folder" "$WORK/remote.txt" <<'PYEOF'
import os
import sys

out, folder, listing = sys.argv[1:]
archives = os.environ.get("IPROOFS_UPLOAD_ARCHIVES", "0") == "1"
remote = {}
for line in open(listing):
    parts = line.split()
    if len(parts) >= 2 and parts[0].isdigit():
        remote[parts[-1]] = int(parts[0])
wrong = []
for root, _dirs, files in os.walk(out):
    for name in files:
        path = os.path.join(root, name)
        rel = os.path.relpath(path, out)
        if rel in ("job.log", "upload.done") or (rel.endswith(".tar") and not archives):
            continue
        size = os.path.getsize(path)
        got = remote.get(f"{folder}/{rel}")
        if got != size:
            wrong.append((rel, size, got))
for rel, size, got in wrong[:20]:
    print(f"upload check: {rel}: {size} bytes here, {got} in the bucket")
print(f"upload check: {len(wrong)} of the files in out/ missing or of another size")
sys.exit(1 if wrong else 0)
PYEOF
}

retry() {  # WHAT CMD...: CMD until it succeeds, again every RETRY_S, until RETRY_STOP_S before the budget ends
  local what=$1
  shift
  until "$@"; do
    if [ $(( $(date +%s) + RETRY_S )) -gt $(( START + BUDGET - RETRY_STOP_S )) ]; then
      log "upload: $what FAILED; no time left for another try"
      return 1
    fi
    log "upload: $what FAILED; next try in $RETRY_S s"
    sleep "$RETRY_S"
  done
}

proof_uploader() {  # keep-io, in the background: each released proof goes up as soon as it is seen
  # A proof directory under io/proofs is complete: the adapter releases it by rename
  # (STANDARD.md §4.2). It goes to the place the final upload copies it to, which then finds it there.
  local dest="hf://buckets/$IPROOFS_UPLOAD_BUCKET/$UPLOAD_FOLDER/dev-results/$RELEASE/$SYSTEM"
  local sent="$WORK/proofs-sent" wait_dir="$WORK/proof-retry" p name run key next
  mkdir -p "$wait_dir"
  touch "$sent"
  local stopping _
  while :; do
    stopping=0
    [ -e "$WORK/proof-uploader.stop" ] && stopping=1  # the run returned: one last pass
    for p in "$DEV/$RELEASE/$SYSTEM"/*/io/proofs/* "$DEV/$RELEASE/$SYSTEM"/.staging-*/io/proofs/*; do
      [ -d "$p" ] || continue
      name=$(basename "$p")
      case "$name" in .*) continue ;; esac  # not released yet
      run=$(basename "$(dirname "$(dirname "$(dirname "$p")")")")
      run=${run#.staging-}
      key="$run/$name"
      grep -qxF "$key" "$sent" && continue
      next=$(cat "$wait_dir/$run-$name" 2>/dev/null || echo 0)
      [ "$(date +%s)" -ge "$next" ] || continue
      if hfcli buckets sync "$p" "$dest/$run/io/proofs/$name" --quiet; then
        echo "$key" >> "$sent"
        log "upload: proof $key sent ($(du -sh "$p" | cut -f1))"
      else  # a staging directory renamed meanwhile is found again under its run id
        echo $(( $(date +%s) + RETRY_S )) > "$wait_dir/$run-$name"
        log "upload: proof $key FAILED; next try in $RETRY_S s"
      fi
    done
    [ "$stopping" = 1 ] && return 0
    for _ in $(seq 60); do [ -e "$WORK/proof-uploader.stop" ] && break; sleep 1; done
  done
}

sync_records() {  # WHAT: campaign and w-prime: the records so far, never io/ or the prover's side
  if hfcli buckets sync "$OUT" "hf://buckets/$IPROOFS_UPLOAD_BUCKET/$UPLOAD_FOLDER" --quiet \
    --exclude '*/io/*' --exclude '*/commitment/prover/*' --exclude '*/prover-ro/*' \
    --exclude '*/.staging-*' --exclude '*/.controls-p1-staging/*'; then
    log "upload: records after $1 sent"
  else
    log "upload: records after $1 FAILED; the end of the job sends them again"
  fi
}

# The hand-off of STANDARD.md §10.5 (iproofs.handoff; the head of this file).
handoff_pointer() {  # the campaign's pointer, handoff/<label>.json at the bucket's top
  local label=${IPROOFS_LABEL:-$MODE}
  "$IP" handoff pointer --label "$label" --folder "$UPLOAD_FOLDER" --commit "$IPROOFS_COMMIT" \
    --started "$START" > "$OUT/handoff.json" \
    && hfcli buckets cp "$OUT/handoff.json" "hf://buckets/$IPROOFS_UPLOAD_BUCKET/$POINTERS/$label.json" --quiet
}

handoff_sent() {  # STAGE PREFIX RECORD: STAGE synced to PREFIX, every listed file there with its size
  hfcli buckets sync "$1" "hf://buckets/$IPROOFS_UPLOAD_BUCKET/$2" --quiet || return 1
  hfcli buckets ls "$IPROOFS_UPLOAD_BUCKET/$2" --recursive > "$WORK/handoff-listing.txt" || return 1
  "$IP" handoff listed "$3" "$1" "$WORK/handoff-listing.txt" --prefix "$2"
}

handoff_session() {  # RUN_DIR: a completed level session's kept files up and checked, then its record
  local run=${1%/} id rel record slot
  id=$(basename "$run")
  rel="dev-results/$RELEASE/$SYSTEM/$id"
  record="$WORK/handoff/$id.json"
  mkdir -p "$WORK/handoff" "$OUT/sessions"
  rm -rf "${WORK:?}/handoff/$id"
  if ! "$IP" handoff record "$run" "$rel" > "$record" \
    || ! "$IP" handoff stage "$run" "$record" "$WORK/handoff/$id"; then
    log "hand-off: $id could not be recorded; no other job takes it before the final upload"
    return 1
  fi
  slot=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["slot"])' "$record")
  # one try: the next session never waits on it; the final upload sends the files all the same
  if ! handoff_sent "$WORK/handoff/$id" "$UPLOAD_FOLDER/$rel" "$record"; then
    log "hand-off: session $slot ($id) not in the bucket as recorded; a W' job takes a later one"
    rm -rf "${WORK:?}/handoff/$id"
    return 1
  fi
  cp "$record" "$OUT/sessions/slot-$slot.json"
  if hfcli buckets cp "$record" "hf://buckets/$IPROOFS_UPLOAD_BUCKET/$UPLOAD_FOLDER/sessions/slot-$slot.json" --quiet; then
    log "hand-off: session $slot ($id) in the bucket, checked: sessions/slot-$slot.json"
  else
    log "hand-off: session $slot ($id) sent, its record FAILED; the final upload sends it"
  fi
  rm -rf "${WORK:?}/handoff/$id"
}

handoff_take() {  # LABEL: the lowest slot its campaign hands off, copied and checked; sets TAKEN
  local label=$1 waited=0 limit folder slot record run_path
  local poll=${IPROOFS_HANDOFF_POLL_S:-60} remote="hf://buckets/$IPROOFS_UPLOAD_BUCKET"
  limit=$IPROOFS_HANDOFF_WAIT_S
  mkdir -p "$WORK/handoff"
  TAKEN=""
  log "hand-off: waiting for a session of $label (commit $HANDOFF_COMMIT, a campaign started at most $HANDOFF_SKEW_S s before this job), at most $limit s"
  while :; do
    folder="" slot=""
    if hfcli buckets cp "$remote/$POINTERS/$label.json" "$WORK/handoff/pointer.json" --quiet 2>/dev/null \
      && folder=$("$IP" handoff folder "$WORK/handoff/pointer.json" --commit "$HANDOFF_COMMIT" \
        --not-before "$((START - HANDOFF_SKEW_S))" 2>/dev/null) \
      && hfcli buckets ls "$IPROOFS_UPLOAD_BUCKET/$folder/sessions" --recursive > "$WORK/handoff/sessions.txt" 2>/dev/null; then
      slot=$("$IP" handoff lowest "$WORK/handoff/sessions.txt" 2>/dev/null)
    fi
    [ -n "$slot" ] && break
    if [ "$waited" -ge "$limit" ] || [ "$(left)" -lt "$STEP_FLOOR_S" ]; then
      log "hand-off: no session of $label after $waited s (folder ${folder:-not found}); P1 not started"
      return 1
    fi
    sleep "$poll"
    waited=$((waited + poll))
  done
  record="$WORK/handoff/$slot"
  if ! hfcli buckets cp "$remote/$folder/sessions/$slot" "$record" --quiet; then
    log "hand-off: $folder/sessions/$slot could not be read"
    return 1
  fi
  run_path=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["run_path"])' "$record")
  TAKEN="$WORK/handoff-copy/$run_path"
  log "hand-off: $folder/sessions/$slot after $waited s; copying $run_path, at most $(left) s"
  rm -rf "$TAKEN" && mkdir -p "$TAKEN"
  if ! budgeted uv tool run --quiet --from "huggingface_hub==$HFCLI_VERSION" hf buckets sync \
      "$remote/$folder/$run_path" "$TAKEN" --quiet \
    || ! "$IP" handoff check "$TAKEN" "$record"; then
    log "hand-off: the copy of $run_path failed or does not match its record; P1 not started"
    TAKEN=""
    return 1
  fi
  log "hand-off: $run_path of $folder copied, every file checked against its record"
}

upload_api() {  # STATUS FOLDER: through the bucket API, which returns once the files are sent
  local status=$1 folder=$2 ok=1
  local dest="hf://buckets/$IPROOFS_UPLOAD_BUCKET/$folder"
  local tars=(--exclude '*.tar')
  [ "${IPROOFS_UPLOAD_ARCHIVES:-0}" = 1 ] && tars=()
  log "upload: out/ through the bucket API to $dest (proof archives: ${IPROOFS_UPLOAD_ARCHIVES:-0})"
  # the records first (no proof archive, no io/), so they arrive even if a large file fails
  if retry records hfcli buckets sync "$OUT" "$dest" --exclude '*.tar' --exclude '*/io/*' --quiet; then
    log "upload: records sent"
  else
    ok=0
  fi
  # the large files, then the file-by-file check: tried again together (a quota or a dropped
  # connection can clear before the job ends)
  send_checked() { hfcli buckets sync "$OUT" "$dest" ${tars[@]+"${tars[@]}"} --quiet && verify_upload "$folder"; }
  if [ "$ok" = 1 ] && retry "large files" send_checked; then
    printf 'dev-results bytes %s\n' "$(dev_bytes)" > "$OUT/upload.done"
    if hfcli buckets cp "$OUT/upload.done" "$dest/upload.done" --quiet; then
      log "upload: done and checked file by file ($(cat "$OUT/upload.done")); exit $status"
    else
      log "upload: sent and checked, but the upload.done marker FAILED; exit $status"
    fi
  else
    log "upload: FAILED or incomplete (see the check above); exit $status"
    ok=0
  fi
  hfcli buckets cp "$OUT/job.log" "$dest/job.log" --quiet || true
  [ "$ok" = 1 ]
}

upload() {
  local status=$?
  prune
  local folder unchecked=0
  folder=${UPLOAD_FOLDER:-"runs/$(date -u +%Y%m%dT%H%M%SZ)-${IPROOFS_LABEL:-$MODE}"}
  if [ -n "${HF_TOKEN:-}" ] && [ -n "${IPROOFS_UPLOAD_BUCKET:-}" ] && [ "${API_DEAD:-0}" != 1 ]; then
    # uv runs the hf CLI: a job that stops before it is installed (a refused argument, a stored
    # run that is not whole) has no API to retry until its budget ends (controls-3, 2026-12-20)
    if command -v uv >/dev/null; then
      upload_api "$status" "$folder" && return
    else
      log "upload: the job stopped before uv was installed, so the bucket API is not tried"
    fi
    [ -n "${IPROOFS_UPLOAD_DIR:-}" ] || return
    log "upload: the bucket API did not take everything; the mount is tried too, unchecked"
    unchecked=1
  fi
  if [ -n "${IPROOFS_UPLOAD_DIR:-}" ]; then
    log "upload: WARNING the bucket mount sends large files in the background and may drop them when the job ends (SASH r1, 2026-11-08); set HF_TOKEN and IPROOFS_UPLOAD_BUCKET for a checked upload"
    local dest="$IPROOFS_UPLOAD_DIR/$folder"
    log "upload: out/ to the mounted bucket, folder $folder"
    if ! mkdir -p "$dest"; then
      log "upload: cannot create the folder; exit $status"
      return
    fi
    # the small files first, so a slow copy of the runs still leaves the log and the probe
    cp "$OUT"/*.json "$OUT"/*.log "$dest/" 2>/dev/null || true
    for part in controls inputs sessions upstream-toy w-prime; do
      [ -d "$OUT/$part" ] && cp -R "$OUT/$part" "$dest/"
    done
    if copy_dev "$dest/dev-results"; then
      if [ "$unchecked" = 1 ]; then
        # after a failed API upload: no upload.done, so no later job takes this folder as whole
        log "upload: copied through the mount, with no upload.done (compare it by hand); exit $status"
      else
        # what seed, controls and merge check first: this copy ended, with this many bytes
        printf 'dev-results bytes %s\n' "$(dev_bytes)" > "$dest/upload.done"
        log "upload: done ($(cat "$dest/upload.done")); exit $status"
      fi
    else
      log "upload: failed; exit $status"
    fi
    cp "$OUT/job.log" "$dest/" 2>/dev/null || true
    return
  fi
  if [ -z "${IPROOFS_UPLOAD:-}" ] || [ -z "${HF_TOKEN:-}" ]; then
    log "upload: skipped (no IPROOFS_UPLOAD_DIR, and IPROOFS_UPLOAD or HF_TOKEN not set); exit $status"
    return
  fi
  log "upload: out/ to dataset $IPROOFS_UPLOAD, folder $folder; exit $status"
  local py="$PY"
  [ -x "$py" ] || py="uv run --no-project --with huggingface_hub==0.36.2 python"
  local keep_staging_io=0  # prune has removed every staging io/ that is not to leave the job
  [ -n "${IPROOFS_DEV_IMAGE:-}" ] && keep_staging_io=1
  IPROOFS_FOLDER="$folder" IPROOFS_OUT="$OUT" IPROOFS_KEEP_STAGING_IO="$keep_staging_io" \
    IPROOFS_KEEP_IO="$KEEP_IO" $py - <<'EOF' || log "upload: failed"
import os
from huggingface_hub import HfApi

api = HfApi()  # reads HF_TOKEN from the environment; it is never printed
repo, out, folder = os.environ["IPROOFS_UPLOAD"], os.environ["IPROOFS_OUT"], os.environ["IPROOFS_FOLDER"]
message = "development run (docs/runbooks/hf-jobs.md)"
ignore = [f"**/.staging-*/{part}/**" for part in ("prover-ro", "verify", "controls-io", "commitment")]
if os.environ.get("IPROOFS_KEEP_STAGING_IO") != "1":  # a development run's io/ is its capture
    ignore.insert(0, "**/.staging-*/io/**")
if os.environ.get("IPROOFS_KEEP_IO") == "1":  # io/proofs holds the archived proof
    ignore.append("dev-results/.archive/**")
# The dataset exists already (hf-jobs.md stage 0): a token scoped to it cannot create it.
# Two commits: the log, probe and self-test first, then the run directories.
api.upload_folder(repo_id=repo, repo_type="dataset", folder_path=out, path_in_repo=folder,
                  allow_patterns=["*.json", "job.log", "controls/**"], commit_message=message)
api.upload_folder(repo_id=repo, repo_type="dataset", folder_path=out, path_in_repo=folder,
                  allow_patterns=["dev-results/**"], ignore_patterns=ignore,
                  commit_message=message)
print("upload: done")
EOF
}
finish() {  # the EXIT trap
  upload
  exec >&- 2>&-
  wait "$TEE" 2>/dev/null || true   # let tee write the last lines of job.log
}
trap finish EXIT

cd "$REPO" || exit 2
log "commit $(git rev-parse HEAD) (asked ${IPROOFS_COMMIT:-unset}); mode $MODE; budget ${BUDGET} s; uid $(id -u)"
if [ "$(git rev-parse HEAD)" != "${IPROOFS_COMMIT:-}" ]; then
  log "the checkout is not IPROOFS_COMMIT; stopping"
  exit 2
fi
case "$BUDGET" in
  ''|*[!0-9]*|0) log "IPROOFS_JOB_BUDGET_S is not a positive number of seconds ('$BUDGET'): launch sets it from the plan; stopping"; exit 2 ;;
esac
case "${IPROOFS_UPLOAD_RESERVE_S:-0}" in
  ''|*[!0-9]*) log "IPROOFS_UPLOAD_RESERVE_S is not a number of seconds ('$IPROOFS_UPLOAD_RESERVE_S'); stopping"; exit 2 ;;
esac
if [ -n "${IPROOFS_UPLOAD_DIR:-}" ]; then
  if mkdir -p "$IPROOFS_UPLOAD_DIR/runs" 2>/dev/null && [ -w "$IPROOFS_UPLOAD_DIR/runs" ]; then
    log "upload bucket: writable"
  else
    log "upload bucket: NOT writable by uid $(id -u); nothing will leave this job"
  fi
fi

# Arguments that can be refused before anything is installed or billed for long.
if [ "$MODE" = run ] && [ $# -ge 1 ]; then
  for step in "${@:2}"; do
    IFS=: read -r _ _ opts <<< "$step"
    if ! has_opt "${opts:-}" keep-io && ! has_opt "${opts:-}" keep-proofs; then
      case ":${opts:-}:" in
        *:session=*|*:controls:*)  # STANDARD.md §5.1, §6.2, §6.4
          log "$step: a session's verify and P1's prove trials read its kept proofs and state; add keep-proofs"
          exit 2 ;;
      esac
      continue
    fi
    if has_opt "${opts:-}" keep-io && [ "$1" = flashprove ]; then
      log "keep-io is refused for flashprove: io/ holds a weights copy, commitment/ the prover's key; use keep-proofs"
      exit 2
    fi
    # a kept SASH run uploads its 44.6 GB proof (the H100 run's manifest) and io/state, not the
    # .archive copy; the bucket's write speed is not documented: 3,600 s is enough for the proof
    # at 12.4 MB/s or more, an assumption (hf-jobs.md stage 2)
    RESERVE=${IPROOFS_UPLOAD_RESERVE_S:-3600}
    KEEP_IO=1
    UPLOAD_FOLDER="runs/$(date -u +%Y%m%dT%H%M%SZ)-${IPROOFS_LABEL:-$MODE}"
  done
fi
if [ "$MODE" = setup ]; then
  if [ $# -ne 2 ]; then
    log "usage: hf-job.sh setup SYSTEM WORKLOAD[:level=ID]"
    exit 2
  fi
  if [ "$1" = flashprove ]; then
    log "setup is refused for flashprove: its io/state holds a weights copy and the prover's key"
    exit 2
  fi
  IFS=: read -r _ setup_opts <<< "$2"
  IFS=: read -r -a setup_flags <<< "${setup_opts:-}"
  for flag in ${setup_flags[@]+"${setup_flags[@]}"}; do
    case "$flag" in
      level=*) ;;
      *) log "a setup takes level=ID only, not $flag: it draws no prompt and proves nothing"; exit 2 ;;
    esac
  done
  # the archive is the setup: it goes up and is checked file by file with the record
  export IPROOFS_UPLOAD_ARCHIVES=1
fi
if [ "$MODE" = run ] && [ $# -ge 2 ]; then  # setup=PATH: a stored setup, checked before any install
  for step in "${@:2}"; do
    IFS=: read -r _ _ opts <<< "$step"
    IFS=: read -r -a step_flags <<< "${opts:-}"
    for flag in ${step_flags[@]+"${step_flags[@]}"}; do
      case "$flag" in setup=*) ;; *) continue ;; esac
      SETUP_PATH=${flag#setup=}
      SETUP_PATH=${SETUP_PATH%/}
      case "$SETUP_PATH" in
        runs/*/dev-results/*/"$1"/_setups/*) ;;
        *) log "setup= must be runs/<folder>/dev-results/<release>/$1/_setups/<setup id>"; exit 2 ;;
      esac
      if [ -z "${IPROOFS_UPLOAD_DIR:-}" ]; then
        log "setup= reads the setup from the mounted bucket: set IPROOFS_UPLOAD_DIR"
        exit 2
      fi
      if [ ! -f "$IPROOFS_UPLOAD_DIR/${SETUP_PATH%%/dev-results/*}/upload.done" ]; then
        log "the upload of ${SETUP_PATH%%/dev-results/*} did not finish (no upload.done): its setup may be partial"
        exit 2
      fi
      if [ ! -f "$IPROOFS_UPLOAD_DIR/$SETUP_PATH/setup.json" ] || [ ! -f "$IPROOFS_UPLOAD_DIR/$SETUP_PATH/state.tar" ]; then
        log "no setup at $SETUP_PATH (setup.json and state.tar)"
        exit 2
      fi
    done
  done
fi
if [ "$MODE" = campaign ] || [ "$MODE" = w-prime ]; then  # STANDARD.md §10.5: refused before the probe
  if [ $# -ne 2 ]; then
    log "usage: hf-job.sh campaign SYSTEM WORKLOAD[:level=ID][:sessions=K,K...][:probe[:prompt=I]][:perturbed]"
    log "       hf-job.sh w-prime SYSTEM WORKLOAD:level=ID:campaign=JOB_ID"
    exit 2
  fi
  IFS=: read -r CAMPAIGN_WORKLOAD campaign_opts <<< "$2"
  IFS=: read -r -a campaign_flags <<< "${campaign_opts:-}"
  CAMPAIGN_LEVEL="" SESSIONS=1,2,3 CAMPAIGN_PROBE=0 CAMPAIGN_PERTURBED=0 PROBE_PROMPT="" FROM_JOB=""
  for flag in ${campaign_flags[@]+"${campaign_flags[@]}"}; do
    case "$MODE:$flag" in
      *:level=?*) CAMPAIGN_LEVEL=${flag#level=} ;;
      campaign:sessions=?*) SESSIONS=${flag#sessions=} ;;
      campaign:probe) CAMPAIGN_PROBE=1 ;;
      campaign:prompt=?*) PROBE_PROMPT=${flag#prompt=} ;;
      campaign:perturbed) CAMPAIGN_PERTURBED=1 ;;
      w-prime:campaign=?*) FROM_JOB=${flag#campaign=} ;;
      campaign:*) log "a campaign takes level=ID, sessions=K,K..., probe, prompt=I and perturbed, not $flag"; exit 2 ;;
      *) log "a w-prime job takes level=ID and campaign=JOB_ID, not $flag"; exit 2 ;;
    esac
  done
  if [ "$MODE" = w-prime ] && { [ -z "$CAMPAIGN_LEVEL" ] || [ -z "$FROM_JOB" ]; }; then
    log "W' is the Model check's of a level's campaign: give level=ID and campaign=JOB_ID"
    exit 2
  fi
  if [ -z "$CAMPAIGN_LEVEL" ] && { [ "$CAMPAIGN_PROBE" = 1 ] || [ "$CAMPAIGN_PERTURBED" = 1 ]; }; then
    log "probe and perturbed are a level's (§10.4, §6.2): add level=ID"
    exit 2
  fi
  if [ -n "$PROBE_PROMPT" ] && { [ "$CAMPAIGN_PROBE" != 1 ] || ! printf '%s' "$PROBE_PROMPT" | grep -Eqx '[0-9]+'; }; then
    log "prompt=I is a probe's: one prompt of the slot by its 0-based index, with probe ($PROBE_PROMPT)"
    exit 2
  fi
  if ! printf '%s' "$SESSIONS" | grep -Eqx '[1-9](,[1-9])*' \
    || [ "$(printf '%s' "$SESSIONS" | tr , '\n' | sort | uniq -d)" != "" ]; then
    log "sessions= lists slots once each, comma-separated: $SESSIONS"
    exit 2
  fi
  if [ -z "${HF_TOKEN:-}" ] || [ -z "${IPROOFS_UPLOAD_BUCKET:-}" ]; then
    log "a $MODE job sends its outputs as they appear through the bucket API, and hands off sessions there: set HF_TOKEN and IPROOFS_UPLOAD_BUCKET"
    exit 2
  fi
  if [ "$MODE" = w-prime ]; then
    case "${IPROOFS_HANDOFF_WAIT_S:-}" in
      ''|*[!0-9]*|0) log "IPROOFS_HANDOFF_WAIT_S is not a positive number of seconds: the plan sets how long W' waits for its campaign's session"; exit 2 ;;
    esac
    case "${IPROOFS_HANDOFF_POLL_S:-60}" in
      ''|*[!0-9]*|0) log "IPROOFS_HANDOFF_POLL_S is not a positive number of seconds"; exit 2 ;;
    esac
    HANDOFF_COMMIT=${IPROOFS_HANDOFF_COMMIT:-$IPROOFS_COMMIT}
    if [ "$HANDOFF_COMMIT" != "$IPROOFS_COMMIT" ]; then
      if ! git cat-file -e "$HANDOFF_COMMIT^{commit}" 2>/dev/null \
        || ! git diff --quiet "$HANDOFF_COMMIT" HEAD -- "systems/${1:-}" \
          ":(exclude)systems/${1:-}/plan.yaml" ":(exclude)systems/${1:-}/tests" \
          ":(exclude)systems/${1:-}/*.md" schema levels workloads reference pyproject.toml uv.lock; then
        log "IPROOFS_HANDOFF_COMMIT $HANDOFF_COMMIT is no commit of this checkout, or it runs another adapter, schema, level, workload or reference than $IPROOFS_COMMIT; stopping"
        exit 2
      fi
      log "hand-off: the campaign's commit $HANDOFF_COMMIT holds this job's adapter, schemas, levels, workloads and references; the harness changed in:"
      git diff --stat "$HANDOFF_COMMIT" HEAD -- harness/src
    fi
  fi
  RELEASE=v1.0
  # its sessions keep their proofs as keep-proofs does; nothing of the prover's state goes up.
  # Its tars are verifier files and proof parts, never a state archive: all go up, checked.
  RESERVE=${IPROOFS_UPLOAD_RESERVE_S:-3600}
  KEEP_IO=1
  export IPROOFS_UPLOAD_ARCHIVES=1
  UPLOAD_FOLDER="runs/$(date -u +%Y%m%dT%H%M%SZ)-${IPROOFS_LABEL:-$MODE}"
fi
if [ "$MODE" = upstream-toy ]; then  # a trial: upstream's own toy, refused before the probe
  if [ $# -ne 1 ]; then
    log "usage: hf-job.sh upstream-toy SYSTEM"
    exit 2
  fi
  if [ ! -f "systems/$1/upstream-toy.sh" ]; then
    log "systems/$1 has no upstream-toy.sh: no upstream toy to run"
    exit 2
  fi
  export IPROOFS_UPLOAD_ARCHIVES=1  # the toy's folder goes up whole, any file name
fi
if [ "$MODE" = lean-build ]; then
  if [ $# -ne 1 ]; then
    log "usage: hf-job.sh lean-build SYSTEM"
    exit 2
  fi
  if [ ! -f "systems/$1/lean-build.sh" ]; then
    log "systems/$1 has no lean-build.sh: nothing to build"
    exit 2
  fi
  export IPROOFS_UPLOAD_ARCHIVES=1  # the stored input is uploaded whole, any file name
fi
LEAN_PATH=""
if [ -n "${IPROOFS_LEAN:-}" ]; then  # a stored input, checked before any install
  case "$MODE" in
    run|setup|campaign|w-prime|controls|reverify) ;;
    *) log "IPROOFS_LEAN is for the modes that run the adapter, not $MODE"; exit 2 ;;
  esac
  LEAN_PATH=${IPROOFS_LEAN%/}
  case "$LEAN_PATH" in
    runs/*/inputs/lean/*) ;;
    *) log "IPROOFS_LEAN must be runs/<folder>/inputs/lean/<hex>"; exit 2 ;;
  esac
  if [ -z "${IPROOFS_UPLOAD_DIR:-}" ]; then
    log "IPROOFS_LEAN is read from the mounted bucket: set IPROOFS_UPLOAD_DIR"
    exit 2
  fi
  if [ ! -f "$IPROOFS_UPLOAD_DIR/${LEAN_PATH%%/inputs/*}/upload.done" ]; then
    log "the upload of ${LEAN_PATH%%/inputs/*} did not finish (no upload.done): its input may be partial"
    exit 2
  fi
  if [ ! -f "$IPROOFS_UPLOAD_DIR/$LEAN_PATH/MANIFEST" ]; then
    log "no stored input at $LEAN_PATH (MANIFEST)"
    exit 2
  fi
fi
stored_done() {  # RUN_PATH: its folder's upload finished, or its campaign handed the run off
  # (sessions/slot-<K>.json names it: its kept files were in the bucket, checked, §10.5)
  local folder=${1%%/dev-results/*}
  [ -f "$IPROOFS_UPLOAD_DIR/$folder/upload.done" ] && return 0
  python3 - "$IPROOFS_UPLOAD_DIR/$folder" "${1#"$folder"/}" <<'PYEOF'
import json
import sys
from pathlib import Path

folder, run_path = Path(sys.argv[1]), sys.argv[2]
for record in sorted((folder / "sessions").glob("slot-*.json")):
    try:
        if json.loads(record.read_text()).get("run_path") == run_path:
            sys.exit(0)
    except ValueError:
        continue
sys.exit(1)
PYEOF
}

stored_checks() {  # SYSTEM RUN_PATH: a stored run that seed, controls and merge can use
  CSYSTEM=$1 RUN_PATH=${2%/}
  if [ -z "${IPROOFS_UPLOAD_DIR:-}" ]; then
    log "$MODE reads the run from the mounted bucket: set IPROOFS_UPLOAD_DIR"
    exit 2
  fi
  case "$RUN_PATH" in
    runs/*/dev-results/*/"$CSYSTEM"/*) ;;
    *) log "RUN_PATH must be runs/<folder>/dev-results/<release>/$CSYSTEM/<run id>"; exit 2 ;;
  esac
  STORED="$IPROOFS_UPLOAD_DIR/$RUN_PATH"   # read-write: seed and merge write here, once
  local folder="${RUN_PATH%%/dev-results/*}"
  if [ ! -f "$STORED/run.json" ] || [ ! -f "$STORED/manifest.json" ]; then
    log "no stored run at $RUN_PATH (run.json and manifest.json)"
    exit 2
  fi
  if ! stored_done "$RUN_PATH"; then
    log "the upload of $folder did not finish (no upload.done), nor did its campaign hand this run off (sessions/): its copy may be partial"
    exit 2
  fi
  if [ -e "$STORED/controls.json" ]; then
    log "$RUN_PATH already has controls.json: its suite has run (§6.2, once per configuration)"
    exit 2
  fi
}

restore_exec() {  # DIR: the exec bit back on every ELF file and #! script (the bucket keeps no modes)
  python3 - "$1" <<'PYEOF'
import os
import sys

n = 0
for root, _, files in os.walk(sys.argv[1]):
    for name in files:
        path = os.path.join(root, name)
        if os.path.islink(path):
            continue
        with open(path, "rb") as f:
            head = f.read(4)
        if head == b"\x7fELF" or head[:2] == b"#!":
            os.chmod(path, os.stat(path).st_mode | 0o111)
            n += 1
print(f"exec bit restored on {n} files")
PYEOF
}

copy_stored() {  # the stored run at RUN_PATH (from READ_FROM) onto this disk, as RUN
  RUN="$WORK/stored/dev-results/${RUN_PATH#*/dev-results/}"
  mkdir -p "$(dirname "$RUN")"
  log "copy $RUN_PATH from the bucket ($(du -sh "$READ_FROM" | cut -f1)), at most $(left) s"
  copy_start=$(date +%s)
  if ! budgeted cp -R "$READ_FROM" "$RUN"; then
    log "the copy failed or reached the deadline; stopping"
    return 3
  fi
  # the bucket's read speed is not documented: this line measures it, for the spend log
  log "copied $(du -sb "$RUN" | cut -f1) bytes in $(( $(date +%s) - copy_start )) s"
  chmod -R u+w "$RUN"  # a copy from the read-only mount keeps its modes; the part writes here
  # the bucket keeps no file modes: a kept build cache (io/state) would hold build scripts and
  # binaries cargo finds fresh but cannot run, so a control prove fails for that and reads as
  # prover_failed. The exec bit goes back on every ELF file and #! script.
  restore_exec "$RUN"
}

record_seed() {  # FILE: the control_seed of a controls-seed.json, with the system python3
  python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["control_seed"])' "$1"
}

# Arguments of seed, controls and merge, refused before anything is installed or billed for long.
case "$MODE" in
  seed|merge)
    if [ $# -ne 2 ]; then
      log "usage: hf-job.sh $MODE SYSTEM RUN_PATH"
      exit 2
    fi
    stored_checks "$1" "$2"
    if [ "$MODE" = seed ] && [ -e "$STORED/controls-seed.json" ]; then
      log "$RUN_PATH already has controls-seed.json: its seed is drawn once (§10.5)"
      exit 2
    fi
    if [ "$MODE" = merge ] && [ ! -f "$STORED/controls-seed.json" ]; then
      log "$RUN_PATH has no controls-seed.json: no part can have run"
      exit 2
    fi
    ;;
  publish)  # STANDARD.md §5.1: a stored run's bytes, found by content, into the public dataset
    if [ $# -ne 2 ]; then
      log "usage: hf-job.sh publish SYSTEM RUN_PATH"
      exit 2
    fi
    CSYSTEM=$1 RUN_PATH=${2%/}
    case "$RUN_PATH" in
      runs/*/dev-results/*/"$CSYSTEM"/*) ;;
      *) log "RUN_PATH must be runs/<folder>/dev-results/<release>/$CSYSTEM/<run id>"; exit 2 ;;
    esac
    STORED="$IPROOFS_UPLOAD_DIR/$RUN_PATH"
    if [ ! -f "$IPROOFS_UPLOAD_DIR/${RUN_PATH%%/dev-results/*}/upload.done" ]; then
      log "the upload of ${RUN_PATH%%/dev-results/*} did not finish (no upload.done)"
      exit 2
    fi
    if [ ! -f "$STORED/run.json" ] || [ ! -f "$STORED/manifest.json" ]; then
      log "no stored run at $RUN_PATH (run.json and manifest.json)"
      exit 2
    fi
    if [ -e "$STORED/published.json" ]; then
      log "$RUN_PATH already has published.json: a run is published once"
      exit 2
    fi
    if [ -z "${IPROOFS_PUBLISH_REPO:-}" ] || [ -z "${HF_TOKEN:-}" ]; then
      log "publish needs IPROOFS_PUBLISH_REPO (ORG/NAME) and HF_TOKEN, allowed to write to it"
      exit 2
    fi
    ;;
  reverify)  # STANDARD.md §6.4: every proof of a kept run verified again on a host with no GPU
    if [ $# -ne 2 ] && [ $# -ne 3 ]; then
      log "usage: hf-job.sh reverify SYSTEM RUN_PATH [PROOF_ID]"
      exit 2
    fi
    CSYSTEM=$1 RUN_PATH=${2%/} PROOF=${3:-}
    case "$PROOF" in */*|.*) log "PROOF_ID names one proof directory: $PROOF"; exit 2 ;; esac
    case "$RUN_PATH" in
      runs/*/dev-results/*/"$CSYSTEM"/*) ;;
      *) log "RUN_PATH must be runs/<folder>/dev-results/<release>/$CSYSTEM/<run id>"; exit 2 ;;
    esac
    STORED="$IPROOFS_UPLOAD_DIR/$RUN_PATH"
    READ_FROM=${IPROOFS_STORED_DIR:-$STORED}
    if ! stored_done "$RUN_PATH"; then
      log "the upload of ${RUN_PATH%%/dev-results/*} did not finish (no upload.done), nor did its campaign hand this run off (sessions/)"
      exit 2
    fi
    if [ ! -d "$READ_FROM/io/proofs" ] || [ ! -d "$READ_FROM/commitment" ]; then
      log "no kept run at $RUN_PATH: it needs io/proofs and commitment/ (a run made with keep-io)"
      exit 2
    fi
    AGAIN=()
    if [ "${IPROOFS_REVERIFY_AGAIN:-}" = 1 ]; then
      if [ -n "$PROOF" ] || [ ! -e "$STORED/reverify" ]; then
        log "IPROOFS_REVERIFY_AGAIN verifies every proof of a run that has reverify/"
        exit 2
      fi
      AGAIN=(--again)
    elif [ -e "$STORED/reverify" ]; then
      log "$RUN_PATH already has reverify/: a run is re-verified once, again only when a §11.3 row forces it (IPROOFS_REVERIFY_AGAIN=1)"
      exit 2
    fi
    ;;
  controls)
    if [ $# -ne 3 ]; then
      log "usage: hf-job.sh controls SYSTEM RUN_PATH ID[,ID...]"
      exit 2
    fi
    stored_checks "$1" "$2"
    IDS=$3
    READ_FROM=${IPROOFS_STORED_DIR:-$STORED}   # a read-only mount of the run, if given
    if [ ! -d "$READ_FROM/io/proofs" ] || [ ! -d "$READ_FROM/commitment" ]; then
      log "no kept run at $RUN_PATH: it needs io/proofs and commitment/ (a run made with keep-io)"
      exit 2
    fi
    if [ ! -f "$READ_FROM/controls-seed.json" ]; then
      log "$RUN_PATH has no controls-seed.json: draw it once with hf-job.sh seed $CSYSTEM $RUN_PATH"
      exit 2
    fi
    # §10.5: W' set up in a job of its own; its outputs mirror the run's layout in its folder
    CONTROLS_FROM="$(dirname "$STORED")/_controls" P1_FROM="$READ_FROM/controls-p1"
    if [ -n "${IPROOFS_W_PRIME:-}" ]; then
      W_PRIME=${IPROOFS_W_PRIME%/}
      case "$W_PRIME" in
        runs/*/*) W_PRIME="" ;;
        runs/?*) ;;
        *) W_PRIME="" ;;
      esac
      if [ -z "$W_PRIME" ]; then
        log "IPROOFS_W_PRIME is a W' job's upload folder, runs/<folder>, not $IPROOFS_W_PRIME"
        exit 2
      fi
      if [ ! -f "$IPROOFS_UPLOAD_DIR/$W_PRIME/upload.done" ]; then
        log "the upload of $W_PRIME did not finish (no upload.done): its W' may be partial"
        exit 2
      fi
      mirror="$IPROOFS_UPLOAD_DIR/$W_PRIME/dev-results/${RUN_PATH#*/dev-results/}"
      CONTROLS_FROM="$(dirname "$mirror")/_controls" P1_FROM="$mirror/controls-p1"
      if [ ! -d "$CONTROLS_FROM" ]; then
        log "$W_PRIME holds no perturbed commitment for this system (_controls/)"
        exit 2
      fi
      if [ -e "$READ_FROM/controls-p1" ]; then
        log "$RUN_PATH has controls-p1/ of its own and IPROOFS_W_PRIME names others: one set of P1's trials"
        exit 2
      fi
    fi
    known=" C1 C2 C3 P1 C4 C5 C6 C7 C8 "
    IFS=, read -ra asked <<< "$IDS"
    for id in "${asked[@]}"; do
      case "$known" in
        *" $id "*) ;;
        *) log "unknown control id '$id'; this suite is:$known"; exit 2 ;;
      esac
    done
    ;;
esac

# An image without uv (the ref-fidelity image, an engine image) gets the pinned release, its
# sha256 checked. The prover images and the pinned vLLM image ship their own (pinned by the image
# digest; job.log records `uv --version`), so nothing is downloaded for them. Before seed and merge,
# which install the harness too (zkvm-inference's image ships no uv).
UV_VERSION=0.11.18
UV_SHA256=588f3e360f69ce02b6982aa99f2240e803933a6b7e176ac01617830adf955add
if ! command -v uv >/dev/null; then
  log "uv: not in the image; uv $UV_VERSION from its GitHub release, sha256 checked"
  UV_DIR="$WORK/uv-$UV_VERSION"
  mkdir -p "$UV_DIR"
  UV_URL="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz"
  if command -v curl >/dev/null; then
    uv_fetch() { curl -fsSL --retry 3 -o "$WORK/uv.tar.gz" "$UV_URL"; }
  else  # the ref-fidelity image has python3 but no curl
    uv_fetch() { python3 -I -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' "$UV_URL" "$WORK/uv.tar.gz"; }
  fi
  if ! uv_fetch \
    || ! echo "$UV_SHA256  $WORK/uv.tar.gz" | sha256sum -c --quiet - \
    || ! tar -xzf "$WORK/uv.tar.gz" -C "$UV_DIR" --strip-components=1; then
    log "uv: download or check failed; stopping"
    exit 3
  fi
  export PATH="$UV_DIR:$PATH"
fi

if [ "$MODE" = publish ]; then
  # no probe, GPU or self-test: the bytes are read from the bucket and sent to the dataset
  log "install the harness"
  if ! uv sync --frozen --no-dev --extra fetch; then
    log "uv sync failed; stopping"
    exit 3
  fi
  LOCAL="$WORK/stored/$(basename "$RUN_PATH")"
  mkdir -p "$LOCAL" "$OUT/published"
  cp "$STORED/run.json" "$STORED/manifest.json" "$LOCAL/"
  folder="${RUN_PATH%%/dev-results/*}"
  # where a job leaves proof bytes: io/ and the commitment store of a kept run, the archives of
  # the rest, and the verifier files each verify call was given (verify/<proof id>/verifier/);
  # the publisher takes only what the manifest records, by content
  sources=()
  for src in "$STORED/io/proofs" "$STORED/commitment/verifier" "$STORED/verify" \
    "$IPROOFS_UPLOAD_DIR/$folder/dev-results/.archive"; do
    [ -d "$src" ] && sources+=("$src")
  done
  if [ "${#sources[@]}" -eq 0 ]; then  # the record then lists every proof as not kept
    log "no proof bytes kept for $RUN_PATH"
    sources=("$LOCAL")
  fi
  log "publish $RUN_PATH to $IPROOFS_PUBLISH_REPO from ${sources[*]}"
  "$PY" docs/runbooks/publish-proofs.py "$LOCAL" --repo "$IPROOFS_PUBLISH_REPO" \
    --path "$folder/$CSYSTEM/$(basename "$RUN_PATH")" --from "${sources[@]}"
  rc=$?
  log "publish exit $rc"
  [ "$rc" -eq 0 ] || exit "$rc"
  cp "$LOCAL/published.json" "$OUT/published/"
  cp "$LOCAL/published.json" "$STORED/published.json"
  log "published.json written to $RUN_PATH (iproofs results import --add-to takes it)"
  exit 0
fi

if [ "$MODE" = lean-build ]; then
  # no probe, GPU or self-test: a CPU build in the system's image, its programs stored by digest
  SYSTEM=$1
  log "install the harness"
  if ! uv sync --frozen --no-dev; then
    log "uv sync failed; stopping"
    exit 3
  fi
  built="$WORK/lean-build"
  rm -rf "$built" && mkdir -p "$built"
  log "lean-build: systems/$SYSTEM/lean-build.sh into $built, at most $(left) s (out/lean-build.log)"
  # upstream's check (tools/check.sh) prints nothing during its kernel replay, nor do lower and
  # emit: the host's shape once, then what runs each minute, go to out/lean-build.ps.log. The
  # sampler holds none of the job's pipes, so an orphaned sleep cannot keep the job open.
  ( exec < /dev/null > /dev/null 2>&1
    { nproc; cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max; echo; } >> "$OUT/lean-build.ps.log"
    while :; do
      { date -u +%FT%TZ; cat /proc/loadavg; grep -E '^(nr_throttled|throttled_usec) ' /sys/fs/cgroup/cpu.stat
        ps -eo etimes,pcpu,rss,args --sort=-pcpu | head -n 16 | cut -c1-240
        free -g | head -n 2; echo; } >> "$OUT/lean-build.ps.log"
      sleep 60
    done ) &
  sampler=$!
  budgeted bash "systems/$SYSTEM/lean-build.sh" "$built" > "$OUT/lean-build.log" 2>&1
  rc=$?
  kill "$sampler" 2> /dev/null
  # the system's own logs (for FlashProve, tools/check.sh's), whatever the build ended with
  [ ! -d "$built/logs" ] || cp -R "$built/logs" "$OUT/lean-build-logs"
  log "lean-build exit $rc"
  tail -n 20 "$OUT/lean-build.log"
  [ "$rc" -eq 0 ] || exit "$rc"
  mkdir -p "$OUT/inputs/lean"
  if ! digest=$("$IP" inputs pack "$built/programs" "$OUT/inputs/lean"); then
    log "the programs could not be stored (iproofs inputs pack); stopping"
    exit 3
  fi
  log "lean-build: stored as inputs/lean/${digest#sha256:} ($(du -sh "$OUT/inputs/lean/${digest#sha256:}" | cut -f1)); later jobs name it with IPROOFS_LEAN=<this upload folder>/inputs/lean/${digest#sha256:}"
  exit 0
fi

if [ "$MODE" = seed ] || [ "$MODE" = merge ]; then
  # no probe, GPU or self-test: these read and write a few small files
  log "install the harness"
  if ! uv sync --frozen --no-dev; then
    log "uv sync failed; stopping"
    exit 3
  fi
  LOCAL="$WORK/stored/$(basename "$RUN_PATH")"
  mkdir -p "$LOCAL" "$OUT/controls"
  for f in run.json manifest.json controls-seed.json; do
    if [ -f "$STORED/$f" ]; then cp "$STORED/$f" "$LOCAL/"; fi
  done
  if [ "$MODE" = seed ]; then
    "$IP" controls "$LOCAL" --draw-seed || exit 2
    if [ -e "$STORED/controls-seed.json" ]; then  # another job drew one meanwhile
      log "$RUN_PATH has controls-seed.json now; this draw is discarded"
      exit 2
    fi
    cp "$LOCAL/controls-seed.json" "$STORED/controls-seed.json"
    cp "$LOCAL/controls-seed.json" "$OUT/controls/"
    log "seed $(record_seed "$STORED/controls-seed.json") written to $RUN_PATH/controls-seed.json"
    exit 0
  fi
  SEED=$(record_seed "$LOCAL/controls-seed.json")
  parts=()
  for part in "$IPROOFS_UPLOAD_DIR"/runs/*/controls/controls-part-"${SEED#0x}"-*.json; do
    [ -f "$part" ] || continue
    folder=$(basename "$(dirname "$(dirname "$part")")")
    mkdir -p "$WORK/parts/$folder"
    cp "$part" "$WORK/parts/$folder/"
    parts+=("$WORK/parts/$folder/$(basename "$part")")
    log "part $folder/$(basename "$part")"
  done
  if [ "${#parts[@]}" -eq 0 ]; then
    log "no part of seed $SEED under runs/*/controls/"
    exit 2
  fi
  "$IP" controls "$LOCAL" --merge "${parts[@]}"
  rc=$?
  log "merge exit $rc (2: refused, nothing written; the message names the part or the control)"
  [ "$rc" -eq 0 ] || exit "$rc"
  if [ -e "$STORED/controls.json" ]; then
    log "$RUN_PATH has controls.json now; this merge is discarded"
    exit 2
  fi
  cp "$LOCAL/controls.json" "$OUT/controls/"
  mkdir -p "$STORED/controls-parts" && cp -R "$WORK/parts/." "$STORED/controls-parts/"
  cp "$LOCAL/controls.json" "$STORED/controls.json"
  log "controls.json written to $RUN_PATH, its ${#parts[@]} parts to $RUN_PATH/controls-parts/"
  exit 0
fi

log "probe"
python3 docs/runbooks/host-probe.py --profile "$PROFILE" --work "$WORK" > "$OUT/probe.json"
log "probe exit $? (1: a profile requirement failed; see FAIL lines above)"
GPU=${IPROOFS_GPU:-$(python3 -c 'import json, sys
rows = json.load(open(sys.argv[1])).get("requirements") or []
found = [r["found"] for r in rows if r["id"] == "suggested_gpu_index"]
print(found[0] if found and found[0] is not None else 0)' "$OUT/probe.json" 2>/dev/null)}
GPU=${GPU:-0}
GPUS=""
case "$PROFILE" in
  # STANDARD.md §4.6: every GPU of the profile is bound and counted; a prover profile binds
  # several only when its id names them, prover-<gpu>x<count>-... (iproofs.model.load_reference)
  serving-*|fidelity-*|prover-[a-z0-9]*x[0-9]-*|prover-[a-z0-9]*x[0-9][0-9]-*)
    # the count is in the name, <kind>-<gpu>x<count>[-hosted] (R6); the runner checks it
    count=$(printf '%s' "$PROFILE" | sed -E 's/^[a-z]+-[a-z0-9]+x([0-9]+).*$/\1/')
    all=0
    for ((i = 1; i < count; i++)); do all="$all,$i"; done
    GPUS=${IPROOFS_GPUS:-$all}
    GPU=${GPUS%%,*}
    ;;
esac
if [ -n "$GPUS" ]; then
  log "profile $PROFILE; bound GPUs $GPUS"
  GPU_ARGS=(--gpus "$GPUS")
else
  log "profile $PROFILE; bound GPU $GPU"
  GPU_ARGS=(--gpu "$GPU")
fi

uv --version
if [ -n "${HF_TOKEN:-}" ] && [ -n "${IPROOFS_UPLOAD_BUCKET:-}" ]; then
  # what the end of the job relies on, tried now: the CLI installs and this token can write
  date -u +%Y-%m-%dT%H:%M:%SZ > "$WORK/upload-check.txt"
  if hfcli buckets cp "$WORK/upload-check.txt" \
    "hf://buckets/$IPROOFS_UPLOAD_BUCKET/upload-checks/${IPROOFS_LABEL:-$MODE}.txt" --quiet; then
    log "upload bucket API: writable"
  else
    log "upload bucket API: a write FAILED (the CLI, the token or the bucket); stopping before any work"
    API_DEAD=1  # the exit's upload goes through the mount, with no API retries
    exit 3
  fi
fi
log "install the harness"
# the image's pip-interface settings (the vLLM image sets UV_OVERRIDE and UV_INDEX_STRATEGY for
# its own packages) never reach the harness install, which is the lock file's alone
if ! env -u UV_OVERRIDE -u UV_INDEX_STRATEGY -u UV_CONSTRAINT \
    uv sync --frozen --no-dev --extra gpu --extra fetch --extra prompts; then
  log "uv sync failed; stopping"
  exit 3
fi
"$IP" --version
if ! "$PY" -c 'import huggingface_hub, pynvml, tokenizers'; then
  log "an extra of the harness is missing (gpu, fetch or prompts); stopping"
  exit 3
fi
INPUT_ARGS=()
if [ -n "$LEAN_PATH" ]; then  # STANDARD.md §11.1: keyed by digest, checked file by file
  rm -rf "$WORK/inputs"
  mkdir -p "$WORK/inputs" && chmod 0755 "$WORK/inputs"
  log "load $LEAN_PATH from the bucket ($(du -sh "$IPROOFS_UPLOAD_DIR/$LEAN_PATH" | cut -f1)), at most $(left) s"
  if ! budgeted "$IP" inputs load "$IPROOFS_UPLOAD_DIR/$LEAN_PATH" "$WORK/inputs/lean"; then
    log "the stored input $LEAN_PATH failed its check or its copy; stopping before any weights"
    exit 3
  fi
  INPUT_ARGS=(--inputs "$WORK/inputs")  # /io/inputs/lean in every adapter call
fi
NGPU=$("$PY" -c 'import pynvml; pynvml.nvmlInit(); print(pynvml.nvmlDeviceGetCount())' 2>/dev/null)
NGPU=${NGPU:-0}
log "GPUs visible: $NGPU"
BOUND=0
if [ "$MODE" = reverify ] && [ "$NGPU" -gt 0 ]; then
  log "reverify runs on a verifier host with no GPU (§6.4); this host has $NGPU"
  exit 2
fi
if { [ "$MODE" = controls ] || [ "$MODE" = reverify ]; } && [ "$NGPU" -eq 0 ]; then
  log "a verifier host: no binding check and no self-test"
else  # a GPU host: the binding check and the self-test, as for run and probe
  log "binding check: the CPUs iproofs run ${GPU_ARGS[*]} binds on $PROFILE"
  "$PY" - "${GPUS:-$GPU}" "$PROFILE" "$RELEASE" <<'EOF'
import sys
from pathlib import Path

from iproofs.model import load_reference
from iproofs.provenance import Host
from iproofs.runner import GpuEnvironment, ServingEnvironment
from iproofs.schema import SchemaRegistry

gpus, profile, release = [int(g) for g in sys.argv[1].split(",")], sys.argv[2], sys.argv[3]
root = Path.cwd()
found = load_reference(release, root, SchemaRegistry.from_tree(root / "schema")).profiles[profile]
n, host = found.cpu.logical_cpus_on_gpu_numa_node, Host(hosted=True)
several = found.kind == "serving" or len(gpus) > 1  # as `iproofs run --gpus` binds them
env = ServingEnvironment(gpus, host, n) if several else GpuEnvironment(gpus[0], host, n)
binding = env.binding
print(f"binding: GPUs {gpus}, {len(binding.prover)} prover CPUs on NUMA node "
      f"{binding.mems[0]}; no verifier CPUs: a GPU host verifies nothing (§6.4)")
EOF
  BOUND=$?
  log "binding check exit $BOUND (not 0: every iproofs run on this GPU refuses to start)"

  log "hosted self-test (STANDARD.md §5.2)"
  env -u HF_TOKEN "$IP" machine-record --hosted "${GPU_ARGS[@]}" --provider "$PROVIDER" --selftest \
    --results "$DEV" > "$OUT/selftest.json"
  SELFTEST=$?
  log "self-test exit $SELFTEST"
  if [ "$MODE" != probe ] && [ "$SELFTEST" -ne 0 ]; then
    log "the self-test failed: stopping before any weights; start the job again for another host"
    exit 5
  fi
fi

[ "$MODE" = probe ] && exit 0
if [ "$MODE" = upstream-toy ]; then  # upstream's toy on the bound GPUs: a trial, never a run record
  if [ "$BOUND" -ne 0 ]; then
    log "the binding check failed; stopping before the toy"
    exit 3
  fi
  SYSTEM=$1
  toy="$OUT/upstream-toy" gpus=${GPUS:-$GPU}
  count=$(( $(printf '%s' "$gpus" | tr -cd , | wc -c) + 1 ))
  mkdir -p "$toy"
  log "upstream-toy: systems/$SYSTEM/upstream-toy.sh on $count GPUs ($gpus), at most $(left) s (out/upstream-toy.log)"
  toy_start=$(date +%s)
  budgeted env -u HF_TOKEN CUDA_VISIBLE_DEVICES="$gpus" bash "systems/$SYSTEM/upstream-toy.sh" \
    "$toy" "$count" > "$OUT/upstream-toy.log" 2>&1
  rc=$?
  tail -n 20 "$OUT/upstream-toy.log"
  python3 - "$OUT/upstream-toy.json" "$SYSTEM" "$rc" "$(( $(date +%s) - toy_start ))" "$count" \
    "$OUT/upstream-toy.log" "$toy/steps.jsonl" <<'PYEOF'
import json
import os
import sys

path, system, rc, seconds, gpus, log, steps = sys.argv[1:]
lines = [line for line in open(log, errors="replace").read().splitlines() if line.strip()]
# each step's exit code, as the system's script records them (none if it stopped before one)
done = [json.loads(line) for line in open(steps)] if os.path.isfile(steps) else []
json.dump({"trial": "upstream-toy", "system": system, "exit_code": int(rc),
           "seconds": int(seconds), "gpus": int(gpus), "steps": done, "last_lines": lines[-5:]},
          open(path, "w"), indent=1)
PYEOF
  log "upstream-toy exit $rc (out/upstream-toy.json)"
  exit "$rc"
fi
if [ "$MODE" = controls ]; then
  # STANDARD.md §10.5: one part of the suite, against a copy of the stored run on this disk
  SEED=$(record_seed "$READ_FROM/controls-seed.json")
  # STANDARD.md §6.4: a GPU host runs P1's prove step only; verifier-cpu-hosted runs every id,
  # P1's verify of the kept trials included. Refused here, before the copy and the weights.
  if [ "$NGPU" -gt 0 ] && [ "$IDS" != P1 ]; then
    log "a GPU host proves P1's trials only (ID = P1); $IDS runs on a verifier host (§6.4)"
    exit 2
  fi
  if [ "$NGPU" -gt 0 ] && [ -e "$READ_FROM/controls-p1" ]; then
    log "$RUN_PATH already has controls-p1/: P1's trials are proved once"
    exit 2
  fi
  if [ "$NGPU" -gt 0 ] && [ -n "${IPROOFS_W_PRIME:-}" ]; then
    log "IPROOFS_W_PRIME feeds a verifier host's controls; P1's trials of a W' job are proved there"
    exit 2
  fi
  case ",$IDS," in
    *,P1,*)
      if [ "$NGPU" -eq 0 ] && [ ! -d "$P1_FROM" ]; then
        log "no controls-p1/ for $RUN_PATH at ${P1_FROM#"$IPROOFS_UPLOAD_DIR"/}: prove P1's trials first (hf-job.sh controls $CSYSTEM $RUN_PATH P1 on a GPU host, or a w-prime job)"
        exit 2
      fi ;;
  esac
  if [ "$NGPU" -gt 0 ] && [ "$BOUND" -ne 0 ]; then
    log "the binding check failed; stopping before the copy and the weights"
    exit 3
  fi
  copy_stored || exit 3
  # STANDARD.md §6.2, C3 and P1: the workload's perturbed commitment, kept beside the stored run in its
  # folder (<release>/<system>/_controls/) or in its W' job's (IPROOFS_W_PRIME), goes beside the
  # copy, where the controls read it; every part of a suite shares it (§10.5)
  if [ -d "$CONTROLS_FROM" ]; then
    cp -R "$CONTROLS_FROM" "$(dirname "$RUN")/_controls"
    log "perturbed commitment: ${CONTROLS_FROM#"$IPROOFS_UPLOAD_DIR"/}"
  fi
  if [ -n "${IPROOFS_W_PRIME:-}" ] && [ -d "$P1_FROM" ]; then  # the W' job's trials of this run
    cp -R "$P1_FROM" "$RUN/controls-p1"
    [ -d "$(dirname "$P1_FROM")/controls-raw" ] && cp -R "$(dirname "$P1_FROM")/controls-raw" "$RUN/controls-raw"
    log "P1's trials: ${P1_FROM#"$IPROOFS_UPLOAD_DIR"/}"
  fi
  extra=()
  if [ "$NGPU" -gt 0 ]; then  # the binding check passed (above)
    workload=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["workload"]["id"])' "$RUN/run.json")
    log "fetch-model $workload, at most $(left) s"
    if ! fetch_weights "$workload"; then
      log "fetch-model $workload failed or reached the deadline; stopping"
      exit 3
    fi
    extra=("${GPU_ARGS[@]}" --prove)
    case ",$IDS," in
      *,P1,*)  # P1 proves with W', which must be in this host's cache: the adapter's perturb
        # makes it again (prepare-perturbed into a scratch root, its record not used); P1 is
        # refused unless its digest is the stored perturbed commitment's model_digest
        level_id=$(python3 -c 'import json, sys; print((json.load(open(sys.argv[1])).get("level") or {}).get("id", ""))' "$RUN/manifest.json")
        log "W' for P1: prepare-perturbed $workload into a scratch results root, at most $(left) s"
        budgeted env -u HF_TOKEN "$IP" controls --prepare-perturbed "$workload" \
          --system "$CSYSTEM" --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" ${level_id:+--level "$level_id"} \
          --results "$WORK/w-prime" ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"} || log "prepare-perturbed failed; P1 is refused below"
        ;;
    esac
  fi
  log "controls $IDS, seed $SEED (from controls-seed.json), ${extra[*]:-no GPU}, at most $(left) s"
  seed_args=(--seed "$SEED")
  [ "$NGPU" -gt 0 ] && seed_args=()  # the prove step draws nothing
  # a progress line per control call that returns (control.call): what a rerun's timeout is
  # sized from if this job stops at its deadline (§10.5)
  budgeted env -u HF_TOKEN "$IP" controls "$RUN" --hosted ${extra[@]+"${extra[@]}"} \
    --provider "$PROVIDER" --only "$IDS" ${seed_args[@]+"${seed_args[@]}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
  rc=$?
  # 0 the part (or P1's trials) is written; 2 refused (P1's trials not proved yet, a GPU other
  # than the run's, a part that exists); 124 or 137 stopped at the deadline: nothing (§10.5).
  log "controls exit $rc"
  mkdir -p "$OUT/controls"
  if [ "$NGPU" -gt 0 ] && [ "$rc" -eq 0 ]; then  # P1's trials into the stored run, once
    cp -R "$RUN/controls-p1" "$OUT/controls/"
    if [ -e "$STORED/controls-p1" ]; then
      log "$RUN_PATH has controls-p1/ now; these trials are discarded"
      exit 2
    fi
    mkdir -p "$STORED/controls-raw"
    cp -R "$RUN/controls-raw/." "$STORED/controls-raw/" 2>/dev/null || true
    cp -R "$RUN/controls-p1" "$STORED/controls-p1"
    log "P1's trials written to $RUN_PATH/controls-p1/"
  else
    cp "$RUN"/controls-part-*.json "$OUT/controls/" 2>/dev/null || log "no part written"
  fi
  cp -R "$RUN/logs" "$OUT/controls/logs"
  exit "$rc"
fi
if [ "$MODE" = reverify ] && [ -n "$PROOF" ]; then
  # one proof (one job per proof, merged later with iproofs reverify --merge): the run without
  # its other proofs, then that one
  RUN="$WORK/stored/dev-results/${RUN_PATH#*/dev-results/}"
  mkdir -p "$RUN/io/proofs"
  log "copy $RUN_PATH without its other proofs, at most $(left) s"
  for item in "$READ_FROM"/* "$READ_FROM"/io/*; do
    case "$item" in "$READ_FROM/io"|"$READ_FROM/io/proofs") continue ;; esac
    rel=${item#"$READ_FROM"/}
    budgeted cp -R "$item" "$RUN/$rel" || { log "the copy failed"; exit 3; }
  done
  if [ ! -d "$READ_FROM/io/proofs/$PROOF" ]; then
    log "no proof $PROOF in $RUN_PATH"
    exit 2
  fi
  budgeted cp -R "$READ_FROM/io/proofs/$PROOF" "$RUN/io/proofs/" || { log "the copy failed"; exit 3; }
  chmod -R u+w "$RUN"
  log "copied $(du -sb "$RUN" | cut -f1) bytes"
  restore_exec "$RUN"
  log "reverify $RUN_PATH proof $PROOF on this host (no GPU), at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" reverify "$RUN" --hosted --provider "$PROVIDER" --only "$PROOF" \
    ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
  rc=$?
  log "reverify exit $rc"
  mkdir -p "$OUT/reverify-parts"
  cp -R "$RUN"/reverify-part-* "$OUT/reverify-parts/" 2>/dev/null || log "no part written"
  exit "$rc"
fi
if [ "$MODE" = reverify ]; then  # STANDARD.md §6.4, on a copy of the stored run on this disk
  copy_stored || exit 3
  log "reverify $RUN_PATH on this host (no GPU), at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" reverify "$RUN" --hosted --provider "$PROVIDER" \
    ${AGAIN[@]+"${AGAIN[@]}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
  rc=$?
  log "reverify exit $rc"
  if [ "$rc" -ne 0 ]; then  # what was done, for the next attempt's timeout
    mkdir -p "$OUT/reverify-partial"
    cp -R "$RUN/.reverify-staging/verifier" "$RUN/.reverify-staging/verify-trace" \
      "$OUT/reverify-partial/" 2>/dev/null || log "nothing verified"
    exit "$rc"
  fi
  made=reverify
  if [ ${#AGAIN[@]} -gt 0 ]; then  # the later re-verify the harness wrote: the highest k
    made=$(cd "$RUN" && ls -d reverify-[0-9]* | sort -t- -k2 -n | tail -1)
  fi
  if [ -e "$STORED/$made" ]; then
    log "$RUN_PATH has $made/ now; this one is discarded"
    exit 2
  fi
  mkdir -p "$OUT/$made" && cp -R "$RUN/$made/." "$OUT/$made/"
  cp -R "$RUN/logs" "$OUT/$made/logs"
  cp -R "$RUN/$made" "$STORED/$made"
  log "$made/ written to $RUN_PATH ($(ls "$STORED/$made/verify-trace" | wc -l) traces)"
  exit 0
fi
if [ "$MODE" = fidelity ]; then  # STANDARD.md §7.1: hf-job.sh fidelity RUNG, in the ref-fidelity image
  if [ $# -ne 1 ] || [ "$BOUND" -ne 0 ]; then
    log "usage: hf-job.sh fidelity RUNG (on a fidelity-* or serving-* profile; binding check must pass)"
    exit 2
  fi
  RUNG=$1
  RELEASE=v1.0
  tree_args=()
  case "${IPROOFS_TOP_TOKEN_TREE:-}" in
    '') ;;
    preview)  # STANDARD.md §7.4: the rows are the sessions preview/build.py places in its copy
      log "preview/build.py: the copy whose rows the top-token run scores, at most $(left) s"
      if ! budgeted "$PY" preview/build.py "$WORK/preview" --data "$WORK/preview/site-data" \
          > "$OUT/preview-build.log" 2>&1; then
        log "preview/build.py failed (out/preview-build.log); stopping before any weights"
        exit 3
      fi
      tree_args=(--tree "$WORK/preview/tree") ;;
    *) log "IPROOFS_TOP_TOKEN_TREE is preview or unset, not '$IPROOFS_TOP_TOKEN_TREE'"; exit 2 ;;
  esac
  case "${IPROOFS_CALL_LIMIT_S:-}" in
    ''|*[!0-9]*|0) log "IPROOFS_CALL_LIMIT_S is not a positive number of seconds: launch sets it from the rung job's call_limit_s"; exit 2 ;;
  esac
  CALL_LIMIT_H=$(awk -v s="$IPROOFS_CALL_LIMIT_S" 'BEGIN { printf "%.6f", s / 3600 }')
  if [ -n "${IPROOFS_TOP_TOKEN:-}" ]; then  # STANDARD.md §10: checked before any weights
    for rate in "${IPROOFS_RATE_LOAD_S:-}" "${IPROOFS_RATE_UNIT_S:-}"; do
      case "$rate" in
        ''|*[!0-9.]*|*.*.*|.) log "IPROOFS_RATE_LOAD_S and IPROOFS_RATE_UNIT_S are not both numbers of seconds: launch sets them from the rung job's rate_check (STANDARD.md §10)"; exit 2 ;;
      esac
    done
  fi
  log "level prompts $RUNG (needs levels/L1-beacon.json at this commit)"
  "$IP" level prompts "$RUNG" --out "$WORK/prompts" || { log "level prompts failed"; exit 3; }
  if [ "${IPROOFS_FIDELITY_PART:-}" = controls ]; then
    # STANDARD.md §7.1: the quantized controls only, built in llama.cpp from a 16-bit GGUF named by
    # IPROOFS_FIDELITY_GGUF=REPO@REVISION:PATTERN; its files are hashed into the part's record
    spec=${IPROOFS_FIDELITY_GGUF:?IPROOFS_FIDELITY_GGUF=REPO@REVISION:PATTERN}
    src=${spec%%:*}; pattern=${spec#*:}; repo=${src%@*}; rev=${src#*@}
    log "download the 16-bit GGUF: $repo at $rev ($pattern), at most $(left) s"
    budgeted env -u HF_TOKEN \
      uv tool run --quiet --from "huggingface_hub==$HFCLI_VERSION" hf download "$repo" --revision "$rev" \
      --include "$pattern" --local-dir "$WORK/reference-gguf" >/dev/null || { log "download of $repo failed"; exit 3; }
    SLOTS=${IPROOFS_FIDELITY_SLOTS:-1}
    log "fidelity run $RUNG --part controls on GPUs ${GPUS:-$GPU}, $SLOTS slots, at most $(left) s"
    budgeted env -u HF_TOKEN "$IP" fidelity run --level L1 --rung "$RUNG" --timeout-h "$CALL_LIMIT_H" \
      --release "$RELEASE" --prompts-dir "$WORK/prompts" --gpus "${GPUS:-$GPU}" --slots "$SLOTS" --hosted \
      --results "$DEV" --work "$WORK/fidelity-io" --part controls \
      --reference-gguf-dir "$WORK/reference-gguf" --gguf-source "$src"
    rc=$?
    log "fidelity run exit $rc"
    exit "$rc"
  fi
  # the rung's reference and other model, at the revisions levels/L1.yaml pins; their files are
  # hashed into fidelity-run.json by the run (STANDARD.md §7.1)
  fetch_args=()
  while IFS=$'\t' read -r what repo rev; do
    [ -n "$repo" ] || continue
    if [ "$rev" = None ]; then log "$what of $RUNG has no pinned revision in levels/L1.yaml"; exit 3; fi
    log "download $what: $repo at $rev, at most $(left) s"
    # timeout runs a program, not the hfcli function: the same command, spelled out
    budgeted env -u HF_TOKEN \
      uv tool run --quiet --from "huggingface_hub==$HFCLI_VERSION" hf download "$repo" --revision "$rev" \
      --local-dir "$WORK/$what" >/dev/null || { log "download of $repo failed"; exit 3; }
    fetch_args+=("--$what-dir" "$WORK/$what")
  done < <("$PY" -c 'import sys
from pathlib import Path
from iproofs.level import load_level
level = load_level(Path.cwd())
rung = next(r for r in level.rungs if r.id == sys.argv[1])
src = getattr(rung.reference, "source", None)
if src is not None:
    print("reference", src.repo, src.revision, sep="\t")
for c in rung.controls:
    if c.recipe == "other_model" and len(sys.argv) < 3:
        print("other-model", c.source.repo, c.source.revision, sep="\t")' "$RUNG" \
    ${IPROOFS_FIDELITY_NO_OTHER:+skip} ${IPROOFS_TOP_TOKEN:+skip})
  if [ "${#fetch_args[@]}" -eq 0 ] || [ "${fetch_args[0]}" != --reference-dir ]; then
    # the reference is the rung's serving record (STANDARD.md §7.1)
    record=$("$PY" -c 'import sys
from pathlib import Path
from iproofs.level import load_level
print(next(r for r in load_level(Path.cwd()).rungs if r.id == sys.argv[1]).serving)' "$RUNG")
    log "fetch-model --serving $record, at most $(left) s"
    budgeted "$IP" fetch-model --serving "$record" || { log "fetch failed"; exit 3; }
  fi
  SLOTS=${IPROOFS_FIDELITY_SLOTS:-1}
  ENGINE=${IPROOFS_FIDELITY_ENGINE:-llama.cpp}
  if [ -n "${IPROOFS_TOP_TOKEN:-}" ]; then
    # STANDARD.md §7.4: the reference's top token on the stored replies of the rung's sets
    gpu_args=()
    [ "$ENGINE" = llama.cpp-cpu ] || gpu_args=(--gpus "${GPUS:-$GPU}")
    log "top-token run $RUNG in $ENGINE${IPROOFS_TOP_TOKEN_SETS:+ on $IPROOFS_TOP_TOKEN_SETS}${IPROOFS_TOP_TOKEN_LIMIT:+, $IPROOFS_TOP_TOKEN_LIMIT keys}, $SLOTS slots, rate check load $IPROOFS_RATE_LOAD_S s + $IPROOFS_RATE_UNIT_S s a reply, at most $(left) s"
    budgeted env -u HF_TOKEN "$IP" top-token run --level L1 --rung "$RUNG" --timeout-h "$CALL_LIMIT_H" \
      --release "$RELEASE" --prompts-dir "$WORK/prompts" --engine "$ENGINE" --slots "$SLOTS" --hosted \
      --results "$DEV" --work "$WORK/top-token-io" ${gpu_args[@]+"${gpu_args[@]}"} \
      ${fetch_args[@]+"${fetch_args[@]}"} ${tree_args[@]+"${tree_args[@]}"} \
      ${IPROOFS_TOP_TOKEN_SETS:+--sets "$IPROOFS_TOP_TOKEN_SETS"} \
      ${IPROOFS_TOP_TOKEN_LIMIT:+--limit "$IPROOFS_TOP_TOKEN_LIMIT"} \
      --rate-load-s "$IPROOFS_RATE_LOAD_S" --rate-unit-s "$IPROOFS_RATE_UNIT_S"
    rc=$?
    log "top-token run exit $rc"
    exit "$rc"
  fi
  log "fidelity run $RUNG in $ENGINE on GPUs ${GPUS:-$GPU}, $SLOTS slots, at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" fidelity run --level L1 --rung "$RUNG" --timeout-h "$CALL_LIMIT_H" \
    --release "$RELEASE" --prompts-dir "$WORK/prompts" --gpus "${GPUS:-$GPU}" --slots "$SLOTS" --hosted \
    --engine "$ENGINE" --results "$DEV" --work "$WORK/fidelity-io" ${fetch_args[@]+"${fetch_args[@]}"}
  rc=$?
  log "fidelity run exit $rc"
  exit "$rc"
fi
if { [ "$MODE" != run ] && [ "$MODE" != setup ] && [ "$MODE" != campaign ] && [ "$MODE" != w-prime ]; } \
  || [ $# -lt 2 ]; then
  log "usage: hf-job.sh probe | hf-job.sh run SYSTEM WORKLOAD:REPETITIONS[:controls][:keep-io|:keep-proofs][:high][:from=DIR][:level=L1][:session=K][:ladder][:perturbed][:setup=PATH]..."
  log "       hf-job.sh setup SYSTEM WORKLOAD[:level=ID]"
  log "       hf-job.sh campaign SYSTEM WORKLOAD[:level=ID][:sessions=K,K...][:probe[:prompt=I]][:perturbed]"
  log "       hf-job.sh w-prime SYSTEM WORKLOAD:level=ID:campaign=JOB_ID | hf-job.sh lean-build SYSTEM | hf-job.sh upstream-toy SYSTEM"
  log "       hf-job.sh seed|merge SYSTEM RUN_PATH | hf-job.sh controls SYSTEM RUN_PATH ID[,ID...]"
  exit 2
fi
if [ "$BOUND" -ne 0 ]; then
  log "the binding check failed; stopping before any weights are fetched"
  exit 3
fi
SYSTEM=$1
shift
# the system's own host requirements (probe.json failed_<system>, e.g. FlashProve 2's ECC, swap,
# MemTotal and read-only host registration): a host that fails one would fail the prover later,
# so the job stops here, its probe uploaded, before the weights and any setup
own=$(python3 -c 'import json, sys
print(" ".join(json.load(open(sys.argv[1])).get("failed_" + sys.argv[2]) or []))' \
  "$OUT/probe.json" "$SYSTEM" 2> /dev/null || true)  # no probe.json: the job goes on, as above
if [ -n "$own" ]; then
  log "the host fails $SYSTEM's own requirements ($own; probe.json); stopping before any weights are fetched"
  exit 3
fi
case "$PROFILE" in
  serving-*)  # STANDARD.md §4.6, /dev/shm before any weights: a tensor-parallel engine's workers share
    # /dev/shm (vLLM's message queues), and a small one fails only after the fetch
    need=$("$PY" -c 'import sys
from pathlib import Path
from iproofs.model import load_reference
from iproofs.schema import SchemaRegistry
root = Path.cwd()
p = load_reference(sys.argv[2], root, SchemaRegistry.from_tree(root / "schema")).profiles[sys.argv[1]]
print(int((getattr(p, "shm_gib_min", None) or 0) * 2**30) if p.gpu.count > 1 else 0)' \
      "$PROFILE" "$RELEASE" 2>/dev/null || echo unknown)
    have=$(df -B1 --output=size /dev/shm 2>/dev/null | tail -1 | tr -d ' ')
    log "shm check: /dev/shm ${have:-unread} bytes, the profile needs ${need}"
    if [ "$need" = unknown ] || { [ "$need" -gt 0 ] && [ "${have:-0}" -lt "$need" ]; }; then
      log "/dev/shm below the serving profile's shm_gib_min, or unread; stopping before any weights"
      exit 3
    fi
    ;;
esac
image_args=()
if [ -n "${IPROOFS_DEV_IMAGE:-}" ]; then
  log "development install of $SYSTEM into $IPROOFS_DEV_IMAGE, from this checkout"
  if [ ! -f "systems/$SYSTEM/dev_install.py" ] \
    || ! python3 "systems/$SYSTEM/dev_install.py" "$IPROOFS_DEV_IMAGE" "${GPUS:-$GPU}"; then
    log "the development install or its engine check failed (or $SYSTEM has none); stopping before any weights"
    exit 3
  fi
  image_args=(--image "$IPROOFS_DEV_IMAGE" --keep-io)
elif [ -n "${IPROOFS_IMAGE:-}" ]; then
  log "runs name the image this job was started from, $IPROOFS_IMAGE, not system.yaml's pin"
  if [ "${IPROOFS_ADAPTER_COMMIT:-}" != "$IPROOFS_COMMIT" ]; then
    log "the image's adapter commit ${IPROOFS_ADAPTER_COMMIT:-unset} is not IPROOFS_COMMIT; stopping before any weights"
    exit 3
  fi
  image_args=(--image "$IPROOFS_IMAGE")
fi
case " $* " in
  *level=*)  # a level's prompts are drawn from the corpus: have it, checked, before any weights
    if [ "$MODE" != setup ] && [ "$MODE" != w-prime ] && ! "$PY" -c 'from pathlib import Path
from iproofs.workloads import fetch_corpus
print("corpus:", len(fetch_corpus(Path.cwd())), "texts in the cache, each with its sha256")'; then
      log "the prompt corpus is not in the cache and could not be fetched; stopping before any weights"
      exit 3
    fi
    ;;
esac
if [ "$MODE" = campaign ]; then  # STANDARD.md §10.5: one job, one host, the state in place
  workload=$CAMPAIGN_WORKLOAD
  level_args=()
  [ -n "$CAMPAIGN_LEVEL" ] && level_args=(--level "$CAMPAIGN_LEVEL")
  common=(--system "$SYSTEM" --workload "$workload" --profile "$PROFILE" --hosted "${GPU_ARGS[@]}"
          --provider "$PROVIDER" --allow-nonconforming --results "$DEV" ${level_args[@]+"${level_args[@]}"}
          --in-place "$INPLACE" ${image_args[@]+"${image_args[@]:0:2}"}
          ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"})
  # §10.5: where W' finds its session, written before the fetch so that it replaces an earlier
  # launch's pointer of this label as early as it can
  if [ -n "$CAMPAIGN_LEVEL" ] && [ "$CAMPAIGN_PROBE" = 0 ]; then
    if handoff_pointer; then
      log "hand-off: $POINTERS/${IPROOFS_LABEL:-$MODE}.json names $UPLOAD_FOLDER at $IPROOFS_COMMIT"
    else
      log "hand-off: the pointer FAILED; a W' job of this campaign finds no session"
    fi
  fi
  log "fetch-model $workload, at most $(left) s"
  if ! fetch_weights "$workload"; then
    log "fetch-model $workload failed or reached the deadline; stopping"
    exit 3
  fi
  rm -rf "$INPLACE"
  mkdir -p "$INPLACE" && chmod 0755 "$INPLACE"
  rm -f "$WORK/proof-uploader.stop"
  proof_uploader &
  UPLOADER=$!
  log "campaign: each released proof goes up to $UPLOAD_FOLDER as it is seen"
  stop_uploader() { touch "$WORK/proof-uploader.stop"; wait "$UPLOADER" 2>/dev/null || true; }
  log "campaign: setup in place ($INPLACE/setup), at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" run "${common[@]}" --make-setup
  rc=$?
  log "setup $SYSTEM $workload exit $rc"
  setup_dir=""
  for made in "$DEV/$RELEASE/$SYSTEM"/_setups/*/setup.json; do
    [ -f "$made" ] && setup_dir=$(dirname "$made")
  done
  sync_records setup
  if [ "$rc" -ne 0 ] || [ -z "$setup_dir" ]; then
    log "the setup failed: no session can use it; stopping"
    stop_uploader
    exit 4
  fi
  failed=0
  first=""
  IFS=, read -r -a slots <<< "$SESSIONS"
  for k in "${slots[@]}"; do
    session_args=(--repetitions 1)  # outside a level: one run of the workload
    [ -n "$CAMPAIGN_LEVEL" ] && session_args=(--session "$k")
    [ "$CAMPAIGN_PROBE" = 1 ] && session_args+=(--probe)
    [ -n "$PROBE_PROMPT" ] && session_args+=(--probe-prompt "$PROBE_PROMPT")
    before=$(ls -d "$DEV/$RELEASE/$SYSTEM"/*/ 2>/dev/null || true)
    log "campaign: session $k on the setup's state, at most $(left) s"
    budgeted env -u HF_TOKEN "$IP" run "${common[@]}" "${session_args[@]}" --setup "$setup_dir" \
      --keep-io
    rc=$?
    log "session $k exit $rc"
    [ "$rc" -eq 0 ] || failed=1
    sync_records "session $k"
    for made in "$DEV/$RELEASE/$SYSTEM"/*/; do
      case "$before" in *"$made"*) continue ;; esac
      status=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["status"])' \
        "$made/run.json" 2>/dev/null)
      log "session $k: ${made#"$DEV"/} ${status:-not written}"
      [ "$status" = completed ] || continue
      [ -z "$first" ] && first=${made%/}
      # §10.5: a W' job and the verify jobs take it as soon as it is in the bucket, checked
      # a hand-off that fails fails no session: its W' job waits for a later one
      if [ -n "$CAMPAIGN_LEVEL" ] && [ "$CAMPAIGN_PROBE" = 0 ]; then handoff_session "$made" || true; fi
    done
    if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then break; fi  # the deadline: nothing more starts
  done
  if [ "$CAMPAIGN_PERTURBED" = 1 ] && [ "$(left)" -gt 600 ]; then  # §6.2: C3 and P1, in place
    log "campaign: W' set up in place ($INPLACE/perturbed), at most $(left) s"
    if ! budgeted env -u HF_TOKEN "$IP" controls --prepare-perturbed "$workload" --system "$SYSTEM" \
      --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" --level "$CAMPAIGN_LEVEL" --results "$DEV" \
      --in-place "$INPLACE" ${image_args[@]+"${image_args[@]:0:2}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}; then
      log "prepare-perturbed failed: the sessions record C3 and P1 not_applicable"
      failed=1
    elif [ -z "$first" ]; then
      log "no session completed: P1 has no run to prove against"
      failed=1
    else
      log "controls ${first#"$DEV"/} --only P1 --prove on W''s state, at most $(left) s"
      if ! budgeted env -u HF_TOKEN "$IP" controls "$first" --only P1 --prove --hosted \
        "${GPU_ARGS[@]}" --provider "$PROVIDER" --in-place "$INPLACE" ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}; then
        log "P1's prove step failed: W''s state is gone with this job, so P1 needs another campaign"
        failed=1
      fi
    fi
    sync_records perturbed
  elif [ "$CAMPAIGN_PERTURBED" = 1 ]; then
    log "$(left) s left before the reserve: W' and P1 not started"
    failed=1
  fi
  stop_uploader
  keep_proofs_only
  drop_in_place
  exit "$failed"
fi
if [ "$MODE" = w-prime ]; then  # STANDARD.md §10.5: W''s site on its own machine of the profile
  workload=$CAMPAIGN_WORKLOAD
  log "fetch-model $workload (W, which perturb changes), at most $(left) s"
  if ! fetch_weights "$workload"; then
    log "fetch-model $workload failed or reached the deadline; stopping"
    exit 3
  fi
  rm -rf "$INPLACE"
  mkdir -p "$INPLACE" && chmod 0755 "$INPLACE"
  log "w-prime: W' set up in place ($INPLACE/perturbed), at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" controls --prepare-perturbed "$workload" --system "$SYSTEM" \
    --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" --level "$CAMPAIGN_LEVEL" --results "$DEV" \
    --in-place "$INPLACE" ${image_args[@]+"${image_args[@]:0:2}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
  rc=$?
  log "prepare-perturbed exit $rc"
  sync_records "W''s setup"  # C3 needs no more of this job: its commitment goes up now
  if [ "$rc" -ne 0 ]; then
    log "W' was not set up: the campaign's sessions record C3 and P1 from no W' job"
    drop_in_place
    exit 4
  fi
  if ! handoff_take "$SYSTEM-$FROM_JOB"; then
    drop_in_place
    exit 4
  fi
  # P1 reads W''s perturbed commitment beside the copy, where this job wrote it
  ln -s "$DEV/$RELEASE/$SYSTEM/_controls" "$(dirname "$TAKEN")/_controls"
  log "controls ${TAKEN#"$WORK"/} --only P1 --prove on W''s state, at most $(left) s"
  budgeted env -u HF_TOKEN "$IP" controls "$TAKEN" --only P1 --prove --hosted "${GPU_ARGS[@]}" \
    --provider "$PROVIDER" --in-place "$INPLACE" ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
  rc=$?
  log "P1's prove step exit $rc"
  # the trials, as the copy's layout: <release>/<system>/<run id>/controls-p1 in this folder,
  # where a controls job finds them (IPROOFS_W_PRIME); unfinished trials kept as evidence
  kept="$DEV/$RELEASE/$SYSTEM/$(basename "$TAKEN")"
  mkdir -p "$kept" "$OUT/w-prime"
  for part in controls-p1 controls-raw; do
    [ -d "$TAKEN/$part" ] && cp -R "$TAKEN/$part" "$kept/$part"
  done
  [ -d "$TAKEN/.controls-p1-staging" ] && cp -R "$TAKEN/.controls-p1-staging" "$kept/controls-p1-unfinished"
  cp "$TAKEN/logs/harness.jsonl" "$OUT/w-prime/harness.jsonl" 2>/dev/null || true
  drop_in_place
  rm -rf "$WORK/handoff-copy"
  [ "$rc" -eq 0 ] || exit 4
  log "w-prime: P1's trials of $(basename "$TAKEN") in $UPLOAD_FOLDER/dev-results/$RELEASE/$SYSTEM/"
  exit 0
fi
failed=0
FETCHED=" "   # serving records fetched and checked by an earlier step of this job
for step in "$@"; do
  if [ "$MODE" = setup ]; then  # WORKLOAD[:level=ID]: no repetitions, checked above
    IFS=: read -r workload opts <<< "$step"
    reps=1
  else
    IFS=: read -r workload reps opts <<< "$step"
  fi
  extra=()
  level_step=0
  p1_step=0
  setup_from=""
  IFS=: read -r -a flags <<< "${opts:-}"
  for flag in ${flags[@]+"${flags[@]}"}; do
    case "$flag" in
      controls) p1_step=1 ;;  # P1's prove trials after the run (STANDARD.md §6.2, §6.4)
      keep-io|keep-proofs) extra+=(--keep-io) ;;  # keep-proofs: pruned after the run
      high) extra+=(--load high) ;;
      from=*) extra+=(--prompts-from "${IPROOFS_UPLOAD_DIR:-/upload}/${flag#from=}") ;;
      level=*) extra+=(--level "${flag#level=}"); level_step=1; RELEASE=v1.0 ;;
      session=*) extra+=(--session "${flag#session=}") ;;
      probe) extra+=(--probe) ;;  # STANDARD.md §10.4: the slot's first batch only
      ladder) extra+=(--load ladder) ;;
      perturbed) ;;  # handled below: the Model check's W' is committed before the run
      setup=*) setup_from=${flag#setup=}; setup_from=${setup_from%/} ;;  # checked above
      *) log "unknown step field $flag in $step"; exit 2 ;;
    esac
  done
  remaining=$(left)
  if [ "$remaining" -le 600 ]; then
    log "$remaining s left before the reserve; $workload not started"
    failed=1
    break
  fi
  if [ -n "$setup_from" ]; then  # the stored setup onto this disk, before the weights
    # keyed by the whole bucket path: two jobs' setups can share a setup id (n counts per job)
    local_setup="$WORK/setups/${setup_from//\//__}"
    if [ ! -f "$local_setup/setup.json" ]; then
      mkdir -p "$WORK/setups"
      log "copy setup $setup_from from the bucket ($(du -sh "$IPROOFS_UPLOAD_DIR/$setup_from" | cut -f1)), at most $(left) s"
      copy_start=$(date +%s)
      if ! budgeted cp -R "$IPROOFS_UPLOAD_DIR/$setup_from" "$local_setup.part" \
        || ! mv "$local_setup.part" "$local_setup"; then
        log "the copy of setup $setup_from failed or reached the deadline; next step"
        rm -rf "$local_setup.part"
        failed=1
        continue
      fi
      log "copied setup $(du -sb "$local_setup" | cut -f1) bytes in $(( $(date +%s) - copy_start )) s (the run checks state.tar's digest)"
    fi
    extra+=(--setup "$local_setup")
  fi
  # production serving runs the publisher's release its serving record pins (STANDARD.md §4.5);
  # HF_TOKEN reaches that fetch only, for files the record takes from the publisher (Q7)
  record=$("$PY" -c 'import sys
from pathlib import Path
from iproofs.schema import SchemaRegistry
from iproofs.serving import record_for
from iproofs.workloads import reference_role
root = Path.cwd()
if reference_role(root, sys.argv[1]) == "serve":
    found = record_for(root, SchemaRegistry.from_tree(root / "schema"), sys.argv[2])
    print(found.id if found else "")' "$SYSTEM" "$workload" 2>/dev/null)
  if [ -n "$record" ] && [ -n "${IPROOFS_DEV_IMAGE:-}" ] && [ "${FETCHED#* "$record" }" = "$FETCHED" ]; then
    # the engine's tokenizer and processor load from the record's files without the weights,
    # as the adapter is dropped: a file the engine cannot read stops the job before the fetch
    small="$WORK/no-weights/$record"
    log "tokenizer check of $record, before its weights"
    if ! timeout --kill-after=60 600 "$IP" fetch-model --serving "$record" --no-weights "$small" \
      || ! python3 "systems/$SYSTEM/dev_install.py" --tokenizer-check "$small"; then
      log "the tokenizer check of $record failed; next step, no weights fetched"
      failed=1
      continue
    fi
  fi
  if [ -n "$record" ] && [ "${FETCHED#* "$record" }" != "$FETCHED" ]; then
    # fetched and checked (§3.1) by an earlier step of this job; the run rehashes it at its
    # start (§11.1), so a second check here would read every byte once more
    log "fetch-model $record: done by an earlier step; the run rehashes it"
  else
    fetch=(fetch_weights "$workload")
    [ -n "$record" ] && fetch=(budgeted "$IP" fetch-model --serving "$record")
    log "fetch-model ${record:-$workload}, at most $(left) s"
    if ! "${fetch[@]}"; then
      log "fetch-model $workload failed or reached the deadline; next step"
      failed=1
      continue
    fi
    [ -n "$record" ] && FETCHED="$FETCHED$record "
  fi
  remaining=$(left)
  if [ "$remaining" -le 600 ]; then
    log "$remaining s left before the reserve; $workload not started"
    failed=1
    break
  fi
  if has_opt "${opts:-}" perturbed; then  # STANDARD.md §6.2: commit W' on this host, for C3 and P1
    level_id=L1
    for flag in ${flags[@]+"${flags[@]}"}; do case "$flag" in level=*) level_id=${flag#level=} ;; esac; done
    log "prepare-perturbed $SYSTEM $workload (level $level_id), at most $(left) s"
    if ! budgeted env -u HF_TOKEN "$IP" controls --prepare-perturbed "$workload" \
      --system "$SYSTEM" --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" --level "$level_id" \
      --results "$DEV" ${image_args[@]+"${image_args[@]:0:2}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}; then
      log "prepare-perturbed failed; the run goes on and records C3 and P1 not_applicable"
    fi
    remaining=$(left)  # the commitment of W' took its time out of the run's
    if [ "$remaining" -le 600 ]; then
      log "$remaining s left before the reserve after prepare-perturbed; $workload not started"
      failed=1
      break
    fi
  fi
  reps_args=(--repetitions "${reps:-1}")
  if [ "$MODE" = setup ]; then  # one setup run: no prompt, no proof (iproofs run --make-setup)
    log "setup $SYSTEM $workload ${extra[*]:-} ${image_args[*]:-}, at most $remaining s (no --keep-io)"
    env -u HF_TOKEN timeout --kill-after=60 "$remaining" "$IP" run --system "$SYSTEM" \
      --workload "$workload" --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" --provider "$PROVIDER" \
      --allow-nonconforming --results "$DEV" --make-setup ${extra[@]+"${extra[@]}"} \
      ${image_args[@]+"${image_args[@]:0:2}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}
    rc=$?
    # 0 the setup is written; 4 it was recorded as failed (setup.json, no archive); 124 or 137
    # stopped at the deadline: its staging directory goes up without its state (prune)
    log "setup $SYSTEM $workload exit $rc"
    for made in "$DEV"/*/"$SYSTEM"/_setups/*/setup.json; do
      [ -f "$made" ] && log "setup: $(dirname "${made#"$DEV"/}") ($(du -sh "$(dirname "$made")" | cut -f1))"
    done
    [ "$rc" -eq 0 ] || failed=1
    continue
  fi
  if [ "$level_step" -eq 1 ]; then  # one run is one session of the level (STANDARD.md §5.1)
    [ "${reps:-1}" = 1 ] || { log "a level step runs one session: REPETITIONS must be 1 in $step"; exit 2; }
    reps_args=()
  fi
  UPLOADER=""
  if { has_opt "${opts:-}" keep-io || has_opt "${opts:-}" keep-proofs; } \
    && [ -n "${HF_TOKEN:-}" ] && [ -n "${IPROOFS_UPLOAD_BUCKET:-}" ]; then
    rm -f "$WORK/proof-uploader.stop"
    proof_uploader &
    UPLOADER=$!
    log "keep-io: each released proof goes up to $UPLOAD_FOLDER as it is seen"
  fi
  before=$(ls -d "$DEV/$RELEASE/$SYSTEM"/*/ 2>/dev/null || true)  # the runs of earlier steps
  log "run $SYSTEM $workload x${reps:-1} ${extra[*]:-} ${image_args[*]:-}, at most $remaining s"
  env -u HF_TOKEN timeout --kill-after=60 "$remaining" "$IP" run --system "$SYSTEM" \
    --workload "$workload" --profile "$PROFILE" --hosted "${GPU_ARGS[@]}" --provider "$PROVIDER" \
    ${reps_args[@]+"${reps_args[@]}"} --allow-nonconforming --results "$DEV" \
    ${extra[@]+"${extra[@]}"} ${image_args[@]+"${image_args[@]}"} ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}  # empty arrays under bash 3.2 too
  rc=$?
  # 0 all repetitions completed; 4 a repetition was recorded as failed; 124 or 137 stopped at
  # the job's deadline: its staging directory is uploaded without io/, the scratch directories
  # and the commitment store (prune); other: a harness error.
  log "run $SYSTEM $workload exit $rc"
  if [ -n "$UPLOADER" ]; then  # one last pass over the released proofs, then the final upload
    touch "$WORK/proof-uploader.stop"
    wait "$UPLOADER" 2>/dev/null || true
  fi
  if [ "$p1_step" -eq 1 ]; then  # STANDARD.md §6.2: P1's trials on the session's hardware, from
    # its kept state (before keep-proofs prunes it), with no verify (§6.4); once per configuration
    for made in "$DEV/$RELEASE/$SYSTEM"/*/; do
      case "$before" in *"$made"*) continue ;; esac
      status=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["status"])' \
        "$made/run.json" 2>/dev/null)
      [ "$status" = completed ] || continue
      log "controls ${made#"$DEV"/} --only P1 --prove on ${GPU_ARGS[*]}, at most $(left) s"
      if ! budgeted env -u HF_TOKEN "$IP" controls "$made" --only P1 --prove --hosted "${GPU_ARGS[@]}" \
        --provider "$PROVIDER" ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"}; then
        log "P1's prove step failed: hf-job.sh controls $SYSTEM RUN_PATH P1 on a GPU host runs it again"
        failed=1
      fi
      break
    done
  fi
  has_opt "${opts:-}" keep-proofs && keep_proofs_only
  if has_opt "${opts:-}" keep-io || has_opt "${opts:-}" keep-proofs; then  # what the upload copies
    for kept in "$DEV/$RELEASE/$SYSTEM"/*/io "$DEV/$RELEASE/$SYSTEM"/*/commitment; do
      [ -d "$kept" ] && log "keep-io: $(du -sh "$kept" | cut -f1) $(basename "$(dirname "$kept")")/$(basename "$kept")"
    done
  fi
  [ "$rc" -eq 0 ] || failed=1
done
exit "$failed"
