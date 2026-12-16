#!/usr/bin/env python3
"""
Parse what htsim_roce prints.

  Connection 14->127 starting at 0 size 2000000          one per flow (what was asked)
  Flow Roce_14_127 17 finished at 412.3 total bytes 500  one per finished flow (sender got the last ACK)
  New: 0 Rtx: 12394                                      end-of-run counters
  Sent: 76522 NACKs: 343
  PFC pause frames: 835 RTOs: 1

Everything the tutorial plots comes from these few lines; no binary log is needed.
"""
import os
import re

CONN_RE = re.compile(r"^Connection (\d+)->(\d+) starting at ([\d.eE+-]+) size (\d+)")
FIN_RE = re.compile(r"^Flow Roce_(\d+)_(\d+) \d+ finished at ([\d.eE+-]+)")
SUMMARY = {
    "rtx_pkts": re.compile(r"\bRtx: (\d+)"),
    "sent_pkts": re.compile(r"\bSent: (\d+)"),
    "nacks": re.compile(r"\bNACKs: (\d+)"),
    "pfc_pauses": re.compile(r"PFC pause frames: (\d+)"),
    "rtos": re.compile(r"\bRTOs: (\d+)"),
}


def parse_run(path):
    """-> dict(fct_us=[...], unfinished=int, flows=int, rtx_pkts, sent_pkts, nacks, pfc_pauses, rtos)"""
    conns, finish, summ = {}, {}, {}
    with open(path, errors="replace") as f:
        for line in f:
            m = CONN_RE.match(line)
            if m:
                conns[(int(m.group(1)), int(m.group(2)))] = float(m.group(3))
                continue
            m = FIN_RE.match(line)
            if m:
                key = (int(m.group(1)), int(m.group(2)))
                t = float(m.group(3))
                finish[key] = min(t, finish.get(key, t))     # printed once per covering ACK: keep the first
                continue
            if line.startswith(("New:", "Sent:", "PFC pause")):
                for k, rx in SUMMARY.items():
                    m = rx.search(line)
                    if m:
                        summ[k] = int(m.group(1))
    fct = [finish[k] - conns[k] for k in conns if k in finish]
    return dict(fct_us=fct, flows=len(conns), unfinished=len(conns) - len(fct), has_summary="pfc_pauses" in summ,
                **{k: summ.get(k, 0) for k in SUMMARY})


def run_state(path):
    """How far can one run.out be trusted?
         'missing'     there is no such file
         'damaged'     the end-of-run summary or every flow is missing: part of the output was lost (disk full? process killed?)
         'unfinished'  the output is complete, but some flows never finished (a real result for a broken experiment;
                       lost output can look the same, which is why such a run is simulated a second time)
         'ok'          every flow that started has finished"""
    if not os.path.exists(path):
        return "missing"
    r = parse_run(path)
    if not r["has_summary"] or r["flows"] == 0:
        return "damaged"
    return "ok" if r["unfinished"] == 0 else "unfinished"
