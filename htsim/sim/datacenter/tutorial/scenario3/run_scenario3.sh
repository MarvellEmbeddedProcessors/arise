#!/usr/bin/env bash
# Scenario 3: a 128-host fat tree, a permutation of 2 MB flows, 100% of hosts sending.
#   ./run_scenario3.sh                 # ECMP, 16 and 256 entropy values, 8 seeds each (25 simulations, about 30 s on 2 cores)
#   ./run_scenario3.sh 0 4 16 64 256   # any list of entropy values (0 = ECMP, one path per flow)
#   JOBS=4 ./run_scenario3.sh          # simulations at a time (default 2)
# Writes results_scenario3/ (one directory per simulation, with cmd.txt and run.out), prints the table, and
# is the baseline that ./try_it.sh compares your exercises with.
set -euo pipefail
cd "$(dirname "$0")"
PY=python3; [ -x ../.venv/bin/python ] && PY=../.venv/bin/python
evs=("$@"); [ ${#evs[@]} -gt 0 ] || evs=(0 16 256)
$PY run_experiments.py -j "${JOBS:-2}" --results results_scenario3 --sizes 128 --loads 100 --evs "${evs[@]}" | grep -E "simulations|finished|WARNING"
$PY summarize.py results_scenario3
