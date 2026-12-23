import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from datetime import datetime, timedelta, timezone
import candidates as C

def dt(s): return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
NOW = dt("2026-12-23T10:00:00Z")

def candles(moves, start=1000.0):
    """Closes that produce the requested percentage path, 5-minute spacing (13 closes: the last is now)."""
    out, price = [], start
    t = NOW - timedelta(minutes=5 * len(moves))
    out.append((t, price))
    for m in moves:
        price = price * (1 + m / 100.0)
        t = t + timedelta(minutes=5)
        out.append((t, price))
    return out

class Price(unittest.TestCase):
    def test_quiet_market_does_not_qualify(self):
        p = C.price_block(candles([0.05, 0.02, 0.01, 0.03, 0.0, 0.02, 0.01, 0.0, 0.02, 0.01, 0.0, 0.02]))
        self.assertIsNone(C.price_move(p))

    def test_one_hour_move_qualifies_against_the_60_minute_close(self):
        p = C.price_block(candles([0.1] * 11 + [0.6]))
        mv = C.price_move(p)
        self.assertIsNotNone(mv); self.assertEqual(mv[0], "up"); self.assertEqual(mv[2], "last_60m")

    def test_move_against_the_last_alert_reference(self):
        p = C.price_block(candles([0.0] * 12))
        mv = C.price_move(p, ref_price=p["last"] / 1.006)
        self.assertIsNotNone(mv); self.assertEqual(mv[0], "up"); self.assertEqual(mv[2], "since_last_alert")

    def test_reversal_counts_as_its_own_move(self):
        p = C.price_block(candles([0.0] * 12))
        mv = C.price_move(p, ref_price=p["last"] * 1.006)
        self.assertIsNotNone(mv); self.assertEqual(mv[0], "down")

    def test_small_move_against_the_reference_is_silent(self):
        p = C.price_block(candles([0.0] * 12))
        self.assertIsNone(C.price_move(p, ref_price=p["last"] / 1.002))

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
