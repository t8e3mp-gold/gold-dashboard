import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from datetime import date
import calendar_sync as C
ICS = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Employment Situation for November 2026\r\nDTSTART;VALUE=DATE:20261204\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:Consumer Price Index for\r\n  November 2026\r\nDTSTART;VALUE=DATE:20261210\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:Employment Situation for October 2026\r\nDTSTART;VALUE=DATE:20261106\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:Productivity\r\nDTSTART;VALUE=DATE:20261205\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
class T(unittest.TestCase):
    def test_parse_future_only_and_kinds(self):
        r = C.parse(ICS, date(2026, 11, 26)); self.assertEqual([(e["date"], e["title"]) for e in r], [("2026-12-04", "US jobs report (NFP)"), ("2026-12-10", "US CPI inflation")])
    def test_merge_keeps_other_sources_replaces_bls_drops_past(self):
        cal = {"checked": "x", "note": "n", "events": [{"title": "PCE", "date": "2026-12-23", "source": "https://www.bea.gov/x"}, {"title": "old", "date": "2026-11-01", "source": "https://www.bea.gov/x"}, {"title": "US CPI inflation", "date": "2027-01-13", "source": "https://www.bls.gov/cpi"}]}
        m = C.merge(cal, C.parse(ICS, date(2026, 11, 26)), date(2026, 11, 26))
        self.assertEqual([e["date"] for e in m["events"]], ["2026-12-04", "2026-12-10", "2026-12-23", "2027-01-13"]); self.assertEqual(m["checked"], "2026-11-26")
if __name__ == "__main__": unittest.main()


FEED = {"schema": "gold-release-calendar/1", "generated_at": "2026-12-23T16:29:08Z", "stale": False,
        "stale_reason": None,
        "releases": [
            {"kind": "NFP", "date": "2027-01-08", "time_local": "08:30",
             "source_url": "https://www.bls.gov/schedule/news_release/empsit.htm",
             "source_path": "internet archive snapshot of bls.gov",
             "source_snapshot_url": "https://web.archive.org/web/1/empsit.htm",
             "source_snapshot_time": "2026-12-21T16:41:58Z"},
            {"kind": "CPI", "date": "2027-01-13", "time_local": "08:30",
             "source_url": "https://www.bls.gov/schedule/news_release/cpi.htm",
             "source_path": "internet archive snapshot of bls.gov",
             "source_snapshot_url": "https://web.archive.org/web/2/cpi.htm",
             "source_snapshot_time": "2026-12-13T09:41:58Z"},
            {"kind": "PPI", "date": "2027-01-14", "time_local": "08:30",
             "source_url": "https://www.bls.gov/schedule/news_release/ppi.htm",
             "source_path": "internet archive snapshot of bls.gov",
             "source_snapshot_url": "https://web.archive.org/web/3/ppi.htm",
             "source_snapshot_time": "2026-12-10T20:28:13Z"},
            {"kind": "GDP", "date": "2027-01-29", "time_local": "08:30",
             "source_url": "https://www.bea.gov/x", "source_path": "p", "source_snapshot_url": "u",
             "source_snapshot_time": "t"},
        ]}
TODAY = date(2026, 12, 23)


class FeedMerge(unittest.TestCase):
    def test_only_named_kinds_and_future_dates(self):
        events, kinds = C.feed_events(FEED, TODAY)
        self.assertEqual([e["date"] for e in events], ["2027-01-08", "2027-01-13", "2027-01-14"])
        self.assertEqual(kinds, {"NFP", "CPI", "PPI"})
        self.assertTrue(all(e["title"] for e in events))

    def test_a_past_release_is_not_added(self):
        feed = dict(FEED, releases=[dict(FEED["releases"][0], date="2026-12-01")])
        events, _ = C.feed_events(feed, TODAY)
        self.assertEqual(events, [])

    def test_merge_adds_and_keeps_what_the_feed_does_not_mention(self):
        cal = {"checked": "x", "note": "n", "events": [
            {"title": "US PCE (Personal Income and Outlays, November)", "date": "2027-02-20",
             "source": "https://www.bea.gov/news/schedule/full"},
            {"title": "US CPI inflation", "date": "2027-01-13", "source": "https://www.bls.gov/x"}]}
        events, kinds = C.feed_events(FEED, TODAY)
        out, counts = C.merge_feed(cal, events, TODAY, FEED["generated_at"])
        dates = [e["date"] for e in out["events"]]
        self.assertIn("2027-02-20", dates)                      # untouched, still future
        self.assertIn("2027-01-08", dates)                      # added
        self.assertEqual(counts["added"], 2)                    # NFP and PPI
        self.assertEqual(counts["updated"], 1)                  # the CPI entry already there
        cpi = [e for e in out["events"] if e["date"] == "2027-01-13"][0]
        self.assertEqual(cpi["source_snapshot_url"], "https://web.archive.org/web/2/cpi.htm")

    def test_a_stale_payload_changes_nothing_and_says_so(self):
        cal = {"checked": "x", "note": "n", "events": [
            {"title": "US CPI inflation", "date": "2027-01-13", "source": "https://www.bls.gov/x"}]}
        events, kinds = C.feed_events(FEED, TODAY)
        out, _ = C.merge_feed(cal, [], TODAY, "old", stale_reason="the feed marked itself stale: snapshot too old")
        cpi = [e for e in out["events"] if e["date"] == "2027-01-13"][0]
        self.assertEqual(cpi["fetch_state"], "previous fetch")
        self.assertIn("stale", cpi["fetch_state_reason"])
        self.assertEqual(len(out["events"]), 1)

    def test_a_missing_kind_is_marked_but_the_others_still_merge(self):
        cal = {"checked": "x", "note": "n", "events": [
            {"title": "US PPI inflation", "date": "2027-01-14", "source": "https://www.bls.gov/ppi"}]}
        events, kinds = C.feed_events(dict(FEED, releases=[r for r in FEED["releases"] if r["kind"] != "PPI"]), TODAY)
        out, _ = C.merge_feed(cal, events, TODAY, FEED["generated_at"], None, {"PPI"})
        ppi = [e for e in out["events"] if e["date"] == "2027-01-14"][0]
        self.assertEqual(ppi["fetch_state"], "previous fetch")
        self.assertIn("did not carry PPI", ppi["fetch_state_reason"])
        self.assertIn("2027-01-08", [e["date"] for e in out["events"]])

    def test_an_unknown_schema_is_refused(self):
        with self.assertRaises(ValueError):
            C.fetch_feed("file:///dev/null")


class SnapshotAge(unittest.TestCase):
    def test_age_in_days_from_the_snapshot_time(self):
        self.assertEqual(C.snapshot_age_days("2026-12-13T09:41:58Z", date(2026, 12, 23)), 10)
        self.assertIsNone(C.snapshot_age_days("", date(2026, 12, 23)))
        self.assertIsNone(C.snapshot_age_days("not a time", date(2026, 12, 23)))

    def test_every_feed_event_carries_the_age_of_its_snapshot(self):
        events, _ = C.feed_events(FEED, TODAY)
        self.assertEqual([e["source_snapshot_age_days"] for e in events], [2, 10, 13])


class MovedDate(unittest.TestCase):
    CAL = {"checked": "x", "note": "n", "events": [
        {"title": "US CPI inflation", "date": "2027-01-13", "source": "https://www.bls.gov/cpi",
         "verified": True}]}

    def feed(self, date):
        return {"schema": "gold-release-calendar/1", "generated_at": "2026-12-23T16:29:08Z", "stale": False,
                "releases": [dict(FEED["releases"][1], date=date)]}

    def test_a_date_that_moves_by_a_day_is_flagged_not_swallowed(self):
        events, _ = C.feed_events(self.feed("2027-01-14"), TODAY)
        out, counts = C.merge_feed(self.CAL, events, TODAY, "2026-12-23T16:29:08Z")
        self.assertEqual(counts["moved"], 1)
        self.assertEqual(len(out["events"]), 1)
        e = out["events"][0]
        self.assertEqual(e["date"], "2027-01-14")
        self.assertEqual(e["date_changed"]["from"], "2027-01-13")
        self.assertEqual(e["date_changed"]["to"], "2027-01-14")
        self.assertEqual(e["previous_dates"], [{"date": "2027-01-13", "replaced_at": "2026-12-23"}])

    def test_the_same_date_is_not_a_move(self):
        events, _ = C.feed_events(self.feed("2027-01-13"), TODAY)
        out, counts = C.merge_feed(self.CAL, events, TODAY, "2026-12-23T16:29:08Z")
        self.assertEqual(counts["moved"], 0)
        self.assertNotIn("date_changed", out["events"][0])

    def test_a_date_far_away_is_a_new_release_not_a_move(self):
        events, _ = C.feed_events(self.feed("2027-03-13"), TODAY)
        out, counts = C.merge_feed(self.CAL, events, TODAY, "2026-12-23T16:29:08Z")
        self.assertEqual(counts["moved"], 0)
        self.assertEqual(counts["added"], 1)
        self.assertEqual(len(out["events"]), 2)
