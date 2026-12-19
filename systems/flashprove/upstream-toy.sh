#!/usr/bin/env bash
# Upstream's own toy on this host's GPUs, a trial (hf-job.sh upstream-toy flashprove):
#   upstream-toy.sh OUT GPUS    OUT an empty folder that exists, GPUS 1 or 2
# No adapter and no harness run: it shows that upstream's programs at the pin run on these cards,
# and nothing it prints is counted (STANDARD.md §13). U = upstream at c0b90132, in /src.
#
# 1. The documented route 4, `python3 start.py demo out/gpu --gpus 1, or 2`, whose last line is
#    `AS EXPECTED` (U/README.md L95, L99). Its card check counts "H100" in `nvidia-smi -L`
#    (U/start.py L140-L141), so on H200 cards it ends `MISSING: N H100`, exit 3, before any toy.
# 2. Then what demo runs underneath, by hand (U/start.py L265-L281): examples/toy.py DIR --gpus N
#    ("plans, commits, proves one batch and makes the verifier key", U/examples/toy.py L1-L5).
#    Demo's own two checks take upstream's toy flag (U/start.py L215), which system.yaml forbids
#    and this script never passes (AGENTS.md rule 4). check.py runs once on the toy's proof
#    without it, and is wanted to end exit 3, `NO VERDICT: this key is a toy's, which takes
#    --toy` (U/check.py L501-L502, L612): the verifier starts and reads the toy's key.
# Each step's exit code goes to OUT/steps.jsonl. Exit: 0 when step 1 ends 0, or step 2 and its
# check end as wanted; else the failing step's exit code, or 1 for a check that ended otherwise.
set -uo pipefail
out=${1:?usage: upstream-toy.sh OUT GPUS}
gpus=${2:?usage: upstream-toy.sh OUT GPUS}
case "$gpus" in 1|2) ;; *) echo "upstream's toy runs on 1 or 2 GPUs, not $gpus" >&2; exit 2 ;; esac
src=/src
py=/opt/venv/bin/python3
cd "$src" || exit 2
nvidia-smi -L
step() {  # NAME EXIT WANTED: one line of OUT/steps.jsonl
  printf '{"step": "%s", "exit_code": %d, "wanted": %d}\n' "$1" "$2" "$3" >> "$out/steps.jsonl"
}

echo "== 1. python3 start.py demo $out/gpu --gpus $gpus"
"$py" start.py demo "$out/gpu" --gpus "$gpus"
rc=$?
step "start.py demo" "$rc" 0
echo "== 1. exit $rc"
[ "$rc" -eq 0 ] && exit 0
demo=$rc

example="$out/direct/example"
echo "== 2. python3 examples/toy.py $out/direct --gpus $gpus"
mkdir -p "$out/direct"
"$py" examples/toy.py "$out/direct" --gpus "$gpus"
rc=$?
step "examples/toy.py" "$rc" 0
echo "== 2. exit $rc"
[ "$rc" -eq 0 ] || exit "$rc"
XDG_CACHE_HOME="$out/check-cache" "$py" -I check.py "$example/kit" "$example/ids" \
  "$example/given" --requests "$example/requests"
rc=$?
step "check.py" "$rc" 3
echo "== check.py: exit $rc, wanted 3"
if [ "$rc" -eq 3 ]; then
  echo "upstream-toy: start.py demo ended $demo, not 0 (steps.jsonl; on H200 cards, its card check);" \
    "examples/toy.py made and proved the toy, and check.py read its key"
  exit 0
fi
echo "upstream-toy: check.py ended $rc, not 3"
exit 1
