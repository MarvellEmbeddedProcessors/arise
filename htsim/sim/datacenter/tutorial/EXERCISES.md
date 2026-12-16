# Exercises: change the scenarios, re-measure

*The hands-on part of the [README](README.md) shows you three scenarios. Here you change them.* Scenario 1 has exercises 1.1-1.5, scenario 3 has exercises 3.1-3.7;
scenario 2 is run-only (its experiment is part of the README).

Every exercise is the same loop: **predict -> change -> run -> compare with your prediction.** Write the prediction down first; a prediction that turns out wrong is the useful part.
Each exercise below has a **? Predict** box; the answer, with the numbers we measured, is folded away. The simulator is deterministic, so your numbers should match **exactly** unless you change something else.

Before you start: `./build_tutorial.sh` has been run (README part 0). Nothing here runs a sweep: every exercise takes seconds to a minute on 2 cores.

---

# Scenario 1: one flow, host - switch - host

```
cd scenario1
./run_scenario1.sh            # prints the lines that matter from run.out, and analyses run.dat
```
Baseline: one 2 MB flow (500 packets of 4000 B), two 100 Gb/s links of 1 us, no switch latency: `Flow Roce_0_1 ... finished at 166.895`.
The hand calculation is in README part 1.3: 500 x 325.12 ns of serialisation, + 0.325 us store-and-forward, + 2 x 1 us to the receiver, + 2.01 us for the last ACK back.
Change one thing at a time in `one_flow.cm` (the traffic) or `one_flow.topo` (the network), predict the new completion time with the same arithmetic, then `./run_scenario1.sh` again.
Undo with `git checkout one_flow.cm one_flow.topo` or by editing back.

### Exercise 1.1: A flow twice as long
In `one_flow.cm` change `size 2000000` to `size 4000000`.

**? Predict.** The completion time: double, or a bit less?

<details><summary>Answer</summary>

**329.455 us.** Twice the serialisation (2 x 162.56 us); the fixed part, about 4.3 us (store-and-forward, links, ACK), stays.
</details>

### Exercise 1.2: Longer links
In the **Tier 0** block of `one_flow.topo` change `Downlink_Latency_ns 1000` to `5000` (the two host-to-switch links).

**? Predict.** How much later does the flow finish? *Hint: how many times do the last data packet and the last ACK cross each link?*

<details><summary>Answer</summary>

**182.895 us** (+16.0): both links are 4 us longer and the last packet and the last ACK both cross both links, 4 x 4 us.
</details>

### Exercise 1.3: A switch with latency
In the Tier 0 block change `Switch_Latency_ns 0` to `1000`.

**? Predict.** How much later?

<details><summary>Answer</summary>

**168.895 us** (+2.0): the last packet and the last ACK each cross the switch once.
</details>

### Exercise 1.4: A second flow in the same direction
Add a line `0->1 id 2 start 0 size 2000000` to `one_flow.cm` and change `Connections 1` to `Connections 2`.

**? Predict.** Two flows share one 100 Gb/s link. When does each finish?

<details><summary>Answer</summary>

**329.130 us** and **329.455 us**: each flow gets half of the link. (Same as exercise 1.1, because the link has to carry the same number of bytes.)
</details>

### Exercise 1.5: The second flow in the opposite direction
Instead make the second flow `1->0 id 2 start 0 size 2000000`.

**? Predict.** Links are full duplex, so the flows should not interfere... or should they? *Hint: what travels back along each flow's path?*

<details><summary>Answer</summary>

**169.409 us** for both: 2.5 us more than alone. Each flow's ACKs now share the return link with the other flow's data packets.
</details>

**Also try:** `-mtu 1500` in `run_scenario1.sh` (more packets, so more headers: **171.045 us**), or let the second flow of exercise 1.4 start later (`start 83000000`, in picoseconds = 83 us): the two flows share the link only from 83 us on,
so the first one finishes at **246.2 us** and the second at **329.8 us**.

**What to take away:** the simulator reproduces a hand calculation to the nanosecond, so a result you cannot explain is a result you should not trust yet. Everything later builds on this.

---

# Scenario 3: spraying at scale (128 hosts, 100% load)

The baseline for all of scenario 3 is what `./run_scenario3.sh` wrote (README part 3.1). If you have not run it yet:

```
cd scenario3
./run_scenario3.sh                  # ECMP, 16 and 256 entropy values, 100% load, 8 seeds: 25 simulations, about 15-30 seconds on 2 cores
```
```
128 hosts, 100% of hosts sending, idle-network FCT 176.2 us, 8 seeds
  entropy values             ECMP (1 path)            16           256
  median FCT increase (%)              105            59             9
  p99 FCT increase (%)                 357           188            76
  retransmitted packets (%)            0.0          22.4           2.9
  PFC pause frames per run            3807          1592           382
```

Now change something and compare with that baseline:

```
./try_it.sh NAME [flags]
```
`try_it.sh` rebuilds the simulator if you edited C++ (a few to 20 seconds), re-runs the same 25 simulations into `results_NAME/` (about 15-30 seconds on 2 cores; `JOBS=4 ./try_it.sh ...` if you have more),
and prints a before/after table (`baseline -> yours`) and writes `scenario3/figures/compare_NAME.png`. A few things worth knowing:

* The **ECMP column** (one path per flow, no spraying) is a control for any change that only touches spraying: it should not move.
* Re-running with no change reproduces the baseline exactly: `./try_it.sh same` prints identical numbers on both sides.
* How to read `compare_NAME.png`: dashed and pale = baseline, solid = yours. Left: p99 FCT increase vs the number of entropy values. Middle: retransmitted packets in % of all sent (the go-back-N waste). Right: CDF of flow completion times at 16 entropy values.
* The tables below show *p99 FCT increase in %*, *retransmitted packets in %* and *PFC pauses per run*, "baseline -> yours"; `try_it.sh` prints two more rows (the maximum FCT and the number of timeouts).
* Want more points on the curve? Run `./run_scenario3.sh 0 4 16 64 256` once (about 1 minute on 2 cores) to extend the baseline, then add `--evs 0 4 16 64 256` to `./try_it.sh`. The "full slice" numbers below were measured like that.

---

## Level 0: command-line knobs (nothing to edit)

### Exercise 3.1: What is the receiver's reorder buffer worth?
Spraying only works because the RoCE receiver in this simulator can buffer packets that arrive ahead of a hole (`-out_of_order`). A real "classic" RoCE NIC cannot. Remove it:
```
./try_it.sh noooo --drop=-out_of_order
```
**? Predict.** What happens to ECMP? To spraying over 16 and 256 values? *Hint: what does a receiver without a reorder buffer do with a packet that arrives ahead of a hole?*

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
                                base -> yours  base -> yours  base -> yours
128 hosts, 100%  p99 FCT (%)       357 -> 357    188 -> 2828     76 -> 1959
                 retransmitted    0.0 -> 0.0    22.4 -> 93.3    2.9 -> 92.6
                 PFC pauses/run  3807 -> 3807  1592 -> 21826   382 -> 10602
```
ECMP is unchanged (one path = no reordering = nothing to buffer). Spraying becomes a disaster: about 93% of all packets sent are retransmissions
(figure: [`scenario3/figures/examples/ex3_1_no_reorder_buffer.png`](scenario3/figures/examples/ex3_1_no_reorder_buffer.png); this run takes about 45 seconds on 2 cores).
*Why does more spraying now give a worse tail than ECMP? What does a single reordered packet cost a go-back-N sender?*
</details>

### Exercise 3.2: Let the switches pick the path: adaptive routing
```
./try_it.sh ar --extra="-strat ecmp_ar"
```
**? Predict.** If the *switches* choose the up-link by queue occupancy, does the host's entropy value still matter?

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
128 hosts, 100%  p99 FCT (%)        357 -> 9     188 -> 10      76 -> 10
                 retransmitted    0.0 -> 0.0    22.4 -> 0.0     2.9 -> 0.0
                 PFC pauses/run  3807 -> 163   1592 -> 175     382 -> 175
```
The switches now choose the up-link per flow by queue occupancy and the host's entropy value no longer matters, so the row goes **flat**: about +10% for every spraying width (at 50% load the tail
disappears too: 187 -> 2, in the full-slice measurement). At this scale switch-level adaptivity beats any oblivious host spraying.
*Why would it be worse with an all-to-all collective instead of a permutation, in a much bigger network, or with an asymmetric network? Try exercise 3.3 with `-strat ecmp_ar` as well.*
</details>

### Exercise 3.3: A degraded link
One link in the network runs at 25% of line rate:
```
./try_it.sh fail --extra="-failed 1"
```
**? Predict.** Which is hurt more by an asymmetric network: ECMP, or spraying?

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
128 hosts, 100%  p99 FCT (%)      357 -> 357    188 -> 383      76 -> 351
                 max FCT (%)      452 -> 452     216 -> 799    613 -> 919
                 retransmitted    0.0 -> 0.0    22.4 -> 24.4    2.9 -> 20.0
```
Oblivious spraying degrades: 256 EVs 76 -> **351**, 64 EVs 127 -> 404 (now worse than ECMP's 357; full slice). Plain ECMP hardly notices at 100% load (357 -> 357): only a flow that happens to be
pinned to the slow link suffers, and that is the case in 3 of the 8 seeds (such a flow takes 660-680 us instead of 360-500), which is no worse than ECMP's worst collisions.
A sprayed flow that sends 1/N of its packets through the slow link gets those packets late, for *every* flow that uses it, and a go-back-N sender cannot hide that.
Oblivious spraying is blind to asymmetry; that is what Bitmap and REPS (see exercise 3.7) are for.
*At 50% load the slow link carries 25% of a normal share, so is it even a bottleneck? Compare the 50% and 100% curves (needs `--loads 50 100` and a baseline with 50% load).* Figure: [`ex3_3_failed_link.png`](scenario3/figures/examples/ex3_3_failed_link.png)
</details>

---

## Level 1: one-line changes to the RoCE code

For the code exercises edit `htsim/sim/roce.h` / `roce.cpp`; `try_it.sh` rebuilds. A reference patch for each is in
`scenario3/exercises/solutions/` (apply from `htsim/`: `patch -p1 < sim/datacenter/tutorial/scenario3/exercises/solutions/NAME.patch`;
undo with `patch -R -p1 < ...`). Try it yourself first, and **always undo a change before the next exercise** (`git checkout ../../../roce.h ../../../roce.cpp` does it).

### Exercise 3.4: Size of the reorder window
`htsim/sim/roce.h`:
```c
#define roceMaxReorder 64
```
This is how far ahead of the first missing packet the receiver keeps packets (a bitmap, so it is NIC memory). A packet beyond the window
is dropped and NACKed once. A 64-packet window is 256 KB, more than the roughly 150 KB bandwidth-delay product of this network, yet spraying over a loaded
fabric still exceeds it (queues add reordering delay on top of the BDP).

**? Predict.** A window of 256 packets: what happens to the retransmissions and to the tail? What about 16?
```
sed -i 's/roceMaxReorder 64/roceMaxReorder 256/' ../../../roce.h && ./try_it.sh reorder256
sed -i 's/roceMaxReorder 256/roceMaxReorder 16/'  ../../../roce.h && ./try_it.sh reorder16
sed -i 's/roceMaxReorder 16/roceMaxReorder 64/'   ../../../roce.h        # put it back
```

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
128 hosts, 100%  p99 FCT (%)      357 -> 357     188 -> 77       76 -> 25
                 retransmitted    0.0 -> 0.0     22.4 -> 0.0      2.9 -> 0.0
                 PFC pauses/run  3807 -> 3807   1592 -> 1174     382 -> 368
```
Full slice (4 / 16 / 64 / 256 EVs, p99 FCT increase at 100% load):

| window (packets) | 4 EVs | 16 EVs | 64 EVs | 256 EVs | retransmitted packets at 256 EVs |
|---|---|---|---|---|---|
| 16  | 1082 | 836 | 832 | 338 | 66% |
| **64 (baseline)** | 275 | 188 | 127 | 76 | 2.9% |
| 256 | **144** | **77** | **40** | **25** | **0%** |

With a 256-packet window the retransmissions vanish completely (go-back-N never fires), and the 256-EV tail is **+25%**. Nothing about the network changed; one `#define` moved the whole curve.
*What does the window cost in a real NIC? (Memory per connection: 256 bits vs 64 bits x millions of connections.) Figures:
[`ex3_4_reorder256.png`](scenario3/figures/examples/ex3_4_reorder256.png), [`ex3_4_reorder16.png`](scenario3/figures/examples/ex3_4_reorder16.png).*
</details>

### Exercise 3.5: Random or round-robin?
Oblivious spraying picks a *random* EV per packet. Random is the worst of the stateless choices: by chance a link
gets several packets of a flow in a row. Pick the EVs in a fixed rotation instead, starting at a random place so flows do not march in lockstep.
In `RoceSrc::choose_ev()` (`roce.cpp`) change
```c
return random() % _num_evs;
```
to
```c
return (_pathid + _highest_sent) % _num_evs;
```
```
./try_it.sh rr
```
**? Predict.** Better, worse or the same at 16 and at 256 values?

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
128 hosts, 100%  p99 FCT (%)      357 -> 357    188 -> 202      76 -> 32
                 retransmitted    0.0 -> 0.0    22.4 -> 20.8     2.9 -> 1.0
```
Same hardware, same zero state, a clear gain at many EVs (full slice: 64 EVs 127 -> **101**, 256 EVs 76 -> **32**) and fewer retransmissions at every width at 100% load (9.6% at 64 EVs instead of 11.0%). At few EVs the tail does *not* improve (4 EVs: 275 -> 260; 16 EVs: 188 -> 202): one hot link is still one hot link, and at 16 EVs 4 of the 8 seeds have a flow that only the 1 ms timeout rescues (worst FCT about 1.4 ms instead of 0.5 ms), which keeps the p99 from improving.
*Would it be dangerous if all flows started on EV 0 and marched in lockstep? Replace `_pathid` by `0` and predict before you run it. (We measured:
no, 16 EVs 212, 64 EVs 103, 256 EVs 30, about the same as the random start (202, 101, 32), because the switch hashes the flow id together with the EV, so the same EV
goes to different links for different flows.)* (Figure: [`ex3_5_round_robin.png`](scenario3/figures/examples/ex3_5_round_robin.png))
</details>

---

## Level 2: a few lines of logic

### Exercise 3.6: A sender that respects the receiver's window
Exercise 3.4 showed that the damage comes from the receiver dropping packets beyond its window. The sender need not send them: allow at
most `roceMaxReorder - 1` packets in flight above the cumulative ACK. In `RoceSrc::doNextEvent()`, before the `send_packet()` call:
```c
if (_highest_sent - _last_acked >= roceMaxReorder - 1) {
    eventlist().sourceIsPending(*this, eventlist().now() + _packet_spacing);   // window full: look again one packet time later
    return;
}
```
(Careful: forgetting the re-schedule makes the source stop for ever. Returning without it is a classic event-driven-simulator bug.)
```
./try_it.sh window
```
**? Predict.** What happens to the retransmissions? To the PFC pauses? Is there a price?

<details><summary>Answer</summary>

```
                                         ECMP         16 EVs        256 EVs
128 hosts, 100%  p99 FCT (%)      357 -> 347     188 -> 73       76 -> 27
                 retransmitted    0.0 -> 0.0     22.4 -> 0.0      2.9 -> 0.0
                 PFC pauses/run  3807 -> 3074   1592 -> 214      382 -> 3
```
Retransmissions go to **0%** at every width and the 100%-load tail improves everywhere (full slice: 4 EVs 275 -> **152**, 64 EVs 127 -> **41**; about as good as exercise 3.4's 256-packet window: 25). PFC pauses at 256 EVs fall from 382 to **3** per run.
There is a price: at 50% load with 256 EVs the tail gets slightly *worse* (3 -> 5), because a flow can no longer burst ahead while the path is free.
*This turns RoCE from "line rate, no congestion control" into "line rate with a 64-packet window", the smallest step towards a real
congestion-controlled transport. What would the right window be? Use exercise 3.4 and this together: `roceMaxReorder 256` plus the window.*
Figure: [`ex3_6_window_sender.png`](scenario3/figures/examples/ex3_6_window_sender.png)
</details>

---

## Level 3: stretch (open-ended, no reference solution)

### Exercise 3.7: Make the sender notice bad paths (Bitmap / REPS)
Everything above is *oblivious*: the sender never learns which EVs are bad. The remedy in the literature is to keep a little state per EV (Bitmap, REPS). This RoCE has no ECN, but it does have signals you can use:
* `RoceSrc::processNack()` and the RTO block in `doNextEvent()` are the places where an EV can be blamed (you will need to know *which* EV;
  ACKs and NACKs are created by the sink with `set_pathid(0)` and do not echo the data packet's EV, so add a field to `RoceAck`/`RoceNack` in `rocepacket.h`);
* the PFC pause (`processPause`) tells the host the *first hop* is stopped, a congestion signal in itself.

Sketch: keep a `std::vector<uint8_t> _bad(_num_evs)` per source; blame the EV of the NACKed packet (set to 2); in `choose_ev()` skip EVs with
a non-zero entry and decrement them (that is the Bitmap idea). Does the tail in exercise 3.3 (the degraded link) improve? Does exercise 3.4's retransmission rate?
This is deliberately unverified: it is an open project.

### Ideas without a reference solution
* **Selective retransmission**: on a NACK resend only the missing packet, not everything after it (the receiver already holds the rest). Compare
  retransmitted-packet % and see how much of the cost of spraying is just go-back-N.
* **Flow size**: bigger flows are more sensitive. Change `FLOW_BYTES` in `scenario3/run_experiments.py` to 20 MB, but note this
  changes the baseline too (the ideal FCT, and the CDFs): use a new baseline name (`--results`) and compare against that. Does the EV count that is "enough" move?
* **Topology**: `scenario3/topologies/fat_tree_128.topo` has `Tiers 3` and 64 inter-pod paths. Make it oversubscribed (`Oversubscribed`) and see whether spraying still helps.
* **Scenario 1 as a measuring stick**: use it to validate a change you make to the simulator. If the 166.895 us moves when you did not mean it to, you broke something.
