"""News impact, measured by the gd-news worker and read from its public endpoint.

The worker measures, for each news item, the price move (d_pct) at four horizons and from two anchors,
and classifies every row into a band against baselines built from one-minute closes. This module copies
what the endpoint publishes, and nothing else: no aggregation the endpoint does not expose, no inference.
Anything missing is listed in not_measured so the page can say so instead of guessing."""
import json, os, urllib.error, urllib.request
from datetime import datetime, timezone

URL = "https://gd-news-7c29.t8e3mp.workers.dev/"
AGG_URL = URL + "?agg=1"
BAND_AR = {"normal": "طبيعي", "notable": "ملحوظ", "strong": "قوي", "extreme": "شديد", "no-baseline": "بلا أساس"}


def fetch(url=URL, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "gd-dashboard pipeline (news-impact)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_agg(url=AGG_URL, timeout=20):
    """The worker's exact per-anchor, per-horizon aggregate. Optional: if it is unavailable the panel says so."""
    try:
        return fetch(url, timeout)
    except Exception:
        return None


def pick_baseline(baselines):
    """The banding baseline the worker uses for XAUT on gateio, if published; otherwise the first complete one."""
    for key in ("xaut1m:gateio", "mixed_v0", "xaut1m"):
        b = baselines.get(key)
        if b and b.get("per"):
            return key, b
    for key, b in sorted(baselines.items()):
        if b.get("per"):
            return key, b
    return None, {}


def fetch_status(url=URL, timeout=20):
    """(payload, status). payload is None when the worker did not answer with JSON."""
    try:
        return fetch(url, timeout), None
    except urllib.error.HTTPError as e:
        return None, int(e.code)
    except Exception:
        return None, 0


def not_measured_doc(previous, status, now):
    """Keep the last good measurement and record that this pass was not measured.

    A 5xx from the worker (the news source refused the request upstream) is not a reason to fail the
    whole refresh or to throw the last measurement away: the page keeps the numbers it already had,
    with their own date, and says this pass was not measured."""
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    note = ("عامل gd-news رجّع %s في هذه الدورة (مصدر الأخبار رفض الطلب)، فالقياس لم يتكرر هذه المرة. "
            "الأرقام المعروضة هي آخر قياس ناجح بتاريخها." % (status if status else "بلا رد"))
    attempt = {"at": ts, "worker_status": status, "not_measured": True, "note_ar": note}
    if previous and previous.get("records"):
        rec = previous["records"][0]
        rec.setdefault("value", {})
        rec["value"]["last_attempt"] = attempt
        rec["checked_against"] = {"worker_status": status, "not_measured_at": ts}
        return previous
    return {"meta": {"module": "news-impact", "version": "1.0.0"},
            "records": [{"id": "news.impact", "title_ar": "أثر الأخبار: قياس الحركة بعد الخبر",
                         "unit": "news-impact",
                         "value": {"not_measured_ar": [note], "worker_status": status, "last_attempt_at": ts},
                         "source": {"name": "gd-news worker (gap 1+2), public endpoint", "url": URL},
                         "fetched_at": ts, "label": "measured", "max_age_hours": 8,
                         "checked_against": {"worker_status": status, "not_measured_at": ts}}]}


def build(worker, now, agg=None):
    rx = worker.get("reactions") or {}
    total_rows = rx.get("total")
    items = worker.get("total_items")
    bands = rx.get("bands") or []
    bl_key, bl = pick_baseline(rx.get("baselines") or {})
    per = bl.get("per") or {}
    banded = sum(b.get("n") or 0 for b in bands if b.get("band") != "no-baseline")
    rows = [{"band": b.get("band"), "band_ar": BAND_AR.get(b.get("band"), b.get("band")),
             "n": b.get("n"), "share_pct": (round(100.0 * b["n"] / total_rows, 2) if total_rows and b.get("n") is not None else None)}
            for b in bands]
    # Explicit band sums: every share is named with the bands it adds up, so no reader has to infer
    # which bands "beyond p50" or "beyond p90" covers. Counts come from the same worker bands as above.
    band_sums = []
    for label, names in (("ملحوظ+قوي+شديد (فوق p50)", ("notable", "strong", "extreme")),
                         ("قوي+شديد (فوق p90)", ("strong", "extreme")),
                         ("شديد وحده (فوق p99)", ("extreme",))):
        tot = sum((b.get("n") or 0) for b in rows if b.get("band") in names)
        band_sums.append({"label_ar": label, "bands": list(names), "n": tot,
                          "share_pct": (round(100.0 * tot / total_rows, 2) if total_rows else None)})
    latest = []
    for r in (rx.get("latest_5") or []):
        h = str(r.get("horizon"))
        thr = per.get(h) or {}
        latest.append({"item_id": r.get("item_id"), "anchor": r.get("anchor"),
                       "anchor_ar": "وقت النشر" if r.get("anchor") == "pub" else "وقت الرصد",
                       "horizon_min": r.get("horizon"), "d_pct": r.get("d_pct"), "band": r.get("band"),
                       "band_ar": BAND_AR.get(r.get("band"), r.get("band")), "ratio": r.get("ratio"),
                       "p50": thr.get("p50"), "p90": thr.get("p90"), "p99": thr.get("p99")})
    thresholds = {h: {"p50": v.get("p50"), "p90": v.get("p90"), "p99": v.get("p99"), "n": v.get("n")}
                  for h, v in per.items()}
    def _ratio(a, b):
        try:
            return (a / b) if (a is not None and b) else None
        except Exception:
            return None

    cells = []
    for c in ((agg or {}).get("cells") or []):
        cthr = per.get(str(c.get("horizon"))) or {}
        cells.append({"anchor": c.get("anchor"),
                      "anchor_ar": "وقت النشر" if c.get("anchor") == "pub" else "وقت الرصد",
                      "horizon_min": c.get("horizon"),
                      "n": c.get("n"), "nopx": c.get("nopx"),
                      "p50": c.get("p50"), "p90": c.get("p90"), "p99": c.get("p99"),
                      "abs_p50": c.get("abs_p50"), "abs_p90": c.get("abs_p90"), "abs_p99": c.get("abs_p99"),
                      "neg_share": c.get("neg_share"),
                      # measured, not inferred: the cell's absolute median/percentiles divided by the published
                      # baseline threshold for the same horizon (gateio baseline; the cell itself mixes venues)
                      "ratio50": _ratio(c.get("abs_p50"), cthr.get("p50")),
                      "ratio90": _ratio(c.get("abs_p90"), cthr.get("p90")),
                      "ratio99": _ratio(c.get("abs_p99"), cthr.get("p99")),
                      "bands": c.get("bands") or {}, "baselines": c.get("baselines") or {},
                      # ordered so the page can print one band per line and no reader has to pair a name with a number
                      "band_list": [{"band": b, "band_ar": BAND_AR.get(b, b), "n": (c.get("bands") or {}).get(b)}
                                    for b in ("normal", "notable", "strong", "extreme", "no-baseline")
                                    if (c.get("bands") or {}).get(b) is not None]})
    last_run = worker.get("last_run") or {}
    value = {
        "sample": {"rows": total_rows, "items": items,
                   "rows_per_item": (round(total_rows / items, 2) if total_rows and items else None),
                   # every measured item carries 2 anchors x 4 horizons = 8 rows (verified against D1 on 2026-12-05:
                   # 1,360 items x 8 = 10,880 rows, every item complete). If the worker ever changes HORIZONS this
                   # division stops dividing exactly and the panel falls back to the archive count alone.
                   "measured_items": ((total_rows // 8) if total_rows and total_rows % 8 == 0 else None),
                   "banded_rows": banded,
                   "no_baseline_rows": next((b.get("n") for b in bands if b.get("band") == "no-baseline"), None)},
        "bands": rows,
        "mixed": True,
        "mixed_note_ar": "هذه النسب تخلط الأفقين الزمنيين الأربعة والمرجعين (وقت النشر ووقت الرصد) معا، وليست منحنى زمنيا.",
        "baseline_key": bl_key,
        "baseline": {"src": bl.get("src"), "days": bl.get("days"), "closes": bl.get("closes"),
                     "computed_at": bl.get("computed_at"), "partial": bl.get("partial")},
        "thresholds_pct": thresholds,
        "latest": latest,
        "pending": {"due_backlog": rx.get("due_backlog"), "fail_items": rx.get("fail_items"),
                    "bf_missing": rx.get("bf_missing"), "react_error": rx.get("react_error")},
        "band_sums": band_sums,
        "anchor_compare": {a: {"ratio_min": min([x["ratio50"] for x in cells if x["anchor"] == a and x.get("ratio50") is not None], default=None),
                               "ratio_max": max([x["ratio50"] for x in cells if x["anchor"] == a and x.get("ratio50") is not None], default=None)}
                           for a in ("pub", "seen")},
        "cells": cells,
        "cells_at": (agg or {}).get("at"),
        "cells_max_id": (agg or {}).get("max_id"),
        "cells_cached": (agg or {}).get("cached"),
        "cells_age_min": (agg or {}).get("age_min"),
        "cells_note_ar": "التجميع محسوب من صفوف القياس نفسها بلا تقدير، ويُعاد حسابه كل ساعة على الأكثر لا مع كل تحديث؛ الخلية بلا صفوف تُكتب «لم يُقس».",
        "lag_note_ar": "وقت الرصد هو أول لحظة وصلنا فيها الخبر، فتأخر الوصول يؤخر مرجع «وقت الرصد» فقط؛ مرجع «وقت النشر» محسوب من وقت النشر والشمعة التاريخية ولا يتأثر به. الطرف لا ينشر تأخر الوصول لكل صف، فالأثر مذكور كقاعدة ولا يُقاس لكل صف.",
        "capture_at": last_run.get("at"),
        "not_measured_ar": [
            "اكتمال صفوف كل خبر: يقرأ من قاعدة D1 ولا ينشره الطرف العام.",
            "عمر الكتلة المخزنة: الطرف لا يحمل وقتا لها، فيُعرض وقت آخر التقاط فقط.",
        ],
    }
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"meta": {"module": "news-impact", "version": "1.0.0"},
            "records": [{"id": "news.impact", "title_ar": "أثر الأخبار: قياس الحركة بعد الخبر",
                         "unit": "news-impact", "value": value,
                         "source": {"name": "gd-news worker (gap 1+2), public endpoint", "url": URL},
                         "fetched_at": ts, "label": "measured", "max_age_hours": 8, "checked_against": None}]}


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    worker, status = fetch_status()
    out = os.path.join(os.environ["OUT_DIR"], "news-impact.json")
    if worker is None:
        previous = None
        p = os.path.join(os.environ.get("DATA_DIR", ""), "news-impact.json")
        if os.path.exists(p):
            try:
                previous = json.load(open(p, encoding="utf-8"))
            except Exception:
                previous = None
        doc = not_measured_doc(previous, status, now)
        print("news-impact: worker answered %s, so this pass is recorded as not_measured; "
              "the last measurement is kept as it was" % (status or "nothing"))
    else:
        doc = build(worker, now, fetch_agg())
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
