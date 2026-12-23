"""What the release criterion would have to be, computed from the rule's own numbers.

The owner approved the standing criterion on 23 December 2026 and withdrew the old one. Both live
in `lab/criterion.py` so the words cannot drift; this file supplies the arithmetic behind them.

It answers, for the running configuration and for the long-window proxy:

1. What is the mean net return per trade, and how big is it against its own variation?
2. How many trades does that edge need before the mean is positive at 95 and 99 percent
   confidence, and the same if the true edge is only half the measured one?
3. How long is that in years at the observed trade rate, and how many independent episodes does it
   imply at the definition the record already uses?
4. Where does the rule stand right now, against the standing criterion and the keep-going rule?

    python lab/gate_math.py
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

JOBS = [("XAUTUSDT", "4h", 400, "running"), ("PAXGUSDT", "4h", 2600, "long-window proxy")]


def one(symbol, interval, days):
    candles, meta = data.load(symbol, interval, days, min_candles=200)
    doc = engine.Engine(registry(), limits=G.LIMITS, symbol=symbol).run(candles)
    sid = registry()[0].id
    trades = [t for t in doc["trades"] if t["strategy"] == sid]
    trades += [t for t in doc["shadow"]["trades"] if t["strategy"] == sid]
    years = (candles[-1][0] - candles[0][0]) / (365.25 * 86_400_000.0)
    out = stats.summary(trades, years)
    out["symbol"] = symbol
    out["interval"] = interval
    out["data"] = meta
    out["beats_hold"] = doc["strategies"][sid]["beats_hold"]
    out["holding_net_pct"] = doc["strategies"][sid]["baseline"]["hold"]["net_pct_of_book"]
    out["strategy_net_pct"] = doc["strategies"][sid]["net_pct_of_book"]
    out["verdict"] = criterion.verdict(out["confidence_now_pct"], out["beats_hold"])
    mean = out["mean_net_pct_per_trade"]
    sd = out["stdev_net_pct_per_trade"]
    rows = []
    for label, mu, z in (("95 percent, measured edge", mean, stats.Z95),
                         ("99 percent, measured edge", mean, stats.Z99),
                         ("95 percent, edge at half", mean / 2.0, stats.Z95),
                         ("99 percent, edge at half", mean / 2.0, stats.Z99)):
        n = stats.needed_trades(mu, sd, z)
        per_year = out.get("trades_per_year") or 0.0
        tpe = out.get("trades_per_episode") or 0.0
        rows.append({"case": label, "assumed_mean_pct": round(mu, 5),
                     "trades_needed": None if n is None else int(n + 0.999),
                     "years": None if n is None or not per_year else round(n / per_year, 1),
                     "episodes": None if n is None or not tpe else round(n / tpe, 0)})
    out["sample_size"] = rows
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "records", "gate_math.json"))
    args = ap.parse_args(argv)

    jobs = []
    for symbol, interval, days, role in JOBS:
        try:
            j = one(symbol, interval, days)
        except Exception as exc:
            jobs.append({"symbol": symbol, "interval": interval, "role": role, "skipped": str(exc)})
            continue
        j["role"] = role
        jobs.append(j)

    running = next((j for j in jobs if j.get("role") == "running"), {})
    out = {
        "criterion": criterion.describe(),
        "jobs": jobs,
        "standing_line": ("confidence the mean is positive: %s percent on %s trades (%s episodes); "
                          "the standing criterion needs 95 percent, the keep-going line is %s percent "
                          "plus beating holding"
                          % (running.get("confidence_now_pct"), running.get("trades"),
                             running.get("episodes"), criterion.KEEP_GOING["confidence_pct"])),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
        fh.write("\n")

    for j in jobs:
        if "skipped" in j:
            print("%s %s: skipped (%s)" % (j["symbol"], j["interval"], j["skipped"]))
            continue
        print("%s %s [%s]: %d trades, %.2f years, %.1f a year, %d episodes"
              % (j["symbol"], j["interval"], j["role"], j["trades"], j["years"],
                 j["trades_per_year"], j["episodes"]))
        print("  mean net %.4f%% per trade, stdev %.4f%%, edge/noise %.4f, win rate %.1f%%"
              % (j["mean_net_pct_per_trade"], j["stdev_net_pct_per_trade"],
                 j["edge_to_noise"] or 0.0, j["win_rate_pct"]))
        if j["trades_needed_95"]:
            print("  confidence now %.1f%%, at 200 trades %.1f%%, at 1000 %.1f%%; %d trades for 95%% = %.1f years"
                  % (j["confidence_now_pct"], j["confidence_at_200_pct"],
                     j["confidence_at_1000_pct"], j["trades_needed_95"], j["years_needed_95"]))
        else:
            print("  confidence now %.1f%%; a negative mean has no sample size that would rescue it"
                  % j["confidence_now_pct"])
        print("  verdict: %s" % j["verdict"])
    print()
    print(out["standing_line"])
    print("retired, with reasons: " + "; ".join(r["criterion"] for r in criterion.RETIRED))
    return 0


if __name__ == "__main__":
    sys.exit(main())
