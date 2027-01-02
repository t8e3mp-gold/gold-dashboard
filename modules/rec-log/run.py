"""rec-log: the recommendation decision log. One fixed record per decision.

The demo side writes records into inbox/decisions.jsonl (append only, one JSON object per line).
This module merges that inbox into data/rec-log.json (append only, deduped by id, stored sorted by
ts_decision), scores every decision whose horizon has passed, and publishes a small summary the phone
page can read. The agent that made a decision never scores it: the score is computed here, once, from the
decision's own venue and net of the fees recorded in the record.

Contract: docs/REC_LOG_CONTRACT.md. Invariants are enforced here and in tools/check_rec_log.py.
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
KEEP = 87600                     # a log entry is history: it never goes stale
SUMMARY_MAX_AGE_H = 8
TIME = "%Y-%m-%dT%H:%M:%SZ"
VENUES = ("binance", "gateio", "kucoin")
BASIS = ("close_1h_below", "close_1d_below", "touch")
STATUSES = ("win", "loss", "flat", "invalidated", "expired", "unscored")
ID_RE = re.compile(r"^reclog\.[a-z0-9]+\.[0-9]{8}t[0-9]{6}z$")
PRIVATE = ("balance", "order_id", "telegram", "account", "screenshot", "password", "api_key", "secret", "email")
SRC = {"name": "recommendation decision log, scored by the pipeline on the decision's own venue",
       "url": "https://github.com/t8e3mp-gold/gold-dashboard/blob/main/docs/REC_LOG_CONTRACT.md"}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime(TIME)


def parse(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def num(x, k, lo=None, hi=None):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise ValueError(k + " must be a number")
    if lo is not None and x < lo:
        raise ValueError("%s below %s" % (k, lo))
    if hi is not None and x > hi:
        raise ValueError("%s above %s" % (k, hi))


def numeric_set(obj, out=None):
    """Every number that appears in a record, as normalised strings, including the digits of ISO times.
    Used to check that reason_ar cites no number the record does not contain."""
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            numeric_set(v, out)
    elif isinstance(obj, list):
        for v in obj:
            numeric_set(v, out)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out |= digits(str(obj))
    elif isinstance(obj, str):
        out |= digits(obj)
    return out


def digits(s):
    """Normalise every number-looking token in a string: Arabic-Indic digits to ASCII, comma decimal to dot,
    trailing zeros dropped, leading zeros dropped. '3,525.00' and '3525' both give {'3525'}."""
    t = str(s).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    out = set()
    for m in re.finditer(r"[0-9]+(?:[.,][0-9]+)?", t):
        x = m.group(0).replace(",", ".")
        if "." in x:
            a, b = x.split(".")
            b = b.rstrip("0")
            x = a + "." + b if b else a
        x = x.lstrip("0") or "0"
        out.add(x)
    return out


def check_record(r):
    """One inbox record against the contract. Raises ValueError; returns the canonical record (id lowercased)."""
    if not isinstance(r, dict):
        raise ValueError("record must be an object")
    for k in ("id", "title_ar", "unit", "value", "source", "fetched_at", "label", "max_age_hours", "checked_against"):
        if k not in r:
            raise ValueError("record missing " + k)
    rid = str(r["id"]).lower()
    if not ID_RE.match(rid):
        raise ValueError("bad id %r: expected reclog.<pair>.<YYYYMMDDTHHMMSSZ>" % r["id"])
    if r["unit"] != "rec-decision":
        raise ValueError("%s: unit must be rec-decision" % rid)
    if r["label"] != "simulated":
        raise ValueError("%s: label must be simulated (demo money)" % rid)
    if r["checked_against"] is not None:
        raise ValueError("%s: checked_against must be null" % rid)
    if not isinstance(r["title_ar"], str) or not r["title_ar"].strip():
        raise ValueError("%s: title_ar must be a non-empty string" % rid)
    src = r["source"]
    if not isinstance(src, dict) or not str(src.get("url", "")).startswith("http"):
        raise ValueError("%s: source must carry a url" % rid)
    for k in r:
        low = k.lower()
        for w in PRIVATE:
            if w in low:
                raise ValueError("%s: private-looking key %r is not allowed in a public log" % (rid, k))

    v = r["value"]
    if not isinstance(v, dict):
        raise ValueError("%s: value must be an object" % rid)
    for k in ("symbol", "pair_id", "ts_decision", "exposure_pct", "direction", "reason_ar", "invalidation",
              "size", "equity_usdt", "price_at_decision", "horizon_h", "fees", "mode", "leverage", "inputs",
              "rules_version", "outcome"):
        if k not in v:
            raise ValueError("%s: value missing %s" % (rid, k))
    sym = v["symbol"]
    if not isinstance(sym, str) or not sym.endswith("/USDT"):
        raise ValueError("%s: symbol must look like XAUT/USDT" % rid)
    if str(v["pair_id"]).lower() != sym.replace("/", "").lower():
        raise ValueError("%s: pair_id does not match symbol" % rid)
    ts = parse(v["ts_decision"])
    if iso(ts) != v["ts_decision"]:
        raise ValueError("%s: ts_decision must be UTC like 2026-12-05T03:40:58Z" % rid)
    if parse(r["fetched_at"]) != ts:
        raise ValueError("%s: fetched_at must equal value.ts_decision" % rid)
    if rid.split(".")[-1] != ts.strftime("%Y%m%dt%H%M%Sz"):
        raise ValueError("%s: id timestamp does not match ts_decision" % rid)
    if rid.split(".")[1] != str(v["pair_id"]).lower():
        raise ValueError("%s: id pair does not match pair_id" % rid)

    exp = v["exposure_pct"]
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or exp < 0 or exp > 100 or round(float(exp), 2) != float(exp):
        raise ValueError("%s: exposure_pct must be a number 0-100 with at most two decimals" % rid)
    if v["direction"] not in ("long", "flat"):
        raise ValueError("%s: direction must be long or flat (spot only, no short)" % rid)
    if (exp == 0) != (v["direction"] == "flat"):
        raise ValueError("%s: direction and exposure_pct disagree" % rid)
    if v["mode"] != "demo":
        raise ValueError("%s: mode must be demo" % rid)
    if v["leverage"] != 1:
        raise ValueError("%s: leverage must be 1 (spot only)" % rid)

    reason = v["reason_ar"]
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("%s: reason_ar is required even when flat" % rid)
    if len(reason) > 140:
        raise ValueError("%s: reason_ar is %d characters, the contract allows 140" % (rid, len(reason)))
    if "\n" in reason.strip():
        raise ValueError("%s: reason_ar must be one sentence" % rid)
    bk = v.get("book")
    if bk is not None:
        if not isinstance(bk, dict) or set(bk) != {"ts", "venue", "levels_looked_at", "depth_levels_hashed", "book_sha256"}:
            raise ValueError("%s: book must carry exactly ts, venue, levels_looked_at, depth_levels_hashed, book_sha256" % rid)
        if bk["venue"] not in VENUES:
            raise ValueError("%s: book.venue must be one of %s" % (rid, ", ".join(VENUES)))
        parse(bk["ts"])
        ll = bk["levels_looked_at"]
        if not isinstance(ll, dict) or set(ll) != {"bids", "asks"}:
            raise ValueError("%s: book.levels_looked_at must be bids and asks" % rid)
        for side in ("bids", "asks"):
            lv = ll[side]
            if not isinstance(lv, list) or len(lv) > BOOK_LEVELS_MAX:
                raise ValueError("%s: book.%s must be a list of at most %d levels" % (rid, side, BOOK_LEVELS_MAX))
            for pair in lv:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("%s: each book level is [price, size]" % rid)
                num(pair[0], "book level price", 0.000001)
                num(pair[1], "book level size", 0)
        h = bk["depth_levels_hashed"]
        if isinstance(h, bool) or not isinstance(h, int) or h < 1:
            raise ValueError("%s: book.depth_levels_hashed must be a whole number above zero" % rid)
        hx = bk["book_sha256"]
        if not isinstance(hx, str) or len(hx) != 64 or any(c not in "0123456789abcdef" for c in hx.lower()):
            raise ValueError("%s: book.book_sha256 must be 64 hex characters" % rid)

    bare = json.loads(json.dumps(r))
    bare["value"]["reason_ar"] = ""
    known = numeric_set(bare)                     # every number except the ones inside the sentence itself
    missing = sorted(digits(reason) - known)
    if missing:
        raise ValueError("%s: reason_ar cites numbers the record does not contain: %s" % (rid, ", ".join(missing)))

    num(v["equity_usdt"], "equity_usdt", 0.000001)
    if "equity_as_of" in v and v["equity_as_of"] is not None:
        parse(v["equity_as_of"])
    hz = v["horizon_h"]
    if isinstance(hz, bool) or not isinstance(hz, int) or hz < 1 or hz > 720:
        raise ValueError("%s: horizon_h must be a whole number of hours 1-720" % rid)
    if not isinstance(v["rules_version"], str) or not v["rules_version"].strip():
        raise ValueError("%s: rules_version must be a non-empty string" % rid)
    fees = v["fees"]
    if not isinstance(fees, dict):
        raise ValueError("%s: fees must be an object" % rid)
    num(fees.get("fee_pct_roundtrip"), "fees.fee_pct_roundtrip", 0, 5)

    p = v["price_at_decision"]
    if not isinstance(p, dict):
        raise ValueError("%s: price_at_decision must be an object" % rid)
    if p.get("venue") not in VENUES:
        raise ValueError("%s: venue must be one of %s" % (rid, ", ".join(VENUES)))
    num(p.get("price"), "price_at_decision.price", 0.000001)
    parse(p.get("ts"))

    inp = v["inputs"]
    if not isinstance(inp, dict) or not {"levels_ts", "news_ts", "backtest_ts"} <= set(inp):
        raise ValueError("%s: inputs must carry levels_ts, news_ts and backtest_ts" % rid)
    # The live writer also stores informational flags next to the timestamps (signal_raw, ma4h_sma20,
    # ma4h_above, rule_version and the shadow blocks). They are part of the logged record and are carried
    # through untouched; only the *_ts values are timestamps and only those are parsed.
    for k, x in inp.items():
        if k.endswith("_ts") and x is not None:
            parse(x)

    inv, size = v["invalidation"], v["size"]
    if exp == 0:
        if inv is not None or size is not None:
            raise ValueError("%s: a flat decision carries no invalidation and no size" % rid)
    else:
        if not isinstance(inv, dict):
            raise ValueError("%s: exposure above 0 needs an invalidation" % rid)
        num(inv.get("price"), "invalidation.price", 0.000001)
        if inv.get("basis") not in BASIS:
            raise ValueError("%s: invalidation.basis must be one of %s" % (rid, ", ".join(BASIS)))
        if not isinstance(inv.get("note_ar"), str) or not inv["note_ar"].strip():
            raise ValueError("%s: invalidation.note_ar is required" % rid)
        if not isinstance(size, dict):
            raise ValueError("%s: exposure above 0 needs a size" % rid)
        num(size.get("usdt"), "size.usdt", 0.000001)
        num(size.get("units"), "size.units", 0)
        want = v["equity_usdt"] * exp / 100.0
        # exposure_pct is stored with two decimals, so at a small exposure the rounding of that field alone
        # moves equity x exposure by up to equity x 0.005 / 100; allow for it instead of failing a record
        # whose size was the real order size.
        tol = max(0.005 * want, 0.01, v["equity_usdt"] * 0.005 / 100.0)
        if abs(size["usdt"] - want) > tol:
            raise ValueError("%s: size.usdt %.6f does not equal equity x exposure = %.6f" % (rid, size["usdt"], want))
        units_want = size["usdt"] / p["price"]
        if size["units"] and abs(size["units"] - units_want) > 0.02 * max(units_want, 1e-9):
            raise ValueError("%s: size.units disagrees with size.usdt / price" % rid)

    o = v["outcome"]
    if o is not None:
        if not isinstance(o, dict) or o.get("status") not in STATUSES:
            raise ValueError("%s: outcome.status must be one of %s" % (rid, ", ".join(STATUSES)))
        if o.get("scored_by") not in (None, "pipeline"):
            raise ValueError("%s: only the pipeline scores an outcome" % rid)

    out = dict(r)
    out["id"] = rid
    return out


def load_inbox(path):
    recs = []
    if not os.path.exists(path):
        return recs
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                recs.append(check_record(json.loads(line)))
            except ValueError as e:
                raise ValueError("inbox line %d: %s" % (n, e))
    return recs


def merge(old, inbox):
    """Append only: old records are never changed. A delivered record with an id already stored must be identical
    except for its outcome, and a stored outcome is never overwritten."""
    by = {str(r["id"]).lower(): r for r in old}
    for r in inbox:
        k = r["id"]
        if k not in by:
            by[k] = r
            continue
        a = json.loads(json.dumps(by[k]))       # deep copies: never mutate a stored record
        b = json.loads(json.dumps(r))
        oa = a["value"].pop("outcome", None)
        ob = b["value"].pop("outcome", None)
        if json.dumps(a, sort_keys=True, ensure_ascii=False) != json.dumps(b, sort_keys=True, ensure_ascii=False):
            raise ValueError("record %s was edited after it was logged; a wrong record is corrected by a new record with 'corrects'" % k)
        if ob is not None and oa is not None and ob != oa:
            raise ValueError("record %s: outcome was already scored and cannot be replaced" % k)
        if oa is not None:
            by[k]["value"]["outcome"] = oa          # keep the pipeline's score
    return sorted(by.values(), key=lambda r: (r["value"]["ts_decision"], r["id"]))


# ---------------------------------------------------------------- candles

def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "gold-dashboard-rec-log/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def venue_pair(venue, pair_id):
    base = pair_id.upper()[:-4]
    return {"binance": base + "USDT", "gateio": base + "_USDT", "kucoin": base + "-USDT"}[venue]


def candles(venue, pair_id, interval, start_ms, end_ms):
    """Closed candles whose open time is in [start_ms, end_ms), oldest first: {t, o, h, l, c}. t in ms.
    Any network or format failure returns [] so the record stays unscored instead of guessed."""
    p = venue_pair(venue, pair_id)
    try:
        if venue == "binance":
            url = "https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=%s&startTime=%d&endTime=%d&limit=1000" % (p, interval, start_ms, end_ms)
            return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])} for k in _get(url)]
        if venue == "gateio":
            url = "https://api.gateio.ws/api/v4/spot/candlesticks?currency_pair=%s&interval=%s&from=%d&to=%d" % (p, interval, start_ms // 1000, end_ms // 1000)
            return sorted([{"t": int(k[0]) * 1000, "o": float(k[5]), "h": float(k[3]), "l": float(k[4]), "c": float(k[2])} for k in _get(url)], key=lambda x: x["t"])
        if venue == "kucoin":
            typ = {"1h": "1hour", "1d": "1day"}[interval]
            url = "https://api.kucoin.com/api/v1/market/candles?type=%s&symbol=%s&startAt=%d&endAt=%d" % (typ, p, start_ms // 1000, end_ms // 1000)
            d = (_get(url) or {}).get("data") or []
            return sorted([{"t": int(k[0]) * 1000, "o": float(k[1]), "c": float(k[2]), "h": float(k[3]), "l": float(k[4])} for k in d], key=lambda x: x["t"])
    except Exception:
        return []
    return []


STEP = {"1h": 3600_000, "1d": 86400_000}
CANDLE_BATCH_MAX = 900  # below Binance's explicit 1,000-candle request cap


def prepare_score_candle_cache(records, cache):
    """Fetch overlapping score windows once per venue/pair/interval group."""
    groups = {}
    for rec in records:
        value = rec["value"]
        if (value["outcome"] or {}).get("scored_by") == "pipeline":
            continue
        t0 = parse(value["ts_decision"])
        hz = t0 + timedelta(hours=value["horizon_h"])
        venue = value["price_at_decision"]["venue"]
        pair_id = value["pair_id"]
        interval = "1d" if (value["invalidation"] or {}).get("basis") == "close_1d_below" else "1h"
        step = STEP[interval]
        group_key = ("score-range", venue, pair_id, interval)
        window_key = (venue, pair_id, interval, int(t0.timestamp() * 1000), int(hz.timestamp() * 1000))
        g = groups.setdefault(group_key, {"start": window_key[3], "end": window_key[4] + step})
        g["start"] = min(g["start"], window_key[3])
        g["end"] = max(g["end"], window_key[4] + step)

    for group_key, group in groups.items():
        venue, pair_id, interval = group_key[1:]
        cache[group_key] = candles_range(venue, pair_id, interval, group["start"], group["end"])


def candles_range(venue, pair_id, interval, start_ms, end_ms):
    """Fetch a shared range in bounded chunks and return unique candles oldest first."""
    if interval not in STEP or end_ms <= start_ms:
        return []
    step = STEP[interval]
    chunk_ms = CANDLE_BATCH_MAX * step
    all_candles = {}
    cursor = start_ms
    while cursor < end_ms:
        stop = min(end_ms, cursor + chunk_ms)
        for candle in candles(venue, pair_id, interval, cursor, stop):
            all_candles[candle["t"]] = candle
        cursor = stop
    return [all_candles[t] for t in sorted(all_candles)]


MIN_SAMPLE = 30   # scored position decisions needed before any per-rule number is shown
BOOK_LEVELS_MAX = 20   # the book digest keeps the top levels only, never the whole book


def iso_ms(ms):
    return iso(datetime.fromtimestamp(ms / 1000, timezone.utc))


def score(rec, now, cache):
    """The pipeline's score for one decision, or None while it is still open. Same venue as the decision,
    net of the recorded fees, daily basis scored on daily closes."""
    v = rec["value"]
    t0 = parse(v["ts_decision"])
    hz = t0 + timedelta(hours=v["horizon_h"])
    venue = v["price_at_decision"]["venue"]
    entry = v["price_at_decision"]["price"]
    fee = v["fees"]["fee_pct_roundtrip"]
    basis = (v["invalidation"] or {}).get("basis")
    interval = "1d" if basis == "close_1d_below" else "1h"
    step = STEP[interval]
    t0ms, hzms, nowms = int(t0.timestamp() * 1000), int(hz.timestamp() * 1000), int(now.timestamp() * 1000)
    key = (venue, v["pair_id"], interval, t0ms, hzms)
    range_key = ("score-range", venue, v["pair_id"], interval)
    if range_key in cache:
        source_candles = cache[range_key]
    else:
        if key not in cache:
            cache[key] = candles(venue, v["pair_id"], interval, t0ms, hzms + step)
        source_candles = cache[key]
    cs = [c for c in source_candles if t0ms <= c["t"] < hzms and c["t"] + step <= nowms]
    complete = bool(cs) and cs[-1]["t"] + step <= nowms and (hzms - (cs[-1]["t"] + step)) < step

    def done(status, price, exit_used=None, note=None):
        out = {"status": status, "ts": iso(hz), "price": None if price is None else round(price, 8), "venue": venue,
               "pnl_usdt": None, "pnl_pct": None, "max_adverse_pct": None, "max_favorable_pct": None,
               "scored_at": iso(now), "scored_by": "pipeline"}
        if status == "unscored":
            out["note"] = note or "no candles"
            return out
        pnl = 0.0 if v["exposure_pct"] == 0 else round(100 * (exit_used / entry - 1) - fee, 4)
        out["pnl_pct"] = pnl
        out["pnl_usdt"] = 0.0 if v["exposure_pct"] == 0 else round((v["size"] or {}).get("usdt", 0) * pnl / 100.0, 6)
        if cs and v["exposure_pct"] > 0:
            out["max_adverse_pct"] = round(100 * (min(c["l"] for c in cs) / entry - 1), 4)
            out["max_favorable_pct"] = round(100 * (max(c["h"] for c in cs) / entry - 1), 4)
        return out

    if v["exposure_pct"] == 0:
        if not complete and now < hz:
            return None
        return done("flat", cs[-1]["c"] if cs else None)
    if not cs:
        if now < hz:
            return None
        return done("unscored", None, note="no %s candles from %s for %s" % (interval, venue, v["pair_id"]))
    inv = v["invalidation"]
    for c in cs:
        hit = (c["l"] <= inv["price"]) if inv["basis"] == "touch" else (c["c"] < inv["price"])
        if hit:
            exit_used = inv["price"] if inv["basis"] == "touch" else c["c"]
            return done("invalidated", c["c"], exit_used)
    if not complete:
        return None
    return done("expired", cs[-1]["c"], cs[-1]["c"])


def equity_stats(records):
    """Counters over scored decisions in decision order: hit rate, average net after fees, and the worst
    peak-to-trough run of the cumulative net pnl (percent of notional, not compounded)."""
    scored = [r for r in records if (r["value"]["outcome"] or {}).get("status") in ("win", "loss", "flat", "invalidated", "expired")
              and r["value"]["exposure_pct"] > 0]
    pnls = [r["value"]["outcome"]["pnl_pct"] for r in scored if r["value"]["outcome"]["pnl_pct"] is not None]
    wins = sum(1 for p in pnls if p > 0)
    cum = peak = dd = 0.0
    for p in pnls:
        cum += p
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return {"scored_with_position": len(pnls), "wins": wins, "losses": sum(1 for p in pnls if p < 0),
            "hit_rate": round(wins / len(pnls), 4) if pnls else None,
            "avg_net_pnl_pct": round(sum(pnls) / len(pnls), 4) if pnls else None,
            "max_drawdown_pct": round(abs(dd), 4) if pnls else None}


def buy_hold_curve(venue, pair_id, t_from, t_to, fee_pct, cache):
    """Buy and hold on the same venue over the same window: one entry and one exit, one roundtrip fee.
    Max drawdown is measured on hourly closes, peak to trough."""
    a, b = int(t_from.timestamp() * 1000), int(t_to.timestamp() * 1000)
    key = ("bh", venue, pair_id, a, b)
    if key not in cache:
        cache[key] = candles(venue, pair_id, "1h", a, b)
    cs = [c for c in cache[key] if a <= c["t"] <= b]
    if len(cs) < 2:
        return None
    first, last = cs[0]["c"], cs[-1]["c"]
    peak, dd = cs[0]["c"], 0.0
    for c in cs:
        peak = max(peak, c["c"])
        dd = min(dd, c["c"] / peak - 1)
    return {"return_pct": round(100 * (last / first - 1) - fee_pct, 4), "max_drawdown_pct": round(abs(dd) * 100, 4),
            "from": iso_ms(cs[0]["t"]), "to": iso_ms(cs[-1]["t"]), "venue": venue,
            "fee_pct_roundtrip": fee_pct, "candles": len(cs)}


SCORED = ("win", "loss", "flat", "invalidated", "expired")


def rule_stats(records, cache):
    """Per rules_version and symbol: net return and max drawdown of the rule, the same two for buy and hold
    over the identical window, the sample size. Nothing is shown below MIN_SAMPLE scored position decisions."""
    groups = {}
    for r in records:
        groups.setdefault((r["value"]["rules_version"], r["value"]["symbol"]), []).append(r)
    out = []
    for key in sorted(groups):
        rs = groups[key]
        pos = [r for r in rs if r["value"]["exposure_pct"] > 0]
        scored = [r for r in pos if ((r["value"]["outcome"] or {}).get("status") in SCORED
                                     and (r["value"]["outcome"] or {}).get("pnl_pct") is not None)]
        scored.sort(key=lambda r: (r["value"]["ts_decision"], r["id"]))
        e = {"rules_version": key[0], "symbol": key[1], "decisions": len(rs), "position_decisions": len(pos),
             "scored": len(scored), "open": sum(1 for r in rs if r["value"]["outcome"] is None),
             "min_sample": MIN_SAMPLE, "sufficient": len(scored) >= MIN_SAMPLE,
             "net_return_pct": None, "max_drawdown_pct": None, "buy_hold": None, "excess_return_pct": None,
             "dd_improvement_pct_points": None, "window": None, "note": None}
        if not e["sufficient"]:
            e["note"] = "not enough data: %d of %d scored position decisions" % (len(scored), MIN_SAMPLE)
            out.append(e); continue
        eq, peak, dd = 1.0, 1.0, 0.0
        for r in scored:
            v, o = r["value"], r["value"]["outcome"]
            eq *= 1 + (o["pnl_pct"] / 100.0) * (v["exposure_pct"] / 100.0)
            peak = max(peak, eq)
            dd = min(dd, eq / peak - 1)
        t_from = parse(scored[0]["value"]["ts_decision"])
        t_to = parse(scored[-1]["value"]["outcome"]["ts"])
        venue = scored[0]["value"]["price_at_decision"]["venue"]
        fee = scored[0]["value"]["fees"]["fee_pct_roundtrip"]
        e["net_return_pct"] = round((eq - 1) * 100, 4)
        e["max_drawdown_pct"] = round(abs(dd) * 100, 4)
        e["window"] = {"from": iso(t_from), "to": iso(t_to), "venue": venue}
        bh = buy_hold_curve(venue, scored[0]["value"]["pair_id"], t_from, t_to, fee, cache)
        e["buy_hold"] = bh
        if bh:
            e["excess_return_pct"] = round(e["net_return_pct"] - bh["return_pct"], 4)
            e["dd_improvement_pct_points"] = round(bh["max_drawdown_pct"] - e["max_drawdown_pct"], 4)
        out.append(e)
    return out


LIVE_TRACK = "demo_testnet"
SHADOW_TRACKS = {"shadow-b"}


def _track(r):
    return r.get("track") or LIVE_TRACK


def _counts(rs):
    c = {"decisions": len(rs), "open": 0, "scored": 0, "unscored": 0}
    for r in rs:
        st = (r["value"]["outcome"] or {}).get("status")
        if st is None:
            c["open"] += 1
        elif st == "unscored":
            c["unscored"] += 1
        else:
            c["scored"] += 1
    return c


def summarize(records, now, cache=None):
    # A record kept for history but with no counterpart in the archive is not evidence: the owner's rule is that
    # logged data is never deleted, so it stays in the file with its own flag, says so, and is counted nowhere.
    unverified = [r for r in records if r.get("no_archive_origin")]
    if unverified:
        records = [r for r in records if not r.get("no_archive_origin")]
    # Default-deny on the live side: only the live track feeds the numbers the owner reads as "the rule's
    # performance". A shadow track builds a sample and never moves a live number; an unfamiliar track is
    # excluded and named in the panel instead of being counted by default.
    groups = {}
    for r in records:
        groups.setdefault(_track(r), []).append(r)
    live = groups.pop(LIVE_TRACK, [])
    shadow_groups = {t: rs for t, rs in groups.items() if t in SHADOW_TRACKS}
    unknown_groups = {t: rs for t, rs in groups.items() if t not in SHADOW_TRACKS}

    counters = {"decisions": len(live), "open": 0, "scored": 0, "unscored": 0, "flat": 0}
    by_symbol = {}
    for r in live:
        v = r["value"]
        o = v["outcome"] or {}
        st = o.get("status")
        if st is None:
            counters["open"] += 1
        elif st == "unscored":
            counters["unscored"] += 1
        else:
            counters["scored"] += 1
            if st == "flat":
                counters["flat"] += 1
        sym = v["symbol"]
        s = by_symbol.setdefault(sym, {"decisions": 0, "open": 0, "open_exposure_pct": 0, "scored": 0, "net_pnl_pct_sum": 0.0})
        s["decisions"] += 1
        if st is None:
            s["open"] += 1
            s["open_exposure_pct"] += v["exposure_pct"]
        elif st not in ("unscored",) and o.get("pnl_pct") is not None:
            s["scored"] += 1
            s["net_pnl_pct_sum"] = round(s["net_pnl_pct_sum"] + o["pnl_pct"], 4)
    by_track = {}
    for r in live:
        tr = _track(r)
        t = by_track.setdefault(tr, {"decisions": 0, "open": 0, "scored": 0})
        t["decisions"] += 1
        st = (r["value"]["outcome"] or {}).get("status")
        if st is None:
            t["open"] += 1
        elif st != "unscored":
            t["scored"] += 1
    counters["open_exposure_pct"] = sum(r["value"]["exposure_pct"] for r in live if r["value"]["outcome"] is None)
    counters["exposure_pct_cap"] = 100
    counters.update(equity_stats(live))
    rows = []
    for r in sorted(live, key=lambda r: (r["value"]["ts_decision"], r["id"]), reverse=True)[:20]:
        v, o = r["value"], (r["value"]["outcome"] or {})
        inv = v["invalidation"] or {}
        rows.append({"id": r["id"], "ts": v["ts_decision"], "symbol": v["symbol"], "track": _track(r),
                     "exposure_pct": v["exposure_pct"], "direction": v["direction"], "reason_ar": v["reason_ar"],
                     "invalidation_price": inv.get("price"), "invalidation_basis": inv.get("basis"),
                     "size_usdt": (v["size"] or {}).get("usdt"), "equity_usdt": v["equity_usdt"],
                     "rules_version": v["rules_version"], "status": o.get("status"), "pnl_pct": o.get("pnl_pct"),
                     "outcome_ts": o.get("ts"), "note": o.get("note")})
    last = max((r["value"]["ts_decision"] for r in live), default=None)

    def _block(t, rs):
        b = dict(_counts(rs))
        b["track"] = t
        b["rules_versions"] = sorted({r["value"]["rules_version"] for r in rs})
        b["last_decision_ts"] = max((r["value"]["ts_decision"] for r in rs), default=None)
        return b

    return {"counters": counters, "rows": rows, "by_symbol": by_symbol, "by_track": by_track,
            "by_rule": rule_stats(live, cache if cache is not None else {}), "min_sample": MIN_SAMPLE,
            "last_decision_ts": last, "rules_versions": sorted({r["value"]["rules_version"] for r in live}),
            "live_track": LIVE_TRACK,
            "shadow": [_block(t, rs) for t, rs in sorted(shadow_groups.items())],
            "unknown_tracks": [_block(t, rs) for t, rs in sorted(unknown_groups.items())],
            "no_archive_origin": {"records": len(unverified), "ids": [r["id"] for r in unverified],
                                  "note_ar": "سجلات محفوظة للتاريخ بلا أصل في الأرشيف: معروضة وموسومة، ومش داخلة في أي رقم فوق."},
            "note_shadow_ar": "مسار ظل: بلا رأس مال وبلا أوامر، بيبني عينة فقط. أرقامه مش داخلة في أي رقم من أرقام المسار الحقيقي فوق.",
            "note_unknown_ar": "مسار غير معروف: استُبعد من أرقام المسار الحقيقي افتراضيا (منع بالافتراض) ومذكور هنا بدل ما يتحسب."}


def build(records, now, cache=None):
    summary = summarize(records, now, cache)
    log = {"meta": {"module": "rec-log", "version": "1.0.0"}, "records": records}
    sm = {"meta": {"module": "rec-log", "version": "1.0.0"}, "records": [{
        "id": "reclog.summary", "title_ar": "سجل القرارات: ملخص", "unit": "rec-log-summary",
        "value": summary, "stats": {"contract": "docs/REC_LOG_CONTRACT.md", "cost": "net of the fee recorded in each decision"},
        "source": SRC, "fetched_at": summary["last_decision_ts"] or iso(now), "label": "simulated",
        "max_age_hours": SUMMARY_MAX_AGE_H,
        "checked_against": None}]}
    return log, sm


def main():
    out_dir = os.environ["OUT_DIR"]
    data_dir = os.environ.get("DATA_DIR", out_dir)
    now = datetime.now(timezone.utc)
    old = {"records": []}
    p = os.path.join(data_dir, "rec-log.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            old = json.load(f)
    inbox = load_inbox(os.path.join(HERE, "inbox", "decisions.jsonl"))
    records = merge(old.get("records", []), inbox)
    cache = {}
    prepare_score_candle_cache(records, cache)
    for r in records:
        if (r["value"]["outcome"] or {}).get("scored_by") == "pipeline":
            continue
        s = score(r, now, cache)
        if s is not None:
            r["value"]["outcome"] = s
    log, sm = build(records, now, cache)
    for name, doc in (("rec-log", log), ("rec-log-summary", sm)):
        with open(os.path.join(out_dir, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
