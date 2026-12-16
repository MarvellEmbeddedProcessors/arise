#!/usr/bin/env bash
# Part 4 of the README: a collective is flows with dependencies. Ring all-reduce on the 128-host fat tree of scenario 3.
#   ./run_allreduce.sh                  # 8 rings of 8 GPUs, 8 MB per GPU, ECMP against 16 and 256 entropy values (about 35 s on 2 cores)
#   ./run_allreduce.sh 0 4 16 64 256    # any list of entropy values (0 = ECMP, one path per flow)
#   ./run_allreduce.sh --placement 2    # another random placement of the rings (see run_allreduce.py --help)
#   JOBS=4 ./run_allreduce.sh           # simulations at a time (default 2)
# Writes results_allreduce/ (the traffic matrix and one directory per run) and prints the table.
set -euo pipefail
cd "$(dirname "$0")"
PY=python3; [ -x ../.venv/bin/python ] && PY=../.venv/bin/python
$PY run_allreduce.py -j "${JOBS:-2}" "$@"
