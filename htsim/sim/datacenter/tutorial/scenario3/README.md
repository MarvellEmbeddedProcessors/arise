# Scenario 3: reference

*The step-by-step walkthrough of this scenario (run ECMP against 16 and 256 entropy values, look at one run, the full sweep, the cost of reordering) is in [part 3 of the main README](../README.md#part-3-scenario-3-spraying-at-data-centre-scale). This page holds the reference details, and how the committed figures were made.*

![headline](figures/s3_tail_vs_evs.png)

## What you run, what was computed for you

| | what | how long |
|---|---|---|
| you run | `./run_scenario3.sh`: 128 hosts, 100% load, ECMP / 16 / 256 entropy values, 8 seeds = 25 simulations, the table. `./try_it.sh NAME ...`: the same slice after a change, compared with that baseline | 15-30 s on 2 cores |
| computed for you | `run_experiments.py` + `plot_results.py`: **3 sizes x 4 loads x 8 spraying widths = 483 simulations** and the figures in `figures/` | ~3 min on 16+ cores, ~30 min on 2: **not needed** |

```
./run_scenario3.sh                 # ECMP, 16 and 256 entropy values; a list of values is allowed: ./run_scenario3.sh 0 4 16 64 256
JOBS=4 ./run_scenario3.sh          # simulations at a time (default 2)
```

To redo the full sweep (about 180 MB in `results/`; it is what `../run_tutorial.sh` does for all three scenarios):

```
../.venv/bin/python run_experiments.py -j 16 && ../.venv/bin/python plot_results.py
```

## The experiment

| | |
|---|---|
| Network | 3-tier fat tree, radix-8 switches, 100 Gb/s links, 1 us per hop, full bisection, **64 equal-cost paths between pods**. 128, 512 or 1024 hosts (`topologies/`). |
| Traffic | a **permutation**: every host sends at most one 2 MB flow (500 packets of 4 KB) and receives at most one, all starting together. Like an all-to-all step in a collective. |
| Load | % of hosts that send (30, 50, 70, 100). In a permutation on a full-bisection fabric this is also the average link utilisation. |
| Transport | htsim RoCE: sends at line rate, **no congestion control**, PFC (lossless) in the switches, go-back-N retransmission. |
| Knob | **`-evs N`**: every packet gets a random EV from 0..N-1, which the switches hash to choose the next hop. `N = 0` is classic RoCE: one random EV per flow, i.e. one path. |
| Metric | **p99 FCT increase (%)** = (99th percentile FCT / FCT of the same flow in an empty network - 1) x 100. The empty-network FCT is 176.2 us for 2 MB at 100 Gb/s (the arithmetic of scenario 1 with 6 links and 5 switches). |

Seeds: 8 permutations at 128 hosts, 4 at 512, 3 at 1024. One directory per simulation: `results/n<hosts>_load<pct>/evs<N>_s<seed>/` with `scenario.cm`, `cmd.txt` (the exact command line; copy and paste to re-run it) and `run.out`.

| figure | shows |
|---|---|
| `s3_entropy_value.png`, `s3_reorder_window.png` | pictures for the README: what an entropy value does; why reordering is costly |
| `s3_balls_into_bins.png` | no simulation: a toy model of why one path per flow leaves some uplinks idle (not used in the walkthrough) |
| `s3_fct_cdf.png` | distribution of flow completion times at 100% load, 128 and 1024 hosts |
| `s3_tail_vs_evs.png` | the headline: p99 FCT increase against the number of entropy values, per size and load |
| `s3_cost.png` | what spraying costs a go-back-N NIC: PFC pauses, retransmissions, timeouts |
| `examples/ex3_*.png` | reference output (`compare_NAME.png`) of exercises 3.1-3.6 |

## How this relates to other spraying results

The literature lists three host-based spraying algorithms: *oblivious* (random EV per packet), *Bitmap* and *REPS* (both learn from ECN-marked ACKs). We study oblivious spraying only,
with the number of EVs as the independent variable. Differences you should know about when you compare with other work:

* **Transport.** This RoCE has PFC and go-back-N, so reordering is much more expensive than with a transport that has trimming and selective retransmission. Our absolute numbers (+76..117% at 256 EVs, 100% load)
  are therefore higher than those of such transports. Exercise 3.4 (a bigger reorder window, +25%) and 3.6 (a sender that respects the window) show how much of the gap is just the reorder window and go-back-N.
* **Chosen by us:** percentile (p99), flow size (2 MB), traffic pattern (permutation), and "load" (fraction of hosts sending).
* **Sizes.** Published curves go to tens of thousands of hosts; we stop at 1024 (3 seeds), which the simulator does in minutes. The trend over size is already visible.
* **Bitmap / REPS need ECN**, which this RoCE does not have; they are left as a stretch exercise (3.7).

## Caveats

* p99 of 300-1000 flows is a noisy statistic; we average over 3-8 permutations. The maximum is dominated by rare timeout stragglers.
* No congestion control: all senders go at line rate, so "FCT increase" mixes collisions with PFC back-pressure.
* "Load" here is the number of hosts that send, not an open-loop arrival rate.
* Single-path ECMP results depend on the hash: we use random per-flow EVs and per-switch salts, 8 seeds at 128 hosts.

## Files

| | |
|---|---|
| `run_scenario3.sh`, `summarize.py` | the 128-host slice in one command; a results directory as a table |
| `try_it.sh` | the exercise loop: rebuild, re-run the slice, overlay on the baseline (`results_scenario3/`) |
| `run_experiments.py` | builds the sweep, runs it in parallel; `-j`, `--results`, `--sizes`, `--loads`, `--evs`, `--extra`, `--drop`, `--force` |
| `scenarios.py` | permutation connection matrices (via the repo's `connection_matrices/gen_permutation.py`) and a validator |
| `plot_results.py`, `compare.py` | the figures; the exercise overlay |
| `topologies/` | `.topo` files (generated from the repo's `fat_tree_1024.topo`) |
| `exercises/solutions/` | reference patches for exercises 3.4-3.6; `figures/examples/`: reference output of exercises 3.1-3.6 |
| `results_scenario3/`, `results_NAME/`, `results/` | your baseline, your exercises, the full sweep (all git-ignored) |
