#!/usr/bin/env bash
# Lean's programs for FlashProve 2, once, in a job of their own inside this system's image:
#   lean-build.sh OUT    (hf-job.sh lean-build flashprove); OUT is an empty folder that exists.
# It writes OUT/programs/ (lean_build.py, beside this file, says what and how), which the job
# packs by digest for the jobs that run the adapter. Exit 0 when every file is there.
set -euo pipefail
exec python3 -I "$(dirname "$(realpath "$0")")/lean_build.py" build "$@"
