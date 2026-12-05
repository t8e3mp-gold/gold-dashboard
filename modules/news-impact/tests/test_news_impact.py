import os, sys, unittest
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import run as R

WORKER = {
    "total_items": 1696,
    "last_run": {"at": "2026-12-05T07:15:12.765Z"},
    "reactions": {
        "total": 1000, "max_id": 10880,
        "bands": [{"band": "normal", "n": 500}, {"band": "notable", "n": 300},
                  {"band": "strong", "n": 100}, {"band": "extreme", "n": 80}, {"band": "no-baseline", "n": 20}],
        "baselines": {"xaut1m:gateio": {"src": "gateio", "days": 7, "closes": 10080, "partial": True,
                                        "per": {"60": {"n": 1253, "p50": 0.12, "p90": 0.53, "p99": 1.23},
                                                "240": {"n": 1230, "p50": 0.30, "p90": 1.17, "p99": 2.69}}}},
        "latest_5": [{"item_id": 167210, "anchor": "seen", "horizon": 60, "d_pct": 1.05, "band": "strong", "ratio": 8.3},
                     {"item_id": 167210, "anchor": "pub", "horizon": 240, "d_pct": 0.06, "band": "normal", "ratio": 0.2}],
        "due_backlog": 313, "fail_items": 1, "bf_missing": 0, "react_error": None,
    },
}

AGG = {
    "at": "2026-12-05T11:00:00.000Z", "max_id": 10880, "cached": False, "age_min": 0,
    "cells": [
        {"anchor": "pub", "horizon": 60, "n": 1360, "nopx": 2, "p50": 0.12, "p90": 0.53, "p99": 1.23,
         "abs_p50": 0.18, "abs_p90": 0.57, "abs_p99": 1.19, "neg_share": 0.5,
         "bands": {"normal": 900, "notable": 400, "strong": 58, "extreme": 2}, "baselines": {"bl_gateio_v1": 1360}},
        {"anchor": "seen", "horizon": 60, "n": 0, "nopx": 0, "p50": None, "p90": None, "p99": None,
         "bands": {}, "baselines": {}},
    ],
}

class NewsImpact(unittest.TestCase):
    def setUp(self):
        self.doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc))
        self.rec = self.doc["records"][0]
        self.v = self.rec["value"]

    def test_record_shape(self):
        self.assertEqual(self.rec["id"], "news.impact")
        self.assertEqual(self.rec["unit"], "news-impact")
        self.assertEqual(self.rec["label"], "measured")
        self.assertEqual(self.rec["source"]["url"], R.URL)

    def test_sample_and_shares(self):
        s = self.v["sample"]
        self.assertEqual(s["rows"], 1000)
        self.assertEqual(s["items"], 1696)
        self.assertEqual(s["banded_rows"], 980)
        self.assertEqual(s["no_baseline_rows"], 20)
        share = {b["band"]: b["share_pct"] for b in self.v["bands"]}
        self.assertEqual(share["normal"], 50.0)
        self.assertEqual(share["no-baseline"], 2.0)

    def test_mixed_is_labelled(self):
        self.assertTrue(self.v["mixed"])
        self.assertIn("وليست منحنى", self.v["mixed_note_ar"])

    def test_latest_carries_its_thresholds(self):
        first = self.v["latest"][0]
        self.assertEqual(first["band_ar"], "قوي")
        self.assertEqual(first["anchor_ar"], "وقت الرصد")
        self.assertEqual(first["p50"], 0.12)
        self.assertEqual(first["p90"], 0.53)
        self.assertEqual(first["p99"], 1.23)
        second = self.v["latest"][1]
        self.assertEqual(second["anchor_ar"], "وقت النشر")
        self.assertEqual(second["p99"], 2.69)

    def test_not_measured_is_stated(self):
        self.assertEqual(len(self.v["not_measured_ar"]), 2)
        self.assertTrue(any("D1" in x for x in self.v["not_measured_ar"]))
        # the per-horizon curve is now published, so it must not be claimed as missing any more
        self.assertFalse(any("منحنى" in x for x in self.v["not_measured_ar"]))

    def test_cells_carry_anchor_horizon_and_baseline(self):
        doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc), AGG)
        v = doc["records"][0]["value"]
        self.assertEqual(len(v["cells"]), 2)
        c = v["cells"][0]
        self.assertEqual(c["anchor_ar"], "وقت النشر")
        self.assertEqual(c["horizon_min"], 60)
        self.assertEqual([c["n"], c["p50"], c["p90"], c["p99"]], [1360, 0.12, 0.53, 1.23])
        self.assertEqual(c["bands"]["normal"], 900)
        self.assertEqual([c["abs_p50"], c["abs_p90"], c["abs_p99"]], [0.18, 0.57, 1.19])
        self.assertEqual(c["neg_share"], 0.5)
        # one band per line on the page: the order must be fixed, not object-key order
        self.assertEqual([b["band"] for b in c["band_list"]], ["normal", "notable", "strong", "extreme"])
        self.assertEqual([b["n"] for b in c["band_list"]], [900, 400, 58, 2])
        self.assertEqual(c["band_list"][0]["band_ar"], "طبيعي")
        self.assertEqual(c["baselines"]["bl_gateio_v1"], 1360)
        self.assertEqual(v["cells_at"], "2026-12-05T11:00:00.000Z")
        self.assertEqual(v["cells_max_id"], 10880)

    def test_band_sums_name_the_bands_they_add(self):
        doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc), AGG)
        v = doc["records"][0]["value"]
        sums = {x["label_ar"]: x for x in v["band_sums"]}
        # every share names the bands it adds up; no bare "beyond p90"
        self.assertEqual(sums["ملحوظ+قوي+شديد (فوق p50)"]["bands"], ["notable", "strong", "extreme"])
        self.assertEqual(sums["قوي+شديد (فوق p90)"]["bands"], ["strong", "extreme"])
        self.assertEqual(sums["شديد وحده (فوق p99)"]["bands"], ["extreme"])
        self.assertEqual([sums["ملحوظ+قوي+شديد (فوق p50)"]["n"], sums["قوي+شديد (فوق p90)"]["n"], sums["شديد وحده (فوق p99)"]["n"]], [480, 180, 80])
        self.assertEqual([sums["ملحوظ+قوي+شديد (فوق p50)"]["share_pct"], sums["قوي+شديد (فوق p90)"]["share_pct"], sums["شديد وحده (فوق p99)"]["share_pct"]], [48.0, 18.0, 8.0])

    def test_cell_ratios_against_the_baseline_threshold(self):
        doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc), AGG)
        v = doc["records"][0]["value"]
        c = v["cells"][0]
        self.assertAlmostEqual(c["ratio50"], 0.18 / 0.12, places=9)
        self.assertAlmostEqual(c["ratio90"], 0.57 / 0.53, places=9)
        self.assertAlmostEqual(c["ratio99"], 1.19 / 1.23, places=9)
        self.assertIsNone(v["cells"][1]["ratio50"])
        self.assertEqual(v["anchor_compare"]["pub"]["ratio_min"], c["ratio50"])
        self.assertIsNone(v["anchor_compare"]["seen"]["ratio_min"])

    def test_empty_cell_is_not_zero(self):
        doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc), AGG)
        v = doc["records"][0]["value"]
        empty = v["cells"][1]
        self.assertEqual(empty["n"], 0)
        self.assertIsNone(empty["p50"])
        self.assertEqual(empty["bands"], {})

    def test_aggregate_unavailable_does_not_break_the_record(self):
        doc = R.build(WORKER, datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc), None)
        v = doc["records"][0]["value"]
        self.assertEqual(v["cells"], [])
        self.assertIsNone(v["cells_at"])
        self.assertIn("لم يُقس", v["cells_note_ar"])

    def test_pending_and_capture_time(self):
        self.assertEqual(self.v["pending"]["due_backlog"], 313)
        self.assertEqual(self.v["pending"]["fail_items"], 1)
        self.assertEqual(self.v["capture_at"], "2026-12-05T07:15:12.765Z")

    def test_missing_reactions_does_not_crash(self):
        doc = R.build({"total_items": 5}, datetime(2026, 12, 5, tzinfo=timezone.utc))
        v = doc["records"][0]["value"]
        self.assertIsNone(v["sample"]["rows"])
        self.assertEqual(v["bands"], [])
        self.assertEqual(v["latest"], [])

if __name__ == "__main__":
    unittest.main()
