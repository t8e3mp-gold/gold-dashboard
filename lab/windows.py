"""The same three rules over several windows, so one regime cannot pass for a result.

    python lab/windows.py --windows 7,14,30,60,95

One long run answers "did it work in that market". This answers "did it work in any market",
which is the question that decides whether a rule is worth more of our time. The market column
is the same book simply held over the same window, so every row shows the rules against the
thing they have to beat.

Writes records/windows.json. Cheap enough to run beside the main record every day.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data  # noqa: E402
import risk_gate as G  # noqa: E402
import engine  # noqa: E402
from strategies import registry_all  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="XAUTUSDT")
    ap.add_argument("--interval", default="5m")
    ap.add_argument("--windows", default="7,14,30,60,95")
    ap.add_argument("--days", type=int, default=None, help="fetch span, default the longest window")
    ap.add_argument("--out", default=os.path.join(HERE, "records", "windows.json"))
    ap.add_argument("--cache", default=None)
    args = ap.parse_args(argv)

    windows = sorted({int(x) for x in args.windows.split(",") if x.strip()})
    days = args.days or max(windows)

    if args.cache and os.path.exists(args.cache):
        with open(args.cache, encoding="utf-8") as fh:
            cached = json.load(fh)
        candles = [(int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
                   for c in cached["candles"]]
        meta = cached["meta"]
    else:
        candles, meta = data.load(args.symbol, args.interval, days)

    last = candles[-1][0]
    rows = []
    for d in windows:
        sub = [c for c in candles if c[0] >= last - d * 86_400_000]
        if len(sub) < 500:
            rows.append({"days": d, "candles": len(sub), "skipped": "not enough candles"})
            continue
        doc = engine.Engine(registry_all(), limits=G.LIMITS_RESEARCH).run(sub)
        st = doc["strategies"]
        hold = st[sorted(st)[0]]["baseline"]["hold"]["net_pct_of_book"]
        rows.append({
            "days": d,
            "candles": len(sub),
            "market_net_pct": hold,
            "trades": doc["account"]["trades"],
            "account_net_pct": doc["account"]["net_pct"],
            "strategies": {sid: {"net_pct": s["net_pct_of_book"], "trades": s["trades"],
                                 "max_drawdown_pct": s["max_drawdown_pct"],
                                 "halted": s["refusals_by_code"].get("R_STRATEGY_DRAWDOWN", 0) > 0,
                                 "beats_hold": s["beats_hold"]}
                           for sid, s in st.items()},
        })

    doc_out = {"as_of": engine.iso(last), "data": meta,
               "note": ("one row per window, same rules throughout; market_net_pct is the same "
                        "book simply held over that window"),
               "windows": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc_out, fh, indent=1, sort_keys=True)
        fh.write("\n")

    print("%-6s %8s %9s  %s" % ("days", "candles", "market", "  ".join("%-10s" % s.id for s in registry_all())))
    for r in rows:
        if "skipped" in r:
            print("%-6d %8d  %s" % (r["days"], r["candles"], r["skipped"]))
            continue
        cells = "  ".join("%+7.2f%%%s" % (s["net_pct"], "*" if s["halted"] else " ")
                          for s in r["strategies"].values())
        print("%-6d %8d %+8.2f%%  %s" % (r["days"], r["candles"], r["market_net_pct"], cells))
    print("* = the strategy hit its 20 percent drawdown halt inside that window")
    return 0


if __name__ == "__main__":
    sys.exit(main())
