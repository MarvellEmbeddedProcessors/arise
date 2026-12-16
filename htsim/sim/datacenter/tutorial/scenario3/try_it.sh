#!/usr/bin/env bash
# Rebuild the simulator, re-run the 128-host experiment, and overlay it on the baseline.
#
#   ./try_it.sh NAME [run_experiments.py arguments]
#
#   ./try_it.sh mine                                   # after editing C++ (rebuilds automatically)
#   ./try_it.sh noooo --drop=-out_of_order             # a command-line change, nothing to rebuild
#   ./try_it.sh ar --extra="-strat ecmp_ar"
#
# Slice: 128 hosts, 100% load, ECMP + 16 + 256 entropy values, 8 seeds = 25 simulations, about 30 seconds on 2 cores.
# (Anything after NAME overrides it, e.g. --loads 50 100 --evs 0 4 16 64 256 for the long slice: ~5 minutes on 2 cores.)
# Needs the baseline from ./run_scenario3.sh (results_scenario3/).  JOBS=4 ./try_it.sh ... uses more cores.
# Output: results_NAME/ and figures/compare_NAME.png
set -euo pipefail
cd "$(dirname "$0")"
PY=python3; [ -x ../.venv/bin/python ] && PY=../.venv/bin/python
[ $# -ge 1 ] || { sed -n '2,13p' "$0"; exit 1; }
name=$1; shift
JOBS=${JOBS:-2}
HTSIM=$(cd ../../../.. && pwd)
baseline=results_scenario3
[ -d "$baseline/ideal_n128" ] || baseline=results            # the full sweep of ../run_tutorial.sh, if you ran it
[ -d "$baseline/ideal_n128" ] || { echo "no baseline yet: run ./run_scenario3.sh first (30 seconds)"; exit 1; }
case "$name" in results|results_scenario3) echo "'$name' is the baseline, pick another name"; exit 1;; esac

echo "== rebuilding (only what changed)"
if ! build_out=$(cmake --build "$HTSIM/build" -j"$JOBS" --target htsim_roce 2>&1); then
    echo "$build_out" | grep -E -B1 -A4 "error" | head -40
    echo "the build failed: fix the C++ error above and run ./try_it.sh again"; exit 1
fi
# defaults; anything you pass after NAME overrides them (the last occurrence of a flag wins)
slice=(--sizes 128 --loads 100 --evs 0 16 256)
echo "== simulating"
$PY run_experiments.py -j "$JOBS" --results "results_$name" --force "${slice[@]}" "$@" | grep -E "simulations|finished|WARNING"
echo "== comparing with $baseline"
$PY compare.py "$baseline" "results_$name" --title "'$name' vs. baseline"
