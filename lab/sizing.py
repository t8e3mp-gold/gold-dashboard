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
from strategies import s2_breakout, s3_trend  # noqa: E402

KEEP = ("s2_breakout", "s3_trend")


def scaled_limits(book, fraction):
    """Every limit scaled with the book, except the position cap, which is set by fraction.
    The venue minimum stays where the venue puts it, because it is not our number to scale."""
    return dict(G.LIMITS,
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

    rows = []
    # The owner's own capital first, where only 50 percent and 100 percent are order sizes that
    # the venue will accept. Then a scaled paper book, where 10, 30 and 100 percent all exist.
    for label, book, fractions in (("owner capital, 10 USDT book", 10.0, (0.5, 1.0)),
                                   ("scaled paper book, 100 USDT", 100.0, (0.1, 0.3, 1.0))):
        for f in fractions:
            limits = scaled_limits(book, f)
            doc = engine.Engine([s2_breakout.Breakout(), s3_trend.TrendFollow()],
                                limits=limits, symbol=args.symbol).run(candles)
            for sid in KEEP:
                s = doc["strategies"][sid]
                sh = doc["shadow"]["strategies"].get(sid, {})
                rows.append({
                    "label": label, "book": book, "fraction": f,
                    "position_usdt": round(book * f, 4), "strategy": sid,
                    "real_trades": s["trades"], "real_net": s["net"],
                    "real_net_pct": s["net_pct_of_book"],
                    "halted": s["halted"], "halted_at": s["halted_at"],
                    "max_drawdown_pct": s["max_drawdown_pct"],
                    "shadow_trades": sh.get("trades", 0), "shadow_net": sh.get("net", 0.0),
                    "shadow_net_pct": sh.get("net_pct_of_book", 0.0),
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

    print("%-28s %6s %8s %-12s %6s %9s %8s %-6s %8s"
          % ("book", "share", "position", "strategy", "trades", "net", "net%", "halt", "shadow"))
    for r in rows:
        print("%-28s %5.0f%% %7.2fu %-12s %6d %9.4f %7.2f%% %-6s %8.4f"
              % (r["label"], r["fraction"] * 100, r["position_usdt"], r["strategy"],
                 r["real_trades"], r["real_net"], r["real_net_pct"],
                 "yes" if r["halted"] else "no", r["shadow_net"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
