#!/usr/bin/env python3
"""Read htsim's binary log (run.dat) directly with numpy, print a few metrics and draw scenario1.png.

run.dat = a few text header lines, a line '# TRACE', then fixed-size 44-byte records:
    time (f8, seconds) | type (u4) | id (u4) | ev (u4) | val1 (f8) | val2 (f8) | val3 (f8)
idmap.txt (written by htsim next to the log) maps every id to a name such as 'SRC0->LS0(0)'.
Records used here:  ev 401 = bytes served so far by a queue (val1);  ev 500 = queue size (val1 = last, val3 = max sample).
"""
import re
import numpy as np

REC = np.dtype([("t", "<f8"), ("type", "<u4"), ("id", "<u4"), ("ev", "<u4"), ("v1", "<f8"), ("v2", "<f8"), ("v3", "<f8")])
raw = open("run.dat", "rb").read()
rec = np.frombuffer(raw[raw.index(b"# TRACE\n") + 8:], dtype=REC)
names = {int(i): n for i, n in (l.split(None, 1) for l in open("idmap.txt").read().splitlines() if l.strip())}
ids = {n.strip(): i for i, n in names.items()}
LINK_GBPS = 100.0

sender, receiver = ids["SRC0->LS0(0)"], ids["LS0->DST1(0)"]       # host 0 -> switch, switch -> host 1


def series(link, ev):
    r = rec[(rec["id"] == link) & (rec["ev"] == ev)]
    return r["t"] * 1e6, r["v1"]


def utilisation(link, window=2):
    """% of line rate, from the bytes served between samples `window` apart (2 x 10 us = 20 us)"""
    t, served = series(link, 401)
    dt = (t[window:] - t[:-window]) * 1e-6
    return t[window:], 100.0 * (served[window:] - served[:-window]) * 8 / dt / (LINK_GBPS * 1e9)


out = open("run.out").read()
fct = float(re.search(r"Flow Roce_0_1 \d+ finished at ([\d.]+)", out).group(1))
t, u = utilisation(sender)
busy = (t > 20) & (t < fct - 20)        # windows fully inside the transfer
tq, q = series(receiver, 500)
print(f"flow completion time          {fct:.3f} us                (stdout)")
print(f"goodput over the FCT          {2e6 * 8 / (fct * 1e-6) / 1e9:.1f} Gb/s              (2 MB / FCT)")
print(f"sender link utilisation       {u[busy].mean():.1f} % while sending   (binary log, bytes served per sample)")
print(f"largest queue seen            {q.max() / 1000:.1f} KB = one packet     (binary log, queue size)")
print(f"log records read              {len(rec)} from {len(names)} named objects")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    raise SystemExit(0)
plt.rcParams.update({"font.size": 11, "axes.titlesize": 12, "axes.titleweight": "bold"})
fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
for link, label, style in ((sender, "host 0 -> switch", "-"), (receiver, "switch -> host 1", "--")):
    t, u = utilisation(link)
    ax[0].plot(t, u, style, lw=2, label=label)
ax[0].axvline(fct, color="k", ls=":", lw=1)
ax[0].text(fct - 4, 30, f"flow done\n{fct:.1f} us", fontsize=10, ha="right")
ax[0].set(xlabel="time (us)", ylabel="link utilisation (%)", ylim=(0, 115), xlim=(0, 200), title="Both links run at line rate")
ax[0].legend(loc="lower left", fontsize=10)
for link, label, style in ((sender, "host 0 -> switch", "-"), (receiver, "switch -> host 1", "--")):
    t, q = series(link, 500)
    ax[1].plot(t, q / 1000, style, lw=2, label=label)
ax[1].set(xlabel="time (us)", ylabel="queue size (KB)", ylim=(0, 12), xlim=(0, 200), title="No queue builds: one packet at a time")
ax[1].legend(loc="upper right", fontsize=10)
for a in ax:
    a.grid(alpha=0.3)
fig.tight_layout()
fig.savefig("scenario1.png", dpi=150)
print("wrote scenario1.png")
