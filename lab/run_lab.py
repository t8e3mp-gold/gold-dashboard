"""Run the lab and write its records.

    python lab/run_lab.py --days 300 --full-log /tmp/lab-decisions.jsonl

What lands in the repository: summary.json (the numbers a person reads, with the hold baseline
on every strategy) and trades.json (every closed trade with its reasons). What does not: the
full per-candle decision log and the full event list, which are megabytes per run and belong in
the workflow artifact, not in git.

Three control runs sit beside the main result. They are controls, not results: they exist to
show what the rules and the gate cost or prevented, and each one is labelled that way in the
record.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import criterion  # noqa: E402
import data  # noqa: E402
import engine  # noqa: E402
import risk_gate as G  # noqa: E402
import stats  # noqa: E402
from strategies import registry  # noqa: E402

REFUSAL_SAMPLE = 20


def run_once(candles, limits, symbol, strategies=None, full_log=None):
    return engine.Engine(strategies or registry(), limits=limits, symbol=symbol).run(candles, full_log=full_log)


def brief(doc):
    return {sid: {"trades": s["trades"], "net": s["net"], "net_pct_of_book": s["net_pct_of_book"],
                  "max_drawdown_pct": s["max_drawdown_pct"], "refusals": s["refusals"],
                  "beats_hold": s["beats_hold"],
                  "shadow": {k: v for k, v in doc["shadow"]["strategies"].get(sid, {}).items()
                             if k in ("trades", "net", "net_pct_of_book", "win_rate_pct",
                                      "avg_net_per_trade", "max_drawdown_pct")}}
            for sid, s in doc["strategies"].items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    # The running configuration from 23 Dec 2026: his own instrument, the horizon the research
    # record found an edge on, one strategy, 9 USDT of a 30 USDT book. PAXG is used only for the
    # long-window research, never for the running record.
    ap.add_argument("--symbol", default="XAUTUSDT")
    ap.add_argument("--interval", default="4h")
    ap.add_argument("--days", type=int, default=300)
    ap.add_argument("--out", default=os.path.join(HERE, "records"))
    ap.add_argument("--full-log", default=None, help="write every candle decision here")
    ap.add_argument("--events", default=None, help="write every fill and refusal here")
    ap.add_argument("--cache", default=None, help="read and write the candle series here")
    args = ap.parse_args(argv)

    if args.cache and os.path.exists(args.cache):
        with open(args.cache, encoding="utf-8") as fh:
            cached = json.load(fh)
        candles = [(int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
                   for c in cached["candles"]]
        meta = cached["meta"]
    else:
        candles, meta = data.load(args.symbol, args.interval, args.days)
        if args.cache:
            with open(args.cache, "w", encoding="utf-8") as fh:
                json.dump({"meta": meta, "candles": candles}, fh)

    log = open(args.full_log, "w", encoding="utf-8") if args.full_log else None
    try:
        doc = run_once(candles, G.LIMITS, args.symbol, full_log=log)
    finally:
        if log:
            log.close()

    controls = {"note": "controls, not results: they show what the rules and the gate cost or prevented"}

    # Same rules, no slippage. Fees cannot be wished away; the slippage number is ours and
    # arbitrary, so the reader sees what it costs.
    flat = dict(G.LIMITS)
    flat["slippage_per_side"] = 0.0
    controls["no_slippage"] = brief(run_once(candles, flat, args.symbol))
    controls["slippage_bps_per_side"] = round(G.LIMITS["slippage_per_side"] * 10000, 2)

    # Same rules with the 20 percent drawdown halt removed: what the halt prevented, or cost.
    relaxed = dict(G.LIMITS)
    relaxed["max_strategy_drawdown_pct"] = 100.0
    controls["halt_removed"] = brief(run_once(candles, relaxed, args.symbol))

    # Each strategy alone, against the three sharing one account and one exposure cap: what
    # the shared gate costs each of them.
    solo = {}
    for s in registry():
        solo[s.id] = brief(run_once(candles, G.LIMITS, args.symbol, strategies=[s]))[s.id]
    controls["solo"] = solo
    doc["controls"] = controls

    # The standing gate line: the confidence in the mean, recomputed on every run so it visibly
    # moves as trades accumulate instead of arriving as a verdict decades later.
    every = doc["trades"] + doc["shadow"]["trades"]
    years = doc["window"]["days"] / 365.25
    gate_stats = stats.summary(every, years)
    only = next(iter(doc["strategies"].values()))
    doc["gate"] = {
        "criterion": criterion.describe(),
        "stats": gate_stats,
        "beats_hold": only["beats_hold"],
        "verdict": criterion.verdict(gate_stats["confidence_now_pct"], only["beats_hold"]),
        "line": ("confidence the mean is positive: %s percent on %d trades (%d episodes), "
                 "standing criterion 95 percent, keep-going line %s percent plus beating holding"
                 % (gate_stats["confidence_now_pct"], gate_stats["trades"],
                    gate_stats["episodes"], criterion.KEEP_GOING["confidence_pct"])),
    }

    doc["data"] = meta
    doc["tool"] = {"script": "lab/run_lab.py", "version": 3,
                   "sources": "Binance public mirror, then Gate.io, then OKX; closed candles only"}

    events = doc.pop("events")
    refusals = [e for e in events if e["kind"] == "refusal"]
    doc["refusals"]["sample"] = refusals[:REFUSAL_SAMPLE]
    trades = doc.pop("trades")
    shadow_trades = doc["shadow"].pop("trades", [])

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(args.out, "trades.json"), "w", encoding="utf-8") as fh:
        json.dump({"as_of": doc["as_of"], "count": len(trades), "trades": trades},
                  fh, indent=1, sort_keys=True)
        fh.write("\n")
    if args.events:
        with open(args.events, "w", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e, sort_keys=True) + "\n")
            for t in shadow_trades:
                fh.write(json.dumps(dict(t, kind="shadow_trade"), sort_keys=True) + "\n")

    acct = doc["account"]
    hold = doc["strategies"][sorted(doc["strategies"])[0]]["baseline"]["hold"]
    print("%s %s -> %s: %d candles, %d trades, net %.4f USDT (%.3f%%)"
          % (meta["symbol"], meta["interval"], doc["as_of"], meta["count"], acct["trades"],
             acct["net"], acct["net_pct"]))
    print("  holding the same book: %+.4f USDT (%+.2f%%), cash: 0.00" % (hold["net"], hold["net_pct_of_book"]))
    for sid in sorted(doc["strategies"]):
        s = doc["strategies"][sid]
        sh = doc["shadow"]["strategies"].get(sid, {})
        print("  %-12s real: %3d trades net %8.4f (%+6.2f%%) win %5.1f%% dd %5.2f%% vs hold %s"
              % (sid, s["trades"], s["net"], s["net_pct_of_book"], s["win_rate_pct"],
                 s["max_drawdown_pct"], "better" if s["beats_hold"] else "worse"))
        if sh:
            print("  %-12s shadow: %3d trades net %8.4f (%+6.2f%%) win %5.1f%% dd %5.2f%%"
                  % ("", sh.get("trades", 0), sh.get("net", 0.0), sh.get("net_pct_of_book", 0.0),
                     sh.get("win_rate_pct", 0.0), sh.get("max_drawdown_pct", 0.0)))
    gate = doc["thousand_trade_gate"]
    print("  count: %d real + %d shadow = %d trades (shadow trades were never positions)"
          % (gate["real"], gate["shadow"], gate["counted"]))
    print("  " + doc["gate"]["line"])
    print("  verdict: " + doc["gate"]["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
