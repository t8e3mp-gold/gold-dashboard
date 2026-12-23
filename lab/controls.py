"""Two controls that test the execution model rather than the ideas.

Neither is a strategy. Both exist to answer one question: are these rules wrong, or are we only
measuring cost? They are recorded in their own file and labelled as controls, and they are never
mixed into the strategy results.

1. THE MIRROR (a paper counterfactual, NOT tradeable under our rules)
   For every trade the rules took, real or shadow, the mirror asks what the opposite side of the
   same signal would have returned: same entry moment, same exit moment, same size, same fees.
   We are spot only and cannot short, so this is arithmetic on the record, not a strategy, and
   the record says so. Its value is diagnostic: if the mirror gains roughly what the rule loses,
   the signal carries information and we are reading it backwards. If the mirror also loses,
   the bleed is cost and structure and no strategy design fixes it at this stake size.

2. LONGER HOLD ON MAKER FEES
   The same rules with two changes, both assumptions rather than measurements: fills priced as
   resting limit orders (zero slippage) and the BNB-discount maker fee of 0.075 percent per side,
   plus a minimum hold of 12 candles so the exit signal cannot act immediately. Stops still apply,
   so this is not a way of hiding losses. If the bleed is cost, this shrinks it; if the bleed is
   the signal, this changes nothing.

    python lab/controls.py --cache /tmp/lab95.json
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data  # noqa: E402
import engine  # noqa: E402
import risk_gate as G  # noqa: E402
from strategies import registry_all  # noqa: E402

MAKER_FEE = 0.00075  # Binance spot maker fee at VIP 0 with the BNB discount: an assumption
MIN_HOLD = 12


def mirror_of(trades, book):
    """The opposite side of the same entries, as arithmetic. Not tradeable: we cannot short.

    A short of the same size, opened and closed at the same moments, pays the same two fees and
    the same two slippage legs, and earns the negative of the long's gross move:
        short_net = -(net + fees) - fees
    """
    if not trades:
        return {"trades": 0}
    net = sum(t["net"] for t in trades)
    fees = sum(t["entry_fee"] + t["exit_fee"] for t in trades)
    mirror = [-t["net"] - 2 * (t["entry_fee"] + t["exit_fee"]) for t in trades]
    wins = len([x for x in mirror if x > 0])
    return {"trades": len(mirror), "net": round(sum(mirror), 6),
            "net_pct_of_book": round(sum(mirror) / book * 100.0, 4),
            "win_rate_pct": round(wins / len(mirror) * 100.0, 2),
            "long_net": round(net, 6), "fees": round(fees, 6),
            "gross_before_fees": round(net + fees, 6),
            "tradeable": False}


def brief(doc):
    out = {}
    for sid, s in doc["strategies"].items():
        sh = doc["shadow"]["strategies"].get(sid, {})
        out[sid] = {"real": {"trades": s["trades"], "net": s["net"],
                             "net_pct_of_book": s["net_pct_of_book"],
                             "win_rate_pct": s["win_rate_pct"]},
                    "shadow": {"trades": sh.get("trades", 0), "net": sh.get("net", 0.0),
                               "net_pct_of_book": sh.get("net_pct_of_book", 0.0),
                               "win_rate_pct": sh.get("win_rate_pct", 0.0)}}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="XAUTUSDT")
    ap.add_argument("--interval", default="5m")
    ap.add_argument("--days", type=int, default=300)
    ap.add_argument("--out", default=os.path.join(HERE, "records", "controls.json"))
    ap.add_argument("--cache", default=None)
    args = ap.parse_args(argv)

    if args.cache and os.path.exists(args.cache):
        with open(args.cache, encoding="utf-8") as fh:
            cached = json.load(fh)
        candles = [(int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
                   for c in cached["candles"]]
        meta = cached["meta"]
    else:
        candles, meta = data.load(args.symbol, args.interval, args.days)

    base = engine.Engine(registry_all(), limits=G.LIMITS_RESEARCH, symbol=args.symbol).run(candles)
    book = G.LIMITS_RESEARCH["book_per_strategy_usdt"]

    # The mirror, computed on every trade the rules produced, real and shadow together, because
    # together they are the whole signal sample.
    mirror = {}
    for sid, s in base["strategies"].items():
        sample = [t for t in base["trades"] if t["strategy"] == sid]
        sample += [t for t in base["shadow"]["trades"] if t["strategy"] == sid]
        mirror[sid] = mirror_of(sample, book)

    maker = dict(G.LIMITS_RESEARCH)
    maker["fee_per_side"] = MAKER_FEE
    maker["slippage_per_side"] = 0.0
    variant = engine.Engine(registry_all(), limits=maker, symbol=args.symbol,
                            min_hold_bars=MIN_HOLD).run(candles)

    doc = {
        "as_of": base["as_of"],
        "data": meta,
        "labels": {
            "mirror": ("CONTROL, NOT TRADEABLE: the opposite side of the same entries, computed "
                       "as arithmetic on the record. Spot only means we cannot short, so this "
                       "measures whether the signal carries information, not a strategy."),
            "maker_longer_hold": ("CONTROL: the same rules with zero slippage, a 0.075 percent "
                                  "maker fee (an assumption, not a measurement) and a 12 candle "
                                  "minimum hold. Stops still apply."),
        },
        "mirror": mirror,
        "maker_longer_hold": brief(variant),
        "maker_longer_hold_settings": {"fee_per_side": MAKER_FEE, "slippage_per_side": 0.0,
                                       "min_hold_bars": MIN_HOLD},
        "baseline_for_comparison": brief(base),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")

    print("mirror control (opposite side of the same entries, not tradeable):")
    for sid in sorted(mirror):
        m = mirror[sid]
        print("  %-12s %4d trades  long %8.4f (%+6.2f%%)  mirror %8.4f (%+6.2f%%)  gross before fees %+7.4f"
              % (sid, m["trades"], m["long_net"], m["long_net"] / book * 100.0,
                 m["net"], m["net_pct_of_book"], m["gross_before_fees"]))
    print("maker fee 0.075%% + no slippage + 12 candle minimum hold:")
    for sid in sorted(doc["maker_longer_hold"]):
        v = doc["maker_longer_hold"][sid]
        b = doc["baseline_for_comparison"][sid]
        print("  %-12s real %8.4f -> %8.4f   shadow %8.4f -> %8.4f"
              % (sid, b["real"]["net"], v["real"]["net"], b["shadow"]["net"], v["shadow"]["net"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
