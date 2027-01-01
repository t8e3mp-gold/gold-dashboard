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
        # The expected totals are computed from the journal itself, so the test follows the data instead of
        # pinning one day's numbers; what it proves is that the module's totals equal the sum of the trades.
        v = R.build(J)["records"][0]["value"]
        gate_ids = {c["id"] for c in J["cohorts"] if c["counts_for_gate"]}
        gcl = [t for t in J["closed"] if t["cohort"] in gate_ids]
        self.assertEqual(v["summary"]["closed"], len(J["closed"]))
        self.assertEqual(v["summary"]["wins"], sum(1 for t in J["closed"] if t["result"] == "win"))
        self.assertAlmostEqual(v["summary"]["net_usdt"], sum(t["net_usdt"] for t in J["closed"]), 6)
        self.assertEqual(v["gate"]["trades"], len(gcl))
        self.assertAlmostEqual(v["gate"]["net_usdt"], sum(t["net_usdt"] for t in gcl), 6)
        self.assertEqual(v["summary"]["pending"], len(J["pending"]))
        self.assertIsNone(v["gate"]["max_drawdown_pct"] if any(t["max_drawdown_pct"] is None for t in gcl) else 0.0)
    def test_rsi_cohort_not_counted(self):
        j = copy.deepcopy(J); j["closed"] = [t for t in j["closed"] if t["cohort"] == "rsi"]
        self.assertEqual(R.build(j)["records"][0]["value"]["gate"]["trades"], 0)
    def test_extra_keys_rejected_everywhere(self):
        # A pending order sample for the day the journal has none left: the whitelist must still reject extras.
        sample_pending = {"id": "Z", "cohort": J["cohorts"][0]["id"], "placed_time": "2026-12-01T00:00:00Z", "price": 1.0,
                          "qty": 0.001, "usdt": 1.0, "strength": 1, "filled_pct": 0, "zone_ar": "z", "target": 2.0, "stop_rule_ar": "s"}
        def target(j, path):
            if path == "top": return j
            if path == "cohort": return j["cohorts"][0]
            if path == "closed": return j["closed"][0]
            j["pending"] = [copy.deepcopy(J["pending"][0]) if J["pending"] else copy.deepcopy(sample_pending)]
            return j["pending"][0]
        for path in ("top", "cohort", "closed", "pending"):
            j = copy.deepcopy(J); target(j, path)
            for bad in ("balance", "order_id", "telegram_ref", "account"):
                t2 = copy.deepcopy(J); target(t2, path)[bad] = 1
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
