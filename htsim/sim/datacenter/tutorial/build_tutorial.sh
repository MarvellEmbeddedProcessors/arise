#!/usr/bin/env bash
# Build everything the tutorial needs, once, and check that it works.
#
#   ./build_tutorial.sh              # about 2 minutes on 2 cores
#   JOBS=4 ./build_tutorial.sh       # compiler processes at a time (default 2)
#
# 1. compiles the simulator (htsim_roce) and the log parser (parse_output)
# 2. creates a Python virtual environment (.venv) with numpy and matplotlib
# 3. self-test: simulates scenario 1 (one flow) and checks the flow completion time, 166.895 us
# It runs no experiment of the tutorial itself; the README does that, step by step. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")"
HERE=$(pwd)
HTSIM=$(cd ../../.. && pwd)               # .../htsim
JOBS=${JOBS:-2}
EXPECTED="166.895"

echo "== 0/3 checking the tools"
missing=0
need() { command -v "$1" >/dev/null 2>&1 || { echo "   missing: $1   ($2)"; missing=1; }; }
need cmake "Debian/Ubuntu: sudo apt install cmake"
need python3 "Debian/Ubuntu: sudo apt install python3"
command -v g++ >/dev/null 2>&1 || command -v c++ >/dev/null 2>&1 || command -v clang++ >/dev/null 2>&1 \
    || { echo "   missing: a C++ compiler   (Debian/Ubuntu: sudo apt install build-essential)"; missing=1; }
python3 -c "import venv, ensurepip" >/dev/null 2>&1 \
    || { echo "   missing: the python3 'venv' module   (Debian/Ubuntu: sudo apt install python3-venv)"; missing=1; }
[ "$missing" -eq 0 ] || { echo "Install the missing tools and run ./build_tutorial.sh again."; exit 1; }
# When a disk fills up, a simulator's output is cut off without any error. The tutorial needs about 400 MB.
free_mb=$(df -Pm . | awk 'NR==2 {print $4}')
if [ "${free_mb:-0}" -lt 1000 ]; then
    echo "   WARNING: only ${free_mb} MB free on this disk; the tutorial needs about 400 MB. Free some space first." >&2
fi

echo "== 1/3 building the simulator with $JOBS compiler processes (skipped if already built)"
if [ ! -x "$HTSIM/build/datacenter/htsim_roce" ] || [ ! -x "$HTSIM/build/parse_output" ]; then
    (cd "$HTSIM" && cmake -S sim -B build -DCMAKE_BUILD_TYPE=Release > build_configure.log 2>&1 \
        || { cat build_configure.log; echo "cmake failed (log above)"; exit 1; })
    rm -f "$HTSIM/build_configure.log"
    (cd "$HTSIM" && cmake --build build -j"$JOBS" --target htsim_roce parse_output 2>&1 \
        | awk '/^\[ *[0-9]+%\]/ { match($0, /[0-9]+%/); printf "\r   compiling ... %s ", substr($0, RSTART, RLENGTH); fflush() }
               /error|Error/ { print "\n" $0 }
               END { print "" }' || true)
fi
[ -x "$HTSIM/build/datacenter/htsim_roce" ] && [ -x "$HTSIM/build/parse_output" ] \
    || { echo "the build failed: run  cd $HTSIM && cmake --build build --target htsim_roce parse_output  to see the errors"; exit 1; }
# the scripts look for the binary next to the sources
[ -e "$HTSIM/sim/datacenter/htsim_roce" ] || ln -s "$HTSIM/build/datacenter/htsim_roce" "$HTSIM/sim/datacenter/htsim_roce"
echo "   htsim_roce and parse_output are in $HTSIM/build"

echo "== 2/3 Python environment (numpy and matplotlib only)"
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c "import numpy, matplotlib" >/dev/null 2>&1; then
    .venv/bin/pip install -q -r requirements.txt \
        || { echo "pip could not install numpy and matplotlib (no network?). Fix that and run ./build_tutorial.sh again."; exit 1; }
fi
echo "   .venv ready: $(.venv/bin/python -c 'import numpy, matplotlib; print("numpy", numpy.__version__, "| matplotlib", matplotlib.__version__)')"

echo "== 3/3 self-test: one flow, host - switch - host (scenario 1)"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
(cd scenario1 && "$HTSIM/build/datacenter/htsim_roce" -nodes 2 -topo one_flow.topo -tm one_flow.cm -mtu 4000 -seed 1 -end 1000 \
    -queue_type lossless_input -strat ecmp_host -paths 16 -q 400 -out_of_order > "$tmp/run.out" 2>&1) || true
got=$(awk '/^Flow Roce_0_1/ {print $6}' "$tmp/run.out")
if [ "$got" = "$EXPECTED" ]; then
    echo "   flow completion time $got us, as expected"
else
    echo "   SELF-TEST FAILED: expected a flow completion time of $EXPECTED us, got '${got:-nothing}'"
    echo "   what the simulator printed:"; tail -5 "$tmp/run.out" | sed 's/^/     /'
    exit 1
fi

echo
echo "OK: everything is built. Next: open README.md in this folder and start at part 1."
