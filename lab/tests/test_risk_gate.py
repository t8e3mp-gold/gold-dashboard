"""Tests for the gate. Every limit is proven to refuse, at its boundary, with the reason.

The gate is the one component that must never be probabilistic, so these tests are the
contract: if one of them fails, no result the lab produces can be trusted.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import risk_gate as G  # noqa: E402

BOOKS = ("s1", "s2", "s3")
BOOK = G.LIMITS["book_per_strategy_usdt"]
CAP = G.LIMITS["max_position_usdt"]
R = G.LIMITS_RESEARCH  # the comparison configuration, for tests about a specific rule


def state(positions=(), cash=None, equity=None, day_start=None, peaks=None, equities=None):
    cash = cash or {b: BOOK for b in BOOKS}
    equities = equities or dict(cash)
    peaks = peaks if peaks is not None else dict(equities)  # a book at its peak unless told otherwise
    equity = sum(equities.values()) if equity is None else equity
    day_start = equity if day_start is None else day_start
    return G.AccountState(book_cash=dict(cash), book_equity=dict(equities),
                          book_peak_equity=dict(peaks), equity=equity,
                          day_start_equity=day_start, positions=tuple(positions))


def pos(strategy="s1", qty=10 / 3600.0, price=3600.0, symbol="XAUTUSDT"):
    return G.Position(strategy=strategy, symbol=symbol, qty=qty, entry_price=price,
                      notional=qty * price)


def buy(notional=None, price=3600.0, strategy="s1", kind="entry"):
    notional = CAP if notional is None else notional
    return G.Order(strategy=strategy, symbol="XAUTUSDT", side="buy" if kind == "entry" else "sell",
                   qty=notional / price, price=price, kind=kind)


class TestStructure(unittest.TestCase):
    def test_clean_entry_allowed(self):
        v = G.check_order(buy(), state())
        self.assertTrue(v.allowed, v.why())
        self.assertEqual(v.violations, ())

    def test_side_and_kind_validated(self):
        o = G.Order(strategy="s1", symbol="XAUTUSDT", side="hold", qty=1.0, price=1.0, kind="maybe")
        v = G.check_order(o, state())
        self.assertFalse(v.allowed)
        self.assertIn("R_SIDE", v.codes)
        self.assertIn("R_KIND", v.codes)

    def test_bad_quantity_and_price(self):
        for qty, price, code in ((0.0, 3600.0, "R_QTY"), (-1.0, 3600.0, "R_QTY"),
                                 (float("nan"), 3600.0, "R_QTY"), (1.0, 0.0, "R_PRICE"),
                                 (1.0, float("inf"), "R_PRICE")):
            o = G.Order(strategy="s1", symbol="XAUTUSDT", side="buy", qty=qty, price=price, kind="entry")
            v = G.check_order(o, state())
            self.assertFalse(v.allowed, (qty, price))
            self.assertIn(code, v.codes, (qty, price, v.codes))

    def test_unknown_strategy_refused(self):
        v = G.check_order(buy(strategy="ghost"), state())
        self.assertFalse(v.allowed)
        self.assertIn("R_UNKNOWN_STRATEGY", v.codes)


class TestNoShort(unittest.TestCase):
    def test_entry_must_be_a_buy(self):
        o = G.Order(strategy="s1", symbol="XAUTUSDT", side="sell", qty=0.001, price=3600.0, kind="entry")
        v = G.check_order(o, state())
        self.assertFalse(v.allowed)
        self.assertIn("R_NO_SHORT", v.codes)

    def test_exit_without_a_position_refused(self):
        v = G.check_order(buy(kind="exit"), state())
        self.assertFalse(v.allowed)
        self.assertIn("R_NOT_HELD", v.codes)

    def test_exit_larger_than_held_refused(self):
        held = pos(qty=10 / 3600.0)
        v = G.check_order(buy(notional=10.01, kind="exit"), state(positions=[held]))
        self.assertFalse(v.allowed)
        self.assertIn("R_EXIT_QTY", v.codes)

    def test_exit_of_exactly_what_is_held_allowed(self):
        held = pos(qty=10 / 3600.0)
        v = G.check_order(buy(notional=10.0, kind="exit"), state(positions=[held], cash={"s1": 0.0, "s2": 10.0, "s3": 10.0}))
        self.assertTrue(v.allowed, v.why())


class TestEntryLimits(unittest.TestCase):
    def test_position_cap_allows_exactly_and_refuses_above(self):
        self.assertTrue(G.check_order(buy(notional=CAP), state()).allowed)
        v = G.check_order(buy(notional=CAP + 0.01), state())
        self.assertFalse(v.allowed)
        self.assertIn("R_POSITION_CAP", v.codes)

    def test_min_notional_allows_exactly_and_refuses_below(self):
        self.assertTrue(G.check_order(buy(notional=5.0), state()).allowed)
        v = G.check_order(buy(notional=4.99), state())
        self.assertFalse(v.allowed)
        self.assertIn("R_MIN_NOTIONAL", v.codes)

    def test_cash_in_book_cannot_be_exceeded(self):
        st = state(cash={"s1": 3.0, "s2": 10.0, "s3": 10.0}, equities={"s1": 3.0, "s2": 10.0, "s3": 10.0})
        v = G.check_order(buy(notional=4.0), st)
        self.assertFalse(v.allowed)
        self.assertIn("R_CASH", v.codes)
        self.assertIn("R_MIN_NOTIONAL", v.codes)

    def test_exposure_cap_refuses_the_third_position(self):
        two = [pos("s1"), pos("s2")]
        st = state(positions=two, cash={"s1": 0.0, "s2": 0.0, "s3": 10.0},
                   equities={"s1": 10.0, "s2": 10.0, "s3": 10.0})
        v = G.check_order(buy(strategy="s3", notional=10.0), st, limits=R)
        self.assertFalse(v.allowed)
        self.assertIn("R_EXPOSURE", v.codes)
        self.assertIn("R_OPEN_COUNT", v.codes)

    def test_two_positions_are_allowed(self):
        st = state(positions=[pos("s1")], cash={"s1": 0.0, "s2": 10.0, "s3": 10.0},
                   equities={"s1": 10.0, "s2": 10.0, "s3": 10.0})
        self.assertTrue(G.check_order(buy(strategy="s2", notional=10.0), st, limits=R).allowed)

    def test_duplicate_entry_refused(self):
        st = state(positions=[pos("s1")], cash={"s1": 0.0, "s2": 10.0, "s3": 10.0},
                   equities={"s1": 10.0, "s2": 10.0, "s3": 10.0})
        v = G.check_order(buy(strategy="s1"), st)
        self.assertFalse(v.allowed)
        self.assertIn("R_DUPLICATE", v.codes)


class TestHalts(unittest.TestCase):
    def test_daily_loss_stops_entries_at_the_limit(self):
        stop = G.LIMITS["max_daily_loss_usdt"]
        self.assertTrue(G.check_order(buy(), state(equity=30.0 - stop + 0.01, day_start=30.0)).allowed)
        v = G.check_order(buy(), state(equity=30.0 - stop, day_start=30.0))
        self.assertFalse(v.allowed)
        self.assertIn("R_DAILY_LOSS", v.codes)

    def test_strategy_drawdown_halts_entries_at_the_limit(self):
        peak = BOOK
        self.assertTrue(G.check_order(buy(), state(peaks={"s1": peak, "s2": peak, "s3": peak},
                                                  equities={"s1": peak * 0.801, "s2": peak, "s3": peak})).allowed)
        v = G.check_order(buy(), state(peaks={"s1": peak, "s2": peak, "s3": peak},
                                       equities={"s1": peak * 0.80, "s2": peak, "s3": peak}))
        self.assertFalse(v.allowed)
        self.assertIn("R_STRATEGY_DRAWDOWN", v.codes)

    def test_other_strategies_keep_trading_when_one_is_halted(self):
        st = state(peaks={"s1": BOOK, "s2": BOOK, "s3": BOOK},
                   equities={"s1": BOOK * 0.7, "s2": BOOK, "s3": BOOK},
                   cash={"s1": BOOK * 0.7, "s2": BOOK, "s3": BOOK})
        self.assertFalse(G.check_order(buy(strategy="s1"), st).allowed)
        self.assertTrue(G.check_order(buy(strategy="s2"), st).allowed)

    def test_exits_are_never_blocked_by_a_halt(self):
        held = pos("s1")
        st = state(positions=[held], cash={"s1": 0.0, "s2": BOOK, "s3": BOOK},
                   equities={"s1": BOOK * 0.7, "s2": BOOK, "s3": BOOK},
                   peaks={"s1": BOOK, "s2": BOOK, "s3": BOOK},
                   equity=30.0 - G.LIMITS["max_daily_loss_usdt"] - 1.0, day_start=30.0)
        v = G.check_order(buy(notional=10.0, kind="exit"), st)
        self.assertTrue(v.allowed, v.why())


class TestRecording(unittest.TestCase):
    def test_every_broken_limit_is_recorded(self):
        st = state(positions=[pos("s1"), pos("s2")], cash={"s1": 0.0, "s2": 0.0, "s3": 1.0},
                   equities={"s1": 10.0, "s2": 10.0, "s3": 1.0}, equity=21.0, day_start=30.0)
        v = G.check_order(buy(strategy="s3", notional=3.0), st, limits=R)
        self.assertFalse(v.allowed)
        for code in ("R_EXPOSURE", "R_OPEN_COUNT", "R_DAILY_LOSS", "R_MIN_NOTIONAL", "R_CASH"):
            self.assertIn(code, v.codes)

    def test_verdict_is_stable_and_ordered(self):
        st = state(positions=[pos("s1"), pos("s2")], cash={"s1": 0.0, "s2": 0.0, "s3": 1.0},
                   equities={"s1": 10.0, "s2": 10.0, "s3": 1.0}, equity=21.0, day_start=30.0)
        first = G.check_order(buy(strategy="s3", notional=3.0), st, limits=R)
        for _ in range(50):
            again = G.check_order(buy(strategy="s3", notional=3.0), st, limits=R)
            self.assertEqual(first, again)
        self.assertEqual(list(first.codes), sorted(first.codes))

    def test_reason_is_human_readable(self):
        v = G.check_order(buy(notional=50.0), state())
        self.assertIn("above the %.2f position cap" % CAP, v.why())


class TestDeterminismSource(unittest.TestCase):
    def test_gate_imports_nothing_that_can_vary(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "risk_gate.py")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for forbidden in ("import random", "import time", "import datetime", "import urllib",
                          "import socket", "import os", "import subprocess"):
            self.assertNotIn(forbidden, text, forbidden)

    def test_every_limit_has_a_source(self):
        for key in G.LIMITS:
            self.assertIn(key, G.LIMIT_SOURCE, key)
            self.assertGreater(G.LIMITS[key], 0, key)

    def test_arbitrary_numbers_are_named(self):
        arbitrary = [k for k, v in G.LIMIT_SOURCE.items() if v[0] == "ARBITRARY"]
        self.assertIn("slippage_per_side", arbitrary)


if __name__ == "__main__":
    unittest.main()
