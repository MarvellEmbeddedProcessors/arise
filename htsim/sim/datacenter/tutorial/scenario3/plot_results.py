#!/usr/bin/env python3
"""
Turn results/ into the tutorial figures.

    python3 plot_results.py       ->  figures/*.png  and  results/summary.csv

    s3_balls_into_bins.png  no simulation: why would more entropy values balance load better? (balls into bins)
    s3_fct_cdf.png          the first look: distribution of flow completion times, one path per flow vs sprayed
    s3_tail_vs_evs.png      HEADLINE: tail FCT increase vs. number of entropy values, per network size and load
    s3_cost.png             what spraying costs a go-back-N RoCE NIC: pause frames, retransmissions, timeouts
"""
import csv
import glob
import os
import sys
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))   # parse_htsim.py is shared with scenario 2
import parse_htsim as ph
import run_experiments as rx

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
FIGDIR = os.path.join(HERE, "figures")

EV_LABEL = {0: "ECMP\n(1 path)", 2: "2", 4: "4", 8: "8", 16: "16", 32: "32", 64: "64", 256: "256"}
LOAD_COLOR = {30: "#56B4E9", 50: "#009E73", 70: "#E69F00", 100: "#D55E00"}      # Okabe-Ito
SIZE_STYLE = {128: dict(color="#0072B2", marker="o"), 512: dict(color="#CC79A7", marker="s"),
              1024: dict(color="#D55E00", marker="^")}
EV_COLOR = {0: "#D55E00", 4: "#CC79A7", 16: "#0072B2", 64: "#56B4E9", 256: "#009E73"}

plt.rcParams.update({
    "figure.dpi": 130, "savefig.dpi": 160, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.3,
    "legend.frameon": False,
})


# ---------------------------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------------------------
def load_ideal(results=RESULTS):
    """idle-network FCT (us) per network size: 2 MB over 6 hops at 100 Gb/s"""
    out = {}
    for d in glob.glob(os.path.join(results, "ideal_n*")):
        n = int(d.rsplit("_n", 1)[1])
        fct = ph.parse_run(os.path.join(d, "run.out"))["fct_us"]
        if not fct:
            sys.exit(f"{d}/run.out has no finished flow (its output is incomplete): run run_experiments.py again, it redoes broken runs")
        out[n] = fct[0]
    return out


def load_results(results=RESULTS):
    """-> {(nodes, load, evs): dict(fct=np.array pooled over seeds, runs=n, rtos, nacks, pfc, rtx, sent, flows, unfinished)}"""
    data = {}
    for d in sorted(glob.glob(os.path.join(results, "n*_load*"))):
        n, load = (int(x) for x in os.path.basename(d)[1:].split("_load"))
        by_evs = defaultdict(list)
        for r in sorted(glob.glob(os.path.join(d, "evs*_s*"))):
            evs = int(os.path.basename(r)[3:].split("_s")[0])
            out = os.path.join(r, "run.out")
            if os.path.exists(out):
                by_evs[evs].append(ph.parse_run(out))
        for evs, runs in by_evs.items():
            data[(n, load, evs)] = dict(
                fct=np.concatenate([r["fct_us"] for r in runs]), runs=len(runs),
                rtos=sum(r["rtos"] for r in runs), nacks=sum(r["nacks"] for r in runs),
                pfc=sum(r["pfc_pauses"] for r in runs), rtx=sum(r["rtx_pkts"] for r in runs),
                sent=sum(r["sent_pkts"] for r in runs), flows=sum(r["flows"] for r in runs),
                unfinished=sum(r["unfinished"] for r in runs))
    return data


def increase_pct(fct, ideal, q):
    """'FCT increase (%)' of the q-th percentile flow relative to the idle network (nan if no flow of this configuration finished)"""
    if len(fct) == 0:
        return float("nan")
    return (np.percentile(fct, q) / ideal - 1) * 100


def ev_axis(evs_present):
    evs = [e for e in rx.EVS if e in evs_present]
    return evs, np.arange(len(evs))


# ---------------------------------------------------------------------------------------------
# fig 0: intuition without simulation
# ---------------------------------------------------------------------------------------------
def fig_intuition(trials=4000, uplinks=8, hosts=8, seed=0):
    """A ToR has `hosts` hosts and `uplinks` uplinks.  Every active host's flow is cut into E equal pieces and each
    piece is hashed to a random uplink.  How loaded is the busiest uplink (1.0 = perfectly balanced at 100% load)?"""
    rng = np.random.RandomState(seed)
    evs = [1, 2, 4, 8, 16, 32, 64, 256]
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw=dict(width_ratios=[1.15, 1]))
    for load in (50, 100):
        active = int(hosts * load / 100)
        mean_max = []
        for e in evs:
            x = rng.randint(0, uplinks, size=(trials, active, e))                  # uplink of every piece
            counts = np.zeros((trials, uplinks))
            for u in range(uplinks):
                counts[:, u] = (x == u).sum(axis=(1, 2))
            mean_max.append((counts.max(axis=1) / e).mean())                       # in units of "one flow"
        ax.plot(range(len(evs)), mean_max, marker="o", color=LOAD_COLOR[load], lw=2,
                label=f"{load}% of the hosts send ({active} flows on {uplinks} uplinks)")
    ax.axhline(1.0, color="black", ls="--", lw=1)
    ax.text(len(evs) - 1, 1.03, "perfect balance at 100% load", ha="right", fontsize=8.5)
    ax.axhline(0.5, color=LOAD_COLOR[50], ls=":", lw=1.2)
    ax.text(len(evs) - 1, 0.435, "perfect balance at 50% load", ha="right", fontsize=8.5, color=LOAD_COLOR[50])
    ax.set_xticks(range(len(evs)))
    ax.set_xticklabels([str(e) for e in evs])
    ax.set_xlabel("pieces each flow is cut into = entropy values per flow")
    ax.set_ylabel("load on the busiest uplink\n(flow rates; the link rate is 1)")
    ax.set_title("Hashing balls into bins: more pieces, flatter load", loc="left")
    ax.legend(fontsize=8.5, loc="upper right")
    # right: one random draw of the 8 flows, as a picture
    rng = np.random.RandomState(3)
    for k, (e, xoff) in enumerate(((1, 0.0), (64, 1.15))):
        counts = np.zeros(uplinks)
        for _ in range(hosts):
            counts += np.bincount(rng.randint(0, uplinks, size=e), minlength=uplinks) / e
        ax2.bar(np.arange(uplinks) + xoff * (uplinks + 1), counts, color="#D55E00" if e == 1 else "#009E73", width=0.8)
        ax2.text(xoff * (uplinks + 1) + (uplinks - 1) / 2, 4.55, "ECMP: each flow on ONE uplink" if e == 1 else
                 "each flow cut into 64 pieces", ha="center", fontsize=9, color="#D55E00" if e == 1 else "#009E73",
                 weight="bold")
    ax2.axhline(1, color="black", ls="--", lw=1)
    ax2.set_xticks([])
    ax2.set_ylim(0, 5.0)
    ax2.set_ylabel("load per uplink (1 = one flow's rate)")
    ax2.set_title("One draw: 8 flows, 8 uplinks", loc="left")
    ax2.grid(axis="x", visible=False)
    fig.text(0.01, 0.005, "Toy model of ONE leaf switch's uplinks (ignores PFC, queues, the second hop). The simulation "
             "(Fig. 1-4) tests whether the real network behaves like this.", fontsize=8, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    return save(fig, "s3_balls_into_bins.png")


# ---------------------------------------------------------------------------------------------
# fig 1: FCT distributions
# ---------------------------------------------------------------------------------------------
def fig_cdf(data, ideal, load=100, sizes=(128, 1024), evs_shown=(0, 4, 16, 64, 256)):
    sizes = [n for n in sizes if (n, load, 0) in data]
    fig, axes = plt.subplots(1, len(sizes), figsize=(5.8 * len(sizes), 4.6), squeeze=False)
    for ax, n in zip(axes[0], sizes):
        for e in evs_shown:
            if (n, load, e) not in data:
                continue
            f = np.sort(data[(n, load, e)]["fct"]) / ideal[n]
            y = np.arange(1, len(f) + 1) / len(f) * 100
            ax.step(f, y, where="post", color=EV_COLOR[e], lw=2,
                    label="ECMP: one path per flow" if e == 0 else f"{e} entropy values")
        ax.axvline(1, color="black", ls="--", lw=1)
        ax.set_xscale("log")
        ax.set_xticks([1, 1.5, 2, 3, 5, 8])
        ax.get_xaxis().set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}x"))
        ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax.set_xlabel("flow completion time / idle-network time (log)")
        ax.set_ylabel("% of flows finished")
        ax.set_title(f"{n} hosts, {load}% of them sending", loc="left")
        ax.set_ylim(0, 101)
    axes[0][0].legend(loc="lower right", fontsize=9)
    fig.suptitle("Same traffic (a random permutation of 2 MB flows, no receiver is oversubscribed), only the way a "
                 "flow picks its paths differs", x=0.01, ha="left", fontsize=11.5, weight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return save(fig, "s3_fct_cdf.png")


# ---------------------------------------------------------------------------------------------
# fig 2: the headline
# ---------------------------------------------------------------------------------------------
def fig_tail(data, ideal):
    sizes = sorted({k[0] for k in data})
    fig, axes = plt.subplots(1, len(sizes), figsize=(4.6 * len(sizes) + 0.4, 4.7), sharey=True, squeeze=False)
    for ax, n in zip(axes[0], sizes):
        evs, x = ev_axis({k[2] for k in data if k[0] == n})
        for load in sorted({k[1] for k in data if k[0] == n}):
            y = [increase_pct(data[(n, load, e)]["fct"], ideal[n], 99) for e in evs]
            ax.plot(x, y, color=LOAD_COLOR[load], marker="o", lw=2, ms=5, label=f"{load}% load")
        ax.axhline(0, color="black", lw=1)
        ax.set_xticks(x)
        ax.set_xticklabels([EV_LABEL[e] for e in evs], fontsize=8.5)
        ax.set_xlabel("entropy values per flow (path choices)")
        ax.set_title(f"{n} hosts", loc="left")
    axes[0][0].set_ylabel("99th-percentile FCT increase (%)\nvs. an idle network")
    axes[0][0].legend(fontsize=9, loc="upper right")
    ymax = axes[0][0].get_ylim()[1]
    axes[0][0].set_ylim(-0.03 * ymax, ymax)
    fig.suptitle("The more paths a flow is sprayed across, the lower the tail  (RoCE, PFC, go-back-N with a 64-packet reorder window)",
                 x=0.01, ha="left", fontsize=11.5, weight="bold")
    n_seeds = {n: rx.SEEDS[n] for n in sizes}
    fig.text(0.01, 0.005, "99th percentile of all flows pooled over seeds (" + ", ".join(f"{n} hosts: {s}" for n, s in n_seeds.items())
             + " seeds). 2 MB flows; ideal = 176 us.", fontsize=8, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 0.93))
    return save(fig, "s3_tail_vs_evs.png")


# ---------------------------------------------------------------------------------------------
# fig 4: the cost of spraying
# ---------------------------------------------------------------------------------------------
def fig_cost(data, load=100):
    sizes = sorted({k[0] for k in data if k[1] == load})
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.3))
    for n in sizes:
        evs, x = ev_axis({k[2] for k in data if k[0] == n and k[1] == load})
        st = SIZE_STYLE[n]
        d = [data[(n, load, e)] for e in evs]
        axes[0].plot(x, [r["pfc"] / max(1, r["flows"]) for r in d], lw=2, label=f"{n} hosts", **st)
        axes[1].plot(x, [100 * r["rtx"] / max(1, r["sent"]) for r in d], lw=2, **st)
        axes[2].plot(x, [100 * r["rtos"] / max(1, r["flows"]) for r in d], lw=2, **st)
    titles = ["PFC pause frames per flow", "retransmitted packets (% of all sent)", "flows that hit a retransmission timeout (%)"]
    notes = ["fewer collisions -> queues stay short -> PFC rarely fires",
             "reordering larger than the receiver's window -> NACK -> go-back-N",
             "dropped beyond the window, never re-NACKed: 1 ms timer"]
    for ax, t, nt in zip(axes, titles, notes):
        evs, x = ev_axis({k[2] for k in data})
        ax.set_xticks(x)
        ax.set_xticklabels([EV_LABEL[e] for e in evs], fontsize=8.5)
        ax.set_xlabel("entropy values per flow\n" + nt, fontsize=9)
        ax.set_title(t, loc="left", fontsize=10.5)
        ax.set_ylim(bottom=0)
    axes[0].legend(fontsize=9)
    fig.suptitle(f"The price of spraying with a go-back-N NIC ({load}% load): few paths means more reordering than balance",
                 x=0.01, ha="left", fontsize=11.5, weight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return save(fig, "s3_cost.png")


def save(fig, name):
    os.makedirs(FIGDIR, exist_ok=True)
    path = os.path.join(FIGDIR, name)
    fig.savefig(path)
    plt.close(fig)
    print("wrote", os.path.relpath(path, HERE))
    return path


def write_summary(data, ideal):
    path = os.path.join(RESULTS, "summary.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["hosts", "load_pct", "evs", "flows", "median_incr_pct", "p99_incr_pct", "max_incr_pct", "rtos",
                    "nacks_per_run", "pfc_pauses_per_run", "retransmitted_pct", "unfinished"])
        for (n, load, e) in sorted(data):
            r = data[(n, load, e)]
            w.writerow([n, load, e, r["flows"], f"{increase_pct(r['fct'], ideal[n], 50):.1f}",
                        f"{increase_pct(r['fct'], ideal[n], 99):.1f}", f"{increase_pct(r['fct'], ideal[n], 100):.1f}",
                        r["rtos"], f"{r['nacks'] / r['runs']:.0f}", f"{r['pfc'] / r['runs']:.0f}",
                        f"{100 * r['rtx'] / max(1, r['sent']):.1f}", r["unfinished"]])
    print("wrote", os.path.relpath(path, HERE))


def main():
    data, ideal = load_results(), load_ideal()
    if not data or not ideal:
        sys.exit("no results found, run run_experiments.py first")
    bad = sum(r["unfinished"] for r in data.values())
    empty = sorted(k for k, r in data.items() if len(r["fct"]) == 0)
    if bad or empty:
        print(f"WARNING: {bad} flows did not finish within the simulated time; tail statistics are underestimated")
        if empty:
            print(f"WARNING: no flow finished at all in {len(empty)} configuration(s), (hosts, load, entropy values), e.g. {empty[:3]}: "
                  "those points are left out of the figures and shown as nan in summary.csv")
        print("         If you did not change the simulator, the output of some runs is incomplete (most often the disk filled up while many\n"
              "         simulations wrote at once: check `df -h .`).  Free some space and run run_experiments.py again (or ../run_tutorial.sh):\n"
              "         broken runs are detected and redone, complete ones are kept.")
    import matplotlib.ticker  # noqa: F401
    write_summary(data, ideal)
    fig_intuition()
    fig_cdf(data, ideal)
    fig_tail(data, ideal)
    fig_cost(data)


if __name__ == "__main__":
    import matplotlib.ticker  # noqa: F401
    main()
