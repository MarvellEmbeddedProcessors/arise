#!/usr/bin/env python3
"""
Traffic ("connection matrices") for the RoCE spraying tutorial.

A connection matrix (".cm") tells htsim who sends how much to whom and when:

    Nodes 128
    Connections 64
    5->77 id 1 start 0 size 2000000
    ...

`start` is in picoseconds, `size` in bytes.

Workload: a *permutation*.  Every sending host sends one 2 MB message to a different host and every host receives
at most one message, so no receiver link is oversubscribed.  Any slowdown therefore comes from the *network core*:
flows that share a link although other links sit idle (ECMP collisions) and the pause frames (PFC) these cause.
That is a faithful model of the all-to-all / data-parallel phases of AI training (each GPU ships its shard to one peer).

"Load" is the percentage of hosts that send (a random subset), which is also the average load of every link
in a full-bisection network.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GEN_PERMUTATION = os.path.join(HERE, "..", "..", "connection_matrices", "gen_permutation.py")


def make_permutation(path, nodes, load_pct, seed, size=2_000_000):
    """The repo's own generator: `conns` random (src, dst) pairs, all starting at t=0."""
    conns = max(1, round(nodes * load_pct / 100))
    subprocess.run([sys.executable, GEN_PERMUTATION, path, str(nodes), str(conns), str(size), "0", str(seed)],
                   check=True, stdout=subprocess.DEVNULL)
    validate_cm(path, nodes, conns)
    return path


def make_single_flow(path, nodes, size=2_000_000):
    """One flow between hosts in different pods on an idle network: the reference ('ideal') FCT."""
    with open(path, "w") as f:
        f.write(f"Nodes {nodes}\nConnections 1\n0->{nodes - 1} id 1 start 0 size {size}\n")
    return path


def read_cm(path):
    flows = []
    with open(path) as f:
        nodes = int(f.readline().split()[1])
        conns = int(f.readline().split()[1])
        for line in f:
            line = line.split()
            if not line:
                continue
            src, dst = line[0].split("->")
            flows.append(dict(src=int(src), dst=int(dst), start=int(line[line.index("start") + 1]),
                              size=int(line[line.index("size") + 1])))
    return nodes, conns, flows


def validate_cm(path, nodes, expect_conns=None):
    """htsim only checks the node count; make sure the matrix is really a permutation."""
    n, conns, flows = read_cm(path)
    assert n == nodes, f"{path}: Nodes {n} != {nodes}"
    assert conns == len(flows), f"{path}: header says {conns} connections, file has {len(flows)}"
    if expect_conns is not None:
        assert conns == expect_conns, f"{path}: {conns} connections, expected {expect_conns}"
    assert len({f['src'] for f in flows}) == len(flows), f"{path}: a host sends twice"
    assert len({f['dst'] for f in flows}) == len(flows), f"{path}: a host receives twice (that would be an incast)"
    assert all(f['src'] != f['dst'] for f in flows), f"{path}: a host sends to itself"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="write a permutation connection matrix")
    ap.add_argument("out")
    ap.add_argument("--nodes", type=int, default=128)
    ap.add_argument("--load", type=int, default=100, help="percent of hosts that send")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    make_permutation(a.out, a.nodes, a.load, a.seed)
    print(f"wrote {a.out}")
