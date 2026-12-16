# RoCE and the number of paths: how much does packet spraying help?

*A hands-on tutorial on network simulation with htsim.*

RoCE (RDMA over Converged Ethernet) is what many AI clusters run today. A classic RoCE transfer is pinned to **one path** by the switches' ECMP hash,
so when several large transfers start together they can collide on one link while other links sit idle. The cure is **packet spraying**: send each packet
with a different *entropy value* (EV, think UDP source port) so that one transfer is spread over many paths.

> **The question of this tutorial:** if a RoCE flow may use *N* different paths, how much does the tail of the flow completion time shrink with *N*, and what does it cost?

## How to use this page

Follow along from start to finish with a terminal. Everything you need for the tutorial is here: the commands, the output you should see, the plots, and what they mean.

* **Run it**: a command to type in the terminal. All commands are copy-paste safe.
* **You should see**: the output of that command. The simulator is deterministic, so your numbers should match **exactly**.
* **What this tells us**: the conclusion, usually next to a plot.
* **? Question**: stop and answer before you read on (say it out loud, or write it down). A prediction that turns out wrong is the useful part.

If you fall behind, nothing is lost: the parts are independent, so you can skip ahead. Each part starts with a `cd` that continues from the previous part (`cd ../scenario2`);
if you are somewhere else, go to the tutorial folder first and drop the `../`. The figures that come from big sweeps (hundreds of simulations) are  
**already computed**, you do not run those.

| Part                                                                                        | What you do                                                                             | Time                |
| ------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ------------------- |
| [0. Set up](#part-0-set-up)                                                                 | build the simulator, learn what a run is made of                                        | ~5 min (+ build)    |
| [1. Scenario 1: one flow](#part-1-scenario-1-one-flow-host---switch---host)                 | run one flow, check the result **by hand**, read the binary log                         | ~15 min             |
| [2. Scenario 2: the hash decides](#part-2-scenario-2-two-flows-two-spines-the-hash-decides) | two identical flows, two spines: a coin flip decides the completion time; then spraying | ~25 min             |
| [3. Scenario 3: spraying at scale](#part-3-scenario-3-spraying-at-data-centre-scale)        | 128 hosts: how many paths does a flow need, and what does reordering cost?              | ~25 min             |
| [4. AI scale](#part-4-connecting-this-to-ai-scale) | a collective is flows with dependencies; one all-reduce experiment; training traces and system simulators | ~15 min |
| [5. Your turn](#part-5-your-turn-exercises) | change one thing, predict, re-run, compare | as long as you like |

---

## Part 0: Set up

### 0.1 Build the simulator

You need a C++ compiler, `cmake` and `python3`. If you have not cloned the repository yet:

```
git clone -b tutorial https://github.com/MarvellEmbeddedProcessors/arise.git
cd arise/htsim/sim/datacenter/tutorial
```

**Run it** (from the tutorial folder, the one that contains this README):

```
./build_tutorial.sh
```

This compiles the simulator `htsim_roce` and the log parser `parse_output` (a minute or two on 2 cores), creates a Python environment with `numpy` and `matplotlib`, and runs a
self-test: it simulates one flow and checks the completion time. It does not run any experiment of the tutorial.

**You should see**:

```
== 0/3 checking the tools
== 1/3 building the simulator with 2 compiler processes (skipped if already built)
   compiling ... 100% 
   htsim_roce and parse_output are in .../htsim/build
== 2/3 Python environment (numpy and matplotlib only)
   .venv ready: numpy 2.x | matplotlib 3.x
== 3/3 self-test: one flow, host - switch - host (scenario 1)
   flow completion time 166.895 us, as expected

OK: everything is built. Next: open README.md in this folder and start at part 1.
```

If it stops with `missing: ...`, install what it names (on Debian/Ubuntu: `sudo apt install build-essential cmake python3-venv`) and run it again; it is safe to repeat.

### 0.2 What is htsim, and what is a run?

htsim is a **packet-level, event-driven** network simulator: it moves individual packets through queues, links and switches, one event at a time, and keeps the exact
time of each. The `htsim_roce` program adds a RoCE transport (sender, receiver, PFC back-pressure, go-back-N retransmission) on top.

![htsim architecture: nodes with a transport protocol, links as queues plus latency, switches, a global event list and an event loop](figures/htsim_architecture.png)

Hosts run the transport (a sender and a receiver); every link is a queue plus a latency; switches forward packets; every hand-over of a packet is an event in one global event list, which the event loop works through in time order. No GPU is involved: the "GPUs" of this tutorial are hosts that send bytes.

Every run is built from three inputs and produces two outputs. Nothing else is hidden (the example is scenario 2):

![anatomy of a run: topology, connection matrix and command line go in; stdout and an optional binary log come out](figures/htsim_run.png)

Every scenario folder has its `.topo` and `.cm`, and the exact command line is in the script that runs it. **Change one input, run again, compare the outputs**.

**? Think.** Why simulate a network at all, instead of measuring a real cluster?
*Hint: what would it take to try 1,024 hosts at 100% load, with 8 different random hash seeds, and a new retransmission scheme?*

### 0.3 Structure for this tutorial

| folder       | scenario                       | use case                                                |
| ------------ | ------------------------------ | ------------------------------------------------------- |
| `scenario1/` | one flow, host - switch - host | trivial example                                         |
| `scenario2/` | two flows, two spines          | why do two identical jobs finish at different times?    |
| `scenario3/` | 128-1024 hosts on a fat tree   | how many paths does a flow need, and what does it cost? |
| `ai_scale/`  | ring all-reduce (optional)     | what does this mean for a training job?                 |

All commands below start from the tutorial folder; each part tells you which `cd` to type.

---

## Part 1: Scenario 1: one flow, host - switch - host

The smallest network that has a switch in it, and a single flow. Before we look at anything interesting, we check that the simulator reproduces a number we can compute on paper.

![scenario 1: host 0 sends one flow through a switch to host 1](scenario1/figures/s1_topology.png)

One flow: 2 MB = 500 packets of 4000 B, starting at t = 0.

### 1.1 Look at the inputs

**Run it:**

```
cd scenario1
cat one_flow.cm
grep -v '^#' one_flow.topo | head -11
```

**You should see:** one flow of 2,000,000 bytes from host 0 to host 1 starting at `t = 0` (times in `.cm` files are in picoseconds), on a topology with 100 Gb/s links and 1000 ns of latency per link.

```
Nodes 2
Connections 1
0->1 id 1 start 0 size 2000000
```

**? Predict.** How long should it take to transfer 2 MB over a 100 Gb/s link?
*Hint: 2 MB is 16 megabits. How long does the sender need just to put the bits on the wire?*

### 1.2 Run it

**Run it:**

```
./run_scenario1.sh
```

**You should see** (under a second):

```
--- what htsim printed (run.out) ---
Connection 0->1 starting at 0 size 2000000
Flow Roce_0_1 46 finished at 166.895 total bytes 500
New: 0 Rtx: 0
Sent: 501 NACKs: 0
PFC pause frames: 0 RTOs: 0
--- what the binary log (run.dat) says ---
flow completion time          166.895 us                (stdout)
goodput over the FCT          95.9 Gb/s              (2 MB / FCT)
sender link utilisation       100.0 % while sending   (binary log, bytes served per sample)
largest queue seen            4.1 KB = one packet     (binary log, queue size)
log records read              1584 from 47 named objects
wrote scenario1.png
```

The line to find is `Flow Roce_0_1 ... finished at 166.895`: the **flow completion time (FCT)** in microseconds of *simulated* time, from the start of the flow until the sender receives the ACK of its last packet.
Nothing was retransmitted (`Rtx: 0`), nothing was paused (`PFC pause frames: 0`).

### 1.3 Where does 166.895 µs come from?

**? Explain.** Our estimate was 160 µs. Account for the remaining 6.9 µs. Each packet carries a 64-byte header on top of its 4000 bytes of payload, the switch stores a whole packet before forwarding it, each link adds 1 µs, and an ACK is 64 bytes.

The simulator reproduces a hand calculation to the nanosecond.

### 1.4 The binary log: the same flow, link by link

The command line of `run_scenario1.sh` has `-o run.dat -log util`: every 10 µs htsim records, for every link, the **bytes it has served** and the **size of its queue**. `run.dat` is plain
records (44 bytes each); `parse_output` turns it into text:

**Run it:**

```
../../../../build/parse_output run.dat -ascii | grep "ID 14 " | head -4
grep -w "^14" idmap.txt
```

**You should see** (id 14 is the link from host 0 to the switch; `idmap.txt` maps every id to a name):

```
0.000010000 Type QUEUE_APPROX ID 14 Ev RANGE LastQ 4064 MinQ 0 MaxQ 4064
0.000010000 Type QUEUE_APPROX ID 14 Ev OVERLOW LastIdled 0 LastDropped 0 QueueBuf 4000000
0.000010000 Type QUEUE_APPROX ID 14 Ev CUM_TRAFFIC CumArr 0 CumIdle 0 CumDrop 0
0.000010000 Type QUEUE_APPROX ID 14 Ev CUM_SERVED Bytes 121920
14 SRC0->LS0(0)
```

`analyze_scenario1.py` (it ran at the end of 1.2) reads this file directly with `numpy`, turns the bytes served into utilisation, and drew `scenario1.png`. Open it in the editor (or see the copy below):

![scenario 1: both links at line rate, no queue](scenario1/figures/s1_one_flow.png)

**What this tells us.**

* **Line rate while it lasts.** Both links are 100% busy for the whole transfer (the dip at the end is the last packets leaving).
* **Goodput is a bit below line rate** (95.9 Gb/s = 2 MB / 166.895 µs): headers and the trip of the last packet and the last ACK add a few percent.
* **No queue builds.** One flow cannot queue behind itself: the queue never holds more than one packet (4.1 KB). Any queue we see later comes from *sharing*.

**? Think.** The log can give us the link utilisation of any link, in any run. If two flows shared one of these links, what would the utilisation and the queue look like?

### 1.5 Change one thing (optional, 2 minutes)

Edit `one_flow.cm` and change `size 2000000` to `size 4000000`. **? Predict** the new completion time, then run `./run_scenario1.sh` again.

Undo the edit afterwards (`git checkout one_flow.cm`). More variations (longer links, a switch with latency, a second flow) are exercises 1.2-1.5 in [EXERCISES.md](EXERCISES.md).

---

## Part 2: Scenario 2: two flows, two spines: the hash decides

Now two flows share a fabric. Classic RoCE pins every flow to **one path**, chosen once by a hash of the packet headers. With a single flow that is harmless. With two?

![scenario 2: two leaves, two spines, four hosts; flows 0 to 2 and 1 to 3](scenario2/figures/s2_fabric.png)

No congestion control: the senders go at line rate.

Two identical flows and two identical spines. **The only thing that changes between runs is the hash seed**: it decides which spine each flow is pinned to.

**? Predict.** Two identical jobs, the same network, the same command, different seeds. Will they take the same time? If not, how long can each take?
*Hint: one flow alone needs 16 MB x 8 / 100 Gb/s = 1.28 ms (the "floor"). What if both flows end up on the same spine?*

### 2.1 Run the same two flows twice

**Run it:**

```
cd ../scenario2
./run_scenario2.sh 1
./run_scenario2.sh 2
```

**You should see:**

```
./run_scenario2.sh 1
Flow Roce_0_2 68 finished at 2609.63 total bytes 4000
Flow Roce_1_3 71 finished at 2609.96 total bytes 4000
PFC pause frames: 398 RTOs: 0
job completion time (slower flow): 2610 us

./run_scenario2.sh 2
Flow Roce_0_2 68 finished at 1309.48 total bytes 4000
Flow Roce_1_3 71 finished at 1309.48 total bytes 4000
PFC pause frames: 0 RTOs: 0
job completion time (slower flow): 1309 us
```

**What this tells us.** Same job, same network, same command: **2610 µs or 1309 µs, decided by the seed alone.**

* 1309 µs is the floor: 1.28 ms of serialisation plus about 2% for headers and the path.
* The collision takes **twice as long** (1.99x): two flows share one 100 Gb/s link. The 398 PFC pause frames are the fabric pushing the queue back onto the senders; nothing is lost, retransmissions are zero.
* The job is only as fast as its slowest flow, which matters: a training step waits for the last transfer.

**? Question.** In the collision both flows finish at almost the same time (2609.63 and 2609.96 µs). A fairness check between the two flows would say *everything is fine*. How could you see that something is wrong?

### 2.2 Observe the idle spine

Add `--util`: the script then also logs the utilisation of every link (`-o run.dat -log util`, as in scenario 1) and prints the load of the two leaf-to-spine uplinks.

**Run it:**

```
./run_scenario2.sh 1 --util
./run_scenario2.sh 2 --util
```

**You should see** (the lines before `--- what the binary log ...` are as above; flow ids in the first lines differ because the log adds objects):

```
./run_scenario2.sh 1 --util
...
--- what the binary log (run.dat) says ---
utilisation of the leaf 0 -> spine uplinks, 0.1-1.2 ms (both flows are sending):
  spine 0 uplink     0.0 % busy    largest queue    0.0 KB   (no packet ever crossed it)
  spine 1 uplink    99.8 % busy    largest queue  146.3 KB
wrote scenario2_util.png

./run_scenario2.sh 2 --util
...
  spine 0 uplink    99.8 % busy    largest queue    4.1 KB
  spine 1 uplink    99.8 % busy    largest queue    4.1 KB
```

Open `scenario2_util.png` (it is overwritten by each run) and compare with the figure below, computed from the same two runs.

![scenario 2: the hash decides](scenario2/figures/s2_hash_decides.png)

**What this tells us.** In the collision seed 1 puts both flows on spine 1: that uplink is saturated and its queue peaks at 146 KB, while spine 0 carries **nothing**. Half of the fabric is unused while the other half is the bottleneck.
**The idle spine is the evidence of the collision**: judge a fabric by its links, not by fairness between flows. In the split run both uplinks are 100% busy and the queue never exceeds one packet.

### 2.3 How often does it happen?

**Run it:** eight seeds, only the job completion time:

```
for s in 1 2 3 4 5 6 7 8; do ./run_scenario2.sh $s | tail -1 | awk '{printf "%s ", $6}'; done; echo
```

**? Predict.** How many of the 8 seeds collide?

**You should see:**

```
2610 1309 1309 2610 2610 2610 1309 2610
```

Five collisions and three splits. We ran the same experiment for **200 seeds** beforehand:

![scenario 2: a coin flip](scenario2/figures/s2_how_often.png)

**What this tells us.** Every run is *either* a split (1.309 ms, 91 runs = 45.5%) *or* a collision (2.610 ms, 109 runs = 54.5%): nothing falls in between. The first flow picks a spine, and the second picks the same one with probability of about half (with 200 samples). Whether your job takes 1.3 or 2.6 ms is decided randomly: two identical jobs on the same cluster finish at different times.

### 2.4 Do not pin a flow to one path: spray

If the problem is "one path per flow, picked by a hash", the fix is not to commit a flow to one path. **Spray** its packets: give every packet a random *entropy value* out of `N`
(`-evs N`); the switches hash that value too, so one flow is spread over both spines packet by packet. Flags after the seed go straight to the simulator.

**? Predict.** Take seed 1, the collision (2610 µs). Spray it over 4 entropy values, then over 64. What happens to the job completion time? Which is better, and by how much?

**Run it:**

```
./run_scenario2.sh 1 -evs 4
./run_scenario2.sh 1 -evs 64
```

**You should see:**

```
./run_scenario2.sh 1 -evs 4
Flow Roce_1_3 71 finished at 1453.83 total bytes 4000
Flow Roce_0_2 68 finished at 1698.97 total bytes 4000
PFC pause frames: 135 RTOs: 0
job completion time (slower flow): 1699 us

./run_scenario2.sh 1 -evs 64
Flow Roce_1_3 71 finished at 1366.57 total bytes 4001
Flow Roce_0_2 68 finished at 1408.18 total bytes 4000
PFC pause frames: 45 RTOs: 0
job completion time (slower flow): 1408 us
```

The collision is gone: 2610 µs becomes 1699 µs with 4 values and **1408 µs** with 64, close to the 1309 µs floor. Add `--util` to see both spines busy.
The two flows are no longer equal (1366 and 1408 µs): random per-packet choices are not a perfect interleaving, so one spine is briefly ahead of the other. The price of spraying comes later.

**? Question.** Seed 2 was a *perfect* split with plain ECMP (1309 µs). Predict what spraying it over just 2 entropy values does, then run `./run_scenario2.sh 2 -evs 2`.

Here is the picture over all 200 seeds (left) and the collision seed with 64 values (right):

![scenario 2: spraying](scenario2/figures/s2_spraying.png)

| entropy values per flow | 1 (ECMP) | 2 | 4 | 16 | 64 |
|---|---|---|---|---|---|
| median job completion | 2.61 ms | 1.95 | 1.70 | 1.50 | 1.40 |
| 90th percentile | 2.61 | 2.61 | 1.98 | 1.75 | 1.52 |
| worst of 200 seeds | 2.61 | 2.61 | 2.61 | 2.03 | 1.72 |

**What this tells us.**

* ECMP is a step: 45% of the runs at 1.31 ms, the rest at 2.61 ms. With 64 values **every** run lands between 1.3 and 1.7 ms: the 2.6 ms cluster is gone.
* **But few entropy values are not enough.** With 2 values a flow can still hash both of its values onto the same spine: the worst case is still 2.61 ms. The values have to cover the paths.

**? Think.** Spraying cures the collisions, but packets of one flow now take different paths and can arrive out of order. At data-centre scale, with 128 hosts and more, how many paths does a flow need, and what will reordering cost? That is scenario 3.

---

## Part 3: Scenario 3: spraying at data-centre scale

The same question on a 3-tier fat tree: how much does the **tail** of the flow completion time (FCT) shrink with the number of paths a flow may use, and what does it cost?

|           |                                                                                                                                                                                                                                    |
| --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Network   | 3-tier fat tree, radix-8 switches, 100 Gb/s links, 1 µs per hop, **64 equal-cost paths between pods**. 128, 512 or 1024 hosts.                                                                                                     |
| Traffic   | a **permutation**: every host sends one 2 MB flow (500 packets of 4 KB) to a different host, all start together. Like one step of an all-to-all collective.                                                                        |
| Load      | % of hosts that send (30, 50, 70, 100). On a full-bisection fabric this is also the average link utilisation.                                                                                                                      |
| Transport | htsim RoCE: sends at line rate, **no congestion control**, PFC (lossless) in the switches, go-back-N retransmission.                                                                                                               |
| Knob      | `-evs N`: every packet gets a random entropy value out of N; the switches hash it to choose the next hop, so a flow may use up to N of the 64 paths. `N = 0` **is classic RoCE: one random value per flow, i.e. one path (ECMP).** |
| Metric    | **p99 FCT increase (%)** = (99th percentile FCT / FCT of the same flow in an empty network - 1) x 100. The empty-network FCT is 176.2 µs (the arithmetic of scenario 1 with 6 links and 5 switches).                               |

![what an entropy value does: the switch hashes flow id, EV and its own salt to choose the next hop](scenario3/figures/s3_entropy_value.png)

Same traffic every time; **only the number of paths a flow may use changes.**

### 3.1 Run it: ECMP against 16 and 256 entropy values

**Run it:**

```
cd ../scenario3
./run_scenario3.sh
```

It runs 25 simulations of a 128-host network (ECMP, 16 and 256 entropy values, 8 random permutations each, plus the empty-network reference), about 15-30 seconds. While it runs: the 8 seeds are 8 different random permutations and 8 different hash salts, so the table below pools about 1000 flows per column.

**? Predict.** Which column will have the smallest p99? And what will 256 values cost?

**You should see:**

```
25 simulations, 2 in parallel; results in results_scenario3/
finished in 16s

128 hosts, 100% of hosts sending, idle-network FCT 176.2 us, 8 seeds
  entropy values             ECMP (1 path)            16           256
  median FCT increase (%)              105            59             9
  p99 FCT increase (%)                 357           188            76
  retransmitted packets (%)            0.0          22.4           2.9
  PFC pause frames per run            3807          1592           382
```

("FCT increase" = flow completion time / idle-network FCT - 1: **p99 +357% means the 99th-percentile flow took 4.6 times as long as it would alone**. The `finished in` time depends on your machine.)

**What this tells us.** Same traffic, one knob: the tail drops from **+357% to +76%**, and the median from +105% to +9%. The price is in the third row: ECMP never retransmits, spraying does.

**? Question.** 16 entropy values retransmit **22.4%** of all packets, but 256 values only 2.9%. More paths, less retransmission? Why?

### 3.2 Look at one run

Every simulation is a directory with the exact command line (`cmd.txt`), the traffic matrix (`scenario.cm`) and everything the simulator printed (`run.out`).

**Run it:**

```
ls results_scenario3/n128_load100 | head -4
for e in 0 16 256; do echo "evs $e:"; tail -3 results_scenario3/n128_load100/evs${e}_s1/run.out; done
for e in 0 256; do echo "slowest flows, evs $e:"; awk '/^Flow/ {print $6}' results_scenario3/n128_load100/evs${e}_s1/run.out | sort -n | tail -2; done
```

**You should see** (seed 1):

```
evs 0:
New: 0 Rtx: 0
Sent: 64128 NACKs: 0
PFC pause frames: 4131 RTOs: 0
evs 16:
New: 0 Rtx: 18817
Sent: 82945 NACKs: 496
PFC pause frames: 1619 RTOs: 0
evs 256:
New: 0 Rtx: 712
Sent: 64840 NACKs: 21
PFC pause frames: 318 RTOs: 0
slowest flows, evs 0:
752.808
753.675
slowest flows, evs 256:
232.188
234.101
```

An ideal flow takes 176.2 µs: with ECMP the slowest flow of this permutation takes **753.7 µs** (4.3x), with 256 values **234.1 µs** (1.3x). With 16 values, 18817 of 82945 packets sent were retransmissions.

### 3.3 Zoom out: the full sweep (already computed)

The table above is one cell. We ran the full sweep beforehand: **3 network sizes x 4 loads x 8 spraying widths = 483 simulations**. You do not need to run it.

![the tail against the number of entropy values](scenario3/figures/s3_tail_vs_evs.png)

**How to read it.** x: the number of entropy values per flow (1 path = ECMP, then 2 ... 256). y: p99 FCT increase, in %. One panel per network size, one line per load.

**What this tells us.**

* **The tail shrinks with the number of paths, and load is the dominant axis.** At 128 hosts, 100% load: ECMP **+357% -> 256 values +76%**; at 50% load: +187% -> **+3.1%**.
* **Big networks stay harder.** 1024 hosts, 100% load: +496% -> +117%. More flows compete for the same 64 paths.
* **A few paths do not help, and often hurt.** 2-4 values give a *higher* p99 than ECMP in 6 or 7 of the 12 size/load combinations (1024 hosts, 30% load, 2 values: +296% against +221% for ECMP);
8 values help only a little. A few paths do not average out the randomness, but they do bring reordering.

**? Question.** Why would spraying over only 2-4 paths be *worse* than not spraying at all?

### 3.4 What the whole distribution looks like

![FCT distributions](scenario3/figures/s3_fct_cdf.png)

**How to read it.** x: FCT divided by the idle-network FCT (the dashed line, 1x, is ideal); y: the percentage of flows finished. **Further left is better.** 100% load, 128 hosts on the left, 1024 on the right.

**What this tells us.**

* **ECMP has a long tail**: the p99 flow takes 4.6x (128 hosts) to 6x (1024) the ideal time.
* **With 256 entropy values the whole distribution moves towards the ideal**: the p99 flow takes about 1.8-2.2x.
* **A few values are not enough**: 4 values overlap with ECMP; that is not spraying yet.

### 3.5 The price: reordering and go-back-N

![the price of spraying](scenario3/figures/s3_cost.png)

How the receiver in this model works: it buffers packets that arrive ahead of a hole, up to 64 packets; beyond that it drops them and NACKs, once.

![why reordering is costly: a receiver with a 64-packet window drops a packet 65 ahead of the hole, the sender goes back, a lost NACK is rescued by a 1 ms timer](scenario3/figures/s3_reorder_window.png)

**What this tells us.**

* **PFC pauses fall steadily with more paths** (left): fewer collisions, queues stay short. At 128 hosts: about 30 -> 3 pause frames per flow, ECMP -> 256 values.
* **Retransmissions peak at middle values** (centre): the sender resends everything after the hole, up to 42% of all packets at 8-32 values, 2.9% at 128 hosts and 256 values. That is the answer to the question in 3.1: few paths means little reordering but little balance; many paths mean balance and short queues; the middle is the worst of both.
* **Rare timeouts, large cost** (right): a handful of flows are saved only by the 1 ms timer (under 1% of flows hit it, at about 5.7x the ideal FCT).

**Spraying trades fewer collisions for reordering that a go-back-N NIC pays for in retransmissions.**

### 3.6 What to take away

* **Many paths cut the tail:** +357% -> +76% at 128 hosts, 100% load; +187% -> +3.1% at 50% load.
* **Big networks stay harder:** 1024 hosts, 100% load: +496% -> +117%.
* **A few paths do not help**, and sometimes hurt.
* **The cost is reordering**, which a go-back-N NIC with a 64-packet window pays for in retransmissions (up to 42% of packets).
* **Caveats:** p99 of a few hundred to a few thousand flows is noisy (we pool 3-8 permutations); there is no congestion control, so "FCT increase" mixes collisions with PFC back-pressure;
"load" is the fraction of hosts that send, not an arrival rate. **Quote the trend and the mechanism, not the absolute percentages.**

---

## Part 4: Connecting this to AI scale

Scenarios 1-3 used synthetic traffic: one flow, two flows, a permutation. A training job does not look like that: its traffic is made of the collectives that distributed training is built from, in an order set by the model.
This part connects the two: some theory in the context of htsim, and one small experiment. It is optional; the exercises do not depend on it.

### 4.1 A collective is a set of flows with dependencies

Data-parallel training ends every step with an **AllReduce**: every GPU contributes its gradients, they are summed, and every GPU receives the result. The network does not see "an all-reduce". It sees point-to-point transfers
between hosts, and the order in which they may start. A **ring all-reduce** over G GPUs, for example, cuts each GPU's data into G chunks and sends every chunk around the ring, one hop at a time (a reduce-scatter, then an all-gather);
the next hop of a chunk cannot start before its previous hop has finished.

htsim's connection matrix can say exactly that. Besides `start T`, a transfer can have `trigger N` (start when trigger N fires) and `send_done_trigger M` (fire trigger M when the last packet of this transfer has been acknowledged).
The repository has a generator for ring all-reduce, `connection_matrices/gen_allreduce.py`, and the `ai_scale/` folder uses it. This is the beginning of the matrix it writes for 8 rings of 8 GPUs (you create it in 4.2):

```
Nodes 128
Connections 960
Triggers 896
14->46 id 1 start 0 size 1000000 send_done_trigger 1
46->71 id 2 trigger 1 size 1000000 send_done_trigger 2
71->36 id 3 trigger 2 size 1000000 send_done_trigger 3
```

Each line is one 1 MB chunk moving one hop around its ring; the chain of triggers is the dependency. The transfers themselves are the RoCE flows you already know: hashed by ECMP, or sprayed with `-evs`.
The all-reduce is done when the last transfer of the slowest chain is done.

### 4.2 Try it: eight all-reduces at the same time

64 of the 128 hosts of the fabric of part 3, chosen at random, form 8 rings of 8 GPUs. Every GPU all-reduces 8 MB (chunks of 1 MB) and all rings start together, as data-parallel groups do. The same network, the same transport, the same knob as in scenario 3.

**? Predict.** With ECMP, how much longer does the all-reduce take than with spraying over 256 entropy values?
*Hint: scenario 2's coin flip, at every step of every ring. A step takes as long as its slowest transfer.*

**Run it:**

```
cd ../ai_scale
./run_allreduce.sh
head -6 results_allreduce/allreduce_8x8_1000000_p1.cm
```

It writes the matrix with the repository's generator and simulates it three times (ECMP, 16 and 256 entropy values), about 30 seconds on 2 cores.

**You should see:**

```
64 GPUs in 8 rings of 8 on the 128-host fat tree; every GPU all-reduces 8 MB (chunks of 1 MB), 960 transfers
3 simulations, 2 in parallel; results in results_allreduce/
finished in 29s

  entropy values                ECMP (1 path)             16            256
  all-reduce time (us)                 2935.5         1491.0         1446.0
  slower than the best run              2.03x          1.03x          1.00x
  retransmitted packets (%)               0.0            0.0            0.0
  PFC pause frames                       6497             16              0

  bandwidth bound: 15 chained transfers of 1 MB at 100 Gb/s = 1200 us
Nodes 128
Connections 960
Triggers 896
14->46 id 1 start 0 size 1000000 send_done_trigger 1
46->71 id 2 trigger 1 size 1000000 send_done_trigger 2
71->36 id 3 trigger 2 size 1000000 send_done_trigger 3
```

("All-reduce time" is the time at which the last of the 960 transfers finished; `finished in` depends on your machine.)

**What this tells us.**

* **Same GPUs, same links, same all-reduce, twice the time.** ECMP: 2935 µs; sprayed over 256 values: 1446 µs, not far above the 1200 µs that 15 chained 1 MB transfers need at 100 Gb/s.
* **The delay accumulates.** Every step of every ring is 64 transfers at once. With ECMP some of them collide on a link (scenario 2), the step waits for the slowest, and the next hop of those chunks starts late, 15 times in a row. 6497 PFC pause frames against 16.
* **This is the "sync" part of a training step.** A step is compute plus synchronisation. Faster GPUs shrink only the compute; the synchronisation is up to the network, and here the network alone doubles it.

**? Question.** Why does spraying help this all-reduce so much, when the transfers are only 1 MB and the rings are perfectly regular?

### 4.3 From one collective to a whole training job

A real training step is not one all-reduce. Which collectives it contains is decided by the model and by how it is parallelised: data-parallel groups all-reduce (or reduce-scatter and all-gather) the gradients; tensor-parallel groups all-reduce or all-gather inside every layer;
expert-parallel groups exchange tokens with an all-to-all; pipeline stages hand activations to the next stage point-to-point. All of it is interleaved with compute, and overlaps with it: the gradient all-reduce of one layer runs while the backward pass of the previous layer computes.

Two kinds of tools fill the gap between a `.cm` file and a job like that:

* **A workload trace.** [Chakra](https://github.com/mlcommons/chakra) execution traces describe a training job as a graph: nodes are compute, memory and communication operations (collectives, point-to-point), edges are the data and control dependencies between them.
Traces can be captured from real runs or generated for a model and a parallelisation strategy, for example one training step of a Llama model on 1,024 GPUs.
* **A system-layer simulator.** [ASTRA-sim](https://github.com/astra-sim/astra-sim) plays such a trace: it models the compute nodes, schedules the collectives, and decomposes every collective (ring, tree, ...) into point-to-point messages, as `gen_allreduce.py` did for the ring.
The messages go to a **network backend**, which says when each of them was delivered; only then does the system layer release the nodes that depend on them. The backend can be an analytical model or a packet-level simulator.

htsim can play the role of such a packet-level backend: the system layer hands it messages, htsim returns delivery times, and everything this tutorial showed (hash collisions, tails, reordering, PFC) shows up in the step time of the whole job.
This tutorial does not include that integration; the picture is the layering.

![the stack from a training job down to the network simulator: a Chakra trace, the ASTRA-sim system layer, the htsim network backend](figures/ai_scale_stack.png)

Experiment 4.2 has the bottom layer and a toy of the middle one: the dependency graph came from a generator instead of a trace, and there is no compute. What a trace adds is what makes "how long does a training step take?" answerable.

**? Think.** In 4.2 all eight rings start at t = 0 and do nothing else. In a real training step, would they? What does that change for the network?

---

## Part 5: Your turn: exercises

Every exercise is the same loop: **predict -> change -> run -> compare with your prediction.** Write the prediction down first.

Scenario 3 has a ready-made loop. `./run_scenario3.sh` (part 3.1) was your **baseline**; now change something and compare:

```
cd ../scenario3
./try_it.sh NAME [flags]
```

`try_it.sh` rebuilds the simulator if you edited C++, re-runs the same 25 simulations into `results_NAME/` (about 15-30 seconds), and prints a **before -> after** table plus the figure `figures/compare_NAME.png`
(dashed = baseline, solid = yours). Re-running without a change reproduces the baseline exactly; the ECMP column is a control for any change that only touches spraying.

| exercise | what you change | what you are asked to predict |
|---|---|---|
| **1.1 - 1.5** | the flow size, link latency, switch latency, a second flow in scenario 1 | the completion time, from the arithmetic of part 1.3 |
| **3.1** | `--drop=-out_of_order`: take the receiver's reorder buffer away | what happens to spraying, and to ECMP? |
| **3.2** | `--extra="-strat ecmp_ar"`: let the *switches* pick the path (adaptive routing) | does the number of entropy values still matter? |
| **3.3** | `--extra="-failed 1"`: one link runs at 25% of line rate | does spraying cope with an asymmetric network? |
| **3.4** | one `#define`: the receiver's reorder window, 64 -> 256 | how much of the cost is just this constant? |
| **3.5** | one line: round-robin instead of random entropy values | is random the best way to spray? |
| **3.6** | five lines: a sender that never sends more than the receiver can buffer | can the sender avoid the retransmissions? |
| **3.7** | open project: make the sender notice bad paths (Bitmap / REPS) | no reference solution |

All of them, with the commands, the reference numbers and the discussion, are in **[EXERCISES.md](EXERCISES.md)**.

---

## Appendix

### If a run goes wrong

* `htsim_roce not found`: the simulator is not built in this checkout yet; run `./build_tutorial.sh`.
* `WARNING: ... flows did not finish`, or an `IndexError` in `plot_results.py`: the output of some simulations is incomplete. When a disk fills up (check `df -h .`) a simulator's output is cut off *without any error*, and on a shared machine where many people run simulations at once that can happen for a few seconds. Free some space and run the same command again:
a run only counts as finished if all its flows finished, so broken runs are redone (once automatically) and complete ones are kept.
* The simulator is deterministic: the same command line always prints the same numbers. A run that differs, or never finishes, on a second try is a real result, not a glitch.
* `try_it.sh` says `no baseline yet`: run `./run_scenario3.sh` first.

### Files

| | |
|---|---|
| `README.md`, `EXERCISES.md` | this walkthrough; the exercises with the commands and reference numbers |
| `build_tutorial.sh` | builds the simulator, creates `.venv`, runs a self-test. Run it once after cloning |
| `run_tutorial.sh` | *not needed for the tutorial*: re-runs **all** sweeps and redraws every figure (~3 minutes on 16+ cores, 600 MB) |
| `requirements.txt`, `.venv/` | `numpy`, `matplotlib`; the virtual environment (git-ignored) |
| `parse_htsim.py` | turns `run.out` into FCTs and counters (shared by scenarios 2 and 3) |
| `scenario1/` | `run_scenario1.sh`, `one_flow.topo/.cm`, `analyze_scenario1.py` (reads the binary log with numpy), [README](scenario1/README.md) |
| `scenario2/` | `run_scenario2.sh` (one run), `analyze_scenario2.py` (utilisation of the uplinks), `run_sweep.py` + `plot_sweep.py` (the 200-seed sweep behind the figures), `topologies/`, `figures/`, [README](scenario2/README.md) |
| `scenario3/` | `run_scenario3.sh`, `try_it.sh`, `run_experiments.py`, `plot_results.py`, `compare.py`, `summarize.py`, `scenarios.py`, `topologies/`, `exercises/solutions/` (reference patches), `figures/`, [README](scenario3/README.md) |
| `ai_scale/` | optional (part 4): `run_allreduce.sh` + `run_allreduce.py`: ring all-reduce on the scenario 3 fabric, built from the repository's `connection_matrices/gen_allreduce.py` |
