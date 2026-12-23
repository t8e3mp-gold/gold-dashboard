"""Would the feeder have missed a move the gold watcher caught?

Both sides are simulated on the same real one-minute closes from the Binance public mirror over a
bounded span, with the rule the agent applies today:
  the watcher: at each 5-minute boundary it reads the last completed one-minute close and compares
  it with its reference (the price at its last alert); 0.5% continues that alert, 0.75% reverses it.
  the feeder (tools/candidates.py): at each 5-minute boundary it makes the same test on the last
  completed close, and also scans every one-minute close since the previous boundary for a crossing
  that came back before the boundary was read.

Usage: python tools/candidates_fidelity.py [hours]     (default 72, at most 336)
Prints the boundaries evaluated, the alerts each side raises, the watcher alerts the feeder missed
(must be none), and the crossings the feeder adds that the watcher stepped over.
Exit code 1 if the feeder missed anything.
"""
import json, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import candidates as C

SPAN_HOURS = 72
BOUNDARY_MIN = 5      # how often the agent's watcher runs today


def fetch(hours=SPAN_HOURS):
    """One-minute closes for the last `hours`, oldest first, paged 1000 at a time."""
    end = int(datetime.now(timezone.utc).timestamp() * 1000)
    start = end - hours * 3600 * 1000
    out = []
    while start < end:
        url = ("https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=1m&limit=1000"
               "&startTime=%d&endTime=%d" % (C.SYMBOL, start, end))
        raw = json.loads(C.get(url))
        if not raw:
            break
        out += [(datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc), float(k[4])) for k in raw]
        start = int(raw[-1][0]) + 60000
        if len(raw) < 1000:
            break
    return out


def _need(direction, last_direction):
    return C.PRICE_PCT if (last_direction is None or direction == last_direction) else C.REVERSAL_PCT


def watcher(candles):
    """The agent's rule: one close per 5-minute boundary."""
    ref = direction = None
    alerts = []
    for i in range(60, len(candles), BOUNDARY_MIN):
        t, c = candles[i]
        base = ref or candles[i - 60][1]
        pct = (c / base - 1) * 100
        d = "up" if pct > 0 else "down"
        if abs(pct) >= _need(d, direction):
            alerts.append({"boundary": C.ts(t), "ts": C.ts(t), "dir": d, "pct": round(pct, 3), "price": c,
                           "boundary_alert": True})
            ref, direction = c, d
    return alerts


def feeder(candles, cooldown=True):
    """The feeder's rule, exactly as tools/candidates.py runs it: the last completed close is tested
    at each boundary (and moves the reference when it fires), and every close since the previous
    boundary is scanned for a crossing that reverted (which never moves the reference)."""
    ref = direction = last_eval = None
    alerts = []
    for i in range(60, len(candles), BOUNDARY_MIN):
        view = candles[:i + 2]                      # the newest element is the still-forming minute
        price = {"last": view[-2][1], "ref_60m": view[-62][1]}
        boundary, crossing = C.price_moves(view, price, ref, direction, last_eval)
        last_eval = C.ts(view[-2][0])
        for mv, is_boundary in ((boundary, True), (crossing, False)):
            if not mv:
                continue
            d, pct, at, cp = mv
            recent = [a for a in alerts if a["dir"] == d and
                      abs((C.parse_ts(at) - C.parse_ts(a["ts"])).total_seconds()) <= C.PRICE_COOLDOWN_MIN * 60]
            if not recent or not cooldown:
                alerts.append({"boundary": C.ts(candles[i][0]), "ts": at, "dir": d, "pct": pct, "price": cp,
                               "boundary_alert": is_boundary})
            if is_boundary:
                ref, direction = cp, d      # the reference moves even when the item was a repeat
            break
    return alerts


def compare(w, f):
    """A watcher alert counts as covered when the feeder raised the same direction at the same
    5-minute boundary. Anything else is a miss."""
    missed = [a for a in w
              if not [b for b in f if b["dir"] == a["dir"] and b["boundary"] == a["boundary"]]]
    w_keys = {(a["boundary"], a["dir"]) for a in w}
    extra = [a for a in f if (a["boundary"], a["dir"]) not in w_keys]
    return missed, extra


def main(hours=SPAN_HOURS):
    candles = fetch(int(hours))
    if len(candles) < 600:
        raise SystemExit("not enough candles returned (%d)" % len(candles))
    w = watcher(candles)
    f_rule = feeder(candles, cooldown=False)     # the rule itself, no anti-spam folding
    f_prod = feeder(candles, cooldown=True)      # what the committed queue would raise
    missed_rule, extra_rule = compare(w, f_rule)
    missed_prod, extra_prod = compare(w, f_prod)
    f = f_prod
    missed, extra = missed_prod, extra_prod
    boundaries = len(range(60, len(candles), BOUNDARY_MIN))
    print("span: %s .. %s (%d one-minute closes, %d five-minute boundaries)"
          % (C.ts(candles[0][0]), C.ts(candles[-1][0]), len(candles), boundaries))
    print("watcher alerts: %d" % len(w))
    for a in w:
        print("  watcher %s %s %.3f%% @ %.2f" % (a["boundary"], a["dir"], a["pct"], a["price"]))
    print("feeder alerts: %d (%d at a boundary, %d only a crossing inside the gap)"
          % (len(f), len([a for a in f if a["boundary_alert"]]), len([a for a in f if not a["boundary_alert"]])))
    for a in f:
        print("  feeder  %s %s %.3f%% @ %.2f (%s)" % (a["boundary"], a["dir"], a["pct"], a["price"],
                                                     "boundary" if a["boundary_alert"] else "crossed %s" % a["ts"]))
    print("rule only (no anti-spam folding): feeder alerts %d, watcher alerts missed %d"
          % (len(f_rule), len(missed_rule)))
    for a in missed_rule:
        print("  MISSED  %s %s %.3f%%" % (a["boundary"], a["dir"], a["pct"]))
    print("with the 10-minute same-direction cooldown: feeder alerts %d, watcher alerts folded into an "
          "earlier alert of the same direction %d" % (len(f_prod), len(missed_prod)))
    for a in missed_prod:
        cover = [b for b in f_prod if b["dir"] == a["dir"] and
                 abs((C.parse_ts(a["boundary"]) - C.parse_ts(b["ts"])).total_seconds()) <= C.PRICE_COOLDOWN_MIN * 60]
        print("  folded  %s %s %.3f%% -> covered by %s" % (a["boundary"], a["dir"], a["pct"],
                                                          cover[0]["ts"] if cover else "NOTHING"))
    print("extra crossings the feeder adds: %d" % len(extra))
    for a in extra:
        print("  extra   %s %s %.3f%% (crossed %s)" % (a["boundary"], a["dir"], a["pct"], a["ts"]))
    return 1 if missed_rule else 0


if __name__ == "__main__":
    sys.exit(main(*[int(x) for x in sys.argv[1:]]))
