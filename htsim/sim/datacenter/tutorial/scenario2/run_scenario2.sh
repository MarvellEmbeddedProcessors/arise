#!/usr/bin/env bash
# Scenario 2: two flows, two spines. One run, one seed.
#   ./run_scenario2.sh SEED [more htsim flags]
#   ./run_scenario2.sh 1              # seed 1: the two flows hash onto the same spine
#   ./run_scenario2.sh 2              # seed 2: they split
#   ./run_scenario2.sh 1 -evs 4       # spray every packet over 4 entropy values
#   ./run_scenario2.sh 1 --util       # also log link utilisation (run.dat) and show the load of each spine uplink
# Prints the flow completion times (microseconds of simulated time) and the job completion time = the slower flow.
set -euo pipefail
cd "$(dirname "$0")"
[ $# -ge 1 ] || { sed -n '2,9p' "$0"; exit 1; }
seed=$1; shift
util=0; flags=()
for a in "$@"; do
    if [ "$a" = "--util" ]; then util=1; else flags+=("$a"); fi
done
[ "$util" -eq 0 ] || flags+=(-o run.dat -log util)
HTSIM_ROCE=../../htsim_roce
[ -x "$HTSIM_ROCE" ] || HTSIM_ROCE=../../../../build/datacenter/htsim_roce
[ -x "$HTSIM_ROCE" ] || { echo "htsim_roce not found: build it first with ../build_tutorial.sh"; exit 1; }
out=$(mktemp /tmp/scenario2.XXXXXX)
trap 'rm -f "$out"' EXIT
"$HTSIM_ROCE" -nodes 4 -topo topologies/leafspine_h2.topo -tm two_flows.cm -mtu 4000 -seed "$seed" -end 5000 \
    -queue_type lossless_input -strat ecmp_host -paths 16 -q 400 -out_of_order ${flags[@]+"${flags[@]}"} > "$out"
grep -E "^(Flow|PFC)" "$out"
grep "^Flow" "$out" | awk '{ if ($6+0 > m) m = $6+0 } END { printf "job completion time (slower flow): %.0f us\n", m }'
if [ "$util" -eq 1 ]; then
    PY=python3; [ -x ../.venv/bin/python ] && PY=../.venv/bin/python
    echo "--- what the binary log (run.dat) says ---"
    $PY analyze_scenario2.py || echo "(analysis skipped: needs python3 with numpy and matplotlib; run ../build_tutorial.sh)"
fi
