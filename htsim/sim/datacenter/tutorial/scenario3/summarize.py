#!/usr/bin/env python3
"""
Print a results directory as a table (no plots).

    python3 summarize.py results_scenario3          # ECMP and each spraying width, one row per load
    python3 summarize.py results                    # the baseline

Numbers are 'FCT increase over the idle network' (idle = one 2 MB flow alone: 176.2 us at 128 hosts), pooled over the seeds.
"""
import os
import sys

import plot_results as pr


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "results"
    d = name if os.path.isabs(name) else os.path.join(pr.HERE, name)
    data, ideal = pr.load_results(d), pr.load_ideal(d)
    if not data or not ideal:
        sys.exit(f"nothing to summarise in {d}")
    for (n, load) in sorted({(k[0], k[1]) for k in data}):
        evs = sorted(k[2] for k in data if k[:2] == (n, load))
        print(f"\n{n} hosts, {load}% of hosts sending, idle-network FCT {ideal[n]:.1f} us, {data[(n, load, evs[0])]['runs']} seeds")
        print(f"  {'entropy values':<26}" + "".join(f"{('ECMP (1 path)' if e == 0 else e):>14}" for e in evs))
        rows = [("median FCT increase (%)", lambda r: pr.increase_pct(r["fct"], ideal[n], 50), "{:.0f}"),
                ("p99 FCT increase (%)", lambda r: pr.increase_pct(r["fct"], ideal[n], 99), "{:.0f}"),
                ("retransmitted packets (%)", lambda r: 100 * r["rtx"] / max(1, r["sent"]), "{:.1f}"),
                ("PFC pause frames per run", lambda r: r["pfc"] / r["runs"], "{:.0f}")]
        for lab, f, fmt in rows:
            print(f"  {lab:<26}" + "".join(f"{fmt.format(f(data[(n, load, e)])):>14}" for e in evs))


if __name__ == "__main__":
    main()
