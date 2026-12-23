"""Does a smaller position let a rule survive its own losing streak?

The 20 percent halt is a share of the book, so it arrives after the same percentage loss whatever
the position size. A smaller position does not make the rule safer; it makes every loss smaller
in absolute terms while the same share of the book disappears. What a smaller position changes is
how long the rule lives before the halt, because fewer dollars are at risk per trade and the fees
are a smaller share of the book per trade... which is exactly the thing worth measuring rather
than arguing about.

One constraint has to be faced first: the venue will not accept an order below 5 USDT. At the
owner's 30 USDT capital that means the smallest possible position is 5 USDT, which is 50 percent
of a 10 USDT book. Ten and thirty percent of his book are not order sizes that exist on the
exchange. So this control runs on a scaled paper book, clearly labelled as such, with every limit
scaled by the same factor so the only thing that changes between rows is the position size as a
share of the book. It also runs the two sizes that do exist at his capital, so the constraint is
visible in the same table.

    python lab/sizing.py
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


def scaled_limits(book, fraction):
    """Every limit scaled with the book, except the position cap, which is set by fraction.
    The venue minimum stays where the venue puts it, because it is not our number to scale."""
    return dict(G.LIMITS_RESEARCH,
                book_per_strategy_usdt=book,
                max_position_usdt=round(book * fraction, 6),
                max_total_exposure_usdt=book * 2,        # two thirds of the three-book capital
                max_daily_loss_usdt=round(book * 0.2, 6),  # the same 6.7 percent of capital
                min_notional_usdt=G.LIMITS["min_notional_usdt"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="PAXGUSDT")
    ap.add_argument("--interval", default="4h")
    ap.add_argument("--days", type=int, default=2600)
    ap.add_argument("--book", type=float, default=30.0, help="paper book per strategy, USDT")
    ap.add_argument("--sizes", default="5,9,15,30",
                    help="position sizes in USDT; only sizes the exchange will accept")
    ap.add_argument("--out", default=os.path.join(HERE, "records", "sizing.json"))
    ap.add_argument("--cache", default=None)
    args = ap.parse_args(argv)

    if args.cache and os.path.exists(args.cache):
        with open(args.cache, encoding="utf-8") as fh:
            cached = json.load(fh)
        candles = [(int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
                   for c in cached["candles"]]
        meta = cached["meta"]
    else:
        candles, meta = data.load(args.symbol, args.interval, args.days, min_candles=500)

    sizes = [float(x) for x in args.sizes.split(",") if x.strip()]
    rows = []
    for size in sizes:
        limits = scaled_limits(args.book, size / args.book)
        limits["max_position_usdt"] = size  # the size itself, not a rounded share
        doc = engine.Engine(registry_all(), limits=limits, symbol=args.symbol).run(candles)
        for sid in sorted(doc["strategies"]):
            st = doc["strategies"][sid]
            sh = doc["shadow"]["strategies"].get(sid, {})
            rows.append({
                "book": args.book, "position_usdt": size,
                "share_pct": round(size / args.book * 100.0, 1),
                "strategy": sid,
                "real_trades": st["trades"], "real_net": st["net"],
                "real_net_pct": st["net_pct_of_book"],
                "halted": st["halted"], "halted_at": st["halted_at"],
                "max_drawdown_pct": st["max_drawdown_pct"],
                "headroom_below_halt_pct": round(limits["max_strategy_drawdown_pct"] - st["max_drawdown_pct"], 2),
                "shadow_trades": sh.get("trades", 0), "shadow_net": sh.get("net", 0.0),
                "shadow_net_pct": sh.get("net_pct_of_book", 0.0),
                "beats_hold": st["beats_hold"],
            })

    doc_out = {
        "as_of": engine.iso(candles[-1][0]),
        "data": meta,
        "note": ("only the position size changes between rows; every other limit is scaled with "
                 "the book so the rules are identical in relative terms. The venue minimum of 5 "
                 "USDT is not scaled, because it is the exchange's number"),
        "venue_minimum_note": ("at a 10 USDT book the smallest possible position is 5 USDT, half "
                               "the book: 10 and 30 percent of his capital are not order sizes the "
                               "exchange will accept"),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc_out, fh, indent=1, sort_keys=True)
        fh.write("\n")

    print("book %.0f USDT per strategy, PAXG 4h, halt 20%%, nothing tuned" % args.book)
    print("%6s %7s %-12s %6s %9s %8s %8s %8s %-5s %9s"
          % ("share", "pos", "strategy", "trades", "net", "net%", "maxdd", "headroom", "halt", "shadow%"))
    for r in rows:
        print("%5.1f%% %6.0fu %-12s %6d %9.4f %7.2f%% %7.2f%% %7.2f%% %-5s %8.2f%%"
              % (r["share_pct"], r["position_usdt"], r["strategy"], r["real_trades"],
                 r["real_net"], r["real_net_pct"], r["max_drawdown_pct"],
                 r["headroom_below_halt_pct"], "yes" if r["halted"] else "no",
                 r["shadow_net_pct"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
