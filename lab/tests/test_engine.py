"""Engine tests: replay, fees, stops, no look-ahead, and the gate actually sitting in the path.

The strategies here are scripted test doubles. They exist to drive the engine, not to trade.
"""

import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import engine as E  # noqa: E402
import risk_gate as G  # noqa: E402

MS = 300_000
START = 1_800_000_000_000


def series(closes, spread=0.002):
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        h = max(o, c) * (1 + spread)
        l = min(o, c) * (1 - spread)
        out.append((START + i * MS, o, h, l, c, 1.0))
    return out


class Scripted:
    """A test double that follows a fixed plan: index -> Decision."""

    note = "scripted test double"

    def __init__(self, sid, plan, warmup=0):
        self.id = sid
        self.plan = plan
        self.warmup = warmup

    def decide(self, bars, in_position):
        i = len(bars) - 1
        if i in self.plan:
            return self.plan[i]
        return E.Decision("hold", "scripted_hold")


def enter(stop=0.02, hold=0):
    return E.Decision("enter", "scripted_entry", stop_pct=stop, max_hold_bars=hold)


def exit_():
    return E.Decision("exit", "scripted_exit")


def run(strategies, closes, limits=None, shadow=True):
    eng = E.Engine(strategies, limits=limits, shadow=shadow)
    log = io.StringIO()
    doc = eng.run(series(closes), full_log=log)
    return doc, log.getvalue()


FLAT = [3600.0] * 40


class TestReplay(unittest.TestCase):
    def test_same_input_gives_byte_identical_output(self):
        plan = {10: enter(0.02, 8), 25: exit_()}
        a, la = run([Scripted("s1", plan)], FLAT)
        b, lb = run([Scripted("s1", plan)], FLAT)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(la, lb)

    def test_replay_holds_with_three_strategies_and_refusals(self):
        plan = {10: enter(0.02, 0)}
        three = [Scripted("s1", plan), Scripted("s2", plan), Scripted("s3", plan)]
        a, la = run(three, FLAT)
        b, lb = run(three, FLAT)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(la, lb)
        self.assertGreater(a["refusals"]["total"], 0)


class TestCosts(unittest.TestCase):
    def test_fees_are_charged_on_both_sides(self):
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0), 20: exit_()})], FLAT)
        t = doc["trades"][0]
        notional = t["notional"]
        expected_fees = notional * 0.001 + t["exit_price"] * t["qty"] * 0.001
        self.assertAlmostEqual(t["entry_fee"] + t["exit_fee"], expected_fees, places=6)
        self.assertAlmostEqual(t["entry_fee"], notional * 0.001, places=6)
        # Flat market: the only loss is two fees and two slippage legs.
        expected_net = -notional * (0.001 * 2 + 0.0005 * 2)
        self.assertAlmostEqual(t["net"], expected_net, delta=notional * 0.0002)
        self.assertLess(t["net"], 0)
        self.assertAlmostEqual(doc["strategies"]["s1"]["fees_paid"], t["entry_fee"] + t["exit_fee"], places=6)

    def test_slippage_moves_the_fill_against_us(self):
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0), 20: exit_()})], FLAT)
        t = doc["trades"][0]
        self.assertGreater(t["entry_price"], 3600.0)
        self.assertLess(t["exit_price"], 3600.0)


class TestFillsAndStops(unittest.TestCase):
    def test_no_look_ahead_entry_fills_at_next_open(self):
        # A jump on candle 11 is the signal's candle; the fill must be candle 11's open, the
        # price before the jump, not the price the signal was read from.
        closes = FLAT[:11] + [3700.0] + FLAT[11:]
        doc, _ = run([Scripted("s1", {10: enter(0.05, 0), 20: exit_()})], closes)
        t = doc["trades"][0]
        self.assertEqual(t["entry_ts"], E.iso(START + 11 * MS))
        self.assertAlmostEqual(t["entry_price"], 3600.0 * 1.0005, places=6)

    def test_stop_is_enforced_by_the_engine(self):
        closes = FLAT[:11] + [3600.0, 3520.0] + [3520.0] * 28
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0)})], closes)
        t = doc["trades"][0]
        self.assertEqual(t["exit_kind"], "stop")
        self.assertEqual(t["exit_reason"], "stop")
        self.assertAlmostEqual(t["exit_price"], t["entry_price"] * 0.98 * 0.9995, places=4)
        self.assertLess(t["net_pct"], -1.9)

    def test_gap_below_the_stop_fills_at_the_open(self):
        rows = [(3600.0, 3608.0, 3592.0, 3600.0)] * 12 + [(3400.0, 3405.0, 3390.0, 3400.0)] * 28
        candles = [(START + i * MS,) + row + (1.0,) for i, row in enumerate(rows)]
        doc = E.Engine([Scripted("s1", {10: enter(0.02, 0)})]).run(candles)
        t = doc["trades"][0]
        self.assertEqual(t["exit_reason"], "stop_gap")
        self.assertAlmostEqual(t["exit_price"], 3400.0 * 0.9995, places=4)

    def test_time_stop_closes_after_the_allowed_bars(self):
        doc, _ = run([Scripted("s1", {10: enter(0.5, 5)})], FLAT)
        t = doc["trades"][0]
        self.assertEqual(t["exit_kind"], "time")
        self.assertEqual(t["bars_held"], 5)

    def test_position_size_respects_the_cap_and_the_fee(self):
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0), 20: exit_()})], FLAT)
        t = doc["trades"][0]
        self.assertLessEqual(t["notional"], 10.0)
        self.assertGreaterEqual(t["notional"], 5.0)


class TestGateInPath(unittest.TestCase):
    # The shared-gate tests belong to the three-book comparison configuration; the running book
    # is one strategy at a time, where the exposure cap can never be reached.
    LIMITS = G.LIMITS_RESEARCH
    def test_third_strategy_is_refused_by_the_shared_gate(self):
        plan = {10: enter(0.02, 0)}
        three = [Scripted("s1", plan), Scripted("s2", plan), Scripted("s3", plan)]
        doc, _ = run(three, FLAT, limits=self.LIMITS)
        refused = [e for e in doc["events"] if e["kind"] == "refusal"]
        self.assertTrue(refused)
        codes = {c for e in refused for c in e["codes"]}
        self.assertIn("R_EXPOSURE", codes)
        self.assertIn("R_OPEN_COUNT", codes)

    def test_refusal_keeps_the_order_and_the_state(self):
        plan = {10: enter(0.02, 0)}
        three = [Scripted("s1", plan), Scripted("s2", plan), Scripted("s3", plan)]
        doc, _ = run(three, FLAT, limits=self.LIMITS)
        ev = [e for e in doc["events"] if e["kind"] == "refusal"][0]
        self.assertIn("order", ev)
        self.assertIn("state", ev)
        self.assertGreater(ev["order"]["notional"], 0)
        self.assertEqual(len(ev["state"]["open_positions"]), 2)
        self.assertTrue(ev["why"])
        self.assertEqual(sorted(ev["codes"]), list(ev["codes"]))

    def test_refusals_are_counted_per_strategy_and_per_rule(self):
        plan = {10: enter(0.02, 0)}
        three = [Scripted("s1", plan), Scripted("s2", plan), Scripted("s3", plan)]
        doc, _ = run(three, FLAT, limits=self.LIMITS)
        self.assertGreater(doc["refusals"]["by_code"].get("R_EXPOSURE", 0), 0)
        self.assertGreater(doc["strategies"]["s3"]["refusals"], 0)
        self.assertEqual(doc["strategies"]["s3"]["trades"], 0)

    def test_hold_decisions_are_counted_with_their_reason(self):
        doc, _ = run([Scripted("s1", {10: enter(0.02, 5)})], FLAT)
        reasons = doc["strategies"]["s1"]["decisions_by_reason"]
        self.assertGreater(reasons.get("scripted_hold", 0), 0)

    def test_full_log_records_every_candle_for_every_strategy(self):
        closes = FLAT
        _, log = run([Scripted("s1", {}), Scripted("s2", {}), Scripted("s3", {})], closes)
        lines = [l for l in log.strip().split("\n") if l]
        self.assertEqual(len(lines), (len(closes) - 1) * 3)


class TestAccounting(unittest.TestCase):
    def test_equity_change_equals_the_sum_of_closed_trades(self):
        closes = FLAT[:11] + [3650.0] * 20 + [3600.0] * 9
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0), 25: exit_()})], closes)
        net = sum(t["net"] for t in doc["trades"])
        self.assertAlmostEqual(doc["account"]["end_equity"] - doc["account"]["start_equity"], net, places=6)
        self.assertEqual(doc["account"]["open_at_end"], 0)

    def test_do_nothing_baseline_is_flat(self):
        doc, _ = run([Scripted("s1", {})], FLAT)
        self.assertEqual(doc["account"]["trades"], 0)
        self.assertEqual(doc["account"]["end_equity"], doc["account"]["start_equity"])
        self.assertEqual(doc["account"]["do_nothing"]["net"], 0.0)


if __name__ == "__main__":
    unittest.main()


class TestEngineLimitsReachTheGate(unittest.TestCase):
    """A limit the engine holds but the gate does not see is a limit that does not exist."""

    def test_engine_limits_are_what_the_gate_enforces(self):
        strict = dict(G.LIMITS)
        strict["min_notional_usdt"] = 50.0
        doc, _ = run([Scripted("s1", {10: enter(0.02, 0), 20: exit_()})], FLAT, limits=strict)
        self.assertEqual(doc["account"]["trades"], 0)
        self.assertIn("R_MIN_NOTIONAL", doc["refusals"]["by_code"])

    def test_removing_the_drawdown_halt_lets_a_losing_strategy_keep_trading(self):
        # The daily loss stop is disabled in both runs so this test isolates the drawdown rule.
        closes = [3600.0 - i * 20 for i in range(140)]
        plan = {i: enter(0.5, 6) for i in range(10, 139, 12)}
        base_limits = dict(G.LIMITS_RESEARCH, max_daily_loss_usdt=1000.0)
        base, _ = run([Scripted("s1", plan)], closes, limits=base_limits)
        relaxed = dict(base_limits, max_strategy_drawdown_pct=100.0)
        loose, _ = run([Scripted("s1", plan)], closes, limits=relaxed)
        self.assertGreater(loose["account"]["trades"], base["account"]["trades"])
        self.assertIn("R_STRATEGY_DRAWDOWN", base["refusals"]["by_code"])
        self.assertNotIn("R_STRATEGY_DRAWDOWN", loose["refusals"]["by_code"])


class TestShadow(unittest.TestCase):
    """After the halt the rule keeps scoring, and the book never notices."""

    LIMITS = dict(G.LIMITS_RESEARCH, max_daily_loss_usdt=1000.0)  # isolate the drawdown halt

    def losing(self, shadow):
        closes = [3600.0 - i * 36 for i in range(140)]  # about one percent per candle
        plan = {i: enter(0.5, 4) for i in range(10, 139, 8)}
        return run([Scripted("s1", plan)], closes, limits=self.LIMITS, shadow=shadow)[0]

    BOOK_FIELDS = ("trades", "wins", "losses", "win_rate_pct", "net", "net_pct_of_book",
                   "fees_paid", "avg_net_per_trade", "best_trade", "worst_trade",
                   "max_drawdown_pct", "exit_mix", "in_sample", "out_of_sample",
                   "end_equity", "halted", "halted_at", "baseline", "beats_hold", "note")

    def test_shadow_does_not_change_the_book(self):
        on, off = self.losing(True), self.losing(False)
        self.assertEqual(on["account"], off["account"])
        self.assertEqual(on["account"]["equity_digest"], off["account"]["equity_digest"])
        for field in self.BOOK_FIELDS:
            self.assertEqual(on["strategies"]["s1"][field], off["strategies"]["s1"][field], field)
        self.assertEqual(on["trades"], off["trades"])

    def test_shadow_starts_only_after_the_halt_and_records_its_reason(self):
        doc = self.losing(True)
        self.assertTrue(doc["strategies"]["s1"]["halted"])
        trades = doc["shadow"]["totals"]["trades"]
        self.assertGreater(trades, 0)
        for t in doc["shadow"]["totals"]["sample"]:
            self.assertTrue(t["shadow"])
            self.assertEqual(t["shadow_reason"], "strategy_halted")
            self.assertEqual(t["halted_on"], doc["strategies"]["s1"]["halted_at"])
            self.assertGreaterEqual(t["entry_ts"], doc["strategies"]["s1"]["halted_at"])

    def test_shadow_never_appears_in_the_real_trades(self):
        doc = self.losing(True)
        self.assertGreater(len(doc["trades"]), 0)
        for t in doc["trades"]:
            self.assertNotIn("shadow", t)
        self.assertEqual(doc["account"]["trades"], len(doc["trades"]))

    def test_shadow_disabled_records_nothing_and_still_halts(self):
        doc = self.losing(False)
        self.assertFalse(doc["shadow"]["enabled"])
        self.assertEqual(doc["shadow"]["totals"]["trades"], 0)
        self.assertTrue(doc["strategies"]["s1"]["halted"])

    def test_thousand_trade_gate_counts_both_and_says_which(self):
        doc = self.losing(True)
        gate = doc["thousand_trade_gate"]
        self.assertEqual(gate["counted"], gate["real"] + gate["shadow"])
        self.assertGreater(gate["shadow"], 0)
        self.assertIn("shadow", gate["note"])
        self.assertIn("not money", doc["shadow_label"].lower())
        self.assertIn("REAL", doc["book_label"])
