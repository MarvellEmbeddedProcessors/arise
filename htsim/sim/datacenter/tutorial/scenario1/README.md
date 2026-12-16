# Scenario 1: reference

*The step-by-step walkthrough of this scenario (run it, check 166.895 us by hand, read the binary log) is in [part 1 of the main README](../README.md#part-1-scenario-1-one-flow-host---switch---host). This page holds the reference details.*

```
 host 0 ---- 100 Gb/s, 1 us ---- switch ---- 100 Gb/s, 1 us ---- host 1        one flow: 2 MB = 500 packets of 4000 B, t = 0
```

## Files

| | |
|---|---|
| `run_scenario1.sh` | runs `htsim_roce` on the two inputs below (well under a second), prints the lines that matter from `run.out`, and analyses the binary log |
| `one_flow.topo` | the network. htsim's fat-tree loader needs at least two tiers: the second tier exists in the file, but a flow between two hosts on the same switch never uses it |
| `one_flow.cm` | the traffic: `0->1 id 1 start 0 size 2000000` (times in picoseconds, sizes in bytes) |
| `analyze_scenario1.py` | reads `run.dat` with `numpy`, prints the metrics, draws `scenario1.png` |
| `figures/s1_one_flow.png` | a copy of the figure the script draws, for the README |
| `figures/s1_topology.png` | a picture of the setup, for the README |
| `run.out`, `run.dat`, `idmap.txt`, `scenario1.png` | what a run writes (git-ignored) |

## The binary log

`-o run.dat -log util` makes htsim record, for every link, the bytes it has served and the size of its queue every 10 us.
`run.dat` is a few text header lines, a line `# TRACE`, then 44-byte records:

```
time (f8) | type (u4) | id (u4) | ev (u4) | val1 (f8) | val2 (f8) | val3 (f8)
```

`idmap.txt` (written next to the log) maps ids to names such as `SRC0->LS0(0)` (host 0 to its leaf switch). `analyze_scenario1.py` reads the file with `numpy.frombuffer` (no parser needed);
`../../../../build/parse_output run.dat -ascii` prints the same records as text.

* event 401 (`CUM_SERVED`) = bytes served so far; event 500 = queue size (`val1` last, `val3` maximum in the interval);
* utilisation = difference of bytes served / (time step x link rate): 100% while the flow is sending;
* goodput over the FCT = 2 MB x 8 / 166.895 us = 95.9 Gb/s (headers and the last packet's trip account for the gap to 100 Gb/s).

The same arithmetic as the hand calculation, for the 3-tier fat tree of scenario 3 (6 links, 5 switches between two hosts of different pods), gives 176.2 us: the idle-network FCT of the 2 MB flows there.

Exercises 1.1-1.5 change this scenario: [`../EXERCISES.md`](../EXERCISES.md).
