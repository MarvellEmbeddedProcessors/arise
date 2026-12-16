#!/usr/bin/env python3
"""
Scenario 2: the hash decides the completion time.

    python3 run_sweep.py            # everything below, about a minute
    python3 run_sweep.py --quick    # fewer seeds
    python3 run_sweep.py --force

The fabric: 2 leaf switches, H hosts per leaf, H spines, 100 Gb/s everywhere (so the fabric is non-blocking).
Host i on leaf 0 sends ONE 16 MB flow to host H+i on leaf 1, all flows start together.  Classic RoCE pins every flow to one
spine by hashing; the only thing that changes between seeds is the hash.

    ecmp H=2      the scenario itself: 2 flows, 2 spines, 200 seeds (some split, some collide)
    spray H=2     the same, but every packet picks one of N entropy values (-evs N), N = 2, 4, 16, 64
    size  H=4,8,16  does it get better or worse in a bigger fabric?  ECMP and spraying (-evs 64), 100 seeds
    ideal         one flow alone: the floor
    logs          three runs with utilisation logging of every leaf uplink: a split run, a collision run, and the
                  same collision seed sprayed

Results: results/<experiment>/..., one directory per simulation with scenario.cm, cmd.txt (copy/paste to re-run) and run.out.
"""
import argparse
import os
import resource
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import parse_htsim as ph                                   # noqa: E402

DC_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
BINARY = os.path.join(DC_DIR, "htsim_roce")
PARSE_OUTPUT = os.path.abspath(os.path.join(DC_DIR, "..", "..", "build", "parse_output"))
RESULTS = os.path.join(HERE, "results")
TOPO_DIR = os.path.join(HERE, "topologies")

FLOW_BYTES = 16_000_000       # 4000 packets of 4 KB: 1.28 ms at 100 Gb/s
MTU = 4000
BASE_ARGS = ["-queue_type", "lossless_input", "-strat", "ecmp_host", "-paths", "16", "-q", "400", "-out_of_order"]
SPRAY_EVS = [2, 4, 16, 64]
SIZES = [4, 8, 16]
SEEDS_LAB, SEEDS_SIZE = 200, 100


# ---------------------------------------------------------------------------------------------------------------
def topo_file(h):
    """2 leaves x h hosts, h spines.  Written once, from a template."""
    os.makedirs(TOPO_DIR, exist_ok=True)
    path = os.path.join(TOPO_DIR, f"leafspine_h{h}.topo")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(f"""# Scenario 2 topology: 2 leaf switches x {h} hosts, {h} spines, 100G everywhere, 1 us per link.
# Every leaf has ONE uplink to EACH spine, so there are {h} equal-cost paths between the two leaves and the fabric is non-blocking.
# Hosts 0..{h-1} (leaf 0) send to hosts {h}..{2*h-1} (leaf 1).
Nodes {2*h}
Tiers 2
Podsize {2*h}

Tier 0
Downlink_speed_Gbps 100
Radix_Down {h}
Radix_Up {h}
Downlink_Latency_ns 1000
Switch_Latency_ns 0

Tier 1
Downlink_speed_Gbps 100
Radix_Down 2
Downlink_Latency_ns 1000
Switch_Latency_ns 0
""")
    return path


def write_cm(path, h, flows=None):
    flows = h if flows is None else flows
    with open(path, "w") as f:
        f.write(f"Nodes {2*h}\nConnections {flows}\n")
        for i in range(flows):
            f.write(f"{i}->{h+i} id {i+1} start 0 size {FLOW_BYTES}\n")


class Job:
    def __init__(self, group, h, evs, seed, flows=None, log=False, name=None):
        self.h, self.evs, self.seed, self.flows, self.log = h, evs, seed, flows, log
        self.dir = os.path.join(RESULTS, group, name or f"h{h}_evs{evs}_s{seed}")

    def command(self):
        cmd = [BINARY, "-nodes", 2 * self.h, "-topo", topo_file(self.h), "-tm", os.path.join(self.dir, "scenario.cm"),
               "-mtu", MTU, "-seed", self.seed, "-end", 3500 if self.log else 60000] + BASE_ARGS
        if self.evs:
            cmd += ["-evs", self.evs]
        if self.log:
            cmd += ["-o", os.path.join(self.dir, "run.dat"), "-log", "util"]
        return [str(c) for c in cmd]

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
        write_cm(os.path.join(self.dir, "scenario.cm"), self.h, self.flows)
        cmd = self.command()
        with open(os.path.join(self.dir, "cmd.txt"), "w") as f:
            f.write(" ".join(shlex.quote(c) for c in cmd) + "\n")
        with open(os.path.join(self.dir, "run.out"), "w") as out:
            try:
                return subprocess.run(cmd, cwd=self.dir, stdout=out, stderr=subprocess.STDOUT, timeout=300,
                                      preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 29, 1 << 29))).returncode
            except subprocess.TimeoutExpired:
                return "timeout"

    def run(self, force=False):
        if self.done and not force:
            return self, "cached"
        for attempt in (1, 2):                      # the simulator is deterministic: a second try only helps against a glitch
            rc = self._simulate()
            if rc == 0 and self.state == "ok":
                break
        if rc == 0 and self.log:                       # decode the binary log next to it
            with open(os.path.join(self.dir, "run.ascii"), "w") as a:
                subprocess.run([PARSE_OUTPUT, os.path.join(self.dir, "run.dat"), "-ascii"], stdout=a, stderr=subprocess.DEVNULL,
                               cwd=self.dir)
            os.remove(os.path.join(self.dir, "run.dat"))
        if rc != 0:
            return self, f"FAILED rc={rc}"
        if self.state != "ok":                         # every flow of this scenario must finish: the output is incomplete
            return self, "FAILED: output incomplete"
        return self, "ok" if attempt == 1 else "ok (2nd try)"


def fct_ms(job):
    """per-flow completion times (ms) of a finished job"""
    return [t / 1000 for t in ph.parse_run(os.path.join(job.dir, "run.out"))["fct_us"]]


def run_all(jobs, nproc, force):
    failed = 0
    with ThreadPoolExecutor(max_workers=nproc) as ex:
        for job, status in ex.map(lambda j: j.run(force), jobs):
            if status not in ("ok", "cached"):
                print("  ", job.dir, status)
            if status.startswith("FAILED"):
                failed += 1
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="40 seeds instead of 200/100")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("-j", "--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    if not os.path.exists(BINARY):
        sys.exit(f"{BINARY} not found. Build it: cd htsim && cmake -S sim -B build && cmake --build build -j8 --target htsim_roce parse_output")
    n_lab, n_size = (40, 40) if args.quick else (SEEDS_LAB, SEEDS_SIZE)
    t0 = time.time()

    jobs = [Job("ideal", 2, 0, 1, flows=1, name="ideal")]
    jobs += [Job("ecmp", 2, 0, s) for s in range(1, n_lab + 1)]
    jobs += [Job("spray", 2, e, s) for e in SPRAY_EVS for s in range(1, n_lab + 1)]
    jobs += [Job("size", h, e, s) for h in SIZES for e in (0, 64) for s in range(1, n_size + 1)]
    print(f"{len(jobs)} simulations ({args.jobs} in parallel)")
    failed = run_all(jobs, args.jobs, args.force)

    # pick the representative seeds for the logged runs: the first split and the first collision
    split_seed = coll_seed = None
    for s in range(1, n_lab + 1):
        f = fct_ms(Job("ecmp", 2, 0, s))
        if len(f) < 2:
            continue
        if max(f) < 1.5 and split_seed is None:
            split_seed = s
        if min(f) > 2.0 and coll_seed is None:
            coll_seed = s
    if split_seed is None or coll_seed is None:
        sys.exit("did not find both a split and a collision seed (try without --quick)")
    print(f"logged runs: split seed {split_seed}, collision seed {coll_seed}")
    logs = [Job("logs", 2, 0, split_seed, log=True, name="ecmp_split"),
            Job("logs", 2, 0, coll_seed, log=True, name="ecmp_collision"),
            Job("logs", 2, 64, coll_seed, log=True, name="spray64_same_seed_as_collision")]
    failed += run_all(logs, args.jobs, args.force)
    with open(os.path.join(RESULTS, "logs", "seeds.txt"), "w") as f:
        f.write(f"split {split_seed}\ncollision {coll_seed}\n")
    print(f"finished in {time.time() - t0:.0f}s")
    if failed:
        sys.exit(f"{failed} simulation(s) failed or left incomplete output (run.out in the results directory).\n"
                 "Most often the disk is full or the process was killed: check `df -h .`, free some space and run the same command again;\n"
                 "runs that are already complete are kept, only the broken ones are redone.")
    print("now run: python3 plot_sweep.py")


if __name__ == "__main__":
    main()
