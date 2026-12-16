#!/usr/bin/env python3
"""
Ring all-reduce on the 128-host fat tree of scenario 3: ECMP against spraying.

    ./run_allreduce.sh                         # 8 rings of 8 GPUs, every GPU all-reduces 8 MB, all rings at once
    ./run_allreduce.sh 0 4 16 64 256           # which numbers of entropy values to try (0 = ECMP)
    ./run_allreduce.sh --placement 2           # another random placement of the rings on the hosts
    python3 run_allreduce.py --rings 4 --gpus 16 --chunk 500000 -j 2 0 256

An all-reduce is not one flow but a chain of them.  connection_matrices/gen_allreduce.py (in this repository) writes a ring all-reduce as a
connection matrix: every GPU's chunk travels around its ring, one hop per transfer, and a transfer may start only when the previous hop of
the same chunk has finished (`trigger N` / `send_done_trigger N` in the .cm file).  The all-reduce is done when the last transfer is done.
(The generator sends each chunk around the ring for 2G-1 hops; the textbook ring all-reduce needs 2(G-1).  The picture does not change.)

What this model leaves out: the reduction itself and any compute; GPUs only send chunks to their ring neighbour, one after the other.
"""
import argparse
import os
import re
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TUTORIAL = os.path.dirname(HERE)
DC_DIR = os.path.dirname(TUTORIAL)                                   # .../htsim/sim/datacenter
GENERATOR = os.path.join(DC_DIR, "connection_matrices", "gen_allreduce.py")
TOPOLOGY = os.path.join(TUTORIAL, "scenario3", "topologies", "fat_tree_128.topo")
HOSTS = 128
BINARY = os.path.join(DC_DIR, "htsim_roce")
if not os.access(BINARY, os.X_OK):
    BINARY = os.path.join(os.path.dirname(os.path.dirname(DC_DIR)), "build", "datacenter", "htsim_roce")
RESULTS = os.path.join(HERE, "results_allreduce")
LINK_GBPS = 100.0

FIN_RE = re.compile(r"^Flow Roce_\d+_\d+ \d+ finished at ([\d.eE+-]+)")
COUNTERS = {"rtx": re.compile(r"\bRtx: (\d+)"), "sent": re.compile(r"\bSent: (\d+)"), "pfc": re.compile(r"PFC pause frames: (\d+)")}


def command(cm, evs, seed):
    cmd = [BINARY, "-nodes", HOSTS, "-topo", TOPOLOGY, "-tm", cm, "-mtu", 4000, "-seed", seed, "-end", 60000,
           "-queue_type", "lossless_input", "-strat", "ecmp_host", "-paths", 16, "-q", 400, "-out_of_order"]
    if evs:
        cmd += ["-evs", evs]
    return [str(c) for c in cmd]


def run(cm, evs, seed, force):
    d = os.path.join(RESULTS, f"{os.path.basename(cm)[:-3]}_s{seed}", f"evs{evs}")      # one directory per matrix, simulator seed and number of EVs
    out = os.path.join(d, "run.out")
    os.makedirs(d, exist_ok=True)
    cmd = command(cm, evs, seed)
    with open(os.path.join(d, "cmd.txt"), "w") as f:
        f.write(" ".join(shlex.quote(c) for c in cmd) + "\n")
    if force or not os.path.exists(out) or "PFC pause frames" not in open(out, errors="replace").read():
        with open(out, "w") as f:
            subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=900)
    return evs, parse(out)


def parse(path):
    finish, c = [], {}
    with open(path, errors="replace") as f:
        for line in f:
            m = FIN_RE.match(line)
            if m:
                finish.append(float(m.group(1)))
                continue
            for k, rx in COUNTERS.items():
                m = rx.search(line)
                if m and line.startswith(("New:", "Sent:", "PFC")):
                    c[k] = int(m.group(1))
    return dict(done=len(finish), last=max(finish) if finish else float("nan"), **{k: c.get(k, 0) for k in COUNTERS})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rings", type=int, default=8, help="number of all-reduce groups running at the same time")
    ap.add_argument("--gpus", type=int, default=8, help="GPUs per ring")
    ap.add_argument("--chunk", type=int, default=1_000_000, help="bytes per chunk (the tensor of every GPU is gpus x chunk)")
    ap.add_argument("--placement", type=int, default=1, help="seed of the random placement of the GPUs on the hosts")
    ap.add_argument("--seed", type=int, default=1, help="seed of the simulator (the ECMP hash)")
    ap.add_argument("-j", "--jobs", type=int, default=2)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("evs", type=int, nargs="*", help="numbers of entropy values to try (0 = ECMP); default 0 16 256")
    args = ap.parse_args()
    evs_list = args.evs or [0, 16, 256]
    if args.rings * args.gpus > HOSTS:
        sys.exit(f"{args.rings} rings x {args.gpus} GPUs do not fit on {HOSTS} hosts")
    if not os.access(BINARY, os.X_OK):
        sys.exit("htsim_roce not found: build it first with ../build_tutorial.sh")

    os.makedirs(RESULTS, exist_ok=True)
    cm = os.path.join(RESULTS, f"allreduce_{args.rings}x{args.gpus}_{args.chunk}_p{args.placement}.cm")
    subprocess.run([sys.executable, GENERATOR, cm, str(HOSTS), str(args.rings * args.gpus), str(args.gpus), str(args.chunk), "0", str(args.placement)],
                   check=True, stdout=subprocess.DEVNULL)
    n_transfers = int(re.search(r"^Connections (\d+)", open(cm).read(), re.M).group(1))
    hops = 2 * args.gpus - 1
    print(f"{args.rings * args.gpus} GPUs in {args.rings} rings of {args.gpus} on the {HOSTS}-host fat tree; every GPU all-reduces "
          f"{args.gpus * args.chunk / 1e6:g} MB (chunks of {args.chunk / 1e6:g} MB), {n_transfers} transfers")
    print(f"{len(evs_list)} simulations, {args.jobs} in parallel; results in {os.path.relpath(RESULTS, HERE)}/")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        res = dict(ex.map(lambda e: run(cm, e, args.seed, args.force), evs_list))
    print(f"finished in {time.time() - t0:.0f}s\n")

    bad = [e for e in evs_list if res[e]["done"] != n_transfers]
    best = min(res[e]["last"] for e in evs_list if e not in bad)
    cols = {e: ("ECMP (1 path)" if e == 0 else str(e)) for e in evs_list}
    print(f"  {'entropy values':<28}" + "".join(f"{cols[e]:>15}" for e in evs_list))
    rows = [("all-reduce time (us)", lambda r: f"{r['last']:.1f}"),
            ("slower than the best run", lambda r: f"{r['last'] / best:.2f}x"),
            ("retransmitted packets (%)", lambda r: f"{100 * r['rtx'] / max(1, r['sent']):.1f}"),
            ("PFC pause frames", lambda r: f"{r['pfc']}")]
    for name, f in rows:
        print(f"  {name:<28}" + "".join(f"{f(res[e]):>15}" for e in evs_list))
    print(f"\n  bandwidth bound: {hops} chained transfers of {args.chunk / 1e6:g} MB at {LINK_GBPS:g} Gb/s = {hops * args.chunk * 8 / LINK_GBPS / 1e3:.0f} us")
    if bad:
        for e in bad:
            print(f"  WARNING: with {cols[e]} only {res[e]['done']} of {n_transfers} transfers finished: its all-reduce time is too small")


if __name__ == "__main__":
    main()
