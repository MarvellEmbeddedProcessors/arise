#!/usr/bin/env python3
"""
Run the RoCE-spraying experiments.

    python3 run_experiments.py                 # everything: 3 network sizes x 4 loads x 8 spraying widths (~3 min)
    python3 run_experiments.py --quick         # 128 hosts only (~30 s)
    python3 run_experiments.py --force

For the exercises (EXERCISES.md): keep the baseline in results/ and write yours elsewhere
    python3 run_experiments.py --results mine --sizes 128 --loads 50 100                      # after editing C++ and rebuilding
    python3 run_experiments.py --results mine --sizes 128 --loads 50 100 --drop=-out_of_order  # a command-line change
    python3 run_experiments.py --results mine --sizes 128 --loads 50 100 --extra="-strat ecmp_ar"

One directory per simulation:  results/n<hosts>_load<pct>/evs<N>_s<seed>/  with scenario.cm, cmd.txt (the exact
command line, copy/paste to re-run), run.out (everything the simulator printed).

The swept parameter is -evs N: every packet of a flow gets a random "entropy value" in 0..N-1, and the switches
hash it to pick the next hop, so a flow is spread over (up to) N of the 64 paths.  N = 0 means classic RoCE: one
random value per flow, i.e. the whole flow follows one path (ECMP).
"""
import argparse
import os
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import scenarios

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import parse_htsim as ph                          # noqa: E402
DC_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
BINARY = os.path.join(DC_DIR, "htsim_roce")
MTU = 4000
FLOW_BYTES = 2_000_000                 # 500 packets of 4 KB
LINK_GBPS = 100

SIZES = [128, 512, 1024]               # hosts
LOADS = [30, 50, 70, 100]              # % of hosts that send
EVS = [0, 2, 4, 8, 16, 32, 64, 256]    # entropy values per flow; 0 = classic RoCE (one path per flow)
SEEDS = {128: 8, 512: 4, 1024: 3}      # more seeds for the small (cheap, noisy) networks
END_US = 30_000                        # all flows finish in << 10 ms; this is only a safety net

# the common simulator arguments.  -q 400: PFC queue sized for headroom; -out_of_order: the receiver buffers
# packets that arrive up to 64 ahead of a hole instead of NACKing at the first gap (essential for spraying).
BASE_ARGS = ["-queue_type", "lossless_input", "-strat", "ecmp_host", "-paths", 16, "-q", 400, "-out_of_order"]

RESULTS_DIR = os.path.join(HERE, "results")
EXTRA_ARGS = []
DROP_FLAGS = set()
RUN_TIMEOUT_S = 900
MAX_FILE_BYTES = 1024**3


def _groups(args):
    out = []
    for a in args:
        if isinstance(a, str) and a.startswith("-") and len(a) > 1 and not a[1].isdigit() or not out:
            out.append([a])
        else:
            out[-1].append(a)
    return out


def merge_args(base, extra, drop=()):
    """extra replaces a flag of the same name in base (-strat may only be given once); drop removes flags"""
    over = {g[0] for g in _groups(extra)} | set(drop)
    return [a for g in _groups(base) if g[0] not in over for a in g] + [a for g in _groups(extra) for a in g]


def topo_file(nodes):
    return os.path.join(HERE, "topologies", f"fat_tree_{nodes}.topo")


def build_command(nodes, evs, seed, run_dir, cm="scenario.cm"):
    args = merge_args(BASE_ARGS, EXTRA_ARGS, DROP_FLAGS)
    cmd = [BINARY, "-nodes", nodes, "-topo", topo_file(nodes), "-tm", os.path.join(run_dir, cm),
           "-mtu", MTU, "-seed", seed, "-end", END_US] + args
    if evs:
        cmd += ["-evs", evs]
    return [str(c) for c in cmd]


def _limit_output():
    import resource
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE_BYTES, MAX_FILE_BYTES))


class Job:
    def __init__(self, nodes, load, evs, seed):
        self.nodes, self.load, self.evs, self.seed = nodes, load, evs, seed
        if load is None:      # the idle-network reference
            self.dir = os.path.join(RESULTS_DIR, f"ideal_n{nodes}")
        else:
            self.dir = os.path.join(RESULTS_DIR, f"n{nodes}_load{load}", f"evs{evs}_s{seed}")

    @property
    def state(self):
        """'ok', 'unfinished', 'damaged' or 'missing': see parse_htsim.run_state"""
        return ph.run_state(os.path.join(self.dir, "run.out"))

    @property
    def done(self):
        # the "PFC pause frames" line alone is not enough: when the disk fills up, the last block of output can survive
        # while the rest is lost.  A run is only done if every flow it started has finished.
        return self.state == "ok"

    def _simulate(self):
        os.makedirs(self.dir, exist_ok=True)
        cm = os.path.join(self.dir, "scenario.cm")
        if self.load is None:
            scenarios.make_single_flow(cm, self.nodes, FLOW_BYTES)
        else:
            scenarios.make_permutation(cm, self.nodes, self.load, self.seed, FLOW_BYTES)
        cmd = build_command(self.nodes, self.evs, self.seed, self.dir)
        with open(os.path.join(self.dir, "cmd.txt"), "w") as f:
            f.write(" ".join(shlex.quote(c) for c in cmd) + "\n")
        with open(os.path.join(self.dir, "run.out"), "w") as out:
            try:
                return subprocess.run(cmd, cwd=self.dir, stdout=out, stderr=subprocess.STDOUT,
                                      preexec_fn=_limit_output, timeout=RUN_TIMEOUT_S).returncode
            except subprocess.TimeoutExpired:
                return "timeout"

    def run(self, force=False):
        if self.done and not force:
            return self, 0.0, "cached"
        t0 = time.time()
        for attempt in (1, 2):                      # the simulator is deterministic: a second try only helps against a glitch
            rc = self._simulate()
            state = self.state
            if rc == 0 and state == "ok":
                return self, time.time() - t0, "ok" if attempt == 1 else "ok (2nd try)"
        if rc == 0 and state == "unfinished":       # twice the same: some flows really never finish
            return self, time.time() - t0, "unfinished"
        return self, time.time() - t0, f"FAILED rc={rc}" if rc != 0 else "FAILED: output incomplete"


def make_jobs(sizes, loads, evs_list, ideal=True):
    jobs = []
    for n in sizes:
        if ideal:
            jobs.append(Job(n, None, 0, 1))
        # largest networks first: they dominate the run time, so start them early
    for n in sorted(sizes, reverse=True):
        for load in loads:
            for evs in evs_list:
                for seed in range(1, SEEDS[n] + 1):
                    jobs.append(Job(n, load, evs, seed))
    return jobs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="128 hosts only")
    ap.add_argument("--sizes", type=int, nargs="+", choices=SIZES, default=None)
    ap.add_argument("--loads", type=int, nargs="+", default=LOADS)
    ap.add_argument("--evs", type=int, nargs="+", default=EVS)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("-j", "--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--results", default="results", metavar="NAME",
                    help="results directory (default 'results' = the baseline; use e.g. 'mine' for an exercise)")
    ap.add_argument("--extra", action="append", default=[], metavar='"ARGS"',
                    help='extra simulator arguments, replacing the same flag if the baseline has it: --extra="-strat ecmp_ar"')
    ap.add_argument("--drop", action="append", default=[], metavar="FLAG",
                    help="remove a baseline flag, e.g. --drop=-out_of_order")
    args = ap.parse_args()

    global RESULTS_DIR
    RESULTS_DIR = args.results if os.path.isabs(args.results) else os.path.join(HERE, args.results)
    for e in args.extra:
        EXTRA_ARGS.extend(shlex.split(e))
    DROP_FLAGS.update(args.drop)
    sizes = args.sizes or ([128] if args.quick else SIZES)
    if not os.path.exists(BINARY):
        sys.exit(f"{BINARY} not found.\nBuild it:  cd htsim && cmake -S sim -B build && cmake --build build -j8 --target htsim_roce")

    # the idle-network reference (one flow, a fraction of a second per size) goes into every results directory
    jobs = make_jobs(sizes, args.loads, args.evs, ideal=True)
    print(f"{len(jobs)} simulations, {args.jobs} in parallel; results in {os.path.relpath(RESULTS_DIR, HERE)}/")
    free_mb = shutil.disk_usage(HERE).free // 2**20
    if free_mb < 1000:
        print(f"WARNING: only {free_mb} MB free on this disk.  When a disk fills up the simulators' output is cut off without any error;\n"
              "         incomplete runs are detected and redone, so if this tool reports any, free some space and run the same command again.")
    failed = unfinished = done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        for job, secs, status in ex.map(lambda j: j.run(args.force), jobs):
            done += 1
            if status not in ("ok", "cached") or secs > 20 or done % 40 == 0:
                tag = "ideal" if job.load is None else f"load {job.load:3d}% evs {job.evs:3d} seed {job.seed}"
                print(f"  [{done:4d}/{len(jobs)}] n={job.nodes:<5d} {tag:30s} {status:8s} {secs:5.1f}s")
            failed += status.startswith("FAILED")
            unfinished += status == "unfinished"
    print(f"finished in {time.time() - t0:.0f}s")
    if unfinished:
        print(f"note: in {unfinished} simulation(s) some flows never finished, also on a second try.  The simulator is deterministic, so this is a real result\n"
              "      (a broken experiment, or the 1 ms timeout missing), not a glitch; the tail statistics of those runs are underestimated.")
    if failed:
        sys.exit(f"{failed} simulation(s) failed or left incomplete output (run.out in the results directory).\n"
                 "Most often the disk is full or the process was killed: check `df -h .`, free some space and run the same command again;\n"
                 "runs that are already complete are kept, only the broken ones are redone.")
    print("now run: python3 plot_results.py" if os.path.basename(RESULTS_DIR) == "results"
          else f"now run: python3 compare.py results {os.path.basename(RESULTS_DIR)}")


if __name__ == "__main__":
    main()
