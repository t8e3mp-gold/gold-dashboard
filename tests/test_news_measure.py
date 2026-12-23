"""The measurement's arithmetic, on synthetic bars where the right answer is known.

The bars are built so that a release either holds its first move or gives it back, which is exactly
what the classifier has to separate. If these tests pass and a real symbol disagrees, the data is
telling us something; if they fail, the code is wrong and no real number can be trusted.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import news_measure as nm  # noqa: E402

T0 = 1766496600          # 2026-12-23T13:30:00Z


BASE = 3900.0


def make_bars(shape):
    """300 flat minutes, then the release minute onwards set by `shape(k)`, the price level at minute k."""
    t, o, h, l, c, v, qv, n, tb, tq = ([] for _ in range(10))
    start = T0 - 300 * 60
    price = BASE
    for i in range(300 + 400):
        minute = start + i * 60
        if i >= 300:
            price = shape(i - 300)
        t.append(minute); o.append(price); h.append(price * 1.0001); l.append(price * 0.9999)
        c.append(price); v.append(1.0); qv.append(price); n.append(10); tb.append(0.5); tq.append(price / 2)
    return {"symbol": "TEST", "files": 1, "bars": len(t), "t": t, "o": o, "h": h, "l": l, "c": c,
            "v": v, "qv": qv, "n": n, "tb": tb, "tq": tq, "first": t[0], "last": t[-1]}


def holds(k):
    return BASE * (1.004 if k < 15 else 1.0045)       # +40bps, then holds and extends


def fades(k):
    return BASE * (1.004 if k < 15 else 1.0)          # +40bps, then straight back


class TestClassification(unittest.TestCase):
    def test_a_move_that_holds_is_hold(self):
        rows = nm.classify(nm.measure(make_bars(holds), [{"ts": T0, "kind": "CPI", "impact": 3}]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cat"], "HOLD")
        self.assertGreater(rows[0]["ret"], 0.9)

    def test_a_move_that_gives_back_is_fade(self):
        rows = nm.classify(nm.measure(make_bars(fades), [{"ts": T0, "kind": "CPI", "impact": 3}]))
        self.assertEqual(rows[0]["cat"], "FADE")
        self.assertLess(rows[0]["ret"], 0.1)

    def test_a_flat_release_is_not_classified(self):
        rows = nm.classify(nm.measure(make_bars(lambda k: BASE), [{"ts": T0, "kind": "CPI", "impact": 3}]))
        self.assertEqual(rows, [])                     # under the 5bps floor, so no HOLD/FADE call

    def test_the_sign_of_the_move_drives_the_wick_orientation(self):
        def down_then_hold(k):
            return BASE * (0.996 if k < 15 else 0.9955)
        r = nm.classify(nm.measure(make_bars(down_then_hold), [{"ts": T0, "kind": "NFP", "impact": 3}]))[0]
        self.assertLess(r["r0"], 0)
        self.assertEqual(r["cat"], "HOLD")


class TestMissingData(unittest.TestCase):
    def test_a_release_with_no_bar_at_that_minute_is_skipped(self):
        k = make_bars(holds)
        self.assertIsNone(nm.measure_one(k, T0 + 30))   # not a bar open time
        self.assertIsNone(nm.measure_one(k, k["t"][0]))  # not enough history before it

    def test_two_releases_in_one_minute_count_once(self):
        bars = make_bars(holds)
        rows = nm.measure(bars, [{"ts": T0, "kind": "PCE", "impact": 3},
                                 {"ts": T0, "kind": "GDP", "impact": 2}])
        self.assertEqual(len(rows), 1)


class TestStats(unittest.TestCase):
    def test_auc_at_the_extremes(self):
        self.assertEqual(nm.auc([0, 0, 1, 1], [1, 2, 3, 4]), 1.0)
        self.assertEqual(nm.auc([0, 0, 1, 1], [4, 3, 2, 1]), 0.0)
        self.assertEqual(nm.auc([0, 1, 0, 1], [1, 1, 1, 1]), 0.5)      # all tied is chance

    def test_wilson_interval_brackets_the_share(self):
        p, lo, hi = nm.wilson(8, 10)
        self.assertAlmostEqual(p, 0.8)
        self.assertLess(lo, p)
        self.assertGreater(hi, p)
        self.assertTrue(all(x != x for x in nm.wilson(0, 0)))          # no data, no interval

    def test_walk_forward_finds_a_signal_that_is_really_there(self):
        rows = []
        for i in range(60):
            hold = i % 2 == 0
            rows.append({"ts": 1000 + i, "cat": "HOLD" if hold else "FADE", "abs0_bps": 20.0,
                         "vol_ratio": 10.0 if hold else 1.0, "taker_adv": 0.5 if hold else -0.5,
                         "wick_adv": -0.1 if hold else -0.6, "pre_drift": 0.0, "brk": 0.0,
                         "persist": 0.8 if hold else 0.2, "vol_decay": 1.0, "rng_bps": 5.0})
        table = {r["signal"]: r for r in nm.signal_table(rows)}
        self.assertEqual(table["vol_ratio"]["orient"], 1.0)
        self.assertGreater(table["vol_ratio"]["test_hit"], 0.9)
        self.assertAlmostEqual(table["vol_ratio"]["test_hit"], 1.0, places=6)


class TestLoading(unittest.TestCase):
    def test_milliseconds_and_microseconds_both_normalise_to_seconds(self):
        self.assertEqual(nm._secs("1766496600000"), T0)          # milliseconds
        self.assertEqual(nm._secs("1766496600000000"), T0)       # microseconds
        self.assertEqual(nm._secs("1766496600"), T0)             # seconds

    def test_duplicate_rows_across_files_collapse(self):
        import csv
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name in ("TEST-1m-2026-11.csv", "TEST-1m-2026-12.csv"):
                with open(os.path.join(d, name), "w", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow([T0 * 1000, 1, 1, 1, 1, 1, 0, 1, 0, 1, 0, 0])
            k = nm.load("TEST", d)
        self.assertEqual(k["bars"], 1)


if __name__ == "__main__":
    unittest.main()
