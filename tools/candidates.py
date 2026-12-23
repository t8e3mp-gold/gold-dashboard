"""candidates: the free 5-minute feeder that lets the gold agent stop polling.

Runs in the Candidates workflow on GitHub's own schedule (free, public repo, no account,
no key). It reads official public sources and writes data/candidates.json holding only
what qualifies as worth an agent's attention, each item with its source link and the time
it was seen. The agent then runs once an hour and reads this queue instead of polling the
sources itself.

Sources (official, free, no account, no key):
  price    Binance public data mirror, XAUTUSDT 1-minute closes (90 of them)
  events   data/news.json (FOMC, BEA schedule, BLS calendar, built by the news module)
  news     Federal Reserve press RSS, ECB press RSS, BEA news releases RSS, Al Jazeera RSS

What qualifies (the rules the agent applied by hand):
  price_move       a one-minute close is 0.5% away from the last alert reference (0.75% when the
                   move is against the last alert, the agent's own rule). Two readings: the last
                   completed close (the agent's own 5-minute test, which moves the reference) and
                   every close since the previous run (a crossing that reverts inside the gap)
  event_upcoming   a high-impact release starts within the next 45 minutes
  event_passed     a high-impact release started within the last 45 minutes
  official_news    a gold-relevant headline seen for the first time

The price reference is the price at the last alert (or the close 60 minutes ago on the
first run), so one alert arms the next one: a 2% run gives several alerts, and a small
reversal does not.

The queue is for alerts only. The file also carries a short headline digest and the price
block, which are context for the hourly run and never a reason to wake one.

Nothing else is stored: no full feed, no candle history. Items older than 7 days are
dropped. The file is committed only when the queue, the next-events list or the price
reference changed, or when the committed file is 55 minutes old, so a quiet market does not
grow the repo; the digest is refreshed on those commits, not on every run.
"""
import hashlib, json, math, os, re, sys, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "candidates.json")
SYMBOL = "XAUTUSDT"
# One-minute closes, 90 of them. The agent's watcher reads completed one-minute closes, so the
# feeder reads the same granularity: a move that crosses the threshold and comes back inside a
# 5-minute gap is still caught, because every 1-minute close in the window is checked.
KLINE_URL = "https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=1m&limit=90" % SYMBOL
# (id, name, url, minimum keyword hits). An official release needs one market word to qualify;
# a news outlet needs two, so a headline that merely mentions a word does not become a candidate.
# BLS has no usable feed (it answers 403 to automated readers); BLS releases arrive through the
# scheduled-event path instead, from the calendar the news module already keeps.
FEEDS = [("fed", "Federal Reserve press releases", "https://www.federalreserve.gov/feeds/press_all.xml", 1),
         ("ecb", "ECB press", "https://www.ecb.europa.eu/rss/press.html", 1),
         ("bea", "BEA news releases", "https://apps.bea.gov/rss/rss.xml", 1),
         ("aljazeera", "Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", 2)]
# A headline is worth an agent run only when it can move gold. Titles are matched, never bodies.
NEWS_WORDS = ["gold", "bullion", "xaut", "inflation", "cpi", "ppi", "payroll", "employment", "unemployment",
              "jobs report", "interest rate", "rate cut", "rate hike", "fomc", "federal funds", "federal reserve",
              "treasury", "yield", "dollar", "tariff", "sanction", "oil", "war", "emergency", "gdp",
              "recession", "debt ceiling", "shutdown", "powell", "ecb", "lagarde", "stimulus", "central bank"]
# A scheduled release is worth attention when it is one the market trades on.
EVENT_WORDS = ["cpi", "consumer price", "ppi", "producer price", "employment situation", "payroll", "nfp",
               "jobs report", "pce", "personal income and outlays", "gdp", "retail sales", "fomc",
               "federal funds rate", "interest rate decision", "unemployment rate", "jobless claims",
               "ism", "durable goods", "consumer confidence", "jolts"]
PRICE_PCT = 0.5          # the agent's alert threshold on a continuation of the last move
REVERSAL_PCT = 0.75      # a move against the last alert needs this much (the agent's own rule)
PRICE_COOLDOWN_MIN = 10  # never two price alerts in the same direction inside this window
EVENT_WINDOW_MIN = 45    # how far around a release the agent wants a 15-minute run
NEWS_MAX_AGE_H = 12      # how far back a headline is still considered; a seen link is never queued twice
KEEP_DAYS = 7
MAX_ITEMS = 300
HEARTBEAT_MIN = 55       # commit the file at least this often, so its age proves the job runs


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0)


def ts(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (gold-dashboard candidates feeder; free public data)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def link_digest(s):
    """16 hex characters: a public link fingerprint, not a credential."""
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def words_hit(text, words):
    t = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    return [w for w in words if " " + w + " " in t or (len(w) > 4 and w in t)]


# ---------- price ----------

# The caution flag's inputs. The threshold and the five kinds are the measured specification in
# docs/news-caution-flag.md; nothing here invents a signal it does not list.
KINDS_FILE = os.path.join(ROOT, "modules", "news", "release_kinds.json")
FLAG_KINDS = ("CPI", "NFP", "PCE", "PPI", "FOMC")
WICK_MIN = 0.35
R0_MIN_BPS = 5.0
FLAG_LOOKBACK_MIN = 45


def load_kinds(path=KINDS_FILE):
    """Title fragment -> kind, longest fragment first. An unmapped title maps to nothing at all."""
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []
    pairs = [(str(p.get("match") or "").lower(), str(p.get("kind") or "")) for p in doc.get("kinds") or []]
    return sorted([p for p in pairs if p[0] and p[1]], key=lambda p: -len(p[0]))


def kind_of(title, pairs):
    t = (title or "").lower()
    for frag, kind in pairs:
        if frag in t:
            return kind
    return None


def parse_bars(raw):
    """[[open_ms, open, high, low, close, ...], ...] -> [{"t": iso, "o","h","l","c"}, ...].
    Kept separate from parse_klines so the closes every other reading uses stay exactly as they were."""
    out = []
    for k in json.loads(raw):
        out.append({"t": ts(datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc)),
                    "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])})
    return out


def release_move(bars, event, now, kind):
    """One release's first move, measured at T+15 and never earlier. Pure.

    r0 is the move from the last pre-release close to the close of the fifteenth bar; the adverse wick
    is how much of the sixteen-bar range the close gave back. A missing bar, a kind outside the five
    measured kinds, or a range of zero means no flag, and the record says which. This records the
    numbers on every pass near a release, fired or not, so a later reader can check the rule."""
    start = parse_ts(event["start"])
    rec = {"release": event["start"], "title": event.get("title", ""), "kind": kind,
           "evaluated_at": ts(now), "fired": False}
    if kind is None:
        rec["why"] = "title not in the kind map"
        return rec
    if kind not in FLAG_KINDS:
        rec["why"] = "kind is outside the five measured kinds"
        return rec
    if now < start + timedelta(minutes=15):
        rec["why"] = "before T+15"
        return rec
    idx = {b["t"]: b for b in bars}
    need = [idx.get(ts(start + timedelta(minutes=i))) for i in range(-1, 15)]
    if any(b is None for b in need):
        rec["why"] = "missing bars around the release"
        return rec
    prev, win = need[0], need[1:]
    r0 = math.log(win[-1]["c"] / prev["c"])
    hi = max(b["h"] for b in win)
    lo = min(b["l"] for b in win)
    range15 = hi - lo
    rec.update({"r0_bps": round(r0 * 10000, 1), "range15": round(range15, 4)})
    if range15 <= 0:
        rec["why"] = "range is zero"
        return rec
    adverse = (hi - win[-1]["c"]) / range15 if r0 > 0 else (win[-1]["c"] - lo) / range15
    rec["adverse"] = round(adverse, 3)
    if abs(r0) * 10000 < R0_MIN_BPS:
        rec["why"] = "move below 5 bps"
        return rec
    if adverse < WICK_MIN:
        rec["why"] = "wick below 35%"
        return rec
    rec["fired"] = True
    rec.pop("why", None)
    return rec


def parse_klines(raw):
    """[[open_ms, open, high, low, close, ...], ...] -> [(open_time_utc, close_float), ...]"""
    out = []
    for k in json.loads(raw):
        out.append((datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc), float(k[4])))
    return out


def price_block(candles):
    """Last completed close, the close an hour back, and the percentage moves. Pure.
    The newest candle is still forming, so every reading uses the last completed one."""
    closed = candles[:-1]
    if len(closed) < 61:
        raise ValueError("not enough candles")
    last = closed[-1][1]
    def pct(back):
        ref = closed[-1 - back][1]
        return round((last / ref - 1) * 100, 3) if ref else None
    return {"symbol": SYMBOL, "last": last, "candle_time": ts(closed[-1][0]), "ref_60m": closed[-61][1],
            "m1_pct": pct(1), "m5_pct": pct(5), "m15_pct": pct(15), "m60_pct": pct(60)}


def _need(direction, last_direction):
    return PRICE_PCT if (last_direction is None or direction == last_direction) else REVERSAL_PCT


def _move(c, base, last_direction):
    """The qualifying move of one close against the reference, or None. Pure."""
    pct = (c / base - 1) * 100
    direction = "up" if pct > 0 else "down"
    return (direction, round(pct, 3)) if abs(pct) >= _need(direction, last_direction) else None


def price_moves(candles, price, ref_price=None, ref_direction=None, last_eval_ts=None):
    """The two price moves that can qualify, as ((boundary move), (crossing move)). Pure.

    boundary: the last completed one-minute close against the reference. This is exactly the test
    the agent's watcher makes at its own 5-minute boundary, so a move it would have caught is
    caught here too, and this is the only move that moves the reference (the same way the
    watcher's reference moves).
    crossing: any one-minute close since the previous evaluation against the same reference. This
    is the finer reading the watcher does not make: a move that crosses the threshold and comes
    back inside the 5-minute gap. It does not move the reference, so it can only add alerts.

    A move that continues the last alert needs PRICE_PCT; a move against it needs REVERSAL_PCT."""
    closed = candles[:-1]
    base = ref_price or price.get("ref_60m")
    if not base or not price.get("last"):
        return None, None
    t, c = closed[-1]
    b = _move(c, base, ref_direction)
    boundary = (b[0], b[1], ts(t), round(c, 2)) if b else None
    pool = [x for x in closed if last_eval_ts is None or ts(x[0]) > last_eval_ts]
    intra = None
    for t2, c2 in pool:
        m = _move(c2, base, ref_direction)
        if m and (intra is None or abs(m[1]) > abs(intra[1])):
            intra = (m[0], m[1], ts(t2), round(c2, 2))
    return boundary, intra


# ---------- scheduled events ----------

def load_events(root=ROOT):
    """High-impact scheduled releases from the news module's published file, else the calendar."""
    events = []
    try:
        doc = json.load(open(os.path.join(root, "data", "news.json"), encoding="utf-8"))
        events = list(doc["records"][0]["value"]["events"])
    except Exception:
        try:
            cal = json.load(open(os.path.join(root, "modules", "news", "calendar.json"), encoding="utf-8"))
            for e in cal["events"]:
                if not e.get("verified"):
                    continue
                hh, mm = [int(x) for x in e["time_et"].split(":")]
                y, mo, d = [int(x) for x in e["date"].split("-")]
                loc = datetime(y, mo, d, hh, mm, tzinfo=ZoneInfo("America/New_York"))
                events.append({"title": e["title"], "start": ts(loc),
                               "source": "official calendar (checked %s)" % cal["checked"], "url": e.get("source")})
        except Exception:
            return []
    keep = []
    for e in events:
        start = e.get("start")
        if not start:
            continue
        try:
            dt = datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if not words_hit(e.get("title", ""), EVENT_WORDS):
            continue
        keep.append({"title": e["title"], "start": ts(dt), "source": e.get("source", ""), "url": e.get("url", "")})
    keep.sort(key=lambda e: e["start"])
    return dedupe_events(keep)


STOP = {"us", "the", "and", "of", "for", "in", "on", "a", "to", "by"}


def _significant(title):
    return [w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in STOP]


def dedupe_events(events):
    """One line per release. The calendar the repo keeps and the BEA schedule can name the same
    release twice ("US PCE (Personal Income and Outlays, November)" and "Personal Income and
    Outlays, November 2026"), so a second event at the same start whose first three significant
    words all appear in the other's title is dropped; the survivor keeps a link when one has it. Pure."""
    out = []
    for e in events:
        words = _significant(e["title"])
        twin = None
        for k in out:
            if k["start"] != e["start"]:
                continue
            other = _significant(k["title"])
            if (len(words) >= 3 and all(w in other for w in words[:3])) or                (len(other) >= 3 and all(w in words for w in other[:3])):
                twin = k
                break
        if twin is None:
            out.append(e)
        elif not twin.get("url") and e.get("url"):
            out[out.index(twin)] = e
    return out


def event_items(events, now):
    """Upcoming and just-passed releases inside the attention window. Pure."""
    out = []
    for e in events:
        delta = (parse_ts(e["start"]) - now).total_seconds() / 60
        if 0 < delta <= EVENT_WINDOW_MIN:
            out.append({"kind": "event_upcoming", "fingerprint": "event_upcoming:%s:%s" % (e["title"], e["start"]),
                        "title": "Release in %d min: %s" % (round(delta), e["title"]),
                        "detail": "Scheduled %s (%s). Pre-alert before the release." % (e["start"], e["source"]),
                        "source": {"name": e["source"], "url": e["url"]}, "numbers": {"minutes_to_release": round(delta)}})
        elif -EVENT_WINDOW_MIN <= delta <= 0:
            out.append({"kind": "event_passed", "fingerprint": "event_passed:%s:%s" % (e["title"], e["start"]),
                        "title": "Released %d min ago: %s" % (round(-delta), e["title"]),
                        "detail": "Scheduled %s (%s). Measure the first reaction against the forecast." % (e["start"], e["source"]),
                        "source": {"name": e["source"], "url": e["url"]}, "numbers": {"minutes_since_release": round(-delta)}})
    return out


# ---------- official headlines ----------

def parse_rss(text):
    root = ET.fromstring(text.lstrip("\ufeff"))
    out = []
    for it in root.iter("item"):
        t = (it.findtext("title") or "").strip()
        l = (it.findtext("link") or "").strip()
        d = it.findtext("pubDate")
        if not t or not d:
            continue
        try:
            dt = parsedate_to_datetime(d.strip())
        except Exception:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        out.append({"title": re.sub(r"\s+", " ", t), "link": l, "published": ts(dt)})
    out.sort(key=lambda x: x["published"], reverse=True)
    return out


def news_items(feeds_res, now):
    """Headlines that can move gold, seen for the first time. Pure."""
    cutoff = ts(now - timedelta(hours=NEWS_MAX_AGE_H))
    out = []
    for fid, name, items, min_hits in feeds_res:
        for x in items:
            if x["published"] < cutoff:
                continue
            hit = words_hit(x["title"], NEWS_WORDS)
            if len(hit) < min_hits:
                continue
            out.append({"kind": "official_news", "fingerprint": "news:%s" % link_digest(x["link"] or x["title"]),
                        "title": x["title"], "detail": "%s, published %s. Matched: %s." % (name, x["published"], ", ".join(hit[:4])),
                        "source": {"name": name, "url": x["link"]}, "numbers": {"published": x["published"]}})
    return out


def headline_digest(feeds_res, limit=10):
    """The newest headlines from every feed, whatever their subject: context for the hourly run,
    never a reason to wake one. Pure."""
    allitems = []
    for fid, name, items, _ in feeds_res:
        for x in items[:5]:
            allitems.append({"title": x["title"], "url": x["link"], "published": x["published"], "feed": name})
    allitems.sort(key=lambda x: x["published"], reverse=True)
    return allitems[:limit]


# ---------- queue ----------

def merge_items(old, new, now):
    """Append the new items that are not already queued, drop items older than KEEP_DAYS, cap the list. Pure."""
    have = {i["fingerprint"]: i for i in old}
    added = []
    for i in new:
        if i["fingerprint"] in have:
            continue
        if i["kind"] == "price_move":
            # One alert per direction per cooldown: the reference price already arms the next one.
            near = [o for o in old if o["kind"] == "price_move" and o["fingerprint"].startswith("price_move:%s:" % i["fingerprint"].split(":")[1])
                    and abs((now - parse_ts(o["ts"])).total_seconds()) <= PRICE_COOLDOWN_MIN * 60]
            if near:
                continue
        i = dict(i, id="%s.%s" % (i["kind"], ts(now)), ts=ts(now))
        have[i["fingerprint"]] = i
        added.append(i)
    cutoff = ts(now - timedelta(days=KEEP_DAYS))
    items = sorted([i for i in have.values() if i["ts"] >= cutoff], key=lambda i: i["ts"])
    return items[-MAX_ITEMS:], added


def next_events(events, now, hours=48, limit=8):
    end = ts(now + timedelta(hours=hours))
    return [e for e in events if ts(now) <= e["start"] <= end][:limit]


def in_event_window(events, now, before_h=2, after_h=1):
    """The repo's wait rule: 2 hours before to 1 hour after a release."""
    for e in events:
        d = (parse_ts(e["start"]) - now).total_seconds() / 3600
        if -after_h <= d <= before_h:
            return True
    return False


def main():
    now = now_utc()
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {}
    sources, feeds_res, new = {}, [], []
    bars = []
    new_ref = None
    old_ref = (old.get("price_ref") or {}).get("price")
    base_price = old_ref or None

    try:
        raw_klines = get(KLINE_URL)
        candles = parse_klines(raw_klines)
        bars = parse_bars(raw_klines)
        price = price_block(candles)
        sources["binance"] = {"ok": True, "last": price["last"], "candles": len(candles)}
        old_ref_dir = (old.get("price_ref") or {}).get("direction")
        boundary, crossing = price_moves(candles, price, old_ref, old_ref_dir, old.get("last_eval_ts"))
        if boundary:
            # The reference moves on every boundary move, even when the queue drops the item as a
            # repeat, so it follows the same path the agent's own watcher follows.
            new_ref = {"price": boundary[3], "ts": boundary[2], "direction": boundary[0], "set_at": ts(now)}
        mv = boundary or crossing
        if mv:
            direction, pct, crossed_at, crossed_price = mv
            new.append({"kind": "price_move", "fingerprint": "price_move:%s:%.2f:%s" % (direction, crossed_price, crossed_at),
                        "title": "XAUT %s %.2f%%" % ("up" if direction == "up" else "down", abs(pct)),
                        "detail": "XAUT/USDT %s crossed %.2f%% %s at %s (%s USDT) against the reference %s. Now %s USDT: 1m %s%%, 5m %s%%, 15m %s%%, 60m %s%%." % (
                            SYMBOL, abs(pct), "up" if direction == "up" else "down", crossed_at, crossed_price,
                            old_ref if old_ref else "close 60 minutes ago (first run)",
                            price["last"], price["m1_pct"], price["m5_pct"], price["m15_pct"], price["m60_pct"]),
                        "source": {"name": "Binance public data mirror", "url": KLINE_URL},
                        "numbers": dict(price, boundary=bool(boundary), crossed_at=crossed_at,
                                        crossed_price=crossed_price, reference=base_price or price["ref_60m"])})
    except Exception as e:
        price = None
        sources["binance"] = {"ok": False, "error": type(e).__name__}

    for fid, name, url, min_hits in FEEDS:
        try:
            items = parse_rss(get(url))
            sources[fid] = {"ok": bool(items), "items": len(items)}
            if items:
                feeds_res.append((fid, name, items, min_hits))
        except Exception as e:
            sources[fid] = {"ok": False, "error": type(e).__name__}

    events = load_events()
    sources["events"] = {"ok": bool(events), "items": len(events)}
    new += event_items(events, now)
    new += news_items(feeds_res, now)

    items, added = merge_items(old.get("items", []), new, now)
    price_ref = new_ref or old.get("price_ref") or {}
    upcoming = next_events(events, now)
    # The flag's inputs, recorded on every pass that has a release in the last 45 minutes, fired or not.
    kinds = load_kinds()
    checks = dict(old.get("release_checks") or {})
    for e in events:
        start = parse_ts(e["start"])
        if not (timedelta(0) <= now - start <= timedelta(minutes=FLAG_LOOKBACK_MIN)):
            continue
        checks[e["start"]] = release_move(bars, e, now, kind_of(e.get("title"), kinds))
    if len(checks) > 40:
        checks = dict(sorted(checks.items())[-40:])

    doc = {"schema_version": 1, "generated_at": ts(now), "symbol": SYMBOL,
           "thresholds": {"price_pct": PRICE_PCT, "reversal_pct": REVERSAL_PCT,
                          "price_cooldown_min": PRICE_COOLDOWN_MIN, "event_window_min": EVENT_WINDOW_MIN},
           "price": price, "price_ref": price_ref, "last_eval_ts": ts(candles[-2][0]), "next_events": upcoming,
           "in_event_window": in_event_window(events, now), "release_checks": checks,
           "sources": sources, "headlines": headline_digest(feeds_res), "items": items}

    age_min = 9999
    if old.get("generated_at"):
        try:
            age_min = (now - parse_ts(old["generated_at"])).total_seconds() / 60
        except ValueError:
            pass
    changed = any(json.dumps(old.get(k), sort_keys=True) != json.dumps(doc.get(k), sort_keys=True)
                  for k in ("items", "next_events", "price_ref", "release_checks"))
    if not changed and age_min < HEARTBEAT_MIN:
        print("candidates: nothing new, %d item(s) queued, file is %.0f min old; left untouched" % (len(items), age_min))
    else:
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print("candidates: wrote %d item(s) (%d new): %s" % (len(items), len(added), ", ".join(i["kind"] for i in added) or "heartbeat only"))

    print("sources: " + json.dumps(sources))
    if price is None and not feeds_res:
        raise SystemExit("price and all feeds failed: " + json.dumps(sources))
    return 0


if __name__ == "__main__":
    sys.exit(main())
