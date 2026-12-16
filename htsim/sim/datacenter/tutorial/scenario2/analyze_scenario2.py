#!/usr/bin/env python3
"""Utilisation of the two leaf-0 -> spine uplinks of scenario 2, read from htsim's binary log (run.dat) with numpy.

    ./run_scenario2.sh 1 --util           # runs seed 1 with -o run.dat -log util, then calls this script
    ./run_scenario2.sh 2 --util
    ./run_scenario2.sh 1 -evs 64 --util   # flags for htsim go before or after --util

Same record format as scenario 1 (see ../scenario1/analyze_scenario1.py):  ev 401 = bytes served so far by a queue,
ev 500 = queue size.  An uplink that never carried a packet writes no records at all: that is an idle link.
Writes scenario2_util.png (utilisation of both uplinks over time).
"""
import re
import sys

import numpy as np

REC = np.dtype([("t", "<f8"), ("type", "<u4"), ("id", "<u4"), ("ev", "<u4"), ("v1", "<f8"), ("v2", "<f8"), ("v3", "<f8")])
LINK_GBPS = 100.0
WINDOW_MS = (0.1, 1.2)         # both flows are sending in this window in every run (the floor is 1.3 ms)

path = sys.argv[1] if len(sys.argv) > 1 else "run.dat"
raw = open(path, "rb").read()
rec = np.frombuffer(raw[raw.index(b"# TRACE\n") + 8:], dtype=REC)
names = {}
for line in open("idmap.txt"):
    if line.strip():
        i, _, n = line.strip().partition(" ")
        names[int(i)] = n
uplink = {}                    # spine number -> id of the queue LS0->US<k>(0)
for i, n in names.items():
    m = re.fullmatch(r"LS0->US(\d+)\(0\)", n)
    if m:
        uplink[int(m.group(1))] = i


def served(link):
    r = rec[(rec["id"] == link) & (rec["ev"] == 401)]
    return r["t"] * 1e3, r["v1"]                       # time in ms, cumulative bytes


def utilisation(link):
    t, b = served(link)
    if len(t) < 2:
        return np.array([]), np.array([])
    dt = np.diff(t) * 1e-3
    u = 100.0 * np.diff(b) * 8 / dt / (LINK_GBPS * 1e9)
    return t[1:], np.clip(np.convolve(u, np.ones(3) / 3, mode="same"), 0, 100)      # 30 us moving average


print(f"utilisation of the leaf 0 -> spine uplinks, {WINDOW_MS[0]}-{WINDOW_MS[1]} ms (both flows are sending):")
series = {}
for k in sorted(uplink):
    t, u = utilisation(uplink[k])
    series[k] = (t, u)
    mean = u[(t > WINDOW_MS[0]) & (t < WINDOW_MS[1])].mean() if len(t) else 0.0
    q = rec[(rec["id"] == uplink[k]) & (rec["ev"] == 500)]
    qmax = q["v3"].max() / 1000 if len(q) else 0.0
    note = "" if len(t) else "   (no packet ever crossed it)"
    print(f"  spine {k} uplink   {mean:5.1f} % busy    largest queue {qmax:6.1f} KB{note}")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    raise SystemExit(0)
fig, ax = plt.subplots(figsize=(7, 3.4))
style = {0: ("-", 5, 0.5), 1: ("--", 2, 1.0)}
for k, (t, u) in series.items():
    ls, lw, al = style.get(k, ("-", 2, 1.0))
    if len(t):
        ax.plot(t, u, ls, lw=lw, alpha=al, label=f"spine {k} uplink")
    else:
        ax.plot([0, 4], [0, 0], ls, lw=lw, alpha=al, label=f"spine {k} uplink (idle)")
ax.set(xlabel="time (ms)", ylabel="utilisation (%)", ylim=(-3, 110), xlim=(0, 3.3), title="leaf 0 -> spine uplinks")
ax.grid(alpha=0.3)
ax.legend(loc="center right", fontsize=9)
fig.tight_layout()
fig.savefig("scenario2_util.png", dpi=140)
print("wrote scenario2_util.png")
