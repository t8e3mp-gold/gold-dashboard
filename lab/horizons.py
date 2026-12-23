"""The same three ideas on 4-hour and 1-day candles, over the longest history the data allows.

The question this answers, stated before the run so it cannot be reinterpreted after it: is the
gross edge per trade positive at longer horizons? Not the net. If gross is around zero on 4h and
1d, the ideas have no edge at any horizon and the next step is different ideas. If gross turns
positive while net stays negative, cost is the binding constraint and the answer is fewer, larger
trades.

Two rules hold for this file:

- No parameter is tuned for the longer horizon. The three strategies run exactly as they run on
  5-minute candles: the same bar counts, the same bands, the same stops. The rule is the same
  rule and its clock changes with the candle, which is a consequence of the design, not a fit.
  If any parameter had to change to make a longer horizon work, that would be a fitted result and
  would have to be labelled as one. Nothing here is.
- The comparison printed on every line is the gross move per trade in basis points against the
  30 basis point round trip (0.1 percent per side plus 5 bp of slippage per side). That single
  ratio says more than any percentage total.

XAUT only has candles from late March 2026, which is far too short at a daily horizon, so PAXG is
used as the long-window proxy: a different token for the same metal, on the same venue, with the
same fee schedule. The record says which is which and never mixes them.

    python lab/horizons.py
"""

import argparse
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data  # noqa: E402
import engine  # noqa: E402
import risk_gate as G  # noqa: E402
from strategies import registry_all  # noqa: E402

COST_BPS = 2 * (G.LIMITS["fee_per_side"] + G.LIMITS["slippage_per_side"]) * 10000  # 30.0
JOBS = [("PAXGUSDT", "4h", 2600), ("PAXGUSDT", "1d", 2600),
        ("XAUTUSDT", "4h", 300), ("XAUTUSDT", "1d", 300)]


def _dt(stamp):
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")


def sample_shape(trades):
    """How many independent events the result actually rests on.

    A trade count is not a sample size when the trades arrive in clusters. An episode here is a
    cluster of entries with no gap longer than 30 days, so 22 trades spread over six years read
    as what they are: a handful of market events, not a track record.
    """
    if not trades:
        return {"trades": 0, "real": 0, "shadow": 0, "months": 0, "episodes": 0}
    entries = sorted(t["entry_ts"] for t in trades)
    real = len([t for t in trades if not t.get("shadow")])
    episodes = 1
    for a, b in zip(entries, entries[1:]):
        if (_dt(b) - _dt(a)).days > 30:
            episodes += 1
    return {"trades": len(trades), "real": real, "shadow": len(trades) - real,
            "months": len({e[:7] for e in entries}), "episodes": episodes,
            "first": entries[0], "last": entries[-1],
            "note": "an episode is a cluster of entries with no gap longer than 30 days"}


def per_trade_bps(trades):
    """The average gross move of a trade, in basis points of its own notional.

    gross = net + the fees the trade paid, so this is what the signal did before costs. It is
    directly comparable with the round trip cost, which is also a share of notional.
    """
    if not trades:
        return {"trades": 0}
    gross = sum(t["net"] + t["entry_fee"] + t["exit_fee"] for t in trades)
    notional = sum(t["notional"] for t in trades)
    net = sum(t["net"] for t in trades)
    return {"trades": len(trades),
            "gross_bps": round(gross / notional * 10000.0, 2) if notional else 0.0,
            "net_bps": round(net / notional * 10000.0, 2) if notional else 0.0,
            "cost_bps": round(COST_BPS, 2),
            "edge_over_cost": (round(gross / notional * 10000.0 - COST_BPS, 2)
                               if notional else 0.0)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "records", "horizons.json"))
    ap.add_argument("--only", default=None, help="comma separated symbol:interval pairs")
    args = ap.parse_args(argv)

    jobs = JOBS
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        jobs = [j for j in JOBS if ("%s:%s" % (j[0], j[1])) in wanted]

    rows = []
    for symbol, interval, days in jobs:
        try:
            candles, meta = data.load(symbol, interval, days, min_candles=60)
        except Exception as exc:
            rows.append({"symbol": symbol, "interval": interval, "skipped": str(exc)})
            continue
        doc = engine.Engine(registry_all(), limits=G.LIMITS_RESEARCH, symbol=symbol).run(candles)
        row = {"symbol": symbol, "interval": interval, "candles": meta["count"],
               "first": meta["first"], "last": meta["last"],
               "fingerprint": meta["fingerprint"],
               "proxy": symbol == "PAXGUSDT",
               "market_net_pct": doc["strategies"][sorted(doc["strategies"])[0]]["baseline"]["hold"]["net_pct_of_book"],
               "strategies": {}}
        for sid, s in doc["strategies"].items():
            real = [t for t in doc["trades"] if t["strategy"] == sid]
            shadow = [t for t in doc["shadow"]["trades"] if t["strategy"] == sid]
            row["strategies"][sid] = {
                "real": {"trades": s["trades"], "net": s["net"], "net_pct_of_book": s["net_pct_of_book"],
                         "win_rate_pct": s["win_rate_pct"], "halted": s["halted"],
                         **per_trade_bps(real)},
                "shadow": {"trades": len(shadow), "net": round(sum(t["net"] for t in shadow), 6),
                           **per_trade_bps(shadow)},
                "all_signals": per_trade_bps(real + shadow),
                "sample": sample_shape(real + shadow),
            }
        rows.append(row)

    doc_out = {
        "as_of": max((r["last"] for r in rows if "last" in r), default=None),
        "note": ("same three rules, same bar counts, no parameter tuned for the horizon; gross_bps "
                 "is the average move per trade before costs, against a 30 bp round trip"),
        "cost_bps_round_trip": round(COST_BPS, 2),
        "proxy_note": ("PAXG is a different token for the same metal on the same venue: the long "
                       "window needs it because XAUT candles start in late March 2026"),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc_out, fh, indent=1, sort_keys=True)
        fh.write("\n")

    print("%-10s %-3s %7s %9s  %-12s %8s %8s %8s %8s"
          % ("symbol", "tf", "candles", "market", "strategy", "trades", "gross", "cost", "net"))
    for r in rows:
        if "skipped" in r:
            print("%-10s %-3s  skipped: %s" % (r["symbol"], r["interval"], r["skipped"]))
            continue
        for sid in sorted(r["strategies"]):
            a = r["strategies"][sid]["all_signals"]
            print("%-10s %-3s %7d %+8.2f%%  %-12s %8d %7.1fbp %7.1fbp %7.1fbp"
                  % (r["symbol"], r["interval"], r["candles"], r["market_net_pct"], sid,
                     a["trades"], a["gross_bps"], a["cost_bps"], a["net_bps"]))
    print("gross and cost are per trade, in basis points of that trade's notional; "
          "trades are every signal, real and shadow")
    print()
    print("%-10s %-3s %-12s %6s %6s %6s %7s %8s"
          % ("symbol", "tf", "strategy", "trades", "real", "shadow", "months", "episodes"))
    for r in rows:
        if "skipped" in r:
            continue
        for sid in sorted(r["strategies"]):
            sh = r["strategies"][sid]["sample"]
            print("%-10s %-3s %-12s %6d %6d %6d %7d %8d"
                  % (r["symbol"], r["interval"], sid, sh["trades"], sh["real"], sh["shadow"],
                     sh["months"], sh["episodes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
