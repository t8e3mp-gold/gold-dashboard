"""Tests for the gate arithmetic and the criterion wording."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import criterion  # noqa: E402
import stats  # noqa: E402


def trade(ts, net_pct):
    return {"entry_ts": ts, "net_pct": net_pct}


class TestStats(unittest.TestCase):
    def test_normal_cdf_is_half_at_zero(self):
        self.assertAlmostEqual(stats.normal_cdf(0.0), 0.5, places=9)

    def test_confidence_rises_with_the_sample(self):
        a = stats.confidence_positive(0.24, 3.09, 116)
        b = stats.confidence_positive(0.24, 3.09, 638)
        self.assertLess(a, b)
        self.assertGreater(a, 70.0)
        self.assertGreater(b, 95.0)

    def test_needed_trades_matches_the_formula(self):
        n = stats.needed_trades(0.24, 3.09, stats.Z95)
        self.assertAlmostEqual(n, (stats.Z95 * 3.09 / 0.24) ** 2, places=6)

    def test_a_negative_edge_needs_no_sample_size_it_can_never_meet(self):
        self.assertIsNone(stats.needed_trades(-0.1, 1.0))

    def test_episodes_cluster_by_thirty_day_gaps(self):
        same = [trade("2026-01-0%d T00:00:00Z".replace(" ", "") % d, 1.0) for d in (1, 2, 3)]
        self.assertEqual(stats.episodes(same), 1)
        split = same + [trade("2026-06-01T00:00:00Z", 1.0)]
        self.assertEqual(stats.episodes(split), 2)

    def test_summary_reports_the_numbers_the_record_quotes(self):
        trades = [trade("2026-01-01T00:00:00Z", 1.0), trade("2026-01-02T00:00:00Z", -1.0),
                  trade("2026-01-03T00:00:00Z", 3.0)]
        s = stats.summary(trades, 1.0)
        self.assertEqual(s["trades"], 3)
        self.assertAlmostEqual(s["mean_net_pct_per_trade"], 1.0, places=6)
        self.assertAlmostEqual(s["win_rate_pct"], 66.67, places=2)
        self.assertEqual(s["episodes"], 1)
        self.assertIsNotNone(s["confidence_now_pct"])


class TestCriterion(unittest.TestCase):
    def test_the_standing_criterion_is_the_approved_one(self):
        self.assertIn("95 percent confidence", criterion.STANDING)
        self.assertIn("beat holding the metal", criterion.STANDING)

    def test_the_retired_criterion_is_recorded_with_reasons(self):
        names = [r["criterion"] for r in criterion.RETIRED]
        self.assertIn("1,000 trades", names)
        self.assertIn("98 percent win rate", names)
        for r in criterion.RETIRED:
            self.assertTrue(r["reason"])

    def test_verdict_states_are_distinct(self):
        self.assertIn("meets", criterion.verdict(96.0, True))
        self.assertIn("may keep running", criterion.verdict(85.0, True))
        self.assertIn("fails the holding", criterion.verdict(85.0, False))
        self.assertIn("below the keep-going", criterion.verdict(40.0, True))

    def test_keep_going_line_is_eighty(self):
        self.assertEqual(criterion.KEEP_GOING["confidence_pct"], 80.0)


if __name__ == "__main__":
    unittest.main()
