"""Self-refresh of modules/news/calendar.json (free, no account, no key).

Two paths, in this order:
  1. the BLS public iCal feed, direct. Tried first, and the day BLS stops refusing GitHub it takes over again
     with no change here.
  2. the release calendar the gold Cloudflare Worker serves at FEED_URL. That Worker reads the Internet
     Archive's most recent capture of the same BLS schedule pages, because BLS 403s both GitHub and
     Cloudflare. Every record it returns carries the real BLS URL, the snapshot URL and the snapshot time.

Runs in the Refresh workflow. If both paths fail, or the file does not parse, nothing is changed and the
reason is printed (exit 0), so the committed file stays the fallback and the watchdog flags it when it is
old.

Merging is additive on purpose: existing entries are kept, new ones are added, and a future event is never
dropped because this fetch did not mention it. When the feed says it is stale, or a kind is missing from
it, the entries for that kind are kept and marked as coming from a previous fetch, with the reason, so a
reader can see the difference between a date nobody has refreshed and a date somebody guessed.
No release date is hardcoded anywhere in this file."""
import json, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
URL = "https://www.bls.gov/schedule/news_release/bls.ics"
FEED_URL = "https://gold-release-calendar.t8e3mp.workers.dev/"
# The titles the repo uses for these kinds. A kind this map does not name is left out of the calendar
# rather than given an invented title.
FEED_TITLES = {"NFP": "US jobs report (NFP)", "CPI": "US CPI inflation", "PPI": "US PPI inflation"}
TITLE_KINDS = {v: k for k, v in FEED_TITLES.items()}
TITLE_KINDS["US jobs report (NFP)"] = "NFP"
PROVENANCE = ("source", "source_path", "source_snapshot_url", "source_snapshot_time",
              "source_snapshot_age_days", "feed_generated_at")
KINDS = [("Employment Situation", "US jobs report (NFP)", "https://www.bls.gov/schedule/news_release/empsit.htm"),
         ("Consumer Price Index", "US CPI inflation", "https://www.bls.gov/schedule/news_release/cpi.htm")]

def fetch(url=URL):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; gold-dashboard-calendar-sync; free public data)", "Accept": "text/calendar,*/*"})
    with urllib.request.urlopen(req, timeout=30) as r: return r.read().decode("utf-8", "replace")

def parse(ics, today):
    """Returns [{title,date,time_et,verified,source}] for future jobs/CPI events inside the next 120 days."""
    text = re.sub(r"\r?\n[ \t]", "", ics); out = []
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        s = re.search(r"^SUMMARY[^:]*:(.*)$", blk, re.M); d = re.search(r"^DTSTART[^:]*:(\d{8})", blk, re.M)
        if not s or not d: continue
        for key, title, src in KINDS:
            if key.lower() in s.group(1).lower():
                dt = datetime.strptime(d.group(1), "%Y%m%d").date()
                if today <= dt <= today + timedelta(days=120):
                    out.append({"title": title, "date": dt.isoformat(), "time_et": "08:30", "verified": True, "source": src})
    seen, uniq = set(), []
    for e in sorted(out, key=lambda e: (e["date"], e["title"])):
        k = (e["date"], e["title"])
        if k not in seen: seen.add(k); uniq.append(e)
    return uniq

def merge(cal, new, today):
    """Keep non-BLS events that are still in the future; replace BLS ones with the fresh list. Returns new calendar dict."""
    last = max((e["date"] for e in new), default=today.isoformat())   # the feed is authoritative up to its last date; later old BLS dates are kept
    keep = [e for e in cal["events"] if e["date"] >= today.isoformat() and ("bls.gov" not in e.get("source", "") or e["date"] > last)]
    cal = dict(cal); cal["events"] = sorted(keep + new, key=lambda e: (e["date"], e["title"])); cal["checked"] = today.isoformat()
    cal["note"] = "BLS events refreshed automatically from the BLS iCal feed by tools/calendar_sync.py on " + today.isoformat() + "; other events as committed. 08:30 America/New_York."
    return cal

def fetch_feed(url=FEED_URL):
    """The Worker's payload. Raises if it is unreachable or is not the schema we know."""
    req = urllib.request.Request(url, headers={"User-Agent": "gold-dashboard-calendar-sync (free public data)",
                                              "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        doc = json.loads(r.read().decode("utf-8", "replace"))
    if doc.get("schema") != "gold-release-calendar/1":
        raise ValueError("unexpected schema %r" % doc.get("schema"))
    return doc


def feed_events(payload, today):
    """[{title,date,time_et,...,provenance}] from the Worker payload, future events only, kinds we name
    only. Returns (events, kinds_present)."""
    out, kinds = [], set()
    gen = payload.get("generated_at") or ""
    for r in payload.get("releases") or []:
        kind = r.get("kind")
        title = FEED_TITLES.get(kind)
        if not title:
            continue                      # an unnamed kind is left out, never given a made-up title
        date = r.get("date") or ""
        if not date or date < today.isoformat():
            continue
        kinds.add(kind)
        snap = r.get("source_snapshot_time") or ""
        out.append({"title": title, "date": date, "time_et": r.get("time_local") or "",
                    "verified": True,
                    "source": r.get("source_url") or "",
                    "source_path": r.get("source_path") or "",
                    "source_snapshot_url": r.get("source_snapshot_url") or "",
                    "source_snapshot_time": snap,
                    # How old the page this date came from is, in days. A date a year out read from a
                    # ten-day-old snapshot is still a good date; it must not look fresher than it is.
                    "source_snapshot_age_days": snapshot_age_days(snap, today),
                    "feed_generated_at": gen})
    return out, kinds


def snapshot_age_days(snapshot_time, today):
    """Whole days between the snapshot the date came from and today, or None if unparseable."""
    if not snapshot_time:
        return None
    try:
        then = datetime.strptime(snapshot_time[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - then).days


def match_entry(events, event, window_days=14):
    """Find the entry this event belongs to. Returns (entry, moved).

    An exact date and title is the same release. The same title within a fortnight is the same release
    with a moved date: BLS does move a release by a day now and then, and a moved date silently
    overwritten would fire the caution flag on the wrong morning."""
    same = [x for x in events if x.get("title") == event["title"]]
    for x in same:
        if x.get("date") == event["date"]:
            return x, False
    best = None
    for x in same:
        try:
            gap = abs((date.fromisoformat(x.get("date") or "") - date.fromisoformat(event["date"])).days)
        except ValueError:
            continue
        if gap <= window_days and (best is None or gap < best[0]):
            best = (gap, x)
    return (best[1], True) if best else (None, False)


def merge_feed(cal, new, today, feed_generated_at, stale_reason=None, missing_kinds=()):
    """Additive merge. Keeps every future entry, adds what the feed has that the file does not, and
    refreshes the provenance of the ones it does. Entries for a missing kind, or every BLS entry when
    the payload is stale, are kept and marked as coming from a previous fetch."""
    events = [dict(e) for e in cal.get("events") or []]
    added = updated = moved = 0
    for e in new:
        hit, was_moved = match_entry(events, e)
        if hit is None:
            events.append(e)
            added += 1
            continue
        if was_moved:
            # Keep the old date as evidence rather than losing it, and say on the entry that it moved.
            hit.setdefault("previous_dates", []).append({"date": hit.get("date"), "replaced_at": today.isoformat()})
            hit["date_changed"] = {"from": hit.get("date"), "to": e["date"], "noticed_at": today.isoformat(),
                                   "source_snapshot_url": e.get("source_snapshot_url") or ""}
            hit["date"] = e["date"]
            moved += 1
        for f in PROVENANCE:
            if e.get(f):
                hit[f] = e[f]
        hit.pop("fetch_state", None)
        hit.pop("fetch_state_reason", None)
        updated += 1
    for e in events:
        if (e.get("date") or "") < today.isoformat():
            continue
        if "bls.gov" not in (e.get("source") or ""):
            continue                      # the BEA and Fed entries are not this feed's business
        kind = TITLE_KINDS.get(e.get("title"))
        reason = None
        if stale_reason:
            reason = stale_reason
        elif missing_kinds and kind in missing_kinds:
            reason = "this fetch did not carry %s" % kind
        if reason:
            e["fetch_state"] = "previous fetch"
            e["fetch_state_reason"] = reason
        else:
            e.pop("fetch_state", None)
            e.pop("fetch_state_reason", None)
    cal = dict(cal)
    cal["events"] = sorted(events, key=lambda e: (e.get("date") or "", e.get("title") or ""))
    cal["checked"] = today.isoformat()
    cal["feed_generated_at"] = feed_generated_at
    cal["note"] = ("BLS release dates come from the release calendar the gold Cloudflare Worker serves "
                   "(Internet Archive snapshots of the BLS schedule pages), merged additively by "
                   "tools/calendar_sync.py on %s; the direct BLS iCal path is still tried first. "
                   "Times as BLS states them, US Eastern." % today.isoformat())
    return cal, {"added": added, "updated": updated, "moved": moved}


def sync_feed(path, today):
    """Try the Worker feed. Returns (changed, message)."""
    try:
        payload = fetch_feed()
    except Exception as e:
        return False, "the release calendar feed was not reachable (%s)" % type(e).__name__
    new, kinds = feed_events(payload, today)
    stale_reason = None
    if payload.get("stale"):
        stale_reason = "the feed marked itself stale: %s" % (payload.get("stale_reason") or "no reason given")
    missing = set(FEED_TITLES) - kinds
    if not new:
        return False, "the feed returned no future events; file unchanged"
    cal = json.load(open(path, encoding="utf-8"))
    out, counts = merge_feed(cal, new, today, payload.get("generated_at") or "", stale_reason, missing)
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return True, ("merged %d added, %d updated, %d moved, %d future events in the file%s"
                  % (counts["added"], counts["updated"], counts["moved"], len(out["events"]),
                     ("; stale: " + stale_reason) if stale_reason else ""))


def main(path="modules/news/calendar.json"):
    today = datetime.now(timezone.utc).date()
    try:
        new = parse(fetch(), today)
    except Exception as e:
        new = None
        print("calendar_sync: BLS direct not reachable (%s); trying the release calendar feed" % type(e).__name__)
    if new is not None:
        kinds = {e["title"] for e in new}
        if len(kinds) >= 2:
            cal = json.load(open(path, encoding="utf-8"))
            out = merge(cal, new, today)
            json.dump(out, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
            print("calendar_sync: updated from BLS direct, %d BLS events" % len(new))
            return 0
        print("calendar_sync: BLS direct parsed but jobs/CPI not both found (%d events); trying the feed" % len(new))
    changed, message = sync_feed(path, today)
    print("calendar_sync: %s%s" % (message, "" if changed else "; file unchanged"))
    return 0

if __name__ == "__main__": sys.exit(main(*sys.argv[1:]))
