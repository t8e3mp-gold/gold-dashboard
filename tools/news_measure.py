"""Event-window measurement on 1-minute bars: what the first move did, and whether it held.

Why the public archive and not the live API: data.binance.vision publishes monthly and daily zips of
klines, keyless and complete, and the live endpoint refuses whole regions. Those zips are also the
only free source carrying taker-buy volume and trade counts, which is what any aggressive-flow
question needs.

Definitions are fixed here so a later reader can reproduce every number in docs/news-caution-flag.md:
  t0    the bar whose open time equals the release minute (the first bar containing the release)
  r0    log(close[t0+15] / close[t0-1])     the first move, 15 minutes after the release
  r1    log(close[t0+60] / close[t0-1])     the same move an hour after the release
  r4    log(close[t0+240] / close[t0-1])    four hours after
  ret   r1 / r0                             how much of the first move is still there
  HOLD  ret >= 0.70      FADE  ret <= 0.30 or the sign reversed      MIXED otherwise

Everything here is arithmetic on bars. Nothing is fitted except the walk-forward thresholds, which
are chosen on the first 60% of the events by time and scored on the last 40%.
"""
from __future__ import annotations

import bisect
import csv
import glob
import io
import json
import math
import os
import statistics
import sys
import zipfile

PRE, POST, H1, H2 = 120, 240, 15, 60
BAR_COLS = ("t", "o", "h", "l", "c", "v", "qv", "n", "tb", "tq")
SIGNALS = ("vol_ratio", "taker_adv", "wick_adv", "pre_drift", "brk", "persist", "vol_decay", "rng_bps")


# ----------------------------------------------------------------------------- loading

def _secs(raw: str) -> int:
    """The archive switched from milliseconds to microseconds in 2025; normalise to seconds."""
    v = int(raw)
    if v > 10 ** 15:
        return v // 1_000_000
    if v > 10 ** 11:
        return v // 1_000
    return v


def read_bars(path: str) -> list[tuple]:
    """One file, either a raw .csv or the .zip the archive ships. Rows are (t, o, h, l, c, v, qv, n, tb, tq)."""
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = z.namelist()[0]
            text = io.TextIOWrapper(z.open(name), encoding="utf-8", errors="replace")
            return _rows(text)
    with open(path, encoding="utf-8", errors="replace") as fh:
        return _rows(fh)


def _rows(lines) -> list[tuple]:
    out = []
    for r in csv.reader(lines):
        if len(r) < 10:
            continue
        try:
            out.append((_secs(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]),
                        float(r[5]), float(r[7]), float(r[8]), float(r[9]), float(r[10])))
        except (ValueError, IndexError):
            continue                      # a header line or a truncated tail
    return out


def load(symbol: str, klines_dir: str) -> dict:
    """All bars for a symbol, sorted and deduplicated, as parallel lists plus a timestamp index."""
    files = sorted(glob.glob(os.path.join(klines_dir, "%s-1m-*.csv" % symbol)) +
                   glob.glob(os.path.join(klines_dir, "%s-1m-*.zip" % symbol)))
    bars, bad = [], []
    for f in files:
        try:
            bars += read_bars(f)
        except Exception:
            # A truncated download or an error page saved under a .zip name must not kill the run:
            # the bars that did arrive are still usable, and the bad file is named in the output.
            bad.append(os.path.basename(f))
    bars.sort(key=lambda b: b[0])
    dedup, last = [], None
    for b in bars:
        if b[0] != last:
            dedup.append(b)
            last = b[0]
    cols = list(zip(*dedup)) if dedup else [()] * 10
    return {"symbol": symbol, "files": len(files), "bars": len(dedup), "bad_files": bad,
            **{name: list(cols[i]) for i, name in enumerate(BAR_COLS)},
            "first": dedup[0][0] if dedup else None, "last": dedup[-1][0] if dedup else None}


# ----------------------------------------------------------------------------- features

def measure_one(k: dict, ts: int) -> dict | None:
    """Every feature for one release minute, or None when the bars around it are not there."""
    t = k["t"]
    i0 = bisect.bisect_left(t, ts)
    if i0 < PRE or i0 + POST >= len(t) or t[i0] != ts:
        return None
    c, h, l, v, qv, n, tb, o = k["c"], k["h"], k["l"], k["v"], k["qv"], k["n"], k["tb"], k["o"]
    p_pre = c[i0 - 1]
    p15, p60, p240 = c[i0 + H1 - 1], c[i0 + H2 - 1], c[i0 + POST - 1]
    if min(p_pre, p15, p60, p240) <= 0:
        return None
    a, b = i0, i0 + H1
    rng = max(h[a:b]) - min(l[a:b])
    volw = sum(v[a:b])
    base = []
    for d in range(1, 21):
        j = i0 - 1440 * d
        if j - PRE < 0:
            break
        base.append(sum(v[j:j + H1]))
    base_med = statistics.median(base) if base else float("nan")
    r0 = math.log(p15 / p_pre)
    sign = 1 if r0 > 0 else (-1 if r0 < 0 else 0)
    bars_up = sum(1 for x in range(a, b) if (c[x] - o[x]) * sign > 0)
    return {
        "ts": ts, "r0": r0, "r1": math.log(p60 / p_pre), "r4": math.log(p240 / p_pre),
        "r5": math.log(c[i0 + 4] / p_pre), "r60_240": math.log(p240 / p60),
        "abs0_bps": abs(r0) * 1e4,
        "vol_ratio": (volw / base_med) if base_med and base_med > 0 else float("nan"),
        "taker_imb": ((2 * sum(tb[a:b]) - volw) / volw) if volw > 0 else float("nan"),
        "wick_up": ((max(h[a:b]) - p15) / rng) if rng > 0 else float("nan"),
        "wick_dn": ((p15 - min(l[a:b])) / rng) if rng > 0 else float("nan"),
        "pre_drift": math.log(c[i0 - 1] / c[i0 - 61]),
        "brk": (max(h[a:b]) - max(h[i0 - 60:i0])) / p_pre * 1e4 if sign > 0
               else (min(l[i0 - 60:i0]) - min(l[a:b])) / p_pre * 1e4,
        "persist": (bars_up / H1) if sign else float("nan"),
        "vol_decay": (sum(v[i0 + 10:i0 + 15]) / sum(v[i0:i0 + 5])) if sum(v[i0:i0 + 5]) > 0 else float("nan"),
        "rng_bps": statistics.median([(h[x] - l[x]) / c[x] for x in range(a, b)]) * 1e4,
        "qv": sum(qv[a:b]), "trades": sum(n[a:b]),
        "fade5": (r0 - math.log(c[i0 + 4] / p_pre)) * sign * 1e4,
    }


def measure(k: dict, events: list[dict]) -> list[dict]:
    """One row per release minute.

    The calendar keeps two releases that share a minute (PCE and the GDP estimate often do), but the
    price can only react once, so counting both would enter the same reaction twice. The first one in
    calendar order wins and the rest are dropped here, not in the calendar.
    """
    rows, missed, seen = [], 0, set()
    for e in events:
        ts = e["ts"]
        if ts in seen:
            continue
        seen.add(ts)
        row = measure_one(k, ts)
        if row is None:
            missed += 1
            continue
        row["kind"] = e.get("kind", "")
        row["impact"] = e.get("impact", 0)
        rows.append(row)
    return rows


def classify(rows: list[dict], floor_bps: float = 5.0, hold: float = 0.70, fade: float = 0.30) -> list[dict]:
    """Attach ret and HOLD/FADE/MIXED. Events whose first move is under the floor are not classified."""
    out = []
    for r in rows:
        if r["abs0_bps"] < floor_bps or r["r0"] == 0:
            continue
        r = dict(r)
        r["ret"] = r["r1"] / r["r0"]
        r["cat"] = "HOLD" if r["ret"] >= hold else ("FADE" if r["ret"] <= fade else "MIXED")
        sign = 1 if r["r0"] > 0 else -1
        r["wick_adv"] = -(r["wick_up"] if sign > 0 else r["wick_dn"])
        r["taker_adv"] = r["taker_imb"] * sign
        r["pre_adv"] = r["pre_drift"] * sign
        out.append(r)
    return out


# ----------------------------------------------------------------------------- statistics

def wilson(k: int, n: int, z: float = 1.96) -> tuple:
    if n == 0:
        return (float("nan"),) * 3
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - hw), min(1.0, c + hw)


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for q in range(i, j + 1):
            ranks[order[q]] = avg
        i = j + 1
    return ranks


def auc(y: list[int], x: list[float]) -> float:
    """Rank-based AUC, ties averaged. 0.5 is chance."""
    pairs = [(yy, xx) for yy, xx in zip(y, x) if xx == xx]
    if not pairs:
        return float("nan")
    ys = [p[0] for p in pairs]
    ranks = _ranks([p[1] for p in pairs])
    n1 = sum(ys)
    n0 = len(ys) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    s = sum(r for r, yy in zip(ranks, ys) if yy == 1)
    return (s - n1 * (n1 + 1) / 2) / (n1 * n0)


def signal_table(rows: list[dict], train_frac: float = 0.6) -> list[dict]:
    """Walk-forward: orient and threshold on the first events, score on the last ones."""
    s = sorted([r for r in rows if r["cat"] in ("HOLD", "FADE")], key=lambda r: r["ts"])
    n = len(s)
    cut = int(n * train_frac)
    if cut < 10 or n - cut < 5:
        return []
    y = [1 if r["cat"] == "HOLD" else 0 for r in s]
    out = []
    for sig in SIGNALS:
        xs = [r.get(sig, float("nan")) for r in s]
        a_tr = auc(y[:cut], xs[:cut])
        orient = 1.0 if (a_tr != a_tr or a_tr >= 0.5) else -1.0
        sc = [orient * x for x in xs]
        train = [v for v in sc[:cut] if v == v]
        if not train:
            continue
        thr = statistics.median(train)
        fire = [(i, v) for i, v in enumerate(sc) if v == v and v >= thr and i >= cut]
        k = sum(1 for i, _ in fire if y[i] == 1)
        p, lo, hi = wilson(k, len(fire))
        out.append({"signal": sig, "orient": orient, "auc": auc(y, sc),
                    "train_hit": (sum(1 for i, v in enumerate(sc[:cut]) if v == v and v >= thr and y[i] == 1)
                                  / max(1, sum(1 for v in sc[:cut] if v == v and v >= thr))),
                    "test_n": len(fire), "test_hit": p, "test_lo": lo, "test_hi": hi,
                    "base": (sum(y[cut:]) / max(1, n - cut))})
    return out


def report(rows: list[dict], label: str) -> dict:
    m = [r for r in rows if r["abs0_bps"] >= 5]
    cats = {}
    for r in m:
        cats[r["cat"]] = cats.get(r["cat"], 0) + 1
    by_kind = {}
    for r in m:
        by_kind.setdefault(r["kind"], []).append(r)
    return {
        "label": label, "events": len(rows), "classified": len(m),
        "hold_share": (cats.get("HOLD", 0) / len(m)) if m else None,
        "fade_share": (cats.get("FADE", 0) / len(m)) if m else None,
        "cats": cats,
        "median_abs0_bps": statistics.median([r["abs0_bps"] for r in m]) if m else None,
        "median_abs1_bps": statistics.median([abs(r["r1"]) * 1e4 for r in m]) if m else None,
        "median_abs4_bps": statistics.median([abs(r["r4"]) * 1e4 for r in m]) if m else None,
        "by_kind": {k: {"n": len(v), "hold": sum(1 for r in v if r["cat"] == "HOLD") / len(v)}
                    for k, v in sorted(by_kind.items())},
        "signals": signal_table(m),
    }


def events_from_csv(path: str) -> list[dict]:
    """Events as (epoch seconds, kind, impact). Accepts the ISO 'utc' column release_calendar writes
    and a bare epoch integer, because both have existed in this repository's files."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            raw = (row.get("utc") or "").strip()
            try:
                ts = int(raw) if raw.isdigit() else int(datetime_to_epoch(raw))
            except Exception:
                continue
            out.append({"ts": ts, "kind": row.get("kind", ""), "impact": int(row.get("impact") or 0)})
    return out


def datetime_to_epoch(s: str) -> float:
    import datetime as dt
    s = s.strip().replace("Z", "+00:00")
    return dt.datetime.fromisoformat(s).timestamp()


def main(argv: list[str]) -> int:
    kdir = "data/klines-archive"
    events_path = "data/events.csv"
    out_dir = "research"
    symbols = ["XAUTUSDT", "PAXGUSDT"]
    i = 1
    while i < len(argv):
        if argv[i] == "--klines-dir":
            kdir = argv[i + 1]; i += 2
        elif argv[i] == "--events":
            events_path = argv[i + 1]; i += 2
        elif argv[i] == "--symbols":
            symbols = argv[i + 1].split(","); i += 2
        elif argv[i] == "--out":
            out_dir = argv[i + 1]; i += 2
        else:
            print("unknown argument %s" % argv[i], file=sys.stderr); return 2
    events = events_from_csv(events_path)
    os.makedirs(out_dir, exist_ok=True)
    summary = []
    for sym in symbols:
        k = load(sym, kdir)
        if not k["bars"]:
            summary.append({"symbol": sym, "error": "no bars found in %s" % kdir})
            continue
        rows = classify(measure(k, events))
        rep = report(rows, sym)
        rep["bars"] = k["bars"]
        rep["files"] = k["files"]
        rep["bad_files"] = k["bad_files"]
        path = os.path.join(out_dir, "measured-%s.csv" % sym.lower())
        with open(path, "w", newline="", encoding="utf-8") as fh:
            cols = ["ts", "kind", "abs0_bps", "r0", "r1", "r4", "ret", "cat", "vol_ratio",
                    "taker_adv", "wick_adv", "pre_adv", "brk", "persist", "vol_decay", "rng_bps", "fade5"]
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        rep["written"] = path
        summary.append(rep)
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
