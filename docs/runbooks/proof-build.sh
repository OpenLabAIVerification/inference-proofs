#!/usr/bin/env bash
# One proof build of a publisher's machine-checked theorem (STANDARD.md §8.5), on a host of
# Hugging Face Jobs (docs/runbooks/proof-build.md), with one of the publisher's own commands at
# the pin, unpatched. FlashProve 0.16.0's sound_of_verify_at (pin 9e2bdd8): MODE=targeted (the
# default), `lake build Johnson.Goal.Skeleton.SoundOfVerifyAt` and its axioms line (lean/THEOREM.md
# L445-L457); MODE=check, the publisher's full check, `python3 -B scripts/check.py` (lean/CHECKING.md
# "The commands" step 5: a build from nothing, the kernel replay and the audit), with elan as the
# publisher tested it. FlashProve 0.20.0's FV.verify_sound (pin c0b9013, proved/FV/Top.lean L66):
# MODE=proved, the publisher's check of proved/ without Charon and Aeneas, `bash proved/check.sh
# proofs` (proved/README.md "Check", proved/check.sh L6: its text, the builds' MIR, a build of the
# proofs from nothing, the axioms walk, the kernel replay, the tests and the builds' sums; FV/Gen,
# the translation, is taken as it is and its sum held to proved/pins), after the publisher's own
# fetches (`lake exe cache get` in lean/, `sh proved/build.sh fetch`, `bash proved/check.sh
# fetch`); then Lean's own `#print axioms FV.verify_sound` on the compiled files, from a file of
# ours outside the tree. The job writes what ran and what it printed into OUT, as it goes;
# `iproofs proof-build record` turns OUT into results/<release>/proof-build/<system>/proof-build.json.
# Nothing here decides a state.
#
# Environment: OUT (a folder in the mounted bucket), IMAGE (the digest the job was started from),
# MODE, BUILD_TIMEOUT_S (the build's own limit, below the job's --timeout, default 25200 = 7 h),
# and for MODE=check LEAN_NUM_THREADS and WIDE_JOBS (check.py's own knobs, CHECKING.md).
set -uo pipefail
REPO=anthropics/FlashProve
MODE=${MODE:-targeted}
PACKAGES="git curl ca-certificates python3 zstd"
if [ "$MODE" = proved ]; then
  PIN=c0b901329435f3060a9b98720529ef1d5575ae69
  THEOREM=FV.verify_sound
  # Lean 4.33.1, which every lean-toolchain pins at the pin; the release archive and its sha256
  # as GitHub's release page lists them (leanprover/lean4, tag v4.33.1, asset digest).
  LEAN_V=4.33.1
  LEAN_SHA256=890afd185370f85666025b883914ab4f4b339136f8c96167b69cfb62aecaf235
  # what the publisher's fetches and check.sh call besides: rustup (both compilers, by their
  # dated names in rust-toolchain.toml and proved/pins) and patch (check.sh fetch, L22)
  PACKAGES="$PACKAGES patch rustup xz-utils"
else
  PIN=9e2bdd8ff5bf9c62f18263d7dac189b0400b260c
  TARGET=Johnson.Goal.Skeleton.SoundOfVerifyAt
  # Lean 4.29.1, which lean/lean-toolchain pins at the pin; the release archive and its sha256 as
  # GitHub's release page lists them (leanprover/lean4, tag v4.29.1, asset digest).
  LEAN_V=4.29.1
  LEAN_SHA256=bf062d29556d655685fb287563c249ad6a8fde34352c18b5e32568a595c1aec1
fi
LEAN_URL=https://github.com/leanprover/lean4/releases/download/v$LEAN_V/lean-$LEAN_V-linux.tar.zst
# elan 4.2.4, the version the publisher names (lean/scripts/check.py L598), by its release digest;
# it is given the archive above as leanprover/lean4:v4.29.1, so it downloads no Lean of its own.
ELAN_URL=https://github.com/leanprover/elan/releases/download/v4.2.4/elan-x86_64-unknown-linux-gnu.tar.gz
ELAN_SHA256=42b94d4244e8353142c456ec0e4ca6528fd898a6c604d4059f494e706e431f63
: "${OUT:?}" "${IMAGE:?}"
BUILD_TIMEOUT_S=${BUILD_TIMEOUT_S:-25200}
case "$MODE" in targeted|check|proved) ;; *) echo "MODE must be targeted, check or proved" >&2; exit 2 ;; esac
case "$BUILD_TIMEOUT_S" in ''|*[!0-9]*) echo "BUILD_TIMEOUT_S must be whole seconds" >&2; exit 2 ;; esac
mkdir -p "$OUT"
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$OUT/job.log"; }
# One JSON object per line, written by json.dumps: KEY=VALUE a string, KEY:=VALUE a JSON value
# (a number), KEY[]=VALUE one more string of a list.
meta() {
  python3 -c 'import json, sys
doc = {}
for arg in sys.argv[2:]:
    key, _, value = arg.partition("=")
    if key.endswith("[]"):
        doc.setdefault(key[:-2], []).append(value)
    elif key.endswith(":"):
        doc[key[:-1]] = json.loads(value)
    else:
        doc[key] = value
with open(sys.argv[1], "a") as f:
    f.write(json.dumps(doc) + "\n")' "$OUT/meta.jsonl" "$@"
}
stop_setup() {  # a step before the build failed: the build never started (status stopped)
  log "setup failed: $1"
  if command -v python3 > /dev/null; then
    meta stopped=setup "step=$1"
  else  # before the packages: $1 is always one of this script's own step names
    printf '{"stopped": "setup", "step": "%s"}\n' "$1" >> "$OUT/meta.jsonl"
  fi
  exit 1
}
# Runs a command every SECONDS in the background until stop_copier, which waits for a copy in
# flight to finish (TERM is acted on once the command returns), so it never races the last copy.
every() {
  local s=$1
  shift
  trap 'exit 0' TERM
  while :; do
    sleep "$s" & wait $!
    "$@"
  done
}
stop_copier() { kill "$copier" 2> /dev/null; wait "$copier" 2> /dev/null; }

if [ "$(id -u)" = 0 ]; then  # once, as root: packages and an ordinary user (lean/CHECKING.md)
  sha256sum "$0" > "$OUT/script-sha256.txt"
  log "machine: $(nproc) CPUs, $(awk '/MemTotal/{print $2" kB"}' /proc/meminfo)"
  apt-get update > "$OUT/apt.log" 2>&1 &&
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      $PACKAGES >> "$OUT/apt.log" 2>&1 || stop_setup apt
  dpkg-query -W $PACKAGES > "$OUT/packages.txt" 2>&1
  useradd -m builder || stop_setup useradd
  bhome=$(getent passwd builder | cut -d: -f6)
  # check.py's scratch copy, below the user's home. On HF Jobs the only writable disk is the
  # container's overlay (its replay ran ten times slower on one, CHECKING.md, a cost in time, not
  # in result); the file systems are listed in df.txt.
  df -hT > "$OUT/df.txt" 2>&1
  scratch=$bhome/scratch
  mkdir -p "$scratch" && chown builder "$scratch" && chmod 700 "$scratch" || stop_setup scratch
  log "scratch: $scratch"
  local_out=$bhome/out
  mkdir -p "$local_out" && cp "$OUT"/* "$local_out"/ && chown -R builder "$local_out"
  cp "$0" "$bhome/proof-build.sh" && chmod 755 "$bhome/proof-build.sh"
  # The user writes below its home; root copies that folder into the bucket as it goes and at
  # the end (the mount need not be writable by the user's uid).
  every 120 cp -r "$local_out"/. "$OUT"/ &
  copier=$!
  user_env=(OUT="$local_out" IMAGE="$IMAGE" BUILD_TIMEOUT_S="$BUILD_TIMEOUT_S" MODE="$MODE"
            SCRATCH="$scratch" WIDE_JOBS="${WIDE_JOBS:-}" SETUP_ONLY="${SETUP_ONLY:-}" HOME="$bhome")
  [ -n "${LEAN_NUM_THREADS:-}" ] && user_env+=("LEAN_NUM_THREADS=$LEAN_NUM_THREADS")
  runuser -u builder -- env "${user_env[@]}" bash "$bhome/proof-build.sh"
  echo "$?" > "$local_out/runner-exit.txt"
  stop_copier
  cp -r "$local_out"/. "$OUT"/
  sync; sleep 60  # the bucket mount's flush (docs/runbooks/hf-jobs.md)
  exit 0
fi

cd "$HOME" || exit 1
log "user $(id -un), image $IMAGE"
curl -fsSL -o lean.tar.zst "$LEAN_URL" || stop_setup lean-download
echo "$LEAN_SHA256  lean.tar.zst" | sha256sum -c - > "$OUT/lean-sha256.txt" 2>&1 ||
  stop_setup lean-sha256
tar --zstd -xf lean.tar.zst && rm lean.tar.zst || stop_setup lean-extract
if [ "$MODE" = check ]; then
  curl -fsSL -o elan.tar.gz "$ELAN_URL" || stop_setup elan-download
  echo "$ELAN_SHA256  elan.tar.gz" | sha256sum -c - > "$OUT/elan-sha256.txt" 2>&1 ||
    stop_setup elan-sha256
  tar -xzf elan.tar.gz && ./elan-init -y --no-modify-path --default-toolchain none \
    > "$OUT/elan.log" 2>&1 || stop_setup elan-install
  export PATH=$HOME/.elan/bin:$PATH
  elan toolchain link "leanprover/lean4:v$LEAN_V" "$HOME/lean-$LEAN_V-linux" >> "$OUT/elan.log" 2>&1 ||
    stop_setup elan-link
  elan --version >> "$OUT/elan.log" 2>&1
else
  export PATH=$HOME/lean-$LEAN_V-linux/bin:$PATH
fi
git init -q fp && cd fp && git remote add origin "https://github.com/$REPO.git" &&
  git fetch -q --depth 1 origin "$PIN" && git checkout -q FETCH_HEAD || stop_setup clone
[ "$(git rev-parse HEAD)" = "$PIN" ] || stop_setup clone-head
cd lean || stop_setup clone
# the Lean that runs here, as elan resolves lean-toolchain in this folder (MODE=check), or the
# archive on PATH (MODE=targeted)
{ lean --version && lake --version; } > "$OUT/lean-version.txt" 2>&1 || stop_setup lean-version
grep -q "version $LEAN_V," "$OUT/lean-version.txt" || stop_setup lean-version
log "$(tr '\n' ' ' < "$OUT/lean-version.txt")"
if [ "$MODE" != proved ]; then
  python3 -B scripts/check.py --only tree > "$OUT/check-tree.log" 2>&1 || stop_setup check-tree
  log "check.py --only tree: $(tail -n 1 "$OUT/check-tree.log")"
fi
if [ -n "${SETUP_ONLY:-}" ]; then log "setup only: stop before the cache fetch"; exit 0; fi
TOOLCHAIN=$(cat lean-toolchain)
lake exe cache get > "$OUT/cache-get.log" 2>&1 || stop_setup cache-get
if grep -q -E 'No cache files to decompress|Decompressed 0 file' "$OUT/cache-get.log"; then
  stop_setup cache-get-empty  # CHECKING.md step 3: an empty fetch would rebuild Mathlib
fi
log "cache get: $(tail -n 1 "$OUT/cache-get.log")"
if [ "$MODE" = proved ]; then
  # the publisher's own fetches (proved/README.md "Build" and "Check"): the compiler of
  # rust-toolchain.toml with the crates under Rust's library, then Aeneas's Lean library at the
  # commit of proved/pins, patched and held to its sum there, and Charon's compiler
  sh ../proved/build.sh fetch > "$OUT/build-fetch.log" 2>&1 || stop_setup build-fetch
  bash ../proved/check.sh fetch > "$OUT/check-fetch.log" 2>&1 || stop_setup check-fetch
  log "fetches: $(tail -n 1 "$OUT/check-fetch.log")"
  rustup toolchain list > "$OUT/rust-toolchains.txt" 2>&1
fi

started=$(date -u +%FT%TZ); t0=$(date +%s)
common=("started_at=$started" "image=$IMAGE" "repo=$REPO" "commit=$(git -C .. rev-parse HEAD)"
        "toolchain_file=$TOOLCHAIN" "timeout_s:=$BUILD_TIMEOUT_S" "mode=$MODE")
if [ "$MODE" = proved ]; then
  # The publisher's check (proved/check.sh), from the tree's top, under a time limit of our own.
  # Its logs are in proved/out/check; they are copied into OUT as it goes and at the end (Lake's
  # own log there only while it is small enough to keep).
  cd .. || exit 1
  args=(bash proved/check.sh proofs)
  argv=()
  for a in timeout -k 60 "$BUILD_TIMEOUT_S" "${args[@]}"; do argv+=("argv[]=$a"); done
  meta "${common[@]}" "${argv[@]}" "theorem=$THEOREM"
  log "check.sh proofs: start"
  blog=$HOME/check-sh.log
  keep_logs() {
    mkdir -p "$OUT/check"
    find proved/out/check -maxdepth 1 -type f -size -200M -exec cp {} "$OUT/check/" \; 2> /dev/null
  }
  copy_check() { cp "$blog" "$OUT/build.log" 2> /dev/null; keep_logs; }
  every 300 copy_check &
  copier=$!
  timeout -k 60 "$BUILD_TIMEOUT_S" "${args[@]}" > "$blog" 2>&1
  code=$?
  seconds=$(( $(date +%s) - t0 ))
  stop_copier
  cp "$blog" "$OUT/build.log"; keep_logs
  meta "exit_code:=$code" "seconds:=$seconds"
  log "check.sh proofs: exit status $code in $seconds s; last line: $(tail -n 1 "$blog" | cut -c1-300)"
  if [ "$code" = 0 ]; then
    # Lean's own line for the theorem, on the files check.sh compiled and replayed: a file of
    # ours outside the tree, read with the folder's own settings (`lake env`), which writes
    # nothing there
    printf 'import FV.Top\n#print axioms %s\n' "$THEOREM" > "$HOME/axioms.lean"
    (cd proved && lake env lean "$HOME/axioms.lean") > "$OUT/axioms.txt" 2>&1
    log "axioms: exit status $? ; $(tr '\n' ' ' < "$OUT/axioms.txt" | cut -c1-300)"
  fi
elif [ "$MODE" = targeted ]; then
  # The publisher's command (THEOREM.md L452-L454), under a time limit of our own so that a stop
  # is recorded with its cause before the job's own timeout.
  meta "${common[@]}" "target=$TARGET"
  log "build $TARGET: start"
  every 300 cp .lake/sound_of_verify_at.log "$OUT/build.log" 2> /dev/null &
  copier=$!
  LEAN_ABORT_ON_PANIC=1 timeout -k 60 "$BUILD_TIMEOUT_S" lake build "$TARGET" \
    > .lake/sound_of_verify_at.log 2>&1
  code=$?
  seconds=$(( $(date +%s) - t0 ))
  stop_copier
  cp .lake/sound_of_verify_at.log "$OUT/build.log"
  grep -A1 "sound_of_verify_at' depends" .lake/sound_of_verify_at.log > "$OUT/axioms.txt" 2>&1
  meta "exit_code:=$code" "seconds:=$seconds"
  log "build $TARGET: exit status $code in $seconds s; axioms: $(tr '\n' ' ' < "$OUT/axioms.txt")"
else
  # The publisher's full check (CHECKING.md step 5), under a time limit of our own. Its scratch
  # copy holds its logs and its result file; they are copied into OUT as it goes and at the end.
  args=(python3 -B scripts/check.py)
  [ -n "${WIDE_JOBS:-}" ] && args+=(--wide-jobs "$WIDE_JOBS")
  argv=()
  for a in timeout -k 60 "$BUILD_TIMEOUT_S" "${args[@]}"; do argv+=("argv[]=$a"); done
  meta "${common[@]}" "${argv[@]}" "lean_num_threads=${LEAN_NUM_THREADS:-}"
  log "check.py: start (LEAN_NUM_THREADS=${LEAN_NUM_THREADS:-unset}, wide jobs ${WIDE_JOBS:-default}, scratch $SCRATCH)"
  keep_logs() {  # check.py's own files: the scratch folder's top level, its logs, not its copy
    mkdir -p "$OUT/check"
    find "$SCRATCH" -maxdepth 2 -type f \( -name '*.log' -o -name '*.txt' -o -name '*.tsv' \) \
      -size -200M -exec cp --parents {} "$OUT/check/" \; 2> /dev/null
  }
  # its output goes outside lean/: the script writes nothing there, and neither do we
  blog=$HOME/check.log
  copy_check() { cp "$blog" "$OUT/build.log" 2> /dev/null; keep_logs; }
  every 300 copy_check &
  copier=$!
  CHECK_SCRATCH_DIR="$SCRATCH" timeout -k 60 "$BUILD_TIMEOUT_S" "${args[@]}" > "$blog" 2>&1
  code=$?
  seconds=$(( $(date +%s) - t0 ))
  stop_copier
  cp "$blog" "$OUT/build.log"; keep_logs
  grep -rh "^VerifierAndGoals.AtTheName.sound_of_verify_at: " "$OUT/check" > "$OUT/axioms.txt" 2>&1
  meta "exit_code:=$code" "seconds:=$seconds"
  log "check.py: exit status $code in $seconds s; last line: $(tail -n 1 "$blog" | cut -c1-300)"
fi
log "done"
