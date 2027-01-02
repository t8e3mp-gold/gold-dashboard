"""Tests for modules/rec-log (docs/REC_LOG_CONTRACT.md). No network: candles are stubbed."""
import importlib.util, json, os, sys, unittest, copy
from datetime import datetime, timezone, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import validate as V

sp = importlib.util.spec_from_file_location("reclog_run", os.path.join(ROOT, "modules", "rec-log", "run.py"))
R = importlib.util.module_from_spec(sp); sp.loader.exec_module(R)

T0 = "2026-12-05T03:40:58Z"
NOW = datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc)          # 26h after the decision: horizon 24h is over


def rec(**over):
    r = {"id": "reclog.xautusdt.20261205t034058z", "title_ar": "قرار XAUT", "unit": "rec-decision",
         "value": {"symbol": "XAUT/USDT", "pair_id": "xautusdt", "ts_decision": T0, "exposure_pct": 0,
                   "direction": "flat", "reason_ar": "مفيش إشارة شراء، فالقرار انتظار.", "invalidation": None, "size": None,
                   "equity_usdt": 5000.0, "price_at_decision": {"price": 3760.56, "venue": "binance", "ts": T0},
                   "horizon_h": 24, "fees": {"fee_pct_roundtrip": 0.2, "source": "measured demo tier 0.1% + 0.1%"},
                   "mode": "demo", "leverage": 1,
                   "inputs": {"levels_ts": T0, "news_ts": None, "backtest_ts": "2026-12-04T21:33:34Z"},
                   "rules_version": "v2.1-no-time-exit-2026-12-04", "outcome": None, "equity_as_of": "2026-12-04T04:41:00Z"},
         "source": {"name": "recommendation, levels and news modules", "url": "https://data-api.binance.vision/api/v3/klines"},
         "fetched_at": T0, "label": "simulated", "max_age_hours": R.KEEP, "checked_against": None, "track": "demo_testnet"}
    for k, v in over.items():
        if k in r["value"]:
            r["value"][k] = v
        else:
            r[k] = v
    return r


def long_rec(exp=20, inv_price=3600.0, basis="close_1h_below"):
    r = rec(exposure_pct=exp, direction="long", invalidation={"price": inv_price, "basis": basis, "note_ar": "إغلاق ساعة تحت المستوى."},
            size={"usdt": 1000.0, "units": 1000.0 / 3760.56}, reason_ar="إشارة شراء عند الدعم مع تأكيد الإغلاق.")
    return r


def candles_for(prices, step_ms=3600_000, start_ms=None):
    """prices: list of (o,h,l,c). Returns candles starting at the decision time."""
    t0 = start_ms if start_ms is not None else int(datetime.fromisoformat(T0.replace("Z", "+00:00")).timestamp() * 1000)
    return [{"t": t0 + i * step_ms, "o": o, "h": h, "l": l, "c": c} for i, (o, h, l, c) in enumerate(prices)]


def stub(cands, interval_seen=None):
    def f(venue, pair_id, interval, start_ms, end_ms):
        if interval_seen is not None:
            interval_seen.append(interval)
        return list(cands)
    return f


class T(unittest.TestCase):
    def setUp(self):
        self._orig = R.candles

    def tearDown(self):
        R.candles = self._orig

    def test_inbox_record_passes_and_id_is_lowercased(self):
        raw = {"id": "reclog.xautusdt.20261205T034058Z"}
        r = rec(**raw)
        out = R.check_record(r)
        self.assertEqual(out["id"], "reclog.xautusdt.20261205t034058z")

    def test_flat_record_scores_flat_with_zero_pnl(self):
        R.candles = stub(candles_for([(3760, 3800, 3700, 3750)] * 24))
        s = R.score(rec(), NOW, {})
        self.assertEqual(s["status"], "flat")
        self.assertEqual(s["pnl_pct"], 0.0)
        self.assertEqual(s["scored_by"], "pipeline")

    def test_overlapping_score_windows_share_one_range_fetch(self):
        a = long_rec()
        b = copy.deepcopy(a)
        b["id"] = "reclog.xautusdt.20261205t044058z"
        b["value"]["ts_decision"] = "2026-12-05T04:40:58Z"
        b["fetched_at"] = b["value"]["ts_decision"]
        calls = []
        base = int(R.parse(T0).timestamp() * 1000)

        def fetched(venue, pair_id, interval, start_ms, end_ms):
            calls.append((venue, pair_id, interval, start_ms, end_ms))
            return candles_for([(3760, 3800, 3700, 3750)] * 26, start_ms=base)

        R.candles = fetched
        cache = {}
        R.prepare_score_candle_cache([a, b], cache)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2], "1h")
        self.assertEqual(calls[0][3], base)
        self.assertEqual(calls[0][4], base + 26 * 3600_000)
        self.assertEqual(R.score(a, NOW, cache)["status"], "expired")
        self.assertEqual(R.score(b, NOW, cache)["status"], "expired")
        self.assertEqual(len(calls), 1)

    def test_score_range_chunks_long_history(self):
        calls = []

        def fetched(venue, pair_id, interval, start_ms, end_ms):
            calls.append((start_ms, end_ms))
            return [{"t": start_ms, "o": 1, "h": 1, "l": 1, "c": 1}]

        R.candles = fetched
        end = (R.CANDLE_BATCH_MAX + 1) * R.STEP["1h"]
        out = R.candles_range("binance", "xautusdt", "1h", 0, end)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], (0, R.CANDLE_BATCH_MAX * R.STEP["1h"]))
        self.assertEqual(calls[1], (R.CANDLE_BATCH_MAX * R.STEP["1h"], end))
        self.assertEqual([c["t"] for c in out], [0, R.CANDLE_BATCH_MAX * R.STEP["1h"]])

    def test_touch_basis_exits_at_the_invalidation_price(self):
        R.candles = stub(candles_for([(3760, 3770, 3650, 3700)] + [(3700, 3710, 3690, 3700)] * 23))
        s = R.score(long_rec(inv_price=3680.0, basis="touch"), NOW, {})
        self.assertEqual(s["status"], "invalidated")
        want = round(100 * (3680.0 / 3760.56 - 1) - 0.2, 4)
        self.assertAlmostEqual(s["pnl_pct"], want, 4)

    def test_close_below_basis_uses_the_candle_close(self):
        R.candles = stub(candles_for([(3760, 3770, 3600, 3610)] + [(3610, 3620, 3600, 3615)] * 23))
        s = R.score(long_rec(inv_price=3680.0, basis="close_1h_below"), NOW, {})
        self.assertEqual(s["status"], "invalidated")
        self.assertAlmostEqual(s["pnl_pct"], round(100 * (3610 / 3760.56 - 1) - 0.2, 4), 4)

    def test_daily_basis_is_scored_on_daily_candles(self):
        seen = []
        R.candles = stub(candles_for([(3760, 3770, 3600, 3610)] * 2, step_ms=86400_000), interval_seen=seen)
        s = R.score(long_rec(inv_price=3680.0, basis="close_1d_below"), NOW, {})
        self.assertEqual(seen, ["1d"])
        self.assertEqual(s["status"], "invalidated")

    def test_expiry_uses_the_last_close_after_the_horizon(self):
        R.candles = stub(candles_for([(3760, 3800, 3740, 3790)] * 24))
        s = R.score(long_rec(inv_price=3500.0), NOW, {})
        self.assertEqual(s["status"], "expired")
        self.assertAlmostEqual(s["pnl_pct"], round(100 * (3790 / 3760.56 - 1) - 0.2, 4), 4)

    def test_no_candles_stays_open_then_unscored(self):
        R.candles = stub([])
        self.assertIsNone(R.score(long_rec(), NOW - timedelta(hours=10), {}))
        s = R.score(long_rec(), NOW, {})
        self.assertEqual(s["status"], "unscored")
        self.assertIn("note", s)

    def test_merge_is_append_only_and_dedupes(self):
        a = R.check_record(rec())
        b = R.check_record(rec(id="reclog.xautusdt.20261205t100000z", ts_decision="2026-12-05T10:00:00Z", fetched_at="2026-12-05T10:00:00Z"))
        out = R.merge([a], [b, copy.deepcopy(a)])
        self.assertEqual([r["id"] for r in out], [a["id"], b["id"]])

    def test_late_record_is_inserted_in_its_place(self):
        a = R.check_record(rec())
        late = R.check_record(rec(id="reclog.xautusdt.20261205t020000z", ts_decision="2026-12-05T02:00:00Z", fetched_at="2026-12-05T02:00:00Z"))
        out = R.merge([a], [late])
        self.assertEqual([r["value"]["ts_decision"] for r in out], ["2026-12-05T02:00:00Z", T0])

    def test_edited_record_is_rejected(self):
        a = R.check_record(rec())
        b = R.check_record(rec(reason_ar="سبب مختلف تماما للقرار."))
        with self.assertRaises(ValueError):
            R.merge([a], [b])

    def test_scored_outcome_is_never_replaced(self):
        a = R.check_record(rec())
        a["value"]["outcome"] = {"status": "flat", "ts": "2026-12-06T03:40:58Z", "price": 3750.0, "venue": "binance",
                                 "pnl_usdt": 0.0, "pnl_pct": 0.0, "max_adverse_pct": None, "max_favorable_pct": None,
                                 "scored_at": "2026-12-06T06:00:00Z", "scored_by": "pipeline"}
        out = R.merge([a], [rec()])
        self.assertEqual(out[0]["value"]["outcome"]["status"], "flat")

    def test_size_must_match_equity_and_exposure(self):
        r = long_rec(exp=20)
        r["value"]["size"]["usdt"] = 2000.0
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_exposure_may_carry_two_decimals(self):
        r = long_rec(exp=20)
        r["value"]["exposure_pct"] = 0.41
        r["value"]["size"]["usdt"] = round(r["value"]["equity_usdt"] * 0.41 / 100.0, 6)
        r["value"]["size"]["units"] = r["value"]["size"]["usdt"] / r["value"]["price_at_decision"]["price"]
        R.check_record(r)
        self.assertEqual(r["value"]["exposure_pct"], 0.41)

    def test_exposure_rejects_more_than_two_decimals(self):
        r = long_rec(exp=20)
        r["value"]["exposure_pct"] = 12.345
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_flat_decision_cannot_carry_a_size(self):
        r = rec()
        r["value"]["size"] = {"usdt": 10.0, "units": 0.0026}
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_reason_citing_a_number_the_record_lacks_is_rejected(self):
        with self.assertRaises(ValueError):
            R.check_record(rec(reason_ar="السبب رقم 987654 غير موجود في السجل."))

    def test_reason_citing_a_number_the_record_has_is_accepted(self):
        r = R.check_record(rec(reason_ar="السعر 3760.56 والهدف بعيد."))
        self.assertTrue(r["id"].startswith("reclog."))

    def test_reason_length_is_enforced(self):
        with self.assertRaises(ValueError):
            R.check_record(rec(reason_ar="ا" * 141))

    def test_private_keys_are_rejected(self):
        r = rec()
        r["account"] = "x"
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_unknown_basis_is_rejected(self):
        with self.assertRaises(ValueError):
            R.check_record(long_rec(basis="close_2h_below"))

    def test_unknown_venue_is_rejected(self):
        r = long_rec()
        r["value"]["price_at_decision"]["venue"] = "okx"
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_summary_counts_and_open_exposure(self):
        a = R.check_record(long_rec())
        b = R.check_record(rec(id="reclog.xautusdt.20261205t050000z", ts_decision="2026-12-05T05:00:00Z", fetched_at="2026-12-05T05:00:00Z"))
        log, sm = R.build([a, b], NOW)
        c = sm["records"][0]["value"]["counters"]
        self.assertEqual(c["decisions"], 2)
        self.assertEqual(c["open"], 2)
        self.assertEqual(c["open_exposure_pct"], 20)

    def test_outputs_pass_the_module_and_envelope_schemas(self):
        a = R.check_record(long_rec())
        log, sm = R.build([a], NOW)
        env = V.load(os.path.join(ROOT, "schemas", "envelope.schema.json"))
        for doc, name in ((log, "rec-log"), (sm, "rec-log-summary")):
            sch = V.load(os.path.join(ROOT, "modules", "rec-log", "schema", name + ".schema.json"))
            errs, stale = V.validate_output(doc, sch, env, NOW)
            self.assertEqual(errs, [], name)
        # The summary now carries the newest decision's own time, so at build time it is exactly as old
        # as that decision (26h here, past the 8h limit); inside the limit it must come back clean.
        self.assertEqual(sm["records"][0]["fetched_at"], a["value"]["ts_decision"])
        sch = V.load(os.path.join(ROOT, "modules", "rec-log", "schema", "rec-log-summary.schema.json"))
        self.assertEqual(V.validate_output(sm, sch, env, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)), ([], []))

    def test_empty_log_builds_a_valid_empty_summary(self):
        log, sm = R.build([], NOW)
        self.assertEqual(log["records"], [])
        self.assertEqual(sm["records"][0]["value"]["counters"]["decisions"], 0)


class TRule(unittest.TestCase):
    """Per-rule report: net return and drawdown against buy and hold, and the sample floor."""

    def setUp(self):
        self._candles = R.candles

    def tearDown(self):
        R.candles = self._candles

    def gen(self, venue, pair_id, interval, start_ms, end_ms):
        step = 3600_000 if interval == "1h" else 86400_000
        n = max(1, (end_ms - start_ms) // step)
        out, p = [], 100.0
        for i in range(n):
            p *= 1.01
            out.append({"t": start_ms + i * step, "o": p, "h": p * 1.002, "l": p * 0.998, "c": p})
        return out

    def build(self, n_pos, n_flat=0):
        recs = []
        base = datetime(2026, 11, 1, tzinfo=timezone.utc)
        for i in range(n_pos):
            t = (base + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            r = long_rec(exp=50, inv_price=1.0)
            r["id"] = "reclog.xautusdt.%02d" % i
            r["value"]["ts_decision"] = t
            r["value"]["price_at_decision"] = {"price": 100.0, "venue": "binance", "ts": t}
            recs.append(r)
        for i in range(n_flat):
            t = (base + timedelta(days=i, hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
            r = rec(); r["id"] = "reclog.flat.%02d" % i
            r["value"]["ts_decision"] = t
            recs.append(r)
        return recs

    def run_all(self, recs):
        R.candles = self.gen
        now = datetime(2026, 12, 6, tzinfo=timezone.utc)
        cache = {}
        for r in recs:
            sc = R.score(r, now, cache)
            if sc is not None:
                r["value"]["outcome"] = sc
        return R.summarize(recs, now, cache)

    def test_below_the_floor_shows_nothing(self):
        summ = self.run_all(self.build(3))
        g = summ["by_rule"][0]
        self.assertFalse(g["sufficient"])
        self.assertEqual(g["scored"], 3)
        self.assertEqual(g["min_sample"], 30)
        self.assertIsNone(g["net_return_pct"])
        self.assertIsNone(g["max_drawdown_pct"])
        self.assertIsNone(g["buy_hold"])
        self.assertIsNone(g["excess_return_pct"])
        self.assertIn("not enough data", g["note"])

    def test_rule_metrics_against_buy_and_hold(self):
        summ = self.run_all(self.build(30))
        self.assertEqual(len(summ["by_rule"]), 1)
        g = summ["by_rule"][0]
        self.assertTrue(g["sufficient"])
        self.assertEqual(g["scored"], 30)
        self.assertEqual(g["position_decisions"], 30)
        self.assertGreater(g["net_return_pct"], 0)
        self.assertEqual(g["max_drawdown_pct"], 0.0)
        self.assertIsNotNone(g["buy_hold"])
        self.assertGreater(g["buy_hold"]["return_pct"], 0)
        self.assertEqual(g["excess_return_pct"], round(g["net_return_pct"] - g["buy_hold"]["return_pct"], 4))
        self.assertEqual(g["dd_improvement_pct_points"], round(g["buy_hold"]["max_drawdown_pct"] - g["max_drawdown_pct"], 4))
        self.assertEqual(g["window"]["venue"], "binance")
        self.assertEqual(g["rules_version"], "v2.1-no-time-exit-2026-12-04")

    def test_waits_are_recorded_but_not_counted(self):
        summ = self.run_all(self.build(3, 5))
        g = summ["by_rule"][0]
        self.assertEqual(g["decisions"], 8)
        self.assertEqual(g["position_decisions"], 3)
        self.assertEqual(g["scored"], 3)
        self.assertEqual(summ["counters"]["decisions"], 8)
        self.assertEqual(summ["min_sample"], 30)

    def test_book_digest_and_candle_close_are_accepted(self):
        r = rec()
        r["value"]["inputs"]["candle_close_ts"] = "2026-12-05T02:59:59Z"
        r["value"]["book"] = {"ts": "2026-12-05T03:59:31Z", "venue": "binance",
                              "levels_looked_at": {"bids": [[3759.42, 5.262], [3759.4, 0.469]],
                                                   "asks": [[3759.43, 4.7195], [3759.58, 0.6661]]},
                              "depth_levels_hashed": 6652, "book_sha256": "aa1ed547" * 8}
        R.check_record(r)

    def test_book_digest_refuses_a_whole_book(self):
        r = rec()
        r["value"]["book"] = {"ts": "2026-12-05T03:59:31Z", "venue": "binance",
                              "levels_looked_at": {"bids": [[100.0, 1.0]] * 21, "asks": [[101.0, 1.0]]},
                              "depth_levels_hashed": 42, "book_sha256": "0" * 64}
        with self.assertRaises(ValueError):
            R.check_record(r)

    def test_book_digest_needs_a_real_hash(self):
        r = rec()
        r["value"]["book"] = {"ts": "2026-12-05T03:59:31Z", "venue": "binance",
                              "levels_looked_at": {"bids": [[100.0, 1.0]], "asks": [[101.0, 1.0]]},
                              "depth_levels_hashed": 42, "book_sha256": "nothex"}
        with self.assertRaises(ValueError):
            R.check_record(r)


class TTrackSplit(unittest.TestCase):
    def test_shadow_never_moves_a_live_number(self):
        live = rec(id="live-1", outcome={"status": None})
        shadow = rec(id="sh-1", track="shadow-b", outcome={"status": "scored", "pnl_pct": 9.9})
        shadow2 = rec(id="sh-2", track="shadow-b", outcome={"status": None})
        summ = R.summarize([live, shadow, shadow2], NOW)
        self.assertEqual(summ["counters"]["decisions"], 1)
        self.assertEqual(summ["counters"]["scored"], 0)
        self.assertEqual(summ["live_track"], "demo_testnet")
        self.assertEqual(len(summ["rows"]), 1)
        self.assertEqual(summ["rows"][0]["id"], "live-1")
        # the rule table sees exactly the one live record; the shadow record does not join it
        self.assertEqual(sum(g["decisions"] for g in summ["by_rule"]), 1)
        self.assertEqual(sum(g["scored"] for g in summ["by_rule"]), 0)
        sh = summ["shadow"][0]
        self.assertEqual([sh["track"], sh["decisions"], sh["scored"], sh["open"]], ["shadow-b", 2, 1, 1])
        self.assertEqual(sh["rules_versions"], ["v2.1-no-time-exit-2026-12-04"])
        self.assertIn("بلا رأس مال وبلا أوامر", summ["note_shadow_ar"])

    def test_unknown_track_is_excluded_and_named(self):
        live = rec(id="live-1", outcome={"status": None})
        odd = rec(id="x-1", track="shadow-z", outcome={"status": "scored", "pnl_pct": 3.0})
        summ = R.summarize([live, odd], NOW)
        self.assertEqual(summ["counters"]["decisions"], 1)
        self.assertEqual([b["track"] for b in summ["unknown_tracks"]], ["shadow-z"])
        self.assertEqual(summ["unknown_tracks"][0]["decisions"], 1)
        self.assertEqual(summ["shadow"], [])
        self.assertIn("منع بالافتراض", summ["note_unknown_ar"])


if __name__ == "__main__":
    unittest.main()
