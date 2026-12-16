#!/usr/bin/env python3
"""
Overlay an exercise run on the baseline.

    python3 compare.py results mine
    python3 compare.py results mine --title "reorder window 256"

Writes figures/compare_<yours>.png and prints a before/after table.  Dashed and pale = baseline, solid = yours.
One row per network size you simulated:
    left     99th-percentile FCT increase vs. number of entropy values (the headline figure, Fig. 2)
    middle   retransmitted packets (% of all sent): the go-back-N waste (Fig. 4)
    right    distribution of FCT at the highest load you simulated, for 16 entropy values (Fig. 1)
"""
import argparse
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

import plot_results as pr
import run_experiments as rx

HERE = pr.HERE
CDF_EVS = 16


def resolve(name):
    return name if os.path.isabs(name) else os.path.join(HERE, name)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("baseline")
    ap.add_argument("mine")
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    base_dir, mine_dir = resolve(args.baseline), resolve(args.mine)
    label = os.path.basename(mine_dir.rstrip("/"))
    label = label[len("results_"):] if label.startswith("results_") else label

    ideal = pr.load_ideal(base_dir)
    base, mine = pr.load_results(base_dir), pr.load_results(mine_dir)
    if not mine:
        sys.exit(f"no results in {mine_dir}; run run_experiments.py --results {label} first")
    sizes = sorted({k[0] for k in mine})
    loads = sorted({k[1] for k in mine})

    fig, axes = plt.subplots(len(sizes), 3, figsize=(14, 4.2 * len(sizes)), squeeze=False)
    for row, n in enumerate(sizes):
        evs, x = pr.ev_axis({k[2] for k in mine if k[0] == n})
        ax_p, ax_c, ax_f = axes[row]
        for load in loads:
            col = pr.LOAD_COLOR.get(load, "gray")
            if not all((n, load, e) in base and (n, load, e) in mine for e in evs):
                continue
            for d, ls, lw, al, lab in ((base, "--", 1.4, 0.55, None), (mine, "-", 2.2, 1.0, f"{load}% load")):
                ax_p.plot(x, [pr.increase_pct(d[(n, load, e)]["fct"], ideal[n], 99) for e in evs], color=col, ls=ls, lw=lw,
                          alpha=al, marker="o", ms=4, label=lab)
                ax_c.plot(x, [100 * d[(n, load, e)]["rtx"] / max(1, d[(n, load, e)]["sent"]) for e in evs], color=col,
                          ls=ls, lw=lw, alpha=al, marker="o", ms=4)
        ax_p.plot([], [], color="gray", ls="--", label="baseline (same colour, dashed)")
        for ax, t, yl in ((ax_p, f"{n} hosts: tail FCT", "p99 FCT increase (%)"),
                          (ax_c, f"{n} hosts: retransmitted packets", "% of all packets sent")):
            ax.set_xticks(x)
            ax.set_xticklabels([pr.EV_LABEL[e] for e in evs], fontsize=8.5)
            ax.set_xlabel("entropy values per flow")
            ax.set_ylabel(yl)
            ax.set_title(t, loc="left")
            ax.set_ylim(bottom=0)
        ax_p.legend(fontsize=8.5)
        # CDF at one spraying width for the highest load
        load = max(loads)
        e = CDF_EVS if (n, load, CDF_EVS) in mine else evs[-1]
        for d, ls, lw, al, lab in ((base, "--", 1.4, 0.6, "baseline"), (mine, "-", 2.2, 1.0, label)):
            if (n, load, e) in d:
                f = np.sort(d[(n, load, e)]["fct"]) / ideal[n]
                ax_f.step(f, np.arange(1, len(f) + 1) / len(f) * 100, where="post", color="#0072B2", ls=ls, lw=lw, alpha=al, label=lab)
        ax_f.axvline(1, color="black", ls="--", lw=1)
        ax_f.set_xscale("log")
        ax_f.set_xticks([1, 1.5, 2, 3, 5, 8])
        ax_f.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}x"))
        ax_f.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax_f.set_xlabel("FCT / idle-network FCT (log)")
        ax_f.set_ylabel("% of flows finished")
        ax_f.set_title(f"{n} hosts, {load}% load, {e} entropy values", loc="left")
        ax_f.legend(fontsize=8.5, loc="lower right")
    fig.suptitle(args.title or f"Exercise '{label}' vs. baseline", x=0.01, ha="left", fontsize=13, weight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    out = os.path.join(HERE, "figures", f"compare_{label}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fig.savefig(out, dpi=140)
    plt.close(fig)

    # ---- table ---------------------------------------------------------------------------------------------
    show = [e for e in (0, 4, 16, 64, 256) if any(k[2] == e for k in mine)]
    print(f"\n{'':9s}{'':24s}" + "".join(f"{('ECMP' if e == 0 else str(e) + ' EVs'):>16s}" for e in show))
    print(f"{'':33s}" + "".join(f"{'base -> yours':>16s}" for _ in show))
    for n in sizes:
        for load in loads:
            if not all((n, load, e) in base for e in show):
                continue
            rows = [
                ("p99 FCT increase (%)", lambda d, k: f"{pr.increase_pct(d[k]['fct'], ideal[n], 99):.0f}"),
                ("max FCT increase (%)", lambda d, k: f"{pr.increase_pct(d[k]['fct'], ideal[n], 100):.0f}"),
                ("retransmitted pkts (%)", lambda d, k: f"{100 * d[k]['rtx'] / max(1, d[k]['sent']):.1f}"),
                ("timeouts (all runs)", lambda d, k: f"{d[k]['rtos']}"),
                ("PFC pauses / run", lambda d, k: f"{d[k]['pfc'] / d[k]['runs']:.0f}"),
            ]
            for i, (name, f) in enumerate(rows):
                head = f"{n} hosts, {load}%" if i == 0 else ""
                print(f"{head:>18s}  {name:22s}" + "".join(f"{f(base, (n, load, e)) + ' -> ' + f(mine, (n, load, e)):>16s}" for e in show))
            print()
    bad = sum(r["unfinished"] for r in mine.values())
    if bad:
        print(f"!! {bad} flows did not finish in your runs (their FCT is missing from the statistics: tails are underestimated)")
    print(f"wrote {os.path.relpath(out, HERE)}")


if __name__ == "__main__":
    main()
