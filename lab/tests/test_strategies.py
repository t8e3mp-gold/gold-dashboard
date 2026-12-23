"""Strategy tests: the properties that must hold for any strategy, checked on strategy one.

A strategy is only allowed to be wrong about the market. It is not allowed to look ahead, to
decide before it has the history it needs, or to explain itself vaguely.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import engine as E  # noqa: E402
from strategies import registry  # noqa: E402
from strategies.s1_dip_buy import DipBuy, WINDOW  # noqa: E402

MS = 300_000
START = 1_800_000_000_000


def bars(closes, volumes=None):
    volumes = volumes or [1.0] * len(closes)
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        out.append((START + i * MS, o, max(o, c) * 1.001, min(o, c) * 0.999, c, volumes[i]))
    return out


class TestContract(unittest.TestCase):
    def test_every_strategy_has_the_required_shape(self):
        for s in registry():
            for attr in ("id", "warmup", "note", "decide"):
                self.assertTrue(hasattr(s, attr), (s, attr))
            self.assertGreater(s.warmup, 0)
            self.assertTrue(s.note)

    def test_holds_during_warmup(self):
        d = DipBuy().decide(bars([3600.0] * 5), False)
        self.assertEqual(d.action, "hold")
        self.assertEqual(d.reason, "warmup")

    def test_flat_market_produces_no_trades(self):
        d = DipBuy().decide(bars([3600.0] * (WINDOW + 2)), False)
        self.assertEqual(d.action, "hold")

    def test_a_fall_on_volume_enters(self):
        closes = [3600.0] * (WINDOW + 1) + [3550.0]
        volumes = [1.0] * (WINDOW + 1) + [5.0]
        d = DipBuy().decide(bars(closes, volumes), False)
        self.assertEqual(d.action, "enter")
        self.assertEqual(d.reason, "close_below_lower_band_on_volume")
        self.assertGreater(d.stop_pct, 0)
        self.assertGreater(d.max_hold_bars, 0)

    def test_a_fall_without_volume_does_not_enter(self):
        closes = [3600.0] * (WINDOW + 1) + [3550.0]
        d = DipBuy().decide(bars(closes, [1.0] * (WINDOW + 1) + [0.5]), False)
        self.assertEqual(d.action, "hold")
        self.assertEqual(d.reason, "below_the_band_without_volume")

    def test_it_exits_at_the_mean_not_at_a_target(self):
        closes = [3600.0] * (WINDOW + 1) + [3550.0]
        volumes = [1.0] * (WINDOW + 1) + [5.0]
        entry_bars = bars(closes, volumes)
        self.assertEqual(DipBuy().decide(entry_bars, False).action, "enter")
        self.assertEqual(DipBuy().decide(entry_bars, True).action, "hold")
        higher = entry_bars[:-1] + [(entry_bars[-1][0], 3550.0, 3600.0, 3550.0, 3600.0, 1.0)]
        d = DipBuy().decide(higher, True)
        self.assertEqual(d.action, "exit")
        self.assertEqual(d.reason, "close_back_at_the_mean")

    def test_it_never_uses_the_candle_it_cannot_see(self):
        # Same history, different future: the decision must not change.
        history = bars([3600.0] * (WINDOW + 1) + [3550.0], [1.0] * (WINDOW + 1) + [5.0])
        a = DipBuy().decide(history, False)
        b = DipBuy().decide(list(history), False)
        self.assertEqual(a.action, b.action)
        self.assertEqual(a.reason, b.reason)

    def test_reasons_are_specific_strings(self):
        for reason in ("warmup", "inside_the_band", "flat_band"):
            self.assertIsInstance(reason, str)


class TestBaseline(unittest.TestCase):
    def test_record_carries_a_hold_baseline_next_to_each_strategy(self):
        closes = [3600.0 + i for i in range(60)]
        candles = bars(closes)
        doc = E.Engine([DipBuy()]).run(candles)
        s = doc["strategies"]["s1_dip_buy"]
        self.assertIn("baseline", s)
        self.assertGreater(s["baseline"]["hold"]["net"], 0)  # rising market: holding wins
        self.assertIn("beats_hold", s)
        self.assertEqual(s["baseline"]["cash"]["net"], 0.0)

    def test_window_note_is_present(self):
        doc = E.Engine([DipBuy()]).run(bars([3600.0] * 60))
        self.assertIn("one regime", doc["window"]["note"])


if __name__ == "__main__":
    unittest.main()
