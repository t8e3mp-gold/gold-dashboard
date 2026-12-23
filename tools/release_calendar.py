"""The US release calendar, built from the organisations that do the releasing.

Why not a calendar API: the free JSON calendars carry only the current week and cannot say when a
release is due before that week starts. The BLS, the BEA and the Fed each publish their own
schedule, so the timing comes from the source itself, keyless, with no aggregator in between.

Times on those pages are Eastern. The conversion to UTC is done here through the zoneinfo database
and not with a fixed offset: 08:30 ET is 13:30 UTC in winter and 12:30 UTC in summer, so a fixed
offset would put half the year's releases on the wrong minute, which is exactly the minute the
measurement in tools/news_measure.py is anchored to.

What this produces: one row per release, deduplicated by minute, with the kind the rest of the
tooling keys on (CPI, NFP, PCE, GDP, FOMC, PPI, ...), the UTC time, the title as the source writes
it, and the URL it came from.
"""
from __future__ import annotations

import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
UA = "Mozilla/5.0 (gold-dashboard release calendar; free public data)"

BLS_SCHEDULE = "https://www.bls.gov/schedule/%d/home.htm"
# When the BLS schedule pages refuse this runner, the release dates come from the gold Worker's calendar
# feed instead, which reads the Internet Archive's snapshots of the same pages. Same releases, same
# minutes, different road; the direct page is still tried first.
FEED_URL = "https://gold-release-calendar.t8e3mp.workers.dev/"
FEED_KINDS = {"CPI": ("Consumer Price Index", 3), "PPI": ("Producer Price Index", 2),
              "NFP": ("Employment Situation", 3)}
BEA_SCHEDULE = "https://www.bea.gov/news/schedule/full"
FED_CALENDAR = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"

MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}

# BLS series worth timing. Real Earnings is dropped on purpose: it lands in the same minute as the
# CPI and would double-count the same price reaction.
BLS_KINDS = [
    ("Employment Situation", "NFP", 3),
    ("Consumer Price Index", "CPI", 3),
    ("Producer Price Index", "PPI", 2),
    ("Employment Cost Index", "ECI", 1),
    ("Productivity and Costs", "PROD", 1),
    ("U.S. Import and Export Price Indexes", "IMPEXP", 1),
    ("Real Earnings", None, 0),
]

# Priority used when two sources name the same release minute. Lower wins.
PRIORITY = {"CPI": 0, "NFP": 1, "FOMC": 2, "PCE": 3, "GDP": 4, "PPI": 5, "ECI": 6, "PROD": 7, "IMPEXP": 8}


def fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode("utf-8", "replace")


def html_rows(doc: str) -> str:
    """Turn an HTML table into pipe-delimited lines so one parser reads pages and text alike.

    The BLS and BEA schedules are tables; the same pages fetched through a text renderer arrive as
    markdown tables. Normalising the HTML to the markdown shape means the row regex is written once
    and tested against both.
    """
    doc = re.sub(r"<(script|style)\b.*?</\1>", " ", doc, flags=re.S | re.I)
    doc = re.sub(r"</t[dh]\s*>", " | ", doc, flags=re.I)
    # A row ends at </tr>. Mark it, then flatten every other newline: a cell can wrap across lines in
    # the source (BEA puts the date and the time in two elements), and a newline inside a cell would
    # otherwise split one release into two rows and lose it.
    doc = re.sub(r"</tr\s*>", "\x00", doc, flags=re.I)
    doc = re.sub(r"<br\s*/?>", " ", doc, flags=re.I)
    doc = re.sub(r"<[^>]+>", " ", doc)
    doc = html.unescape(doc)
    doc = re.sub(r"\s+", " ", doc)
    return doc.replace("\x00", "\n")


def cells_of(line: str) -> list[str]:
    """Split one table row into cells.

    A markdown row starts with a pipe; an HTML row does not, because the opening <td> tags turn into
    spaces. Dropping a leading empty cell handles both, so the same parsers read a rendered page and
    the raw HTML the runner will see.
    """
    cells = [c.strip() for c in line.split("|")]
    while cells and cells[0] == "":
        cells.pop(0)
    while cells and cells[-1] == "":
        cells.pop()
    return cells


def parse_bls(text: str) -> list[dict]:
    """Rows of 'Thursday, January 1, 2026 | 10:00 AM | Job Openings ...' from a BLS schedule."""
    out = []
    for line in html_rows(text).splitlines():
        cells = cells_of(line)
        if len(cells) < 3:
            continue
        d = re.match(r"[A-Za-z]+day,\s+([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})", cells[0])
        t = re.match(r"(\d{1,2}):(\d{2})\s*([AP]M)", cells[1])
        if not d or not t:
            continue
        kind, impact = None, 0
        for prefix, k, i in BLS_KINDS:
            if cells[2].startswith(prefix):
                kind, impact = k, i
                break
        if not kind or impact == 0:
            continue
        hh = int(t.group(1)) % 12 + (12 if t.group(3) == "PM" else 0)
        et = datetime(int(d.group(3)), MONTHS[d.group(1)], int(d.group(2)), hh, int(t.group(2)), tzinfo=ET)
        out.append({"kind": kind, "impact": impact, "title": cells[2], "et": et,
                    "source": "BLS", "url": "https://www.bls.gov/schedule/"})
    return out


def parse_bea(text: str, year: int) -> list[dict]:
    """The BEA full schedule carries no year: it is the current year's page, so the year is passed in."""
    out = []
    for line in html_rows(text).splitlines():
        cells = cells_of(line)
        if len(cells) < 3:
            continue
        m = re.match(r"([A-Za-z]+)\s+(\d{1,2})\s+(\d{1,2}):(\d{2})\s*([AP]M)", cells[0])
        if not m or m.group(1) not in MONTHS:
            continue
        title = max((c for c in cells[1:] if c and not re.fullmatch(r"[A-Z] ?(ews|ata)|View", c)),
                    key=len, default="")
        if title.startswith("Personal Income and Outlays"):
            kind, impact = "PCE", 3
        elif (title.startswith("Gross Domestic Product") or title.startswith("GDP")) and "Estimate" in title:
            # Regional and by-industry products are also 'GDP' pages on this schedule; only the
            # quarterly estimate moves the market, and only those titles carry 'Estimate'.
            kind, impact = "GDP", 2
        else:
            continue
        hh = int(m.group(3)) % 12 + (12 if m.group(5) == "PM" else 0)
        et = datetime(year, MONTHS[m.group(1)], int(m.group(2)), hh, int(m.group(4)), tzinfo=ET)
        out.append({"kind": kind, "impact": impact, "title": title, "et": et,
                    "source": "BEA", "url": BEA_SCHEDULE})
    return out


def parse_fed(text: str) -> list[dict]:
    """FOMC statements land at 14:00 ET on the second day of each meeting."""
    flat = re.sub(r"\s+", " ", html_rows(text))
    out = []
    for sec in re.finditer(r"(\d{4}) FOMC Meetings(.{0,4000}?)(?=\d{4} FOMC Meetings|$)", flat, flags=re.S):
        year = int(sec.group(1))
        body = sec.group(2).split("Meeting associated")[0]
        for m in re.finditer(
                r"(January|February|March|April|May|June|July|August|September|October|November|December)"
                r"(?:/(January|February|March|April|May|June|July|August|September|October|November|December))?"
                r" (\d{1,2})-(\d{1,2})\*?", body):
            mon = MONTHS[m.group(2) or m.group(1)]
            et = datetime(year, mon, int(m.group(4)), 14, 0, tzinfo=ET)
            out.append({"kind": "FOMC", "impact": 3, "title": "FOMC statement", "et": et,
                        "source": "Fed", "url": FED_CALENDAR})
    return out


def dedupe(events: list[dict]) -> list[dict]:
    """One row per release, keyed by minute and kind.

    Two sources naming the same release collapse into one row. Two different releases in the same
    minute do not: PCE and the GDP estimate often land together at 08:30, they carry different numbers
    and different surprises, and the recorder needs both. The measurement code collapses them again
    when it only wants one price reaction per minute.
    """
    best = {}
    for e in events:
        key = (int(e["et"].astimezone(UTC).timestamp()), e["kind"])
        cur = best.get(key)
        if cur is None or PRIORITY.get(e["kind"], 9) <= PRIORITY.get(cur["kind"], 9):
            best[key] = e
    return [best[k] for k in sorted(best)]


def parse_feed(doc: dict) -> list[dict]:
    """CPI, PPI and Employment Situation releases from the Worker's calendar feed."""
    out = []
    for r in doc.get("releases") or []:
        kind = r.get("kind")
        if kind not in FEED_KINDS:
            continue
        utc = r.get("datetime_utc") or ""
        try:
            et = datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).astimezone(ET)
        except ValueError:
            continue
        name, impact = FEED_KINDS[kind]
        ref = r.get("reference_month") or ""
        out.append({"et": et, "kind": kind, "impact": impact,
                    "title": (name + " (" + ref + ")") if ref else name,
                    "source": "release calendar feed, Internet Archive snapshot of the BLS schedule",
                    "url": r.get("source_url") or ""})
    return out


def build(year: int | None = None, years_back: int = 1) -> list[dict]:
    """Every known release, in UTC, sorted. A page that is unavailable is skipped, never guessed."""
    now = datetime.now(UTC)
    year = year or now.year
    events, errors = [], []
    for y in [year - 1, year, year + 1]:
        try:
            events += parse_bls(fetch(BLS_SCHEDULE % y))
        except Exception as exc:                      # 403 outside the US, or a bad day
            errors.append({"source": "BLS", "year": y, "error": str(exc)[:200]})
    if not any(e["kind"] in ("CPI", "PPI", "NFP") for e in events):
        # No BLS release dates from the pages themselves: take them from the feed instead, and say so
        # in the errors list so the state file carries the reason rather than a silent substitution.
        try:
            doc = json.loads(fetch(FEED_URL))
            if doc.get("schema") != "gold-release-calendar/1":
                raise ValueError("unexpected schema %r" % doc.get("schema"))
            events += parse_feed(doc)
            errors.append({"source": "BLS", "via": "release calendar feed",
                           "error": "schedule pages refused; dates taken from the archive-snapshot feed",
                           "feed_generated_at": doc.get("generated_at") or "",
                           "feed_stale": bool(doc.get("stale"))})
        except Exception as exc:
            errors.append({"source": "BLS feed", "error": str(exc)[:200]})
    # The BEA full schedule is the current year's page and carries no year of its own, so it is read
    # once with the year being built. Reading it twice would stamp today's page onto last year.
    try:
        events += parse_bea(fetch(BEA_SCHEDULE), year)
    except Exception as exc:
        errors.append({"source": "BEA", "year": year, "error": str(exc)[:200]})
    try:
        events += parse_fed(fetch(FED_CALENDAR))
    except Exception as exc:
        errors.append({"source": "Fed", "error": str(exc)[:200]})
    rows = []
    for e in dedupe(events):
        rows.append({"utc": e["et"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "et": e["et"].strftime("%Y-%m-%dT%H:%M:%S"),
                     "kind": e["kind"], "impact": e["impact"], "title": e["title"],
                     "source": e["source"], "url": e["url"]})
    return rows, errors


def main(argv: list[str]) -> int:
    out = argv[1] if len(argv) > 1 else "data/events.csv"
    rows, errors = build()
    with open(out, "w", newline="", encoding="utf-8") as fh:
        fh.write("utc,et,kind,impact,title,source,url\n")
        for r in rows:
            fh.write(",".join('"%s"' % str(r[k]).replace('"', "'")
                              for k in ("utc", "et", "kind", "impact", "title", "source", "url")) + "\n")
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    print(json.dumps({"written": out, "events": len(rows), "by_kind": counts, "errors": errors}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
