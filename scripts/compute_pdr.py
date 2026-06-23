#!/usr/bin/env python3
"""D6 — packet-based Packet Delivery Ratio (PDR) from the load-balance base run.

For each ablation cell we have:
  * live_flows.csv      — RustiFlow per-flow features; cols "Total Fwd Packet" +
                          "Total Bwd packets" sum to the packets RustiFlow folded
                          into flows (= packets that reached the IDS pipeline).
  * tcpreplay.log       — the replay sender's own accounting:
                          "Actual: N packets (...) sent"   -> tx_packets (all injected)
                          "Flows: ... U unique flow packets, V unique non-flow packets"

We report two ratios per cell, then pool per pcap:

  pdr_vs_tx   = captured / tx_packets
      Lower bound on delivery: the denominator includes non-flow packets (ARP,
      malformed, non-IP) that RustiFlow legitimately never turns into flows, so
      they are charged as "loss". Pessimistic.

  pdr_vs_flow = captured / unique_flow_packets   (tcpreplay's own flow-packet count)
      Upper bound: denominator already excludes non-flow packets, so this isolates
      capture/extraction loss of packets that *should* have produced flow state.

captured = Σ(Total Fwd Packet + Total Bwd packets) over all flow rows.

Bias is documented, not hidden: this is a flow-reconstructed proxy, NOT a NIC-level
drop count. Strict NIC-drop PDR (RX-drop counters) is bundled into the deferred RQ2
libpcap re-run. Output: output/results_ablation/pdr_aggregated.csv
"""
import csv
import os
import re
import statistics as st
from collections import defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(REPO, "output/results_ablation/custom_sweep_loadbalance")
OUT = os.path.join(REPO, "output/results_ablation/pdr_aggregated.csv")

TX_RE = re.compile(r"Actual:\s+([\d]+)\s+packets")
FLOW_RE = re.compile(r"([\d]+)\s+unique flow packets,\s+([\d]+)\s+unique non-flow packets")
FWD_COL = "Total Fwd Packet"
BWD_COL = "Total Bwd packets"


FLOWID_COL = "Flow ID"


def captured_packets(csv_path, tx):
    """Σ(fwd+bwd) over *unique* flows (dedup by Flow ID, max packets per flow).

    live_flows.csv is a verbose per-export dump: at low replay rate (mbps100)
    RustiFlow re-emits the same flow on every active-timeout tick, each row
    carrying the running cumulative packet counter (not a per-interval delta).
    Naively summing rows double-counts — a single benign flow inflated the
    mbps100 benign cell to ~2.2e9 packets (~2067x tx). Deduping by Flow ID and
    keeping the max (final cumulative) count per flow collapses 132,774 raw rows
    back to 88,202 real flows whose sum matches the high-rate cell to <0.01%.

    NOTE: this is a flow-reconstructed PDR proxy, NOT a NIC drop count; the
    duplicate-export behavior is logged as a RustiFlow limitation (see docsync
    §limitations). Strict RX-drop PDR is deferred to the RQ2 libpcap re-run.
    Returns (captured, raw_rows, unique_flows, dup_rows).
    """
    by_flow = {}
    raw = 0
    with open(csv_path, newline="") as f:
        rdr = csv.DictReader(f)
        if not {FWD_COL, BWD_COL, FLOWID_COL} <= set(rdr.fieldnames or []):
            return None, 0, 0, 0
        for r in rdr:
            try:
                v = int(float(r[FWD_COL])) + int(float(r[BWD_COL]))
            except (TypeError, ValueError):
                continue
            raw += 1
            k = r[FLOWID_COL]
            if v > by_flow.get(k, -1):
                by_flow[k] = v
    return sum(by_flow.values()), raw, len(by_flow), raw - len(by_flow)


def parse_tcpreplay(log_path):
    tx = uflow = nonflow = None
    with open(log_path, errors="ignore") as f:
        for line in f:
            m = TX_RE.search(line)
            if m:
                tx = int(m.group(1))
            m = FLOW_RE.search(line)
            if m:
                uflow, nonflow = int(m.group(1)), int(m.group(2))
    return tx, uflow, nonflow


def pcap_of(dirname):
    m = re.match(r"run_([a-z_]+)_mbps", dirname)
    return m.group(1) if m else None


def ci95(vals):
    n = len(vals)
    if n < 2:
        return ""
    t = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571}.get(n, 1.96)
    return f"{t * st.pstdev(vals) / (n ** 0.5):.4f}" if n else ""


def main():
    per_cell = []
    for d in sorted(os.listdir(BASE)):
        cell = os.path.join(BASE, d)
        if not os.path.isdir(cell):
            continue
        lf = os.path.join(cell, "live_flows.csv")
        tl = os.path.join(cell, "tcpreplay.log")
        if not (os.path.exists(lf) and os.path.exists(tl)):
            continue
        pcap = pcap_of(d)
        tx, uflow, nonflow = parse_tcpreplay(tl)
        cap, raw, uniq, dup = captured_packets(lf, tx)
        if cap is None or not tx:
            continue
        # loop_factor: tcpreplay loops a small pcap to fill the replay window, so
        # the same 5-tuples (=same Flow ID) recur across loops. raw_rows/unique
        # mixes that with within-loop re-exports; uflow/cap (tcpreplay's own flow
        # packets vs our deduped per-flow packets) is the cleaner loop estimate.
        loopf = round(uflow / cap, 2) if (uflow and cap) else ""
        row = {
            "pcap": pcap, "cell": d, "captured": cap, "tx_packets": tx,
            "unique_flow_packets": uflow or "", "non_flow_packets": nonflow or "",
            "raw_rows": raw, "unique_flows": uniq, "dup_export_rows": dup,
            "loop_factor": loopf,
            "pdr_vs_tx": round(cap / tx, 4),
            "pdr_vs_flow": round(cap / uflow, 4) if uflow else "",
        }
        per_cell.append(row)

    # pooled per-pcap (mean + median of per-cell ratios + 95% CI)
    by = defaultdict(lambda: {"tx": [], "flow": [], "cap": [], "txp": [],
                              "uf": [], "drop": 0, "loop": []})
    for r in per_cell:
        b = by[r["pcap"]]
        b["tx"].append(r["pdr_vs_tx"])
        if r["pdr_vs_flow"] != "":
            b["flow"].append(r["pdr_vs_flow"])
        b["cap"].append(r["captured"])
        b["txp"].append(r["tx_packets"])
        if r["unique_flow_packets"] != "":
            b["uf"].append(r["unique_flow_packets"])
        b["drop"] += r["dup_export_rows"]
        if r["loop_factor"] != "":
            b["loop"].append(r["loop_factor"])

    # A flow-reconstructed PDR is only trustworthy when the pcap was NOT looped:
    # if it looped, Flow-ID recurrence across loops collapses N loops into one
    # flow set, deflating the ratio to ~1/loops. Flag reliability by loop_factor.
    LOOP_OK = 1.5
    agg = []
    for pcap in sorted(by):
        b = by[pcap]
        lf_mean = round(st.mean(b["loop"]), 2) if b["loop"] else ""
        reliable = "yes" if (lf_mean != "" and lf_mean <= LOOP_OK) else "no(looped)"
        agg.append({
            "pcap": pcap, "n_cells": len(b["tx"]),
            "loop_factor_mean": lf_mean, "reliable": reliable,
            "dup_export_rows_collapsed": b["drop"],
            "pdr_vs_tx_mean": round(st.mean(b["tx"]), 4),
            "pdr_vs_tx_median": round(st.median(b["tx"]), 4),
            "pdr_vs_tx_ci95": ci95(b["tx"]),
            "pdr_vs_flow_mean": round(st.mean(b["flow"]), 4) if b["flow"] else "",
            "pdr_vs_flow_median": round(st.median(b["flow"]), 4) if b["flow"] else "",
            "pdr_vs_flow_ci95": ci95(b["flow"]) if b["flow"] else "",
            "captured_sum": sum(b["cap"]), "tx_sum": sum(b["txp"]),
            "uflow_sum": sum(b["uf"]) if b["uf"] else "",
        })

    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(agg[0].keys()))
        w.writeheader()
        w.writerows(agg)

    print(f"wrote {os.path.relpath(OUT, REPO)} ({len(per_cell)} cells, {len(agg)} pcaps)\n")
    hdr = ["pcap", "n", "loopx", "reliable", "pdr_vs_tx", "pdr_vs_flow"]
    print(" | ".join(hdr))
    for a in agg:
        print(" | ".join([
            a["pcap"], str(a["n_cells"]),
            str(a["loop_factor_mean"]), a["reliable"],
            f'{a["pdr_vs_tx_mean"]:.4f}',
            (f'{a["pdr_vs_flow_mean"]:.4f}' if a["pdr_vs_flow_mean"] != "" else "-")]))
    print("\nNOTE: reliable=no(looped) -> pcap looped by tcpreplay; flow-reconstructed "
          "PDR collapses loops via Flow-ID recurrence and UNDERSTATES delivery. "
          "Use only 'reliable=yes' rows; strict RX-drop PDR deferred to RQ2.")


if __name__ == "__main__":
    main()
