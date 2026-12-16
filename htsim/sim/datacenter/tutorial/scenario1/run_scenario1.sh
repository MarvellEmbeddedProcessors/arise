#!/usr/bin/env bash
# Scenario 1: one RoCE flow, host 0 -> switch -> host 1.   ./run_scenario1.sh
# Writes run.out (what htsim prints), run.dat (binary log) and, if numpy + matplotlib are available, scenario1.png.
set -euo pipefail
cd "$(dirname "$0")"
HTSIM_ROCE=../../htsim_roce
[ -x "$HTSIM_ROCE" ] || HTSIM_ROCE=../../../../build/datacenter/htsim_roce
[ -x "$HTSIM_ROCE" ] || { echo "htsim_roce not found: build it first (see ../README.md)"; exit 1; }

# one 2 MB flow = 500 packets of 4000 B payload, starts at t = 0; -o/-log util write the binary log
"$HTSIM_ROCE" -nodes 2 -topo one_flow.topo -tm one_flow.cm -mtu 4000 -seed 1 -end 1000 \
    -queue_type lossless_input -strat ecmp_host -paths 16 -q 400 -out_of_order \
    -o run.dat -log util > run.out
echo "--- what htsim printed (run.out) ---"
grep -E "^(Connection|Flow|Sent|New|PFC)" run.out

PY=python3; [ -x ../.venv/bin/python ] && PY=../.venv/bin/python
echo "--- what the binary log (run.dat) says ---"
$PY analyze_scenario1.py || echo "(analysis skipped: needs python3 with numpy and matplotlib; see ../requirements.txt)"
