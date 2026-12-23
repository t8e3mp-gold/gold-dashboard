import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from datetime import datetime, timedelta, timezone
import candidates as C

def dt(s): return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
NOW = dt("2026-12-23T10:00:00Z")

def candles(moves, start=1000.0):
    """One-minute closes that follow the requested percentage path (61+ closes so a 60-minute move exists)."""
    out, price = [], start
    t = NOW - timedelta(minutes=len(moves))
    out.append((t, price))
    for m in moves:
        price = price * (1 + m / 100.0)
        t = t + timedelta(minutes=1)
        out.append((t, price))
    return out + [(t + timedelta(minutes=1), price)]   # the still-forming minute, ignored by every reading

FLAT = [0.0] * 70

class Price(unittest.TestCase):
    def test_the_forming_candle_is_not_read(self):
        c = candles(FLAT) + [(NOW + timedelta(minutes=1), 2000.0)]
        self.assertAlmostEqual(C.price_block(c)["last"], candles(FLAT)[-1][1], places=6)

    def test_quiet_market_does_not_qualify(self):
        c = candles([0.02, -0.02] * 35)
        b, x = C.price_moves(c, C.price_block(c))
        self.assertIsNone(b); self.assertIsNone(x)

    def test_boundary_continuation_of_the_last_alert(self):
        c = candles(FLAT + [0.55])
        p = C.price_block(c)
        b, x = C.price_moves(c, p, ref_price=p["ref_60m"], ref_direction="up")
        self.assertIsNotNone(b); self.assertEqual(b[0], "up")

    def test_reversal_needs_the_larger_threshold(self):
        c = candles(FLAT)
        p = C.price_block(c)
        ref = p["last"]
        c2 = candles(FLAT + [-0.5])
        self.assertIsNone(C.price_moves(c2, C.price_block(c2), ref_price=ref, ref_direction="up")[0])
        c3 = candles(FLAT + [-0.8])
        b, _ = C.price_moves(c3, C.price_block(c3), ref_price=ref, ref_direction="up")
        self.assertIsNotNone(b); self.assertEqual(b[0], "down")

    def test_a_crossing_that_reverts_inside_the_gap_is_caught(self):
        # +0.6% three minutes before the boundary, flat again at the boundary: the watcher steps over it.
        c = candles(FLAT + [0.6, -0.6, 0.0, 0.0])
        p = C.price_block(c)
        b, x = C.price_moves(c, p, ref_price=p["ref_60m"], last_eval_ts=C.ts(NOW - timedelta(minutes=5)))
        self.assertIsNone(b, "the boundary close is back to the reference")
        self.assertIsNotNone(x, "the crossing inside the gap must still be reported")
        self.assertEqual(x[0], "up")

    def test_short_history_is_refused(self):
        with self.assertRaises(ValueError):
            C.price_block(candles([0.1, 0.1]))

class Events(unittest.TestCase):
    def test_upcoming_inside_window(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW + timedelta(minutes=20)), "source": "BLS", "url": "https://www.bls.gov/cpi"}]
        self.assertEqual([i["kind"] for i in C.event_items(ev, NOW)], ["event_upcoming"])

    def test_passed_inside_window(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW - timedelta(minutes=10)), "source": "BLS", "url": ""}]
        self.assertEqual([i["kind"] for i in C.event_items(ev, NOW)], ["event_passed"])

    def test_outside_window_is_silent(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW + timedelta(hours=3)), "source": "BLS", "url": ""},
              {"title": "FOMC statement day", "start": C.ts(NOW - timedelta(hours=4)), "source": "FOMC", "url": ""}]
        self.assertEqual(C.event_items(ev, NOW), [])

    def test_one_line_per_release(self):
        ev = [{"title": "GDP (Third Estimate), Industries, Corporate Profits, State GDP, and State Personal Income, 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "Personal Income and Outlays, November 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US PCE (Personal Income and Outlays, November)", "start": "2026-12-23T13:30:00Z", "source": "official calendar", "url": "https://www.bea.gov/news/schedule/full"}]
        out = C.dedupe_events(ev)
        self.assertEqual(len(out), 2, "the same release listed twice must become one line")
        self.assertEqual(out[1]["url"], "https://www.bea.gov/news/schedule/full", "the survivor keeps the link")

    def test_different_releases_at_the_same_minute_are_both_kept(self):
        ev = [{"title": "GDP (Third Estimate), 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US jobs report (NFP)", "start": "2026-12-23T13:30:00Z", "source": "BLS", "url": ""}]
        self.assertEqual(len(C.dedupe_events(ev)), 2)

    def test_wait_window_covers_two_hours_before_one_after(self):
        ev = [{"title": "US jobs report (NFP)", "start": C.ts(NOW + timedelta(minutes=90)), "source": "BLS", "url": ""}]
        self.assertTrue(C.in_event_window(ev, NOW))
        ev = [{"title": "US jobs report (NFP)", "start": C.ts(NOW - timedelta(minutes=90)), "source": "BLS", "url": ""}]
        self.assertFalse(C.in_event_window(ev, NOW))

class Headlines(unittest.TestCase):
    def feed(self, fid, name, min_hits, titles):
        items = [{"title": t, "link": "https://example.org/" + str(i), "published": C.ts(NOW)} for i, t in enumerate(titles)]
        return (fid, name, items, min_hits)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from datetime import datetime, timedelta, timezone
import candidates as C

def dt(s): return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
NOW = dt("2026-12-23T10:00:00Z")

def candles(moves, start=1000.0):
    """One-minute closes that follow the requested percentage path (61+ closes so a 60-minute move exists)."""
    out, price = [], start
    t = NOW - timedelta(minutes=len(moves))
    out.append((t, price))
    for m in moves:
        price = price * (1 + m / 100.0)
        t = t + timedelta(minutes=1)
        out.append((t, price))
    return out + [(t + timedelta(minutes=1), price)]   # the still-forming minute, ignored by every reading

FLAT = [0.0] * 70

class Price(unittest.TestCase):
    def test_the_forming_candle_is_not_read(self):
        c = candles(FLAT) + [(NOW + timedelta(minutes=1), 2000.0)]
        self.assertAlmostEqual(C.price_block(c)["last"], candles(FLAT)[-1][1], places=6)

    def test_quiet_market_does_not_qualify(self):
        c = candles([0.02, -0.02] * 35)
        b, x = C.price_moves(c, C.price_block(c))
        self.assertIsNone(b); self.assertIsNone(x)

    def test_boundary_continuation_of_the_last_alert(self):
        c = candles(FLAT + [0.55])
        p = C.price_block(c)
        b, x = C.price_moves(c, p, ref_price=p["ref_60m"], ref_direction="up")
        self.assertIsNotNone(b); self.assertEqual(b[0], "up")

    def test_reversal_needs_the_larger_threshold(self):
        c = candles(FLAT)
        p = C.price_block(c)
        ref = p["last"]
        c2 = candles(FLAT + [-0.5])
        self.assertIsNone(C.price_moves(c2, C.price_block(c2), ref_price=ref, ref_direction="up")[0])
        c3 = candles(FLAT + [-0.8])
        b, _ = C.price_moves(c3, C.price_block(c3), ref_price=ref, ref_direction="up")
        self.assertIsNotNone(b); self.assertEqual(b[0], "down")

    def test_a_crossing_that_reverts_inside_the_gap_is_caught(self):
        # +0.6% three minutes before the boundary, flat again at the boundary: the watcher steps over it.
        c = candles(FLAT + [0.6, -0.6, 0.0, 0.0])
        p = C.price_block(c)
        b, x = C.price_moves(c, p, ref_price=p["ref_60m"], last_eval_ts=C.ts(NOW - timedelta(minutes=5)))
        self.assertIsNone(b, "the boundary close is back to the reference")
        self.assertIsNotNone(x, "the crossing inside the gap must still be reported")
        self.assertEqual(x[0], "up")

    def test_short_history_is_refused(self):
        with self.assertRaises(ValueError):
            C.price_block(candles([0.1, 0.1]))

class Events(unittest.TestCase):
    def test_upcoming_inside_window(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW + timedelta(minutes=20)), "source": "BLS", "url": "https://www.bls.gov/cpi"}]
        self.assertEqual([i["kind"] for i in C.event_items(ev, NOW)], ["event_upcoming"])

    def test_passed_inside_window(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW - timedelta(minutes=10)), "source": "BLS", "url": ""}]
        self.assertEqual([i["kind"] for i in C.event_items(ev, NOW)], ["event_passed"])

    def test_outside_window_is_silent(self):
        ev = [{"title": "US CPI inflation", "start": C.ts(NOW + timedelta(hours=3)), "source": "BLS", "url": ""},
              {"title": "FOMC statement day", "start": C.ts(NOW - timedelta(hours=4)), "source": "FOMC", "url": ""}]
        self.assertEqual(C.event_items(ev, NOW), [])

    def test_one_line_per_release(self):
        ev = [{"title": "GDP (Third Estimate), Industries, Corporate Profits, State GDP, and State Personal Income, 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "Personal Income and Outlays, November 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US PCE (Personal Income and Outlays, November)", "start": "2026-12-23T13:30:00Z", "source": "official calendar", "url": "https://www.bea.gov/news/schedule/full"}]
        out = C.dedupe_events(ev)
        self.assertEqual(len(out), 2, "the same release listed twice must become one line")
        self.assertEqual(out[1]["url"], "https://www.bea.gov/news/schedule/full", "the survivor keeps the link")

    def test_different_releases_at_the_same_minute_are_both_kept(self):
        ev = [{"title": "GDP (Third Estimate), 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US jobs report (NFP)", "start": "2026-12-23T13:30:00Z", "source": "BLS", "url": ""}]
        self.assertEqual(len(C.dedupe_events(ev)), 2)

    def test_wait_window_covers_two_hours_before_one_after(self):
        ev = [{"title": "US jobs report (NFP)", "start": C.ts(NOW + timedelta(minutes=90)), "source": "BLS", "url": ""}]
        self.assertTrue(C.in_event_window(ev, NOW))
        ev = [{"title": "US jobs report (NFP)", "start": C.ts(NOW - timedelta(minutes=90)), "source": "BLS", "url": ""}]
        self.assertFalse(C.in_event_window(ev, NOW))

class Headlines(unittest.TestCase):
    def feed(self, fid, name, min_hits, titles):
        items = [{"title": t, "link": "https://example.org/" + str(i), "published": C.ts(NOW)} for i, t in enumerate(titles)]
        return (fid, name, items, min_hits)

    def test_official_release_needs_one_market_word(self):
        res = [self.feed("fed", "Federal Reserve press releases", 1, ["Federal Reserve issues FOMC statement on inflation"])]
        self.assertEqual(len(C.news_items(res, NOW)), 1)

    def test_news_outlet_needs_two(self):
        res = [self.feed("aljazeera", "Al Jazeera English", 2, ["Iran war enters its fifth week"])]
        self.assertEqual(C.news_items(res, NOW), [])
        res = [self.feed("aljazeera", "Al Jazeera English", 2, ["Oil prices jump as Iran war widens"])]
        self.assertEqual(len(C.news_items(res, NOW)), 1)

    def test_old_headline_is_ignored(self):
        items = [{"title": "Gold hits record as inflation cools", "link": "https://example.org/x",
                  "published": C.ts(NOW - timedelta(hours=C.NEWS_MAX_AGE_H + 1))}]
        self.assertEqual(C.news_items([("fed", "Federal Reserve press releases", items, 1)], NOW), [])

    def test_digest_keeps_newest_first(self):
        items = [{"title": "b", "link": "https://example.org/b", "published": C.ts(NOW)},
                 {"title": "a", "link": "https://example.org/a", "published": C.ts(NOW - timedelta(minutes=30))}]
        self.assertEqual([x["title"] for x in C.headline_digest([("fed", "Fed", items, 1)])], ["b", "a"])

class Queue(unittest.TestCase):
    def item(self, kind, fp, minutes_ago=0):
        return {"kind": kind, "fingerprint": fp, "title": fp, "detail": "", "source": {"name": "", "url": ""},
                "numbers": {}, "id": kind + ".x", "ts": C.ts(NOW - timedelta(minutes=minutes_ago))}

    def test_same_fingerprint_is_never_queued_twice(self):
        old = [self.item("event_passed", "event_passed:CPI:2026-12-23T13:30:00Z")]
        items, added = C.merge_items(old, [self.item("event_passed", "event_passed:CPI:2026-12-23T13:30:00Z")], NOW)
        self.assertEqual((len(items), added), (1, []))

    def test_price_alert_cooldown_is_per_direction(self):
        old = [self.item("price_move", "price_move:up:3590.00", 5)]
        self.assertEqual(C.merge_items(old, [self.item("price_move", "price_move:up:3595.10")], NOW)[1], [])
        self.assertEqual(len(C.merge_items(old, [self.item("price_move", "price_move:down:3580.00")], NOW)[1]), 1)

    def test_price_alert_allowed_after_cooldown(self):
        old = [self.item("price_move", "price_move:up:3590.00", C.PRICE_COOLDOWN_MIN + 5)]
        self.assertEqual(len(C.merge_items(old, [self.item("price_move", "price_move:up:3595.10")], NOW)[1]), 1)

    def test_week_old_items_are_dropped_and_list_is_capped(self):
        old = [self.item("official_news", "news:old", 60 * 24 * 8)]
        items, added = C.merge_items(old, [self.item("official_news", "news:new")], NOW)
        self.assertEqual([i["fingerprint"] for i in items], ["news:new"])
        many = [self.item("official_news", "news:%d" % i, i) for i in range(C.MAX_ITEMS + 20)]
        items, _ = C.merge_items(many, [], NOW)
        self.assertEqual(len(items), C.MAX_ITEMS)
        self.assertEqual(items[-1]["fingerprint"], "news:0")

if __name__ == "__main__":
    unittest.main()


class CautionFlag(unittest.TestCase):
    """The measured rule in docs/news-caution-flag.md, on a hand-built sixteen-bar window."""

    T = "2026-12-23T13:30:00Z"

    def bars(self, closes, highs=None, lows=None, drop=None):
        """Bars from T-1 to T+14 at one-minute spacing, with the high and the low given or implied."""
        out, t0 = [], dt(self.T) - timedelta(minutes=1)
        for i, c in enumerate(closes):
            h = highs[i] if highs else max(c, closes[i - 1] if i else c)
            l = lows[i] if lows else min(c, closes[i - 1] if i else c)
            out.append({"t": C.ts(t0 + timedelta(minutes=i)), "o": c, "h": h, "l": l, "c": c})
        if drop is not None:
            out = [b for i, b in enumerate(out) if i != drop]
        return out

    def ev(self, title="US CPI inflation", kind_start=None):
        return {"title": title, "start": kind_start or self.T}

    def test_parse_bars_keeps_the_whole_bar(self):
        raw = '[["%d", "100.0", "105.0", "99.0", "104.0", "0"]]' % (int(dt(self.T).timestamp() * 1000))
        b = C.parse_bars(raw)[0]
        self.assertEqual((b["o"], b["h"], b["l"], b["c"]), (100.0, 105.0, 99.0, 104.0))
        self.assertEqual(b["t"], self.T)

    def test_fires_when_the_close_gives_back_forty_percent(self):
        # 16 bars: T-1 at 4000, T..T+14 rising to 4012, high 4020, low 4000.
        closes = [4000.0] + [4000.0 + i for i in range(15)]
        closes[-1] = 4012.0
        highs = [c for c in closes]
        highs[7] = 4020.0
        lows = [4000.0] * 16
        rec = C.release_move(self.bars(closes, highs, lows), self.ev(), dt("2026-12-23T13:46:00Z"), "CPI")
        self.assertTrue(rec["fired"])
        self.assertAlmostEqual(rec["r0_bps"], 30.0, places=1)
        self.assertAlmostEqual(rec["adverse"], 0.4, places=2)

    def test_silent_when_the_wick_is_short(self):
        closes = [4000.0] + [4000.0 + i for i in range(15)]
        closes[-1] = 4018.0
        highs = [c for c in closes]
        highs[7] = 4020.0
        lows = [4000.0] * 16
        rec = C.release_move(self.bars(closes, highs, lows), self.ev(), dt("2026-12-23T13:46:00Z"), "CPI")
        self.assertFalse(rec["fired"])
        self.assertEqual(rec["why"], "wick below 35%")

    def test_no_flag_without_all_sixteen_bars(self):
        closes = [4000.0] + [4000.0 + i for i in range(15)]
        rec = C.release_move(self.bars(closes, drop=9), self.ev(), dt("2026-12-23T13:46:00Z"), "CPI")
        self.assertFalse(rec["fired"])
        self.assertEqual(rec["why"], "missing bars around the release")

    def test_never_before_the_fifteenth_minute(self):
        closes = [4000.0] + [4000.0 + i for i in range(15)]
        rec = C.release_move(self.bars(closes), self.ev(), dt("2026-12-23T13:40:00Z"), "CPI")
        self.assertFalse(rec["fired"])
        self.assertEqual(rec["why"], "before T+15")

    def test_gdp_is_outside_the_five(self):
        closes = [4000.0] + [4000.0 + i for i in range(15)]
        rec = C.release_move(self.bars(closes), self.ev("Q3 GDP third estimate"), dt("2026-12-23T13:46:00Z"), "GDP")
        self.assertFalse(rec["fired"])
        self.assertIn("five measured kinds", rec["why"])

    def test_an_unmapped_title_produces_no_flag(self):
        kinds = C.load_kinds()
        self.assertIsNone(C.kind_of("Something nobody has seen before", kinds))
        self.assertEqual(C.kind_of("US jobs report (NFP)", kinds), "NFP")
        self.assertEqual(C.kind_of("US CPI inflation", kinds), "CPI")
        self.assertEqual(C.kind_of("US PCE (Personal Income and Outlays, November)", kinds), "PCE")

    def test_a_small_move_is_not_judged(self):
        # Half a dollar on 4000 is about 1.25 bps: a real range, but no move worth judging.
        closes = [4000.0] + [4000.0 + 0.5 * i / 15 for i in range(15)]
        rec = C.release_move(self.bars(closes), self.ev(), dt("2026-12-23T13:46:00Z"), "CPI")
        self.assertFalse(rec["fired"])
        self.assertIn("below 5 bps", rec["why"])

    def test_a_flat_range_is_not_judged(self):
        rec = C.release_move(self.bars([4000.0] * 16), self.ev(), dt("2026-12-23T13:46:00Z"), "CPI")
        self.assertFalse(rec["fired"])
        self.assertEqual(rec["why"], "range is zero")
