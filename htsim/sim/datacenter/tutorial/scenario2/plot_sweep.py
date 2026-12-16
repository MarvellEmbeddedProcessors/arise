#!/usr/bin/env python3
"""
Turn scenario2/results/ into the scenario 2 figures (and results/summary.txt).

    python3 plot_sweep.py

    s2_hash_decides.png    completion times of a split run and a collision run (bars, floor at 1.3 ms) and the
                              utilisation of both spine uplinks over time
    s2_how_often.png       200 seeds of the same experiment: two clusters of completion times, one coin flip each
    s2_spraying.png        the same two flows with every packet sprayed over N entropy values: the 2.6 ms cluster disappears
    s2_bigger_fabric.png   H flows over H spines: the chance of a perfect split collapses, the slowdown grows; spraying
                              keeps the tail low but pays in retransmissions (the bridge to the main sweep)
"""
import glob
import math
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import parse_htsim as ph                                                 # noqa: E402

RESULTS = os.path.join(HERE, "results")
FIGDIR = os.path.join(HERE, "figures")
LINK_BPS = 100e9
SERIAL_MS = 16_000_000 * 8 / LINK_BPS * 1000          # 1.28 ms: the serialisation floor of one 16 MB flow at 100 Gb/s
BLUE, ORANGE, SKY, GREEN, GRAY, PINK = "#0072B2", "#D55E00", "#56B4E9", "#009E73", "#8E9492", "#CC79A7"
SPINE_COLOR = [BLUE, ORANGE]

plt.rcParams.update({
    "figure.dpi": 130, "savefig.dpi": 160, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.3, "legend.frameon": False,
})


# ---------------------------------------------------------------------------------------------------------------
def runs(group, pattern):
    return [ph.parse_run(p + "/run.out") for p in sorted(glob.glob(os.path.join(RESULTS, group, pattern)))]


def job_ms(rs):
    """completion time of the job = the slowest flow, in ms, per run"""
    return np.array([max(r["fct_us"]) / 1000 for r in rs])


def idle_ms():
    return ph.parse_run(os.path.join(RESULTS, "ideal", "ideal", "run.out"))["fct_us"][0] / 1000


def read_log(run_dir):
    """-> (flow_fcts_ms, {spine: (t_ms[], util[])}, {spine: max queue bytes}, pfc_pauses, rtx_pkts)
    Utilisation of a leaf-0 uplink = bytes served per 10 us sample / what the link can carry.  An uplink that never carried a
    packet writes no records: it is idle (util = 0)."""
    idmap = {}
    for line in open(os.path.join(run_dir, "idmap.txt")):
        i, _, name = line.strip().partition(" ")
        idmap[int(i)] = name
    uplink_id = {}
    for i, n in idmap.items():
        m = re.fullmatch(r"LS0->US(\d+)\(0\)", n)
        if m:
            uplink_id[i] = int(m.group(1))
    served, maxq = {}, {}
    for line in open(os.path.join(run_dir, "run.ascii"), errors="replace"):
        m = re.match(r"([\d.]+) Type QUEUE_APPROX ID (\d+) Ev CUM_SERVED Bytes (\d+)", line)
        if m and int(m.group(2)) in uplink_id:
            served.setdefault(uplink_id[int(m.group(2))], []).append((float(m.group(1)), int(m.group(3))))
            continue
        m = re.match(r"[\d.]+ Type QUEUE_APPROX ID (\d+) Ev RANGE LastQ \d+ MinQ \d+ MaxQ (\d+)", line)
        if m and int(m.group(1)) in uplink_id:
            k = uplink_id[int(m.group(1))]
            maxq[k] = max(maxq.get(k, 0), int(m.group(2)))
    h = max(uplink_id.values()) + 1
    series = {}
    for k in range(h):
        if k not in served:
            continue
        t = np.array([x[0] for x in served[k]])
        b = np.array([x[1] for x in served[k]], dtype=float)
        u = np.diff(b) * 8 / (np.diff(t) * LINK_BPS)
        u = np.convolve(u, np.ones(3) / 3, mode="same")            # 30 us moving average
        series[k] = (t[1:] * 1000, np.clip(u, 0, 1))
    r = ph.parse_run(os.path.join(run_dir, "run.out"))
    return [x / 1000 for x in r["fct_us"]], series, {k: maxq.get(k, 0) for k in range(h)}, r["pfc_pauses"], r["rtx_pkts"], h


def seeds():
    d = {}
    for line in open(os.path.join(RESULTS, "logs", "seeds.txt")):
        k, v = line.split()
        d[k] = int(v)
    return d


def save(fig, name):
    os.makedirs(FIGDIR, exist_ok=True)
    path = os.path.join(FIGDIR, name)
    fig.savefig(path)
    plt.close(fig)
    print("wrote", os.path.relpath(path, HERE))


def util_panel(ax, series, h, title, end_ms=3.3, note=None):
    # two uplinks at the same 100% would hide each other: draw spine 0 as a thick pale line, spine 1 dashed on top
    style = [dict(lw=6, alpha=0.45, ls="-"), dict(lw=1.8, alpha=1.0, ls=(0, (4, 2)))]
    for k in range(h):
        t, u = series[k] if k in series else (np.array([0, end_ms]), np.array([0.0, 0.0]))
        ax.plot(t, u * 100, color=SPINE_COLOR[k], label=f"spine {k} uplink", **style[k])
    ax.set_xlim(0, end_ms)
    ax.set_ylim(-3, 112)
    ax.set_ylabel("utilisation (%)")
    ax.set_title(title, loc="left")
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 1.28), fontsize=8.5, ncol=2, handlelength=2.6)
    if note:
        ax.text(*note[0], note[1], color=note[2], fontsize=9.5, weight="bold", ha="center", va="center")


# ---------------------------------------------------------------------------------------------------------------
def fig_a1():
    sd = seeds()
    idle = idle_ms()
    split = read_log(os.path.join(RESULTS, "logs", "ecmp_split"))
    coll = read_log(os.path.join(RESULTS, "logs", "ecmp_collision"))
    fig = plt.figure(figsize=(13, 5.6))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.45], hspace=0.62, wspace=0.22)
    ax = fig.add_subplot(gs[:, 0])
    x = np.array([0, 1, 3, 4])
    vals = sorted(split[0]) + sorted(coll[0])
    cols = [BLUE, BLUE, ORANGE, ORANGE]
    ax.bar(x, vals, color=cols, width=0.8)
    for xi, v in zip(x, vals):
        ax.text(xi, v + 0.04, f"{v:.2f} ms", ha="center", fontsize=10, weight="bold")
    ax.axhline(idle, color="black", ls="--", lw=1.3)
    ax.text(2.0, idle + 0.05, f"floor {idle:.2f} ms\n(16 MB at\n100 Gb/s)", ha="center", va="bottom", fontsize=9)
    ax.set_xticks([0.5, 3.5])
    ax.set_xticklabels([f"split run\n(seed {sd['split']}): flows on\ndifferent spines",
                        f"collision run\n(seed {sd['collision']}): both flows\non the same spine"])
    ax.set_ylabel("flow completion time (ms)")
    ax.set_ylim(0, 3.2)
    ax.grid(axis="x", visible=False)
    ax.set_title("Same two flows, same size, different hash", loc="left")
    ax.text(3.5, 2.95, "both flows equally slow:\nfairness hides the problem", ha="center", fontsize=9, color=ORANGE)
    a2 = fig.add_subplot(gs[0, 1])
    util_panel(a2, split[1], split[5], "Split: both uplinks busy", note=None)
    a3 = fig.add_subplot(gs[1, 1], sharex=a2)
    idle_spine = [k for k in range(coll[5]) if k not in coll[1]][0]
    util_panel(a3, coll[1], coll[5], "Collision: one uplink saturated, one idle",
               note=((1.4, 12 if idle_spine == 0 else 12), f"spine {idle_spine}: idle", SPINE_COLOR[idle_spine]))
    a3.set_xlabel("time (ms)")
    fig.suptitle("Scenario 2: the hash decides the completion time", x=0.01, ha="left", fontsize=13, weight="bold")
    save(fig, "s2_hash_decides.png")
    fig_a1_parts(split, coll, idle, sd)
    return split, coll, idle


def fig_a1_parts(split, coll, idle, sd):
    """The two halves of the first figure as separate pictures:
    s2_completion.png = the bars, s2_utilisation.png = the two utilisation traces."""
    fig, ax = plt.subplots(figsize=(8.2, 4.3))
    x = np.array([0, 1, 3, 4])
    vals = sorted(split[0]) + sorted(coll[0])
    ax.bar(x, vals, color=[BLUE, BLUE, ORANGE, ORANGE], width=0.8)
    for xi, v in zip(x, vals):
        ax.text(xi, v + 0.04, f"{v:.2f} ms", ha="center", fontsize=11, weight="bold")
    ax.axhline(idle, color="black", ls="--", lw=1.3)
    ax.text(2.0, idle + 0.05, f"floor {idle:.2f} ms\n(one flow alone)", ha="center", va="bottom", fontsize=10)
    ax.set_xticks([0.5, 3.5])
    ax.set_xticklabels([f"split run (seed {sd['split']}):\nflows on different spines",
                        f"collision run (seed {sd['collision']}):\nboth flows on the same spine"], fontsize=10.5)
    ax.set_ylabel("flow completion time (ms)")
    ax.set_ylim(0, 3.2)
    ax.grid(axis="x", visible=False)
    ax.set_title("Same two flows, same size, different hash", loc="left")
    fig.tight_layout()
    save(fig, "s2_completion.png")

    fig, (a2, a3) = plt.subplots(2, 1, figsize=(8.2, 4.5), sharex=True, gridspec_kw=dict(hspace=0.7))
    util_panel(a2, split[1], split[5], "Split: both uplinks busy")
    idle_spine = [k for k in range(coll[5]) if k not in coll[1]][0]
    util_panel(a3, coll[1], coll[5], "Collision: one uplink saturated, one idle",
               note=((1.4, 12), f"spine {idle_spine}: idle", SPINE_COLOR[idle_spine]))
    a3.set_xlabel("time (ms)")
    fig.subplots_adjust(top=0.84, bottom=0.12, left=0.09, right=0.98)
    save(fig, "s2_utilisation.png")


def fig_a2():
    mx = job_ms(runs("ecmp", "h2_evs0_s*"))
    idle = idle_ms()
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    bins = np.arange(1.2, 2.9, 0.05)
    ax.hist(mx[mx < 2], bins=bins, color=BLUE, label=f"split: {np.sum(mx < 2)} runs ({100 * np.mean(mx < 2):.1f}%)")
    ax.hist(mx[mx >= 2], bins=bins, color=ORANGE, label=f"collision: {np.sum(mx >= 2)} runs ({100 * np.mean(mx >= 2):.1f}%)")
    ax.axvline(idle, color="black", ls="--", lw=1.2)
    ax.text(idle + 0.02, ax.get_ylim()[1] * 0.97, "floor", fontsize=9, va="top")
    ax.set_xlabel("job completion time = slowest flow (ms)")
    ax.set_ylabel(f"number of runs (of {len(mx)} seeds)")
    ax.set_title("Two flows, two spines: completion time is a coin flip", loc="left")
    ax.legend(loc="upper center", fontsize=10)
    ax.text(0.5, -0.27, "Only the hash seed changes between runs: same topology, same flows, same sizes, no packet is ever lost.\n"
            "The probability that two flows pick the same one of two spines is 1/2.", transform=ax.transAxes,
            ha="center", va="top", fontsize=9, color="#444444")
    fig.tight_layout()
    save(fig, "s2_how_often.png")
    return mx


def fig_a3():
    idle = idle_ms()
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13, 4.4), gridspec_kw=dict(width_ratios=[1, 1.15], wspace=0.22))
    curves = [("ECMP (1 path per flow)", job_ms(runs("ecmp", "h2_evs0_s*")), ORANGE)]
    pal = {2: PINK, 4: SKY, 16: BLUE, 64: GREEN}
    for e in (2, 4, 16, 64):
        curves.append((f"{e} entropy values", job_ms(runs("spray", f"h2_evs{e}_s*")), pal[e]))
    for label, v, c in curves:
        v = np.sort(v)
        ax.step(v, np.arange(1, len(v) + 1) / len(v) * 100, where="post", color=c, lw=2.2, label=label)
    ax.axvline(idle, color="black", ls="--", lw=1.2)
    ax.set_xlabel("job completion time = slowest flow (ms)")
    ax.set_ylabel("% of runs finished")
    ax.set_title("Spraying removes the 2.6 ms cluster", loc="left")
    ax.legend(loc="lower right", fontsize=9)
    spray = read_log(os.path.join(RESULTS, "logs", "spray64_same_seed_as_collision"))
    util_panel(ax2, spray[1], spray[5], f"The collision seed ({seeds()['collision']}) with every packet sprayed over 64 values",
               end_ms=2.0)
    ax2.set_xlabel("time (ms)")
    ax2.text(1.72, 55, "both spines busy;\nthe flows finish in %.2f ms" % max(spray[0]), ha="center", fontsize=9.5)
    fig.suptitle("The same two flows, sprayed", x=0.01, ha="left", fontsize=13, weight="bold")
    fig.subplots_adjust(top=0.82, bottom=0.14, left=0.06, right=0.98)
    save(fig, "s2_spraying.png")
    return curves


def fig_a4():
    idle = idle_ms()
    hs = [2, 4, 8, 16]
    stats = {}
    for h in hs:
        for e in (0, 64):
            rs = runs("ecmp", "h2_evs0_s*") if (h == 2 and e == 0) else \
                 runs("spray", "h2_evs64_s*") if h == 2 else runs("size", f"h{h}_evs{e}_s*")
            mx = job_ms(rs) / idle
            stats[(h, e)] = dict(med=np.median(mx), p90=np.percentile(mx, 90), perfect=np.mean(mx < 1.1),
                                 rtx=100 * sum(r["rtx_pkts"] for r in rs) / max(1, sum(r["sent_pkts"] for r in rs)), n=len(rs))
    fig, axs = plt.subplots(1, 3, figsize=(14, 4.9), gridspec_kw=dict(wspace=0.3))
    ax = axs[0]
    theory = [math.factorial(h) / h ** h for h in hs]
    ax.semilogy(hs, [max(stats[(h, 0)]["perfect"], 1e-3) for h in hs], "o-", color=ORANGE, lw=2.2, label="simulated, ECMP")
    ax.semilogy(hs, theory, "s--", color="black", lw=1.2, label="theory  H! / H^H")
    ax.set_xticks(hs)
    ax.set_xlabel("flows H = spines H")
    ax.set_ylabel("runs where every flow gets its own spine")
    ax.set_ylim(5e-4, 1.5)
    ax.set_title("A perfect hash split gets rare", loc="left")
    ax.legend(fontsize=9, loc="upper right")
    ax.text(16, 1.2e-3, "0 of 100 runs", fontsize=8.5, ha="right", color=ORANGE)
    ax = axs[1]
    for e, c, lab in ((0, ORANGE, "ECMP"), (64, GREEN, "sprayed, 64 entropy values")):
        med = [stats[(h, e)]["med"] for h in hs]
        p90 = [stats[(h, e)]["p90"] for h in hs]
        ax.plot(hs, med, "o-", color=c, lw=2.2, label=f"{lab}: median")
        ax.plot(hs, p90, "o:", color=c, lw=1.6, label=f"{lab}: 90th percentile")
    ax.axhline(1, color="black", ls="--", lw=1.2)
    ax.set_xticks(hs)
    ax.set_xlabel("flows H = spines H")
    ax.set_ylabel("job completion time / floor")
    ax.set_title("ECMP slowdown = flows on the busiest spine", loc="left")
    ax.legend(fontsize=8.5, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    ax = axs[2]
    ax.bar(range(len(hs)), [stats[(h, 64)]["rtx"] for h in hs], color=GREEN, width=0.6)
    for i, h in enumerate(hs):
        ax.text(i, stats[(h, 64)]["rtx"] + 0.8, f"{stats[(h, 64)]['rtx']:.1f}%", ha="center", fontsize=10, weight="bold")
    ax.set_xticks(range(len(hs)))
    ax.set_xticklabels(hs)
    ax.set_xlabel("flows H = spines H")
    ax.set_ylabel("retransmitted packets (% of sent)")
    ax.set_ylim(0, 60)
    ax.grid(axis="x", visible=False)
    ax.set_title("But sprayed packets arrive out of order", loc="left")
    fig.suptitle("A bigger fabric: more ways to collide, and more reordering when you spray", x=0.01, ha="left", fontsize=13, weight="bold")
    fig.subplots_adjust(top=0.82, bottom=0.30, left=0.06, right=0.98)
    save(fig, "s2_bigger_fabric.png")
    return stats


# ---------------------------------------------------------------------------------------------------------------
def summary(split, coll, idle, mx, curves, stats):
    L = []
    L.append(f"floor (one flow alone): {idle:.3f} ms; serialisation of 16 MB at 100 Gb/s: {SERIAL_MS:.3f} ms")
    L.append("")
    L.append("Scenario 2, two logged runs (flows 0->2 and 1->3):")
    for name, r in (("split", split), ("collision", coll)):
        fcts, series, maxq, pfc, rtx, h = r
        util = {k: (float(np.mean(series[k][1][(series[k][0] > 0.1) & (series[k][0] < 1.2)])) if k in series else 0.0) for k in range(h)}
        L.append(f"  {name:10s} FCTs {sorted(round(x, 3) for x in fcts)} ms | mean util 0.1-1.2 ms: " +
                 ", ".join(f"spine{k} {100 * util[k]:.0f}%" for k in range(h)) +
                 f" | uplink queue high-water: " + ", ".join(f"spine{k} {maxq[k] // 1000} KB" for k in range(h)) +
                 f" | PFC pauses {pfc} | retransmitted packets {rtx}")
    L.append("")
    L.append(f"Scenario 2, {len(mx)} seeds: split {np.sum(mx < 2)} ({100 * np.mean(mx < 2):.1f}%), collision {np.sum(mx >= 2)} ({100 * np.mean(mx >= 2):.1f}%); "
             f"split median {np.median(mx[mx < 2]):.3f} ms, collision median {np.median(mx[mx >= 2]):.3f} ms")
    L.append("")
    L.append("2 flows over 2 spines, job completion time (slowest flow), ms:")
    for label, v, _ in curves:
        L.append(f"  {label:26s} median {np.median(v):.2f}  mean {np.mean(v):.2f}  90th pct {np.percentile(v, 90):.2f}  worst {np.max(v):.2f}")
    L.append("")
    L.append("H flows over H spines, job completion / floor (100 seeds; H=2: all 200):")
    for h in (2, 4, 8, 16):
        for e in (0, 64):
            s = stats[(h, e)]
            L.append(f"  H={h:2d} {'ECMP   ' if e == 0 else 'spray64'}  median {s['med']:.2f}x  p90 {s['p90']:.2f}x  "
                     f"perfect split {100 * s['perfect']:.0f}%  retransmitted {s['rtx']:.1f}%")
    text = "\n".join(L)
    with open(os.path.join(RESULTS, "summary.txt"), "w") as f:
        f.write(text + "\n")
    print("\n" + text)


def main():
    split, coll, idle = fig_a1()
    mx = fig_a2()
    curves = fig_a3()
    stats = fig_a4()
    summary(split, coll, idle, mx, curves, stats)


if __name__ == "__main__":
    main()
