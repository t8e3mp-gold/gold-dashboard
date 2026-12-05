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
        self.assertEqual(len(self.v["not_measured_ar"]), 3)
        self.assertTrue(any("D1" in x for x in self.v["not_measured_ar"]))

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
