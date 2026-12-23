"""The calendar has to be right to the minute: every measurement downstream is anchored to it.

The two things worth testing are the ones that broke while this was being written — a row whose date
and time sit in two elements of one cell, and a page that is a single year's schedule being read twice
and stamped onto the wrong year — plus the daylight-saving conversion, because 08:30 ET is 13:30 UTC
for half the year and 12:30 UTC for the other half.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import release_calendar as rc  # noqa: E402


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


class TestBLS(unittest.TestCase):
    def test_winter_and_summer_offsets(self):
        events = rc.parse_bls(fixture("bls_schedule.html"))
        by_month = {}
        for e in events:
            by_month[e["et"].month] = e
        # January: 08:30 ET is EST, so 13:30 UTC
        self.assertEqual(by_month[1]["et"].astimezone(rc.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "2026-01-13T13:30:00Z")
        # June: 08:30 ET is EDT, so 12:30 UTC
        self.assertEqual(by_month[6]["et"].astimezone(rc.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "2026-06-12T12:30:00Z")

    def test_real_earnings_is_dropped(self):
        # It shares the CPI's minute and would count the same price reaction twice.
        titles = [e["title"] for e in rc.parse_bls(fixture("bls_schedule.html"))]
        self.assertFalse(any(t.startswith("Real Earnings") for t in titles))

    def test_holiday_rows_without_a_time_are_skipped(self):
        kinds = {e["kind"] for e in rc.parse_bls(fixture("bls_schedule.html"))}
        self.assertEqual(kinds, {"CPI", "NFP"})


class TestBEA(unittest.TestCase):
    def test_row_whose_date_and_time_are_split(self):
        events = rc.parse_bea(fixture("bea_schedule.html"), 2026)
        pce = [e for e in events if e["kind"] == "PCE"]
        self.assertEqual(len(pce), 1)
        self.assertEqual(pce[0]["et"].astimezone(rc.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "2026-01-22T15:00:00Z")          # 10:00 EST

    def test_gdp_estimate_is_kept_and_regional_gdp_is_not(self):
        events = rc.parse_bea(fixture("bea_schedule.html"), 2026)
        gdp = [e for e in events if e["kind"] == "GDP"]
        self.assertEqual(len(gdp), 1)
        self.assertIn("Advance Estimate", gdp[0]["title"])
        self.assertEqual(gdp[0]["et"].astimezone(rc.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "2026-04-30T12:30:00Z")          # 08:30 EDT


class TestFed(unittest.TestCase):
    TEXT = ("#### 2026 FOMC Meetings January 27-28 Statement: PDF | HTML Minutes: PDF | HTML "
            "(Released February 18, 2026) March 17-18* Statement: PDF | HTML "
            "* Meeting associated with a Summary of Economic Projections. "
            "#### 2027 FOMC Meetings January 26-27 Statement: PDF | HTML")

    def test_statement_is_second_day_at_two_pm_eastern(self):
        events = rc.parse_fed(self.TEXT)
        self.assertEqual([e["et"].astimezone(rc.UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for e in events],
                         ["2026-01-28T19:00:00Z", "2026-03-18T18:00:00Z", "2027-01-27T19:00:00Z"])

    def test_year_section_does_not_leak_into_the_next(self):
        events = rc.parse_fed(self.TEXT)
        self.assertEqual({e["et"].year for e in events}, {2026, 2027})


class TestDedupe(unittest.TestCase):
    def _ev(self, kind, utc):
        return {"kind": kind, "et": rc.datetime.fromisoformat(utc).replace(tzinfo=rc.UTC),
                "title": kind, "impact": 3, "source": "x", "url": "y"}

    def test_same_release_from_two_sources_collapses(self):
        rows = rc.dedupe([self._ev("CPI", "2026-06-12T12:30:00"), self._ev("CPI", "2026-06-12T12:30:00")])
        self.assertEqual(len(rows), 1)

    def test_two_different_releases_in_one_minute_are_both_kept(self):
        # PCE and the GDP estimate land together at 08:30 and carry different surprises.
        rows = rc.dedupe([self._ev("PCE", "2026-04-30T12:30:00"), self._ev("GDP", "2026-04-30T12:30:00")])
        self.assertEqual(len(rows), 2)


class TestBuild(unittest.TestCase):
    def test_an_unreachable_page_is_reported_not_invented(self):
        real = rc.fetch

        def fake(url, timeout=25):
            if "bls.gov" in url:
                raise RuntimeError("403")
            return real(url, timeout)
        rc.fetch = fake
        try:
            rows, errors = rc.build(year=2026)
        finally:
            rc.fetch = real
        self.assertTrue(any(e["source"] == "BLS" for e in errors))
        self.assertFalse(any(r["source"] == "BLS" for r in rows))
        self.assertTrue(all(r["utc"].endswith("Z") for r in rows))


if __name__ == "__main__":
    unittest.main()
