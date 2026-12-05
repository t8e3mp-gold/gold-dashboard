import os, sys, copy, unittest, importlib.util
from datetime import datetime, timezone, timedelta
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import validate as V
sp = importlib.util.spec_from_file_location("tj_run", os.path.join(ROOT, "modules", "trade-journal", "run.py")); R = importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
J = R.load(os.path.join(ROOT, "modules", "trade-journal", "journal.json"))
# The clock follows the data: a later journal update can never look like a record from the future,
# and the staleness check still measures against a real moment one minute after the record.
NOW = datetime.fromisoformat(R.build(J)["records"][0]["fetched_at"].replace("Z", "+00:00")) + timedelta(minutes=1)
class T(unittest.TestCase):
    def test_real_file_passes_and_totals(self):
        v = R.build(J)["records"][0]["value"]
        self.assertEqual(v["summary"]["closed"], 3); self.assertEqual(v["summary"]["wins"], 2); self.assertAlmostEqual(v["summary"]["net_usdt"], 0.0715, 4)
        self.assertEqual(v["gate"]["trades"], 2); self.assertAlmostEqual(v["gate"]["net_usdt"], -0.0225, 4); self.assertIsNone(v["gate"]["max_drawdown_pct"])
        self.assertEqual(v["summary"]["pending"], 4)
    def test_rsi_cohort_not_counted(self):
        j = copy.deepcopy(J); j["closed"] = [t for t in j["closed"] if t["cohort"] == "rsi"]
        self.assertEqual(R.build(j)["records"][0]["value"]["gate"]["trades"], 0)
    def test_extra_keys_rejected_everywhere(self):
        for path in ("top", "cohort", "closed", "pending"):
            j = copy.deepcopy(J)
            tgt = {"top": j, "cohort": j["cohorts"][0], "closed": j["closed"][0], "pending": j["pending"][0]}[path]
            for bad in ("balance", "order_id", "telegram_ref", "account"):
                t2 = copy.deepcopy(j); tg2 = {"top": t2, "cohort": t2["cohorts"][0], "closed": t2["closed"][0], "pending": t2["pending"][0]}[path]; tg2[bad] = 1
                with self.assertRaises(ValueError): R.check(t2)
    def test_result_must_match_net(self):
        j = copy.deepcopy(J); j["closed"][0]["result"] = "loss"
        with self.assertRaises(ValueError): R.check(j)
    def test_exit_after_entry_and_unknown_cohort(self):
        j = copy.deepcopy(J); j["closed"][0]["exit_time"] = j["closed"][0]["entry_time"]
        with self.assertRaises(ValueError): R.check(j)
        j = copy.deepcopy(J); j["closed"][0]["cohort"] = "zzz"
        with self.assertRaises(ValueError): R.check(j)
    def test_no_private_words_in_output(self):
        import json; s = json.dumps(R.build(J), ensure_ascii=False).lower()
        for w in ("telegram", "approved", "balance", "order_id", "screenshot", "free usdt"): self.assertNotIn(w, s)
    def test_output_valid(self):
        d = R.build(J); env = V.load(os.path.join(ROOT, "schemas", "envelope.schema.json")); sch = V.load(os.path.join(ROOT, "modules", "trade-journal", "schema", "trade-journal.schema.json"))
        errs, stale = V.validate_output(d, sch, env, NOW); self.assertEqual(errs, [])
if __name__ == "__main__":
    unittest.main()
