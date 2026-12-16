# Scenario 2: reference

*The step-by-step walkthrough of this scenario (run two flows twice, see the idle spine, a coin flip over 200 seeds, spraying) is in [part 2 of the main README](../README.md#part-2-scenario-2-two-flows-two-spines-the-hash-decides). This page holds the reference details, and how the committed figures were made.*

```
 host0 ─┐                  ┌─ spine0 ─┐                 ┌─ host2          flows: 0 -> 2 and 1 -> 3
        leaf0 ── 100G ─────┤          ├──── 100G ── leaf1                 16 MB each = 4000 packets of 4000 B
 host1 ─┘                  └─ spine1 ─┘                 └─ host3          all links 100 Gb/s, 1 us
```

Two elephant RoCE flows of the same size start together across a fabric with two equal spines. Classic RoCE uses static ECMP: the switches hash the flow once and it stays on that spine for its whole life.
**Nothing else changes between runs**: same topology, same flow size, same (absent) congestion control. Only the hash seed.

## What you run, what was computed for you

| | what | how long |
|---|---|---|
| you run | `./run_scenario2.sh SEED [-evs N] [--util]`: one run, prints the flow completion times and the job completion time (the slower flow) | under a second |
| computed for you | `run_sweep.py` + `plot_sweep.py`: 1601 simulations (200 seeds for H=2, 100 for H=4, 8, 16, with and without spraying) and the five figures in `figures/` | ~20 s on 16 cores, ~3 min on 2: **not needed** |

To redo the sweep (it writes `results/`, about 70 MB, and `results/summary.txt` with every number quoted in the README):

```
../.venv/bin/python run_sweep.py -j 2        # --quick for fewer seeds
../.venv/bin/python plot_sweep.py            # figures/s2_*.png and results/summary.txt
```

Every simulation is a directory under `results/` with `cmd.txt`, `scenario.cm` and `run.out`. The three runs that are logged for utilisation (`results/logs/`) were run with `-log util`.

| figure | shows |
|---|---|
| `s2_fabric.png` | a picture of the setup (2 leaves, 2 spines, 4 hosts), for the README |
| `s2_hash_decides.png` | the split run and the collision run: completion times and the utilisation of both spine uplinks over time (`s2_completion.png` and `s2_utilisation.png` are its two halves) |
| `s2_how_often.png` | 200 seeds: 91 splits (45.5%) at 1.309 ms, 109 collisions (54.5%) at 2.610 ms |
| `s2_spraying.png` | ECDF of the job completion time for 1 (ECMP), 2, 4, 16, 64 entropy values; and the collision seed sprayed over 64 values |
| `s2_bigger_fabric.png` | H flows over H spines: odds of a perfect split, ECMP slowdown, retransmissions caused by spraying (not used in the walkthrough) |

## Files

| | |
|---|---|
| `run_scenario2.sh` | one run, one seed; flags after the seed go to `htsim_roce`; `--util` also logs the link utilisation and analyses it |
| `analyze_scenario2.py` | reads `run.dat` with `numpy`: utilisation and largest queue of the two leaf-0 uplinks, draws `scenario2_util.png` |
| `two_flows.cm`, `topologies/` | the traffic of the two-flow experiment; `leafspine_h{2,4,8,16}.topo` (generated) |
| `run_sweep.py`, `plot_sweep.py` | the sweep and the figures |
| `figures/` | the committed figures |
| `results/` | one directory per run (git-ignored) |

## Caveats

* 200 seeds (H=2) and 100 seeds (H=4, 8, 16) are samples; percentages are sample frequencies (+-3.5 points for 200 seeds).
* The "hash" is a per-flow random entropy value plus a per-switch salt, so a seed changes who collides, which is what a real fabric does when flows (queue pairs) come and go.
* "Utilisation" is bytes served by the leaf-to-spine port per 10 us sample, divided by the link capacity (100 Gb/s). The first/last 10-20 us of each run are ramp-up and tail.
* The fabric is non-blocking: 100 Gb/s hosts and 100 Gb/s uplinks, so a spine uplink only saturates when two flows share it.
* No congestion control (as in the rest of the tutorial): senders always go at line rate and PFC does the throttling. This scenario does not say what a congestion-control scheme would change.
* Spraying uses oblivious random EVs per packet. Real implementations (REPS, bitmap) learn which EVs are good; they are not modelled.

## Changes to the simulator (all scenarios)

The tutorial needed a few changes to the shared simulator files. Nothing changes for a run that does not use the new options.

* `main_roce.cpp`: `-log util` (per-uplink utilisation, sampled every 10 us; adds a `CUM_SERVED` cumulative-bytes record to `loggers.cpp`/`loggertypes.h`, written by `QueueLoggerSampling`; utilisation is then `d(bytes) * 8 / (dt * link rate)`; off unless asked for);
  new option `-evs N`; the end-of-run summary also prints `Sent:` and `NACKs:` totals, the number of `PFC pause frames:` (a new counter in `queue_lossless_input.cpp/.h`) and of `RTOs:`.
* `roce.cpp/.h`: `choose_ev()` picks the EV of each packet (`RoceSrc::_num_evs`, set by `-evs`; 0 keeps the old behaviour exactly).
* `roce.cpp`: **a retransmission timeout** (1 ms, `RoceSrc::setMinRTO`). Without it a flow whose last NACK was dropped hangs for ever; with spraying that happened in 9 of the 224 sprayed 128-host simulations (one flow each).
  The sink drops a packet that is more than 64 ahead of the cumulative ACK and NACKs *only the first time*.
* `roce.cpp`: the NACK counter was incremented twice per NACK; the sink's "ooo count" debug prints are silenced unless the connection is being logged.
* `roce.cpp`: `RoceSrc::connect()` converted the start time of a flow from microseconds to picoseconds a second time, although connection matrices store `start` in picoseconds already. Flows that start at 0 never noticed; a flow with `start 83000000` (an optional variation of exercise 1.4) would have started after 83 seconds.
* `fat_tree_topology.cpp`: with `-topo`, `FatTreeTopologyCfg::initialize()` reset the queue sizes that `-q` had just set to 0, so `htsim_roce -topo ... -q N` stopped with `Missing queue_up for tier 0`. The other binaries (`htsim_uec` ...) set the queue sizes again afterwards and are not affected.

Runs without `-evs` behave exactly as before these changes: we ran the 564 non-spraying simulations of scenarios 2 and 3 (ECMP, no `-evs`) with and without them (the unpatched simulator plus only the `-topo` fix, which is needed to read the topology files at all) and compared the flow completion times, retransmissions and PFC pause counts: identical.
(The two `-log util` runs of scenario 2 cannot run on the unpatched simulator and are not part of the comparison.)
