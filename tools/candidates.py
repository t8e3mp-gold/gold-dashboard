"""candidates: the free 5-minute feeder that lets the gold agent stop polling.

Runs in the Candidates workflow on GitHub's own schedule (free, public repo, no account,
no key). It reads official public sources and writes data/candidates.json holding only
what qualifies as worth an agent's attention, each item with its source link and the time
it was seen. The agent then runs once an hour and reads this queue instead of polling the
sources itself.

Sources (official, free, no account, no key):
  price    Binance public data mirror, XAUTUSDT 5-minute candles
  events   data/news.json (FOMC, BEA schedule, BLS calendar, built by the news module)
  news     Federal Reserve press RSS, ECB press RSS, BEA news releases RSS, Al Jazeera RSS

What qualifies (the rules the agent applied by hand):
  price_move       the price is 0.5% away from the last alert reference, either direction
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
import hashlib, json, os, re, sys, urllib.request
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
KLINE_URL = "https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=5m&limit=24" % SYMBOL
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
PRICE_PCT = 0.5          # the agent's alert threshold on a real move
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

def parse_klines(raw):
    """[[open_ms, open, high, low, close, ...], ...] -> [(open_time_utc, close_float), ...]"""
    out = []
    for k in json.loads(raw):
        out.append((datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc), float(k[4])))
    return out


def price_block(candles):
    """Last close, the closes behind the moves, and the percentage moves. Pure."""
    if len(candles) < 13:
        raise ValueError("not enough candles")
    last = candles[-1][1]
    def pct(back):
        ref = candles[-1 - back][1]
        return round((last / ref - 1) * 100, 3) if ref else None
    return {"symbol": SYMBOL, "last": last, "candle_time": ts(candles[-1][0]), "ref_60m": candles[-13][1],
            "m5_pct": pct(1), "m15_pct": pct(3), "m60_pct": pct(12)}


def price_move(price, ref_price=None):
    """(direction, pct, basis) of the move that qualifies, or None. Pure.
    The reference is the price at the last alert; on the first run it is the close 60 minutes ago."""
    base = ref_price or price.get("ref_60m")
    if not base or not price.get("last"):
        return None
    pct = round((price["last"] / base - 1) * 100, 3)
    if abs(pct) < PRICE_PCT:
        return None
    return ("up" if pct > 0 else "down", pct, "since_last_alert" if ref_price else "last_60m")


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
    return keep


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
    old_ref = (old.get("price_ref") or {}).get("price")

    try:
        price = price_block(parse_klines(get(KLINE_URL)))
        sources["binance"] = {"ok": True, "last": price["last"]}
        mv = price_move(price, old_ref)
        if mv:
            direction, pct, basis = mv
            new.append({"kind": "price_move", "fingerprint": "price_move:%s:%.2f" % (direction, price["last"]),
                        "title": "XAUT %s %.2f%%" % ("up" if direction == "up" else "down", abs(pct)),
                        "detail": "XAUT/USDT %s is %.2f%% %s (%s). 5m %s%%, 15m %s%%, 60m %s%%." % (
                            SYMBOL, abs(pct), "up" if direction == "up" else "down",
                            "since the last alert" if basis == "since_last_alert" else "against the close 60 minutes ago",
                            price["m5_pct"], price["m15_pct"], price["m60_pct"]),
                        "source": {"name": "Binance public data mirror", "url": KLINE_URL}, "numbers": price})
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
    price_ref = old.get("price_ref") or {}
    if any(i["kind"] == "price_move" for i in added):
        price_ref = {"price": price["last"], "ts": ts(now), "direction": added[-1]["fingerprint"].split(":")[1]}
    upcoming = next_events(events, now)
    doc = {"schema_version": 1, "generated_at": ts(now), "symbol": SYMBOL,
           "thresholds": {"price_pct": PRICE_PCT, "price_cooldown_min": PRICE_COOLDOWN_MIN, "event_window_min": EVENT_WINDOW_MIN},
           "price": price, "price_ref": price_ref, "next_events": upcoming,
           "in_event_window": in_event_window(events, now),
           "sources": sources, "headlines": headline_digest(feeds_res), "items": items}

    age_min = 9999
    if old.get("generated_at"):
        try:
            age_min = (now - parse_ts(old["generated_at"])).total_seconds() / 60
        except ValueError:
            pass
    changed = any(json.dumps(old.get(k), sort_keys=True) != json.dumps(doc.get(k), sort_keys=True)
                  for k in ("items", "next_events", "price_ref"))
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
