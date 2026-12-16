#!/usr/bin/env bash
# NOT needed for the tutorial (use ./build_tutorial.sh, then follow README.md).
# This re-runs ALL sweeps of the three scenarios and redraws every figure in the scenarioN/figures/ folders:
#   ./run_tutorial.sh            # everything: scenario 3 on 128/512/1024 hosts (483 simulations), ~3 minutes on 16+ cores, ~30 on 2
#   ./run_tutorial.sh --quick    # smaller sweeps, scenario 3 on 128 hosts only (~1 minute on 16 cores)
#   JOBS=4 ./run_tutorial.sh     # compiler and simulation processes at a time (default: all cores)
set -euo pipefail
cd "$(dirname "$0")"
JOBS=${JOBS:-$(nproc)}
export JOBS

# build the simulator and the Python environment (skipped if already done)
./build_tutorial.sh

# scenario 1 (one flow: under a second), scenario 2 (two flows, two spines: the 200-seed sweep), then scenario 3 (the main sweep)
(cd scenario1 && ./run_scenario1.sh >/dev/null && echo "scenario 1 done (scenario1/scenario1.png)")
QUICK=""; for a in "$@"; do [ "$a" = "--quick" ] && QUICK="--quick"; done
(cd scenario2 && ../.venv/bin/python run_sweep.py -j "$JOBS" $QUICK && ../.venv/bin/python plot_sweep.py && echo "scenario 2 done (scenario2/figures)")
(cd scenario3 && ../.venv/bin/python run_experiments.py -j "$JOBS" "$@" && ../.venv/bin/python plot_results.py && echo "scenario 3 done (scenario3/figures)")
