"""relay: composes the words the sending side only has to relay.

Every pass this writes data/relay.json with two things:
  report  the four-hour routine text for the block that just ended, once per block
  alerts  one text per threshold crossing, newest first, the last ten

The contract with the sender is the `id`: it sends the ids it has not sent yet and composes
nothing. Every text is complete on its own, in Arabic, numbers and labels only: no analysis, no
recommendation, and no judgement about whether a move is real or a trap. That judgement stays with
the agent. Nothing here sends anything.

The report is built from the same public data the dashboard uses: one-minute closes for the block
(Binance public data mirror) and the levels file the pipeline already publishes. Crossings are
found by replaying the feeder's own rule over those closes, so the report and the alerts agree with
what the queue recorded.
"""
import json, os, sys
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import candidates as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "relay.json")
LEVELS = os.path.join(ROOT, "data", "levels.json")
KLINE = ("https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=1m&limit=1000"
         "&startTime=%d&endTime=%d")
CAIRO = ZoneInfo("Africa/Cairo") if ZoneInfo else timezone(timedelta(hours=2))
BLOCK_HOURS = 4
# The routine sends are at 08:05, 12:05, 16:05, 20:05 and 00:05 Cairo, five a day. A report is
# composed for the four hours that end at each of those times, so these are the Cairo hours a
# report block starts at. The 00:00 to 04:00 block has no send and produces no report; the feeder
# keeps capturing through it, only the text is not composed.
REPORT_BLOCK_STARTS = (4, 8, 12, 16, 20)
# A report is composed at the block end and not long after: the relay sends it at :05. Composing a
# block that ended hours ago (after a gap in the passes) would send a stale report as if it were
# new, so past this many minutes the block gets no report at all.
REPORT_GRACE_MIN = 10
MAX_ALERTS = 10
MAX_LOG = 200
ALERT_LOG = os.path.join(ROOT, "data", "alerts-log.json")
MAX_FLAGS = 8
CANDIDATES = os.path.join(ROOT, "data", "candidates.json")
# The caution flag's Arabic names, one per kind the measured specification covers. A kind with no
# name here produces no flag, so a new release kind is a one-line change and never a guess.
FLAG_TITLES = {"CPI": "مؤشر أسعار المستهلك الأمريكي", "NFP": "تقرير الوظائف الأمريكي",
               "PCE": "التضخم المفضّل للفيدرالي (PCE)", "PPI": "أسعار المنتجين الأمريكي",
               "FOMC": "قرار الفائدة الفيدرالي"}
# The measured priors, verbatim from docs/news-caution-flag.md. These are the specification's numbers
# and are printed as they are; they are not recomputed here.
FLAG_PRIORS = {
    "CPI": "CPI بيثبت أكتر من غيره: 72% من حركاته الأولى بتفضل (عينة 32).",
    "NFP": "NFP أقلها ثباتاً: 42% بس بتفضل (عينة 33).",
    "PCE": "PCE بيثبت غالباً: 80% (عينة 10).",
    "FOMC": "FOMC بيثبت في 67% من الحالات (عينة 21).",
    "PPI": "PPI قريب من النص: 54% (عينة 24).",
}
BOUNDARY_MIN = 5
CONTRACT = ("كل نص هنا جاهز للإرسال كما هو. المعرّف id ثابت: أرسل ما لم ترسله بعد. "
            "لا تحليل ولا توصية ولا حكم على الحركة. التقرير يُبنى مرة واحدة لكل فترة وينتهي عند "
            "موعد الإرسال: 08:05 و12:05 و16:05 و20:05 و00:05 بتوقيت القاهرة.")


def local(dt):
    return dt.astimezone(CAIRO)


def hm(dt):
    """Cairo clock time, HH:MM, for a person reading on a phone."""
    return local(dt).strftime("%H:%M")


def block_of(now):
    """The four-hour Cairo block that contains `now`, as (start, end) in UTC."""
    n = local(now)
    start = n.replace(hour=(n.hour // BLOCK_HOURS) * BLOCK_HOURS, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc), (start + timedelta(hours=BLOCK_HOURS)).astimezone(timezone.utc)


def completed_block(now):
    """The four-hour block that has just ended, as (start, end) in UTC."""
    start, _ = block_of(now)
    return start - timedelta(hours=BLOCK_HOURS), start


def report_block(now):
    """The block a report is owed for right now, or (None, None) when there is none. Pure."""
    start, end = completed_block(now)
    if local(start).hour not in REPORT_BLOCK_STARTS:
        return None, None
    if (now - end).total_seconds() > REPORT_GRACE_MIN * 60:
        return None, None
    return start, end


def skip_record(now):
    """Why the last block produced no report, so a gap in the record is explainable later. Pure.
    Returns None when a report is due."""
    start, end = completed_block(now)
    if report_block(now)[0] is not None:
        return None
    minutes = round((now - end).total_seconds() / 60)
    if local(start).hour not in REPORT_BLOCK_STARTS:
        reason = "هذه الفترة ليس لها إرسال مجدول، فلا يُبنى لها تقرير. الاستمرار في التسجيل لا يتوقف."
    else:
        reason = ("انتهت الفترة قبل %d دقيقة، أي بعد مهلة %d دقائق، فلا يُرسل تقرير متأخر كأنه حال السوق الآن."
                  % (minutes, REPORT_GRACE_MIN))
    return {"block": {"start": C.ts(start), "end": C.ts(end)}, "period": "%s إلى %s القاهرة" % (hm(start), hm(end)),
            "minutes_late": minutes, "reason_ar": reason}


def fetch_window(start, end):
    """One-minute candles (time, open, high, low, close) between two instants."""
    url = KLINE % (C.SYMBOL, int(start.timestamp() * 1000), int(end.timestamp() * 1000))
    out = []
    for k in json.loads(C.get(url)):
        out.append((datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc),
                    float(k[1]), float(k[2]), float(k[3]), float(k[4])))
    return out


def crossings(candles, start_index=0):
    """Threshold crossings inside the window, by replaying the feeder's rule at 5-minute
    boundaries. Returns [{direction, pct, at, price, reference, reference_at}]. Pure."""
    events = []
    ref = ref_at = ref_dir = None
    for i in range(start_index, len(candles)):
        t, _, _, _, close = candles[i]
        if i < start_index + 60:
            continue
        base = ref or candles[i - 60][4]
        base_at = ref_at or candles[i - 60][0]
        pct = (close / base - 1) * 100
        direction = "up" if pct > 0 else "down"
        need = C._need(direction, ref_dir)
        if abs(pct) >= need:
            events.append({"direction": direction, "pct": round(pct, 3), "at": t, "price": close,
                           "reference": base, "reference_at": base_at, "need": need})
            ref, ref_at, ref_dir = close, t, direction
    return events


def nearest_levels(price, path=LEVELS):
    """The closest level above and below the price, from the levels file. Pure."""
    try:
        doc = json.load(open(path, encoding="utf-8"))
        zones = doc["records"][0]["value"]["zones"]
    except Exception:
        return None, None
    above = [z for z in zones if z.get("mid") and z["mid"] > price]
    below = [z for z in zones if z.get("mid") and z["mid"] < price]
    up = min(above, key=lambda z: z["mid"]) if above else None
    down = max(below, key=lambda z: z["mid"]) if below else None
    return up, down


def money(x):
    return "%.2f" % x


def pct(x):
    return "%+.2f%%" % x


def report_text(now, block, lead, previous):
    """The four-hour routine text for the block that has just ended. `block` holds the candles of the
    block itself; `lead` the same range with an hour of lead-in, so a crossing in the first hour can
    still be measured against a reference. Pure."""
    start, end = report_block(now)
    if not block or start is None:
        return None, None
    closes = [c[4] for c in block]
    highs = [c[2] for c in block]
    lows = [c[3] for c in block]
    close = closes[-1]
    hi, lo = max(highs), min(lows)
    hi_at = block[highs.index(hi)][0]
    lo_at = block[lows.index(lo)][0]
    up, down = nearest_levels(close)
    moved = [m for m in crossings(lead) if start <= m["at"] <= end]
    lines = ["تقرير XAUT، أربع ساعات (%s إلى %s القاهرة)" % (hm(start), hm(end)), ""]
    lines.append("سعر إغلاق الفترة: %s USDT (%s)" % (money(close), hm(block[-1][0])))
    if previous and previous.get("close"):
        delta = (close / previous["close"] - 1) * 100
        lines.append("التغير عن التقرير السابق: %s (كان %s USDT في تقرير %s)"
                     % (pct(delta), money(previous["close"]), previous.get("at") or "غير مسجل"))
    else:
        lines.append("التغير عن التقرير السابق: لا يوجد تقرير سابق مسجل")
    lines.append("أعلى الفترة: %s USDT (%s)" % (money(hi), hm(hi_at)))
    lines.append("أدنى الفترة: %s USDT (%s)" % (money(lo), hm(lo_at)))
    lines.append("مدى الفترة: %.2f%%" % ((hi / lo - 1) * 100))
    lines.append("")
    lines.append("أقرب المستويات:")
    if up:
        lines.append("مقاومة %s (%s فوق السعر، قوة %s)" % (money(up["mid"]), pct((up["mid"] / close - 1) * 100), up.get("strength") if up.get("strength") is not None else "غير محددة"))
    else:
        lines.append("مقاومة: لا يوجد مستوى أعلى مسجل")
    if down:
        lines.append("دعم %s (%s تحت السعر، قوة %s)" % (money(down["mid"]), pct((down["mid"] / close - 1) * 100), down.get("strength") if down.get("strength") is not None else "غير محددة"))
    else:
        lines.append("دعم: لا يوجد مستوى أدنى مسجل")
    lines.append("")
    if moved:
        lines.append("عبور حدود في الفترة: %d" % len(moved))
        for m in moved[-5:]:
            lines.append("- %s %s %s%% (المرجع %s)" % (hm(m["at"]), "صعود" if m["direction"] == "up" else "هبوط",
                                                      "%.2f" % abs(m["pct"]), money(m["reference"])))
    else:
        lines.append("عبور حدود في الفترة: لا شيء")
    lines.append("")
    lines.append("المصدر: Binance XAUTUSDT، والمستويات من ملف المستويات في المشروع")
    return lines, {"close": close, "at": hm(end), "high": hi, "low": lo}


def alert_text(m):
    """One threshold crossing, ready to send. Pure."""
    direction = "صعود" if m["direction"] == "up" else "هبوط"
    need = m["need"]
    lines = ["تنبيه سعر XAUT: %s %s%%" % (direction, "%.2f" % abs(m["pct"])),
             "الوقت: %s القاهرة" % hm(m["at"]),
             "السعر عند العبور: %s USDT" % money(m["price"]),
             "المرجع: %s USDT (%s القاهرة)" % (money(m["reference"]), hm(m["reference_at"])),
             "الحد المطبق: %.2f%%" % need,
             "المصدر: Binance XAUTUSDT"]
    return "\n".join(lines)


def flag_text(rec):
    """One caution flag, ready to send. The wording is the specification's, filled with the numbers
    the feeder measured; the caution and its disclaimer sit in the headline, the body carries the
    numbers. Pure."""
    kind = rec.get("kind")
    title = FLAG_TITLES.get(kind)
    prior = FLAG_PRIORS.get(kind)
    if not title or not prior:
        return None
    r0 = float(rec.get("r0_bps") or 0)
    wick = float(rec.get("adverse") or 0) * 100
    direction = "صعود" if r0 > 0 else "هبوط"
    return (
        "⚠️ احتمال ارتداد — %s — ده تحذير مش توصية، ومش إشارة دخول أو خروج.\n"
        "الحركة الأولى بعد الخبر: %s %.1f نقطة أساس في أول 15 دقيقة،\n"
        "لكن الشمعة أغلقت راجعة %.1f%% من مداها — يعني السعر اخترق وتراجع جوّه.\n\n"
        "في البيانات المقاسة، الحركات اللي شكلها كده بترتد بالكامل في 31%% من الحالات\n"
        "على PAXG (عينة 45) و23%% على XAUT (عينة 13)، مقابل 24%% و18%% للحركات العادية.\n"
        "و%s"
    ) % (title, direction, abs(r0), wick, prior)


def flags_from_checks(checks):
    """The flags the feeder recorded, newest first, one per release minute. A check that stayed
    silent produces nothing here: silence is the correct output, not a message."""
    out = []
    for key, rec in (checks or {}).items():
        if not isinstance(rec, dict) or not rec.get("fired"):
            continue
        text = flag_text(rec)
        if not text:
            continue
        out.append({"id": "flag.%s" % rec.get("release", key), "ts": rec.get("evaluated_at"),
                    "release": rec.get("release", key), "kind": rec.get("kind"), "text": text})
    out.sort(key=lambda f: f["ts"] or "", reverse=True)
    return out[:MAX_FLAGS]


def read_checks(path=CANDIDATES):
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}
    return doc.get("release_checks") or {}


def read_items(path=CANDIDATES):
    """The committed items from the feeder's file. Read, never recomputed.

    The crossing line is built from what was committed, so it says the same thing on every pass and
    can be checked against the file, instead of comparing the price again and inventing a new line."""
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []
    return list(doc.get("items") or [])


def read_log(path=ALERT_LOG):
    """The committed alert log, oldest first. Missing or unreadable reads as empty."""
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []
    rows = doc.get("alerts") if isinstance(doc, dict) else doc
    return list(rows or [])


def merge_log(log, fresh, keep=MAX_LOG):
    """The log with the new alerts appended once, by id, oldest first. Pure."""
    have = {a.get("id") for a in log if isinstance(a, dict)}
    out = list(log)
    for a in fresh or []:
        if not isinstance(a, dict) or not a.get("id") or a["id"] in have:
            continue
        have.add(a["id"])
        out.append(a)
    out.sort(key=lambda a: a.get("ts") or "")
    return out[-keep:]


def crossing_line(items):
    """One line for the newest committed price_move, with the anchor it moved away from named. Pure.

    Two moves in a row share one anchor: the price the first one crossed at is the reference of the
    second. Printing that anchor with the move it came from is what stops the pair reading as two
    separate events. Nothing here compares prices: every number comes from a committed item."""
    moves = [i for i in (items or []) if isinstance(i, dict) and i.get("kind") == "price_move"]
    if not moves:
        return None
    moves.sort(key=lambda i: i.get("ts") or "")
    last = moves[-1]
    num = last.get("numbers") or {}
    ref, crossed = num.get("reference"), num.get("crossed_price")
    if not isinstance(ref, (int, float)) or not isinstance(crossed, (int, float)) or not ref:
        return None
    pct = (crossed / ref - 1) * 100
    prev = moves[-2] if len(moves) > 1 else None
    pnum = (prev or {}).get("numbers") or {}
    if prev is not None and pnum.get("crossed_price") == ref:
        anchor = {"price": ref, "ts": pnum.get("crossed_at"), "from": "price_move", "id": prev.get("id")}
        anchor_ar = "عبور %.2f عند %s" % (ref, pnum.get("crossed_at"))
    else:
        anchor = {"price": ref, "ts": None, "from": "ref_60m", "id": None}
        anchor_ar = "إغلاق 60 دقيقة قبل أول تنبيه"
    return {"id": "crossing.%s" % (last.get("ts") or ""), "ts": last.get("ts"),
            "direction": "up" if pct > 0 else "down", "pct": round(pct, 3),
            "crossed_price": crossed, "crossed_at": num.get("crossed_at"),
            "anchor": anchor, "item_id": last.get("id"),
            "text": "عبر %.2f عند %s (%+.2f%%). المرجع %.2f جاء من %s، وهو نفس مرجع الحركة السابقة، فالتنبيهان حركة واحدة لا حركتان."
                    % (crossed, num.get("crossed_at"), pct, ref, anchor_ar)}


def previous_numbers(old, start):
    """The numbers a report is compared against, or None. Pure.

    A report that is being recomposed for the same block must never be compared with itself: the
    stored report for that block IS this report, not a previous one. Recomposition is normal (a
    later pass sees a moved price or a new level), and a change line reading +0.00% against the
    same close looks like a measurement while saying nothing. So the comparison carried forward is
    the one recorded when the block was first composed; a report of a different block is a genuine
    previous report."""
    rep = (old or {}).get("report") or {}
    if start is not None and rep.get("id") == "report.%s" % C.ts(start):
        return rep.get("previous")
    return rep.get("numbers")


def compose(now=None, previous=None, alert_log=None, items=None):
    """The whole relay document for this pass, and whether it differs from what was there. Pure."""
    now = now or C.now_utc()
    start, end = report_block(now)
    skip = skip_record(now)
    log = read_log() if alert_log is None else list(alert_log)
    line = crossing_line(read_items() if items is None else items)
    if start is None:
        return {"schema_version": 1, "generated_at": C.ts(now), "symbol": C.SYMBOL,
                "contract": CONTRACT, "report": None, "skip": skip,
                "alerts": list(reversed(log[-MAX_ALERTS:])), "crossing": line,
                "alert_log": {"count": len(log), "path": "data/alerts-log.json"},
                "flags": flags_from_checks(read_checks())}
    lead = fetch_window(start - timedelta(minutes=90), now)
    window = [c for c in lead if start <= c[0] <= end]
    lines, numbers = report_text(now, window, lead, previous)
    doc = {"schema_version": 1, "generated_at": C.ts(now), "symbol": C.SYMBOL,
           "contract": CONTRACT, "report": None, "skip": None, "alerts": [],
           "flags": flags_from_checks(read_checks())}
    if lines:
        doc["report"] = {"id": "report.%s" % C.ts(start), "ts": C.ts(now),
                         "block": {"start": C.ts(start), "end": C.ts(end)},
                         "numbers": numbers, "text": "\n".join(lines)}
    fresh = [{"id": "alert.%s" % C.ts(m["at"]), "ts": C.ts(m["at"]), "text": alert_text(m)}
             for m in crossings(lead)]
    log = merge_log(log, fresh)
    doc["alerts"] = list(reversed(log[-MAX_ALERTS:]))
    doc["crossing"] = line
    doc["alert_log"] = {"count": len(log), "path": "data/alerts-log.json"}
    return doc


def changed(old, doc):
    """True when the words differ from what is already in the file, ignoring the timestamp.

    Anything that is not a timestamp changing means the file is worth a commit; nothing changing means
    it is not, and that holds even on a day with no report at all. Rewriting the same words every five
    minutes only to move generated_at made the feeder look busy while nothing had happened."""
    def canonical(d):
        return json.dumps({k: v for k, v in d.items() if k != "generated_at"}, sort_keys=True, ensure_ascii=False)
    return not old or canonical(old) != canonical(doc)


def main():
    now = C.now_utc()
    old = {}
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {}
    previous = previous_numbers(old, report_block(now)[0])
    log = read_log()
    doc = compose(now, previous, alert_log=log, items=read_items())
    log = merge_log(log, doc.get("alerts") or [])
    if doc.get("report") is not None:
        doc["report"]["previous"] = previous     # carried forward so a recomposition keeps it
    if doc.get("report") is None and old.get("report"):
        doc["report"] = old["report"]          # the last report stands until the next block ends
    skips = list(old.get("skips") or [])
    if doc.get("skip") and all(s["block"]["start"] != doc["skip"]["block"]["start"] for s in skips):
        skips.append(doc["skip"])
    doc["skips"] = skips[-8:]                  # the last eight skipped blocks, newest last
    doc.pop("skip", None)
    if not changed(old, doc):
        print("relay: nothing new (report %s, %d alert(s) already composed)"
              % (old["report"]["id"], len(old.get("alerts", []))))
        return 0
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(ALERT_LOG, "w", encoding="utf-8") as f:
        json.dump({"schema_version": 1, "generated_at": C.ts(now), "alerts": log}, f, ensure_ascii=False, indent=1)
    print("relay: wrote report %s, %d alert(s) (%d in the log), %d flag(s)"
          % ((doc.get("report") or {}).get("id"), len(doc["alerts"]), len(log), len(doc.get("flags") or [])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
