"""Forecast, previous, actual and publication time for every US release — recorded once, never guessed.

Why this exists: the surprise (actual against forecast) is the only input that could turn the news
work into a rule, and no free source carries consensus history. So the record has to start before it
can be used, and it has to still be trustworthy a year later. Two rules make that hold:

  1. A field is filled once, from a named source, and a different value never overwrites it. A second
     source agreeing is kept as evidence; a second source disagreeing becomes a conflict and the
     record is flagged for review. Nothing is rewritten silently.
  2. A field no source can fill stays null with the reason written down. A missed run leaves a gap
     that is visible, never a number that looks measured and is not.

Free paths only, all public and keyless:
  calendar   BLS schedule, BEA full schedule, Fed meeting calendar  (tools/release_calendar.py)
  forecast   ForexFactory's weekly JSON — current week only, there is no free history
  previous   the same weekly file
  actual     BEA release page (PCE, GDP), BLS release pages (CPI, PPI, NFP), Fed statement (FOMC)
  pub time   BEA RSS pubDate, the embargo line on the BEA/BLS page, the Fed calendar for FOMC

The weekly file is the fragile link: it only ever holds the current week, so a forecast is captured
only if a run happens during that week. When one is missed the record says so and stays empty.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import release_calendar as cal                                        # noqa: E402

ET = ZoneInfo("America/New_York")
UTC = timezone.utc
UA = "Mozilla/5.0 (gold-dashboard forecast/actual recorder; free public data)"

FF_WEEK = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
# The gold Cloudflare Worker's macro payload. FRED is not blocked where BLS is, so when the BLS release
# page refuses this runner the actual is computed from FRED's index instead of being left empty. It is
# recorded as computed, with the series and the observation date, and a published BLS figure always wins.
MACRO_URL = "https://gold-release-calendar.t8e3mp.workers.dev/macro"
# Order of authority for a CPI, PPI or Employment Situation actual, and why:
#   1. the BLS public API (api.bls.gov, keyless) — the published series, and the block is on the web
#      pages, not the API. The API carries index levels, not the headline percentage, so a percentage is
#      computed from BLS's own published levels and the record says exactly that.
#   2. FRED's index through the gold Worker — also computed, and only a fallback when the API fails.
#   3. a gap. A missing figure stays missing rather than becoming a guess.
# The BLS web release page, when it is readable at all, still wins over both: it carries the published
# percentage itself, and a real disagreement between it and a computed figure becomes a conflict.
BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
# A free registration key from the gold Gmail raises the daily cap from 25 queries to 500 and
# counts them per key instead of per address. It arrives as the Actions secret BLS_API_KEY and is
# only ever read from the environment; without it the same call still runs keyless, just capped lower.
BLS_API_KEY = os.environ.get("BLS_API_KEY", "").strip()
BLS_API_MIN_HOURS = 6          # at most four queries a day, inside both the keyless 25 and the keyed 500
BLS_FIELDS = {"CPI": ["cpi_mm", "core_cpi_mm"], "PPI": ["ppi_mm"], "NFP": ["payrolls_k"]}
BLS_SERIES = {                 # field -> (seasonally adjusted series id, how the figure is formed)
    "cpi_mm": ("CUSR0000SA0", "pct"),
    "core_cpi_mm": ("CUSR0000SA0L1E", "pct"),
    "ppi_mm": ("WPSFD4", "pct"),
    "payrolls_k": ("CES0000000001", "diff"),
}
# The cross-check series, read from FRED's public CSV endpoint (no key). Each is the seasonally adjusted
# measure the release is about, which matters: all-commodities PPI (PPIACO) is a different measure from
# the final-demand release, so comparing against it would manufacture a disagreement.
#
# How WPSFD4 was verified as the BLS final-demand SA series, rather than adopted from memory:
#   1. the BLS API returns 159.731 for 2026-11 and 159.931 for 2026-10;
#   2. FRED's PPIFIS (PPI final demand, seasonally adjusted) returns the same two levels, 159.731 and
#      159.931, from a different surface;
#   3. the change computed from those levels is -0.13%, which rounds to -0.1%, and BLS's own November
#      release (ppi_12152026, "The Producer Price Index for final demand fell 0.1 percent in November,
#      seasonally adjusted") and the secondary reports that day (AP, Reuters, Axios) all say -0.1%.
# A series id that has not been through that check does not belong in this file.
#
# DBnomics is not used: no working endpoint shape could be verified, and a fallback that always fails
# looks like coverage without being any. The order stays BLS API, then FRED derived, then a stated gap.
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s&cosd=%s"
FRED_CROSS = {"cpi_mm": ("CPIAUCSL", "pct"), "core_cpi_mm": ("CPILFESL", "pct"),
              "ppi_mm": ("PPIFIS", "pct"), "payrolls_k": ("PAYEMS", "diff")}
MACRO_FILL = {
    "CPI": [("cpi_mm", "CPIAUCSL", "mom_pct"), ("core_cpi_mm", "CPILFESL", "mom_pct")],
    "PPI": [("ppi_mm", "PPIACO", "mom_pct")],
    "NFP": [("payrolls_k", "PAYEMS", "mom_change_thousands")],
}
BEA_RSS = "https://apps.bea.gov/rss/rss.xml"
BLS_RELEASE = {"CPI": "https://www.bls.gov/news.release/cpi.nr0.htm",
               "PPI": "https://www.bls.gov/news.release/ppi.nr0.htm",
               "NFP": "https://www.bls.gov/news.release/empsit.nr0.htm"}
FED_STATEMENT = "https://www.federalreserve.gov/newsevents/pressreleases/monetary%s.htm"

# The series that carries each release's headline surprise. GDP depends on which estimate it is,
# because ForexFactory names the three estimates differently.
FF_PRIMARY = {"PCE": ["Core PCE Price Index m/m"], "CPI": ["CPI m/m"], "PPI": ["PPI m/m"],
              "NFP": ["Non-Farm Employment Change"], "FOMC": ["Federal Funds Rate"],
              "GDP": ["GDP q/q"]}
FF_GDP = [("Advance", "GDP q/q"), ("Second", "Prelim GDP q/q"), ("Third", "Final GDP q/q")]

CONFIDENCE = {"official": 2, "secondary": 1}

# The figures each release carries. The composite "actual" field is rebuilt from these on every run,
# so a figure found on a later pass (BEA reworded its core PCE line between October and November and
# the first pass missed it) still lands in the summary instead of being frozen at the first snapshot.
FIGURES = {
    "PCE": ["core_pce_mm", "core_pce_yy", "pce_mm", "pce_yy"],
    "GDP": ["gdp_annualised"],
    "CPI": ["cpi_mm", "cpi_yy", "core_cpi_mm", "core_cpi_yy"],
    "PPI": ["ppi_mm", "ppi_yy"],
    "NFP": ["payrolls_k", "unemployment_rate"],
    "FOMC": ["fed_target_low", "fed_target_high"],
}


# ----------------------------------------------------------------------------- transport

def _fetch_text(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _fetch_json(url: str, timeout: int = 30):
    return json.loads(_fetch_text(url, timeout))


def page_text(doc: str) -> str:
    doc = re.sub(r"<(script|style)\b.*?</\1>", " ", doc, flags=re.S | re.I)
    doc = re.sub(r"<[^>]+>", " ", doc)
    return re.sub(r"\s+", " ", html.unescape(doc))


def parse_embargo(text: str) -> str | None:
    """The publication instant the page itself declares, in UTC.

    Both agencies print it, in slightly different words: BEA 'EMBARGOED UNTIL RELEASE AT 8:30 a.m.
    EST, Wednesday, November 25, 2026'; BLS 'embargoed until 8:30 a.m. (ET) Thursday, December 10,
    2026'. The zone name is ignored on purpose — the date decides EST or EDT.
    """
    m = re.search(r"(?:embargoed until|release at).{0,160}?(\d{1,2}):(\d{2})\s*([ap])\.?\s*m\.?"
                  r"\s*(?:\((?:ET|EST|EDT)\)|(?:EST|EDT))?,?\s*[A-Za-z]+,\s+"
                  r"([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})", text, flags=re.I | re.S)
    if not m:
        return None
    hh = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    if m.group(4).capitalize() not in cal.MONTHS:
        return None
    et = datetime(int(m.group(6)), cal.MONTHS[m.group(4).capitalize()], int(m.group(5)),
                  hh, int(m.group(2)), tzinfo=ET)
    return et.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def one(pattern: str, text: str) -> str | None:
    """A value only when the page yields exactly one distinct match. Ambiguity is reported, not resolved.

    A page that says the same thing twice (a summary line and the same line in a table) is not
    ambiguous, so identical repeats collapse to one value; two different values return None.
    """
    hits = {" ".join(h) if isinstance(h, tuple) else h for h in re.findall(pattern, text, flags=re.I)}
    return hits.pop() if len(hits) == 1 else None


NEG_VERBS = {"decreased", "declined", "fell", "down"}


def figure(pattern: str, text: str) -> str | None:
    """A signed figure from a '(verb) (number) percent' sentence.

    The verb is captured because the sign is the whole point: a CPI that 'decreased 0.1 percent' must
    not be recorded as 0.1. A pattern whose verb is not one of the recognised ones is treated as
    unsigned only when the verb itself is positive.
    """
    hits = set(re.findall(pattern, text, flags=re.I))
    if len(hits) != 1:
        return None
    h = hits.pop()
    if isinstance(h, tuple):
        verb, value = h[0].lower(), h[-1]
        return ("-" if verb in NEG_VERBS else "") + value
    return h


def first_of(patterns: list[str], text: str) -> str | None:
    """The first pattern that yields one value. The agencies reword the same field month to month:
    payrolls are 'rose by 119,000' in one release and 'was essentially unchanged (-6,000)' in another.
    """
    for p in patterns:
        v = figure(p, text) or one(p, text)
        if v is not None:
            return v
    return None


def parse_core_pce(t: str) -> tuple:
    """The core PCE pair, which the agency words two different ways.

    October read 'the PCE price index also increased 0.3 percent' for the month and '...increased 3.3
    percent from one year ago' for the year; November dropped the word 'also'. So the sentence is
    classified by what follows the figure — 'from one year ago' means the year-over-year line — rather
    than by the word 'also', which is not stable.
    """
    mm, yy = set(), set()
    for verb, value, tail in re.findall(
            # The trailing context is captured in a lookahead so it does not consume the text: with a
            # consuming group, one sentence would swallow the start of the next and a page that puts
            # the two lines together would lose the second figure.
            r"Excluding food and energy, the PCE price index (?:also )?(increased|decreased) "
            r"(\d+\.\d+) percent(?=(.{0,40}))", t, flags=re.I):
        signed = ("-" if verb.lower() in NEG_VERBS else "") + value
        (yy if tail.lower().lstrip().startswith("from one year ago") else mm).add(signed)
    return (mm.pop() if len(mm) == 1 else None, yy.pop() if len(yy) == 1 else None)


def parse_actual(kind: str, text: str) -> dict:
    """Headline figures for one release, straight from the issuing agency's page, with their sign."""
    t = page_text(text)
    if kind == "PCE":
        core_mm, core_yy = parse_core_pce(t)
        return {
            "core_pce_mm": core_mm,
            "core_pce_yy": core_yy,
            "pce_mm": figure(r"From the preceding month, the PCE price index for [A-Za-z]+ "
                             r"(increased|decreased) (\d+\.\d+) percent", t),
            "pce_yy": figure(r"From the same month one year ago, the PCE price index for [A-Za-z]+ "
                             r"(increased|decreased) (\d+\.\d+) percent", t),
        }
    if kind == "GDP":
        return {"gdp_annualised": figure(r"[Rr]eal (?:gross domestic product|GDP)(?: \(GDP\))? "
                                         r"(increased|decreased) at an annual rate of (\d+\.\d+) percent", t)}
    if kind == "CPI":
        return {
            "cpi_mm": figure(r"Consumer Price Index for All Urban Consumers \(CPI-U\) "
                             r"(rose|increased|decreased|fell) (\d+\.\d+) percent", t),
            "cpi_yy": figure(r"Over the last 12 months, the all items index "
                             r"(increased|decreased) (\d+\.\d+) percent", t),
            "core_cpi_mm": figure(r"index for all items less food and energy "
                                  r"(rose|increased|decreased|fell) (\d+\.\d+) percent", t),
            "core_cpi_yy": figure(r"all items less food and energy index (rose|increased|decreased) "
                                  r"(\d+\.\d+) percent over the year", t),
        }
    if kind == "PPI":
        return {
            "ppi_mm": figure(r"Producer Price Index for final demand (rose|increased|decreased|fell) "
                             r"(\d+\.\d+) percent", t),
            "ppi_yy": figure(r"final demand index (rose|increased|decreased) (\d+\.\d+) percent "
                             r"for the 12 months ended", t),
        }
    if kind == "NFP":
        return {
            "payrolls_k": first_of([
                r"Total nonfarm payroll employment (?:rose|increased|decreased|declined) by ([\d,]+)",
                r"Total nonfarm payroll employment was essentially unchanged in [A-Za-z]+ \((-?[\d,]+)\)",
                r"Total nonfarm payroll employment (?:changed little|edged (?:up|down)) ?\(?(-?[\d,]+)\)?",
            ], t),
            "unemployment_rate": first_of([
                r"unemployment rate (?:was|remained at|changed little at) (\d+\.\d+) percent",
                r"unemployment rate (?:edged|changed) (?:up|down) (?:to|at) (\d+\.\d+) percent",
            ], t),
        }
    if kind == "FOMC":
        m = set(re.findall(r"target range for the federal funds rate[^.]{0,80}? (?:at|to) ([\d\-\/]+) to "
                           r"([\d\-\/]+) percent", t, flags=re.I))
        if len(m) == 1:
            low, high = m.pop()
            return {"fed_target_low": low, "fed_target_high": high}
        return {}
    return {}


def describes_this_release(published_at: str | None, release_utc: str, tolerance_h: int = 6) -> bool:
    """Is the page in hand the release we think it is?

    A BLS release page always shows the newest release, so fetching it for an event three weeks old
    would otherwise stamp this month's figures onto last month's record — the worst kind of error,
    because it looks measured. The page prints its own publication instant; if that is not the
    release we are recording, the figures are refused.
    """
    if not published_at:
        return False
    a = datetime.strptime(published_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    b = datetime.strptime(release_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return abs((a - b).total_seconds()) <= tolerance_h * 3600


BEA_TITLE = {"PCE": ("personal income and outlays",), "GDP": ("gross domestic product", "gdp")}


def bea_release_for(release_utc: str, items: list[dict], kind: str = "",
                    tolerance_min: int = 10) -> dict | None:
    """The BEA item published at the release minute.

    Matching on the publication time rather than the title is deliberate: BEA's schedule and its RSS
    word the same release differently ('GDP (Third Estimate), Industries, ...' against 'GDP, (Third
    Estimate) and Corporate Profits'), while both agree on the minute it came out.
    """
    target = datetime.strptime(release_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    keys = BEA_TITLE.get(kind, ())
    by_time, by_title = None, None
    for it in items:
        pub = it.get("pub_utc")
        if not pub:
            continue
        gap = abs((datetime.strptime(pub, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) - target).total_seconds())
        if gap > tolerance_min * 60:
            continue
        if by_time is None or gap < by_time[0]:
            by_time = (gap, it)
        # PCE and the GDP estimate are published in the same minute, so the minute alone cannot tell
        # them apart: the title decides which page carries this record's figures.
        if keys and any(k in it["title"].lower() for k in keys) and (by_title is None or gap < by_title[0]):
            by_title = (gap, it)
    hit = by_title or by_time
    return hit[1] if hit else None


def parse_rss(doc: str) -> list[dict]:
    """BEA's feed: one <item> per release, with the publication time in <pubDate>."""
    out = []
    for m in re.finditer(r"<item\b[^>]*>(.*?)</item>", doc, flags=re.S):
        body = m.group(1)
        title = re.search(r"<title>(.*?)</title>", body, flags=re.S)
        link = re.search(r"<link>(.*?)</link>", body, flags=re.S)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", body, flags=re.S)
        pub_utc = None
        if pub:
            # strptime's %Z does not reliably accept 'EST'/'EDT', so the zone word is matched and then
            # ignored: the date decides which offset applies, and BEA always prints Eastern time.
            m2 = re.match(r"\w+,\s+(\d{1,2})\s+(\w{3})\s+(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})",
                          re.sub(r"\s+", " ", pub.group(1)).strip())
            if m2:
                month = {mm: i for i, mm in enumerate(
                    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
                try:
                    dt = datetime(int(m2.group(3)), month[m2.group(2)], int(m2.group(1)),
                                  int(m2.group(4)), int(m2.group(5)), int(m2.group(6)), tzinfo=ET)
                    pub_utc = dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                except (KeyError, ValueError):
                    pub_utc = None
        out.append({"title": html.unescape(title.group(1)).strip() if title else "",
                    "link": (link.group(1).strip() if link else ""),
                    "pub_utc": pub_utc})
    return out


def ff_events(doc) -> list[dict]:
    """ForexFactory's weekly file, times converted to UTC. forecast/previous stay as printed strings."""
    out = []
    for e in doc if isinstance(doc, list) else []:
        if e.get("country") != "USD":
            continue
        try:
            dt = datetime.fromisoformat(e["date"]).astimezone(UTC)
        except Exception:
            continue
        out.append({"title": (e.get("title") or "").strip(), "utc": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "impact": e.get("impact") or "", "forecast": (e.get("forecast") or "").strip(),
                    "previous": (e.get("previous") or "").strip()})
    return out


def pick_primary(kind: str, title: str, at_minute: list[dict]) -> tuple[dict | None, str]:
    """Which of the series at this minute carries the release's headline surprise."""
    titles = {e["title"]: e for e in at_minute}
    wanted = list(FF_PRIMARY.get(kind, []))
    if kind == "GDP":
        for word, ff_title in FF_GDP:
            if word.lower() in title.lower():
                wanted = [ff_title]
                break
    for w in wanted:
        if w in titles:
            return titles[w], "mapped title '%s'" % w
    high = [e for e in at_minute if e["impact"].lower() == "high"]
    if len(high) == 1:
        return high[0], "only high-impact USD series at the release minute"
    return None, "no series matched"


# ----------------------------------------------------------------------------- record

def new_record(ev: dict) -> dict:
    return {"key": "%s|%s" % (ev["utc"], ev["kind"]), "release_utc": ev["utc"], "kind": ev["kind"],
            "title": ev["title"], "impact": ev["impact"],
            "calendar_source": {"name": ev["source"], "url": ev["url"]},
            "fields": {}, "related": [], "conflicts": [], "notes": [], "attempts": {},
            "status": "upcoming", "first_seen": None, "last_run": None}


def set_field(rec: dict, name: str, value, *, source: str, url: str = "", method: str = "",
              confidence: str = "secondary", observed_at: str = "", published_at: str = "") -> bool:
    """Fill a field once. A different value never overwrites it; it becomes a conflict instead."""
    if value in (None, "", []):
        return False
    cur = rec["fields"].get(name)
    if cur is None or cur.get("value") in (None, ""):
        rec["fields"][name] = {"value": value, "source": source, "source_url": url, "method": method,
                               "confidence": confidence, "observed_at": observed_at,
                               "published_at": published_at}
        return True
    if str(cur["value"]) == str(value):
        cur.setdefault("also_seen", []).append({"source": source, "observed_at": observed_at})
        return False
    rec["conflicts"].append({"field": name, "kept": cur["value"], "rejected": value,
                             "source": source, "url": url, "observed_at": observed_at})
    if "needs_review" not in rec["status"]:
        rec["status"] = "needs_review"
    return False


def refresh_actual(rec: dict, kind: str) -> None:
    """Rebuild the composite actual from the figure fields, so it is never a stale snapshot."""
    vals = {n: rec["fields"][n]["value"] for n in FIGURES.get(kind, []) if n in rec["fields"]}
    if not vals:
        return
    prev = rec["fields"].get("actual") or {}
    first = rec["fields"][next(n for n in FIGURES[kind] if n in rec["fields"])]
    rec["fields"]["actual"] = {
        "value": vals,
        "source": prev.get("source") or first.get("source", ""),
        "source_url": prev.get("source_url") or first.get("source_url", ""),
        "method": "derived from the figure fields",
        "confidence": "official",
        "observed_at": prev.get("observed_at") or first.get("observed_at", ""),
        "published_at": (rec["fields"].get("published_at") or {}).get("value", ""),
    }


def settle_status(rec: dict, now: datetime) -> str:
    if any(c["field"] for c in rec["conflicts"]):
        return "needs_review"
    if rec["fields"].get("actual"):
        # A record with an actual but no forecast cannot yield a surprise, so it is marked apart
        # instead of being counted as usable history.
        return "complete" if rec["fields"].get("forecast") else "actual_no_forecast"
    rel = datetime.strptime(rec["release_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    if rel > now:
        return "upcoming"
    if rec["fields"].get("forecast"):
        return "awaiting_actual"
    return "forecast_missing"


def post_json(url: str, body: dict, timeout: int = 40) -> dict:
    """One POST, JSON in and JSON out. BLS's API takes the series list in the body."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def bls_observations(cache: dict, post=None) -> dict:
    """series_id -> [(period_date, value)] newest first, from one BLS API query per run."""
    post = post or post_json
    if "doc" in cache:
        return cache["doc"]
    year = datetime.now(UTC).year
    ids = sorted({sid for sid, _ in BLS_SERIES.values()})
    out = {}
    try:
        body = {"seriesid": ids, "startyear": str(year - 1), "endyear": str(year)}
        if BLS_API_KEY:
            body["registrationkey"] = BLS_API_KEY
        doc = post(BLS_API, body)
        if doc.get("status") != "REQUEST_SUCCEEDED":
            raise ValueError("BLS API status %r: %s" % (doc.get("status"), doc.get("message")))
        for series in (doc.get("Results") or {}).get("series") or []:
            rows = []
            for d in series.get("data") or []:
                period = d.get("period") or ""
                if not period.startswith("M") or period == "M13":
                    continue                  # annual averages are not monthly observations
                try:
                    rows.append(("%s-%02d-01" % (d["year"], int(period[1:])), float(d["value"])))
                except (TypeError, ValueError, KeyError):
                    continue
            out[series.get("seriesID")] = rows
        cache["doc"] = out
        cache["at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception as exc:
        cache["doc"] = {}
        cache["error"] = str(exc)[:200]
        cache["at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return cache["doc"]


def fred_pair(series_id: str, since: str, fetch_text=_fetch_text) -> tuple:
    """The two newest monthly observations of a FRED series, as (date_new, v_new, date_prev, v_prev).

    FRED's public CSV endpoint needs no key. A series that cannot be read returns () and the
    cross-check is simply not made."""
    try:
        text = fetch_text(FRED_CSV % (series_id, since))
    except Exception:
        return ()
    rows = []
    for line in text.splitlines()[1:]:
        parts = line.strip().split(",")
        if len(parts) != 2 or not parts[1] or parts[1] == ".":
            continue
        try:
            rows.append((parts[0], float(parts[1])))
        except ValueError:
            continue
    rows.sort()
    if len(rows) < 2:
        return ()
    (d_prev, v_prev), (d_new, v_new) = rows[-2], rows[-1]
    return d_new, v_new, d_prev, v_prev


def fill_actual_from_bls_api(rec: dict, kind: str, now: datetime, cache: dict, fetch_json,
                             fetch_text=None) -> str:
    """Fill a release's actual from the BLS API, then cross-check it against FRED.

    The figure is formed from BLS's published levels, so the field says published series and computed
    figure, never that BLS published this percentage. Returns a short detail, or "" when nothing was
    filled."""
    if kind not in BLS_FIELDS:
        return ""
    last = (rec.get("attempts") or {}).get("bls_api") or {}
    if last.get("at"):
        try:
            age = (now - datetime.strptime(last["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)).total_seconds() / 3600
            if age < BLS_API_MIN_HOURS:
                return ""
        except ValueError:
            pass
    obs = bls_observations(cache)
    rec["attempts"]["bls_api"] = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "ok": bool(obs),
                                  "detail": cache.get("error") or "%d series" % len(obs)}
    if not obs:
        return ""
    want = expected_observation(rec["release_utc"])
    filled, why = [], []
    for field in BLS_FIELDS[kind]:
        series_id, how = BLS_SERIES[field]
        rows = obs.get(series_id) or []
        if len(rows) < 2:
            why.append("%s returned %d observations" % (series_id, len(rows)))
            continue
        (date_new, val_new), (date_prev, val_prev) = rows[0], rows[1]
        if date_new != want:
            why.append("%s newest observation is %s, this release needs %s" % (series_id, date_new, want))
            continue
        if how == "pct":
            if not val_prev:
                why.append("%s previous value is zero" % series_id)
                continue
            value = round((val_new / val_prev - 1) * 100, 2)
            method = ("(latest / previous - 1) * 100 from the BLS published seasonally adjusted index "
                      "levels %s and %s; the API carries the levels, so the percentage is computed here"
                      % (date_prev, date_new))
        else:
            value = round(val_new - val_prev, 1)
            method = ("latest - previous from the BLS published levels %s and %s, in thousands of "
                      "persons" % (date_prev, date_new))
        set_field(rec, field, value, source="BLS public API (keyless), series %s" % series_id,
                  url=BLS_API, method=method, confidence="official",
                  observed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        cur = rec["fields"].get(field) or {}
        cur.setdefault("series_id", series_id)
        cur.setdefault("observation_date", date_new)
        cur.setdefault("value_raw", val_new)
        cur.setdefault("previous_value_raw", val_prev)
        cur.setdefault("fetch_time", cache.get("at") or "")
        cur.setdefault("value_basis", "computed from the published index level")
        filled.append(field)
        cross = FRED_CROSS.get(field)
        if cross:
            pair = fred_pair(cross[0], (date_prev[:8] + "01"), fetch_text or _fetch_text)
            fred = None
            if pair and pair[0] == date_new:
                if cross[1] == "pct" and pair[2]:
                    fred = round((pair[1] / pair[3] - 1) * 100, 2)
                elif cross[1] == "diff":
                    fred = round(pair[1] - pair[3], 1)
            if fred is not None and abs(float(fred) - float(value)) > 0.05:
                rec["conflicts"].append({"field": field + "_cross_check", "kept": value, "rejected": fred,
                                         "source": "FRED %s, cross-check" % cross[0],
                                         "url": FRED_CSV % (cross[0], ""),
                                         "observed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")})
    if filled:
        return "from the BLS API: " + ",".join(filled)
    return "no fill: " + "; ".join(why)


def macro_indexes(fetch_json, cache: dict) -> dict:
    """series_id -> record from the Worker's macro payload, fetched once per run."""
    if "doc" not in cache:
        try:
            cache["doc"] = fetch_json(MACRO_URL) or {}
        except Exception as exc:
            cache["doc"] = {}
            cache["error"] = str(exc)[:200]
    doc = cache["doc"]
    return {r.get("series_id"): r for r in (doc.get("release_indexes") or []) if r.get("series_id")}


def expected_observation(release_utc: str) -> str:
    """The month a release reports on: the month before the one it is published in, as FRED dates it."""
    rel = datetime.strptime(release_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    first = rel.replace(day=1)
    prev = (first - timedelta(days=1)).replace(day=1)
    return prev.strftime("%Y-%m-%d")


def fill_actual_from_macro(rec: dict, kind: str, now: datetime, fetch_json, cache: dict) -> str:
    """Fill a release's actual from FRED's index when the issuing page cannot be read.

    Recorded as computed, never as published: the field carries the series id, the observation date,
    the fetch time and the method, so a reader can see in one line that the number is FRED's level
    divided out here. Returns a short detail string, or "" when nothing was filled."""
    if kind not in MACRO_FILL:
        return ""
    idx = macro_indexes(fetch_json, cache)
    if not idx:
        return "macro payload unavailable: %s" % cache.get("error", "no release_indexes")
    want = expected_observation(rec["release_utc"])
    filled, why = [], []
    for field, series_id, derived_key in MACRO_FILL[kind]:
        r = idx.get(series_id)
        if not r:
            why.append("%s missing from the payload" % series_id)
            continue
        latest = (r.get("latest") or {})
        obs = latest.get("date") or ""
        if obs != want:
            # An index for an earlier month is not this release's actual, and a guess here would look
            # exactly like a measurement.
            why.append("%s newest observation is %s, this release needs %s" % (series_id, obs or "none", want))
            continue
        d = (r.get("derived") or {}).get(derived_key) or {}
        value = d.get("value")
        if value is None:
            why.append("%s carries no %s" % (series_id, derived_key))
            continue
        got = set_field(rec, field, value,
                        source="FRED %s via the gold Worker, computed" % series_id,
                        url=MACRO_URL,
                        method="%s (%s); computed by us from the published index, not a BLS figure"
                               % (d.get("method") or derived_key, derived_key),
                        confidence="computed", observed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        cur = rec["fields"].get(field) or {}
        cur.setdefault("series_id", series_id)
        cur.setdefault("observation_date", obs)
        cur.setdefault("value_raw", latest.get("value_raw"))
        cur.setdefault("fetch_time", (cache.get("doc") or {}).get("generated_at") or "")
        cur.setdefault("derived_note", (r.get("derived") or {}).get("note") or "")
        if got:
            filled.append(field)
    if filled:
        return "computed from FRED: " + ",".join(filled)
    return "no fill: " + "; ".join(why)


def collect(rec: dict, now: datetime, *, fetch_text=_fetch_text, fetch_json=_fetch_json,
            ff_cache: dict | None = None, rss_cache: dict | None = None,
            macro_cache: dict | None = None, bls_cache: dict | None = None) -> dict:
    """One pass over one record. Every network failure is recorded against the source, never guessed."""
    macro_cache = {} if macro_cache is None else macro_cache
    bls_cache = {} if bls_cache is None else bls_cache
    now_s = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rec["last_run"] = now_s
    rel = datetime.strptime(rec["release_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    kind = rec["kind"]

    # forecast and previous, from the weekly file, while it still covers this release
    if not rec["fields"].get("forecast") and rel >= now - timedelta(days=1):
        try:
            ff = (ff_cache or {}).get("events")
            if ff is None:
                ff = ff_events(fetch_json(FF_WEEK))
                if ff_cache is not None:
                    ff_cache["events"] = ff
            at_minute = [e for e in ff if abs((datetime.strptime(e["utc"], "%Y-%m-%dT%H:%M:%SZ")
                                               .replace(tzinfo=UTC) - rel).total_seconds()) <= 60]
            primary, method = pick_primary(kind, rec["title"], at_minute)
            if primary:
                set_field(rec, "forecast", primary["forecast"], source="ForexFactory weekly JSON",
                          url=FF_WEEK, method=method, confidence="secondary", observed_at=now_s)
                set_field(rec, "previous", primary["previous"], source="ForexFactory weekly JSON",
                          url=FF_WEEK, method=method, confidence="secondary", observed_at=now_s)
                rec["related"] = [{"title": e["title"], "forecast": e["forecast"],
                                   "previous": e["previous"], "impact": e["impact"]} for e in at_minute]
            rec["attempts"]["forecast"] = {"at": now_s, "ok": bool(primary),
                                           "detail": method if primary else "no matching series"}
        except Exception as exc:
            rec["attempts"]["forecast"] = {"at": now_s, "ok": False, "error": str(exc)[:200]}

    # The actual, once the release is behind us. It is re-attempted while a figure the release should
    # carry is still missing — a page that words something differently, or an agency that posts a
    # second table later, gets another look. Retries stop after a week and are at most hourly, so a
    # figure that will never parse does not turn into a request every five minutes for ever.
    missing = [n for n in FIGURES.get(kind, []) if n not in rec["fields"]]
    last = rec.get("attempts", {}).get("actual", {}).get("at")
    due = True
    if last:
        try:
            due = (now - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)) >= timedelta(hours=1)
        except ValueError:
            due = True
    wants = (not rec["fields"].get("actual")) or (missing and rel > now - timedelta(days=7))
    if wants and due and rel <= now - timedelta(minutes=5):
        try:
            if kind in ("PCE", "GDP"):
                items = (rss_cache or {}).get("items")
                if items is None:
                    items = parse_rss(fetch_text(BEA_RSS))
                    if rss_cache is not None:
                        rss_cache["items"] = items
                hit = bea_release_for(rec["release_utc"], items, kind)
                if not hit:
                    rec["attempts"]["actual"] = {"at": now_s, "ok": False,
                                                 "detail": "no BEA item published at the release minute"}
                else:
                    page = fetch_text(hit["link"])
                    values = parse_actual(kind, page)
                    pub = parse_embargo(page) or hit.get("pub_utc") or ""
                    if pub and not describes_this_release(pub, rec["release_utc"]):
                        rec["attempts"]["actual"] = {
                            "at": now_s, "ok": False,
                            "detail": "BEA page describes a different release (published %s)" % pub}
                        rec["status"] = settle_status(rec, now)
                        return rec
                    filled = [k for k, v in values.items()
                              if set_field(rec, k, v, source="BEA release page", url=hit["link"],
                                           method="regex on the release text", confidence="official",
                                           observed_at=now_s, published_at=pub)]
                    set_field(rec, "published_at", pub, source="BEA release page", url=hit["link"],
                              method="embargo line" if parse_embargo(page) else "RSS pubDate",
                              confidence="official", observed_at=now_s)
                    rec["fields"].setdefault("release_url", {"value": hit["link"], "source": "BEA RSS",
                                                             "source_url": BEA_RSS, "method": "pubDate match",
                                                             "confidence": "official", "observed_at": now_s,
                                                             "published_at": pub})
                    if not filled:
                        rec["attempts"]["actual"] = {"at": now_s, "ok": False,
                                                     "detail": "page parsed but no figure matched"}
                    else:
                        rec["attempts"]["actual"] = {"at": now_s, "ok": True, "detail": ",".join(filled)}
            elif kind in BLS_RELEASE:
                url = BLS_RELEASE[kind]
                filled = []
                try:
                    page = fetch_text(url)
                    values = parse_actual(kind, page)
                    pub = parse_embargo(page) or ""
                    if not describes_this_release(pub or None, rec["release_utc"]):
                        rec["attempts"]["actual"] = {
                            "at": now_s, "ok": False,
                            "detail": "page describes a different release (published %s)" % (pub or "unknown")}
                    else:
                        filled = [k for k, v in values.items()
                                  if set_field(rec, k, v, source="BLS release page", url=url,
                                               method="regex on the release text", confidence="official",
                                               observed_at=now_s, published_at=pub)]
                        rec["attempts"]["actual"] = {"at": now_s, "ok": bool(filled),
                                                     "detail": ",".join(filled) or "no figure matched"}
                except Exception as exc:
                    rec["attempts"]["actual"] = {"at": now_s, "ok": False, "error": str(exc)[:200]}
                if not filled:
                    # The published page could not be read: BLS API first, then FRED's index, and a gap
                    # if both fail. See the order-of-authority note next to BLS_API.
                    detail = fill_actual_from_bls_api(rec, kind, now, bls_cache, fetch_json)
                    if detail:
                        rec["attempts"]["bls_api_fill"] = {"at": now_s, "ok": detail.startswith("from the BLS API"),
                                                           "detail": detail}
                    if not any(f in rec["fields"] for f in BLS_FIELDS.get(kind, [])):
                        detail = fill_actual_from_macro(rec, kind, now, fetch_json, macro_cache)
                        if detail:
                            rec["attempts"]["macro_actual"] = {"at": now_s, "ok": detail.startswith("computed"),
                                                               "detail": detail}
            elif kind == "FOMC":
                url = FED_STATEMENT % rel.astimezone(ET).strftime("%Y%m%da")
                page = fetch_text(url)
                values = parse_actual(kind, page)
                filled = [k for k, v in values.items()
                          if set_field(rec, k, v, source="Fed statement", url=url,
                                       method="regex on the statement", confidence="official",
                                       observed_at=now_s, published_at=rec["release_utc"])]
                rec["attempts"]["actual"] = {"at": now_s, "ok": bool(filled),
                                             "detail": ",".join(filled) or "no target range matched"}
        except Exception as exc:
            rec["attempts"]["actual"] = {"at": now_s, "ok": False, "error": str(exc)[:200]}

    refresh_actual(rec, kind)
    rec["status"] = settle_status(rec, now)
    return rec


def run(state_path: str, now: datetime | None = None, window_back: int = 21, window_fwd: int = 45,
        *, fetch_text=_fetch_text, fetch_json=_fetch_json, calendar: list[dict] | None = None,
        dry_run: bool = False) -> dict:
    """Refresh the calendar, then fill every record in the window. Safe to run as often as you like."""
    now = now or datetime.now(UTC)
    state = {"schema": 1, "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "records": {}}
    if os.path.exists(state_path):
        try:
            state = json.load(open(state_path, encoding="utf-8"))
        except Exception:
            state = {"schema": 1, "records": {}}
    state.setdefault("records", {})
    errors = []
    if calendar is None:
        calendar, errors = cal.build(year=now.year)
    lo, hi = now - timedelta(days=window_back), now + timedelta(days=window_fwd)
    ff_cache, rss_cache, macro_cache, bls_cache = {}, {}, {}, {}
    touched = 0
    for ev in calendar:
        rel = datetime.strptime(ev["utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if not (lo <= rel <= hi):
            continue
        key = "%s|%s" % (ev["utc"], ev["kind"])
        rec = state["records"].get(key)
        if rec is None:
            rec = new_record(ev)
            rec["first_seen"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            state["records"][key] = rec
        collect(rec, now, fetch_text=fetch_text, fetch_json=fetch_json,
                ff_cache=ff_cache, rss_cache=rss_cache, macro_cache=macro_cache, bls_cache=bls_cache)
        touched += 1
    state["generated_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    state["calendar_errors"] = errors
    if not dry_run:
        tmp = state_path + ".tmp"
        os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, state_path)                 # atomic: a killed run cannot leave half a file
    counts = {}
    for r in state["records"].values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"state": state_path, "touched": touched, "records": len(state["records"]),
            "by_status": counts, "calendar_errors": errors, "now": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def main(argv: list[str]) -> int:
    args = {"state": "data/forecast-actual.json", "now": None, "dry_run": False}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--state":
            args["state"] = argv[i + 1]; i += 2
        elif a == "--now":
            args["now"] = datetime.strptime(argv[i + 1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC); i += 2
        elif a == "--dry-run":
            args["dry_run"] = True; i += 1
        else:
            print("unknown argument %s" % a, file=sys.stderr); return 2
    print(json.dumps(run(args["state"], args["now"], dry_run=args["dry_run"]), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
