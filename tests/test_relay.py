import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from datetime import datetime, timedelta, timezone
import relay as R

UTC = timezone.utc

def dt(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=UTC)

def candles(start, prices, highs=None, lows=None):
    out = []
    for i, p in enumerate(prices):
        t = start + timedelta(minutes=i)
        out.append((t, p, (highs[i] if highs else p), (lows[i] if lows else p), p))
    return out

class Blocks(unittest.TestCase):
    def test_block_covering_now_is_four_hours_of_cairo_time(self):
        start, end = R.block_of(dt(2026, 12, 23, 13, 6))   # 15:06 Cairo
        self.assertEqual((R.hm(start), R.hm(end)), ("12:00", "16:00"))

    def test_completed_block_is_the_one_before_it(self):
        start, end = R.completed_block(dt(2026, 12, 23, 13, 6))
        self.assertEqual((R.hm(start), R.hm(end)), ("08:00", "12:00"))

    def test_first_block_of_the_day_completes_the_previous_day(self):
        start, end = R.completed_block(dt(2026, 12, 23, 0, 30))   # 02:30 Cairo
        self.assertEqual((R.hm(start), R.hm(end)), ("20:00", "00:00"))
        self.assertEqual(start.date().isoformat(), "2026-12-22")

    def test_block_boundaries_are_exact(self):
        start, _ = R.block_of(dt(2026, 12, 23, 10, 0))     # 12:00 Cairo exactly
        self.assertEqual(R.hm(start), "12:00")

    def test_the_block_without_a_send_has_no_report(self):
        # the routine sends are at 08:05, 12:05, 16:05, 20:05 and 00:05 Cairo, so the block that
        # runs 00:00 to 04:00 has no send and must not compose anything
        self.assertEqual(R.report_block(dt(2026, 12, 23, 3, 0))[0], None)    # 05:00 Cairo
        self.assertEqual(R.report_block(dt(2026, 12, 23, 5, 30))[0], None)   # 07:30 Cairo
        # just after midnight Cairo the block that ended at 00:00 is reported
        self.assertEqual(R.hm(R.report_block(dt(2026, 12, 22, 22, 5))[1]), "00:00")

    def test_the_five_sends_each_get_the_block_that_ends_at_them(self):
        want = {dt(2026, 12, 23, 6, 5): ("04:00", "08:00"),    # 08:05 Cairo
                dt(2026, 12, 23, 10, 5): ("08:00", "12:00"),   # 12:05 Cairo
                dt(2026, 12, 23, 14, 5): ("12:00", "16:00"),   # 16:05 Cairo
                dt(2026, 12, 23, 18, 5): ("16:00", "20:00"),   # 20:05 Cairo
                dt(2026, 12, 23, 22, 5): ("20:00", "00:00")}   # 00:05 Cairo
        for now, (hs, he) in want.items():
            start, end = R.report_block(now)
            self.assertEqual((R.hm(start), R.hm(end)), (hs, he), "wrong block at %s UTC" % now.isoformat())


    def test_a_stale_block_is_not_reported(self):
        # a report composed long after the block ended would be sent as if it were news
        self.assertEqual(R.report_block(dt(2026, 12, 23, 6, 30))[0], None)    # 08:30 Cairo, block ended 08:00
        self.assertIsNotNone(R.report_block(dt(2026, 12, 23, 6, 8))[0])       # 08:08 Cairo, inside the grace


    def test_a_skipped_block_says_why(self):
        # no send for this block: stated, not silent
        no_send = R.skip_record(dt(2026, 12, 23, 3, 0))       # 05:00 Cairo, block 00:00-04:00
        self.assertIsNotNone(no_send)
        self.assertIn("ليس لها إرسال مجدول", no_send["reason_ar"])
        # late passes: the block ended past the grace
        late = R.skip_record(dt(2026, 12, 23, 6, 30))         # 08:30 Cairo, block ended 08:00
        self.assertIn("بعد مهلة", late["reason_ar"])
        self.assertEqual(late["minutes_late"], 30)
        # a due block is not a skip
        self.assertIsNone(R.skip_record(dt(2026, 12, 23, 6, 5)))


class Report(unittest.TestCase):
    def setUp(self):
        self.levels = R.nearest_levels
        R.nearest_levels = lambda price, path=None: (
            {"mid": 3610.0, "strength": 5}, {"mid": 3560.0, "strength": 6})

    def tearDown(self):
        R.nearest_levels = self.levels

    def test_report_carries_the_numbers_and_no_placeholders(self):
        now = dt(2026, 12, 23, 10, 5)          # 12:05 Cairo, just after the 08:00-12:00 block ended
        start, end = R.completed_block(now)
        prices = [3580.0] * 240
        prices[60] = 3595.0
        prices[120] = 3570.0
        block = candles(start, prices, highs=[p + 1 for p in prices], lows=[p - 1 for p in prices])
        lines, numbers = R.report_text(now, block, block, {"close": 3570.0, "at": "08:00"})
        text = "\n".join(lines)
        self.assertIn("3595.00", text)            # the period high
        self.assertIn("3569.00", text)            # the period low
        self.assertIn("التغير عن التقرير السابق", text)
        self.assertIn("مقاومة 3610.00", text)
        self.assertIn("دعم 3560.00", text)
        for bad in ("{", "}", "[", "]", "TODO", "—"):
            self.assertNotIn(bad, text, "a text that is sent verbatim must not carry a placeholder")
        self.assertEqual(numbers["close"], 3580.0)

    def test_no_previous_report_is_said_in_words(self):
        now = dt(2026, 12, 23, 10, 5)
        start, _ = R.completed_block(now)
        block = candles(start, [3580.0] * 240)
        lines, _ = R.report_text(now, block, block, None)
        self.assertIn("لا يوجد تقرير سابق مسجل", "\n".join(lines))

    def test_empty_block_composes_nothing(self):
        self.assertEqual(R.report_text(dt(2026, 12, 23, 10, 5), [], [], None), (None, None))

class Alerts(unittest.TestCase):
    def test_alert_text_is_complete_and_uses_the_applied_threshold(self):
        m = {"direction": "up", "pct": 0.852, "at": dt(2026, 12, 22, 14, 46), "price": 3604.5,
             "reference": 3574.05, "reference_at": dt(2026, 12, 22, 13, 40), "need": 0.5}
        text = R.alert_text(m)
        self.assertIn("تنبيه سعر XAUT", text)
        self.assertIn("صعود 0.85%", text)
        self.assertIn("3604.50", text)
        self.assertIn("الحد المطبق: 0.50%", text)
        for bad in ("{", "}", "[", "]", "—"):
            self.assertNotIn(bad, text)

    def test_a_crossing_is_found_by_the_feeder_rule(self):
        start = dt(2026, 12, 23, 8, 0)
        prices = [1000.0] * 70 + [1000.0 * 1.006] + [1000.0 * 1.006] * 5
        found = R.crossings(candles(start, prices))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["direction"], "up")
        self.assertAlmostEqual(found[0]["need"], R.C.PRICE_PCT)

    def test_a_quiet_window_has_no_crossing(self):
        start = dt(2026, 12, 23, 8, 0)
        self.assertEqual(R.crossings(candles(start, [1000.0] * 80)), [])

if __name__ == "__main__":
    unittest.main()


class CautionFlagText(unittest.TestCase):
    """The flag text is the specification's wording with the measured numbers filled in."""

    REC = {"release": "2026-04-03T12:30:00Z", "kind": "NFP", "r0_bps": -13.1, "adverse": 0.41,
           "fired": True, "evaluated_at": "2026-04-03T12:46:00Z"}

    def test_the_caution_and_its_disclaimer_are_in_the_headline(self):
        text = R.flag_text(self.REC)
        first = text.split("\n")[0]
        self.assertIn("احتمال ارتداد", first)
        self.assertIn("مش توصية", first)
        self.assertIn("مش إشارة دخول أو خروج", first)
        # the body no longer carries a separate disclaimer line
        self.assertEqual(text.strip().split("\n")[-1][:2], "وN")

    def test_the_wick_keeps_one_decimal(self):
        self.assertIn("41.0%", R.flag_text(self.REC))

    def test_the_numbers_and_the_prior_are_the_measured_ones(self):
        text = R.flag_text(self.REC)
        self.assertIn("هبوط 13.1 نقطة أساس", text)
        self.assertIn("42% بس بتفضل (عينة 33)", text)

    def test_a_kind_without_a_name_produces_nothing(self):
        self.assertIsNone(R.flag_text(dict(self.REC, kind="GDP")))

    def test_a_silent_check_produces_nothing(self):
        self.assertEqual(R.flags_from_checks({"a": dict(self.REC, fired=False)}), [])

    def test_one_flag_per_release_minute_newest_first(self):
        older = dict(self.REC, release="2026-04-02T12:30:00Z", evaluated_at="2026-04-02T12:46:00Z")
        flags = R.flags_from_checks({"a": self.REC, "b": older})
        self.assertEqual([f["id"] for f in flags],
                         ["flag.2026-04-03T12:30:00Z", "flag.2026-04-02T12:30:00Z"])


class NoChurn(unittest.TestCase):
    """A pass that composes the same words must not rewrite the file just to move generated_at."""

    DOC = {"schema_version": 1, "generated_at": "2026-12-23T15:00:00Z", "symbol": "XAUTUSDT",
           "contract": "c", "report": None, "alerts": [], "flags": [],
           "skips": [{"block": {"start": "2026-12-23T06:00:00Z", "end": "2026-12-23T10:00:00Z"},
                      "period": "p", "minutes_late": 214, "reason_ar": "r"}]}

    def test_a_second_identical_pass_is_not_a_change(self):
        later = dict(self.DOC, generated_at="2026-12-23T15:05:00Z")
        self.assertFalse(R.changed(self.DOC, later))

    def test_a_new_flag_is_a_change(self):
        later = dict(self.DOC, flags=[{"id": "flag.2026-12-23T13:30:00Z", "ts": "2026-12-23T13:46:00Z", "text": "t"}])
        self.assertTrue(R.changed(self.DOC, later))

    def test_a_new_skip_is_a_change(self):
        later = dict(self.DOC, skips=self.DOC["skips"] + [dict(self.DOC["skips"][0],
                       block={"start": "2026-12-23T10:00:00Z", "end": "2026-12-23T14:00:00Z"})])
        self.assertTrue(R.changed(self.DOC, later))

    def test_an_empty_file_is_always_a_change(self):
        self.assertTrue(R.changed({}, self.DOC))


class PreviousReport(unittest.TestCase):
    """A block recomposed in a later pass must not be compared with itself."""

    def test_a_recomposed_block_is_not_compared_with_itself(self):
        start = dt(2026, 12, 23, 14)
        old = {"report": {"id": "report.2026-12-23T14:00:00Z", "numbers": {"close": 3595.17, "at": "20:00"}}}
        self.assertIsNone(R.previous_numbers(old, start))

    def test_a_recomposition_keeps_the_comparison_recorded_for_the_block(self):
        start = dt(2026, 12, 23, 14)
        carried = {"close": 3580.0, "at": "16:00"}
        old = {"report": {"id": "report.2026-12-23T14:00:00Z", "previous": carried,
                          "numbers": {"close": 3595.17, "at": "20:00"}}}
        self.assertEqual(R.previous_numbers(old, start), carried)

    def test_a_report_of_a_different_block_is_a_previous_report(self):
        start = dt(2026, 12, 23, 18)
        nums = {"close": 3595.17, "at": "20:00"}
        old = {"report": {"id": "report.2026-12-23T14:00:00Z", "numbers": nums}}
        self.assertEqual(R.previous_numbers(old, start), nums)

    def test_no_report_at_all_gives_no_previous_report(self):
        self.assertIsNone(R.previous_numbers({}, dt(2026, 12, 23, 14)))
        self.assertIsNone(R.previous_numbers({"report": None}, dt(2026, 12, 23, 14)))


class TestCrossingLine(unittest.TestCase):
    """The crossing line is built from committed price_move items, and it names its anchor."""

    def _move(self, ts, crossed, ref, cid=None):
        return {"kind": "price_move", "id": cid or "price_move.%s" % ts, "ts": ts,
                "numbers": {"reference": ref, "crossed_price": crossed, "crossed_at": ts}}

    def test_the_anchor_is_the_price_the_previous_move_crossed_at(self):
        items = [self._move("2026-12-23T13:46:00Z", 3568.61, 3600.0),
                 self._move("2026-12-23T17:45:00Z", 3597.66, 3568.61)]
        line = R.crossing_line(items)
        self.assertEqual(line["anchor"]["price"], 3568.61)
        self.assertEqual(line["anchor"]["from"], "price_move")
        self.assertEqual(line["anchor"]["ts"], "2026-12-23T13:46:00Z")
        self.assertIn("3568.61", line["text"])
        self.assertIn("حركة واحدة", line["text"])

    def test_the_first_move_says_the_anchor_is_the_sixty_minute_close(self):
        line = R.crossing_line([self._move("2026-12-23T13:46:00Z", 3568.61, 3600.0)])
        self.assertEqual(line["anchor"]["from"], "ref_60m")
        self.assertIsNone(line["anchor"]["ts"])
        self.assertIn("إغلاق 60 دقيقة", line["text"])

    def test_the_percentage_comes_from_the_committed_numbers(self):
        line = R.crossing_line([self._move("2026-12-23T13:46:00Z", 3597.66, 3568.61)])
        self.assertAlmostEqual(line["pct"], 0.81, places=2)
        self.assertEqual(line["direction"], "up")

    def test_no_price_move_means_no_line(self):
        self.assertIsNone(R.crossing_line([]))
        self.assertIsNone(R.crossing_line([{"kind": "official_news", "ts": "2026-12-23T13:32:27Z"}]))

    def test_a_move_without_numbers_produces_no_line(self):
        self.assertIsNone(R.crossing_line([{"kind": "price_move", "ts": "2026-12-23T13:46:00Z"}]))


class TestAlertLog(unittest.TestCase):
    """The alert log keeps what was already shown; the page reads the log, not a rolling window."""

    def test_a_new_alert_is_appended_once(self):
        log = R.merge_log([], [{"id": "alert.a", "ts": "2026-12-23T13:46:00Z", "text": "x"}])
        self.assertEqual([a["id"] for a in log], ["alert.a"])
        again = R.merge_log(log, [{"id": "alert.a", "ts": "2026-12-23T13:46:00Z", "text": "x"}])
        self.assertEqual(len(again), 1)

    def test_the_log_is_oldest_first_and_bounded(self):
        rows = [{"id": "alert.%d" % i, "ts": "2026-12-23T13:%02d:00Z" % i, "text": "x"} for i in range(5)]
        log = R.merge_log([], rows, keep=3)
        self.assertEqual([a["id"] for a in log], ["alert.2", "alert.3", "alert.4"])
