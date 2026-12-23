"""Closed candles for the lab, from free public sources, with the checks that make them usable.

Plan A Binance public data mirror, Plan B Gate.io, Plan C OKX. Only closed candles are kept
(the forming candle is dropped, so nothing can be seen before it exists), the series must be
contiguous at the chosen interval, and prices must be internally consistent. The source, the
range and a short fingerprint travel with every result so a number can always be traced back
to the data behind it.

No account and no key is involved in any of this: these are the public endpoints the
dashboard already reads.
"""

import hashlib
import json
import urllib.request
from datetime import datetime, timezone

INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000,
               "1d": 86_400_000}
OKX_BAR = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}
SOURCES = ("binance", "gate", "okx")


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "gold-dashboard-lab"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _row(ts, o, h, l, c, v):
    return (int(ts), float(o), float(h), float(l), float(c), float(v))


def fetch_binance(symbol, interval, start_ms, now_ms, get=get_json, max_pages=400):
    """Binance public data mirror: 1000 candles per request, walked forward."""
    ms = INTERVAL_MS[interval]
    out, t, pages = [], start_ms, 0
    base = ("https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=%s&limit=1000"
            % (symbol, interval))
    while pages < max_pages:
        rows = get(base + ("&startTime=%d" % t if t else ""))
        pages += 1
        if not rows:
            break
        for r in rows:
            if int(r[6]) <= now_ms:  # close time already passed: the candle is closed
                out.append(_row(r[0], r[1], r[2], r[3], r[4], r[5]))
        t = int(rows[-1][0]) + ms
        if len(rows) < 1000:
            break
    return out


def fetch_gate(symbol, interval, start_ms, now_ms, get=get_json, max_pages=400):
    """Gate.io spot candlesticks: 1000 per request, walked forward. Row order differs."""
    ms = INTERVAL_MS[interval]
    pair = symbol.replace("USDT", "_USDT")
    out, t, pages = [], start_ms, 0
    while pages < max_pages:
        url = ("https://api.gateio.ws/api/v4/spot/candlesticks?currency_pair=%s&interval=%s&limit=1000"
               % (pair, interval))
        if t:
            url += "&from=%d" % (t // 1000)
        rows = get(url)
        pages += 1
        if not rows:
            break
        for r in rows:
            ts = int(r[0]) * 1000
            if ts + ms <= now_ms:  # [ts, quote_volume, close, high, low, open, base_volume, closed]
                out.append(_row(ts, r[5], r[3], r[4], r[2], r[6]))
        t = int(rows[-1][0]) * 1000 + ms
        if len(rows) < 1000:
            break
    return out


def fetch_okx(symbol, interval, start_ms, now_ms, get=get_json, max_pages=400):
    """OKX history candles: 100 per request, walked backwards. Slower, so it is the last plan."""
    ms = INTERVAL_MS[interval]
    inst = symbol.replace("USDT", "-USDT")
    out, after, pages = [], None, 0
    while pages < max_pages:
        url = ("https://www.okx.com/api/v5/market/history-candles?instId=%s&bar=%s&limit=100"
               % (inst, OKX_BAR.get(interval, interval)))
        if after:
            url += "&after=%d" % after
        doc = get(url)
        rows = doc.get("data") or []
        pages += 1
        if not rows:
            break
        for r in rows:
            ts = int(r[0])
            if r[8] == "1" and ts + ms <= now_ms:  # confirmed, and closed
                out.append(_row(ts, r[1], r[2], r[3], r[4], r[5]))
        after = min(int(r[0]) for r in rows)
        if min(int(r[0]) for r in rows) <= start_ms:
            break
    return out


FETCHERS = {"binance": fetch_binance, "gate": fetch_gate, "okx": fetch_okx}


def validate(candles, ms, min_candles=500):
    """Returns an error string, or None when the series is usable as a series."""
    if len(candles) < min_candles:
        return "only %d candles" % len(candles)
    for i, (t, o, h, l, c, v) in enumerate(candles):
        if min(o, h, l, c) <= 0 or v < 0:
            return "non-positive price or negative volume at index %d" % i
        if h < max(o, c) or l > min(o, c) or h < l:
            return "inconsistent high/low at index %d" % i
        if i and t - candles[i - 1][0] != ms:
            return "gap or duplicate at index %d" % i
        if t % ms:
            return "misaligned open time at index %d" % i
    return None


def fingerprint(candles):
    """Short, stable fingerprint of the series: 16 hex characters, enough to trace a run."""
    payload = json.dumps(candles, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def load(symbol="XAUTUSDT", interval="5m", days=240, now_ms=None, sources=SOURCES, get=get_json,
         min_candles=500):
    """Candles plus their provenance. Tries each source in order; a source that fails or
    returns a broken series is named in the meta and the next one is tried."""
    ms = INTERVAL_MS[interval]
    now_ms = now_ms if now_ms is not None else int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    start_ms = now_ms - days * 86_400_000
    tried = []
    for src in sources:
        try:
            candles = FETCHERS[src](symbol, interval, start_ms, now_ms, get=get)
        except Exception as exc:  # a blocked or broken source is a fallback, not a crash
            tried.append("%s: %s" % (src, exc.__class__.__name__))
            continue
        candles = sorted({c[0]: c for c in candles}.values())
        candles = [c for c in candles if c[0] >= start_ms]
        err = validate(candles, ms, min_candles)
        if err:
            tried.append("%s: %s" % (src, err))
            continue
        meta = {
            "source": src,
            "symbol": symbol,
            "interval": interval,
            "count": len(candles),
            "first": iso(candles[0][0]),
            "last": iso(candles[-1][0]),
            "fingerprint": fingerprint(candles),
            "rejected_sources": tried,
        }
        return candles, meta
    raise RuntimeError("no usable candle source: " + "; ".join(tried))
