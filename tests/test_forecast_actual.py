"""The recorder's contract, in tests.

Three properties matter more than any single figure:
  * a recorded value is never replaced by a different one — the first stays and the conflict is visible;
  * a field no source can fill stays empty, with the failure written down, instead of being guessed;
  * running twice changes nothing, so a schedule that fires late or twice is harmless.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import forecast_actual as fa  # noqa: E402
from datetime import datetime, timezone


def dt(x):
    return datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


def rec(**kw):
    r = {"key": "k", "release_utc": "2026-12-23T13:30:00Z", "kind": "PCE", "title": "PCE",
         "impact": 3, "calendar_source": {}, "fields": {}, "related": [], "conflicts": [],
         "notes": [], "attempts": {}, "status": "upcoming", "first_seen": None, "last_run": None}
    r.update(kw)
    return r


class TestMergeRules(unittest.TestCase):
    def test_a_field_is_filled_once(self):
        r = rec()
        self.assertTrue(fa.set_field(r, "forecast", "0.2%", source="FF", observed_at="t1"))
        self.assertEqual(r["fields"]["forecast"]["value"], "0.2%")

    def test_a_different_value_never_overwrites_the_first(self):
        r = rec()
        fa.set_field(r, "forecast", "0.2%", source="FF", observed_at="t1")
        fa.set_field(r, "forecast", "0.3%", source="someone else", observed_at="t2")
        self.assertEqual(r["fields"]["forecast"]["value"], "0.2%")
        self.assertEqual(len(r["conflicts"]), 1)
        self.assertEqual(r["conflicts"][0]["rejected"], "0.3%")
        self.assertEqual(r["status"], "needs_review")

    def test_the_same_value_from_another_source_is_evidence_not_a_change(self):
        r = rec()
        fa.set_field(r, "actual", "0.3", source="BEA", observed_at="t1")
        fa.set_field(r, "actual", "0.3", source="BEA again", observed_at="t2")
        self.assertEqual(r["conflicts"], [])
        self.assertEqual(len(r["fields"]["actual"]["also_seen"]), 1)

    def test_an_empty_value_is_never_recorded(self):
        r = rec()
        for empty in (None, "", []):
            self.assertFalse(fa.set_field(r, "actual", empty, source="BEA"))
        self.assertEqual(r["fields"], {})

    def test_zero_is_a_real_value_and_is_recorded(self):
        # A flat month is a real reading; only None and empty strings mean "no data".
        r = rec()
        self.assertTrue(fa.set_field(r, "pce_mm", "0.0", source="BEA"))


class TestActuals(unittest.TestCase):
    def test_pce_figures_and_signs(self):
        v = fa.parse_actual("PCE", fixture("bea_pce.txt"))
        self.assertEqual(v, {"core_pce_mm": "0.3", "core_pce_yy": "3.3", "pce_mm": "0.3", "pce_yy": "3.8"})

    def test_core_pce_survives_the_wording_change(self):
        # November dropped the word 'also' that October used; both must still parse, with the right
        # figure in each field.
        november = ("Excluding food and energy, the PCE price index increased 0.2 percent in November. "
                    "Excluding food and energy, the PCE price index increased 3.2 percent from one year ago.")
        self.assertEqual(fa.parse_core_pce(november), ("0.2", "3.2"))
        self.assertEqual(fa.parse_core_pce(fa.page_text(fixture("bea_pce.txt"))), ("0.3", "3.3"))

    def test_gdp_annualised(self):
        self.assertEqual(fa.parse_actual("GDP", fixture("bea_gdp.txt")), {"gdp_annualised": "4.3"})

    def test_cpi_keeps_the_negative_sign(self):
        v = fa.parse_actual("CPI", fixture("bls_cpi.txt"))
        self.assertEqual(v["cpi_mm"], "-0.1")          # 'decreased 0.1 percent' must not become 0.1
        self.assertEqual(v["cpi_yy"], "3.7")
        self.assertEqual(v["core_cpi_mm"], "0.2")
        self.assertEqual(v["core_cpi_yy"], "2.9")

    def test_nfp_handles_the_unchanged_wording(self):
        v = fa.parse_actual("NFP", fixture("bls_nfp.txt"))
        self.assertEqual(v["payrolls_k"], "-6,000")
        self.assertEqual(v["unemployment_rate"], "4.0")

    def test_fomc_target_range_when_the_rate_moves(self):
        v = fa.parse_actual("FOMC", fixture("fed_statement.txt"))
        self.assertEqual(v, {"fed_target_low": "4", "fed_target_high": "4-1/4"})

    def test_an_ambiguous_page_yields_nothing(self):
        text = ("The Consumer Price Index for All Urban Consumers (CPI-U) rose 0.2 percent in May. "
                "The Consumer Price Index for All Urban Consumers (CPI-U) rose 0.3 percent in June.")
        self.assertIsNone(fa.parse_actual("CPI", text)["cpi_mm"])


class TestEmbargo(unittest.TestCase):
    def test_bea_wording(self):
        self.assertEqual(fa.parse_embargo(fixture("bea_pce.txt")), "2026-11-25T13:30:00Z")

    def test_bls_wording_with_a_release_id_between(self):
        self.assertEqual(fa.parse_embargo(fixture("bls_nfp.txt")), "2026-12-04T13:30:00Z")
        self.assertEqual(fa.parse_embargo(fixture("bls_cpi.txt")), "2026-12-10T13:30:00Z")

    def test_summer_release_converts_to_twelve_thirty(self):
        text = "embargoed until 8:30 a.m. (ET) Thursday, June 11, 2026"
        self.assertEqual(fa.parse_embargo(text), "2026-06-11T12:30:00Z")

    def test_no_embargo_line_is_none_not_a_guess(self):
        self.assertIsNone(fa.parse_embargo("no embargo line here"))


class TestSecondLook(unittest.TestCase):
    def test_a_figure_missed_on_the_first_pass_is_filled_on_a_later_one(self):
        # First pass: the page yields only the headline figures. Later the same page yields the core
        # pair too; the record must pick them up rather than stopping at its first snapshot.
        # A page carrying only the headline figures, then the real page with the core pair as well.
        first_page = ("EMBARGOED UNTIL RELEASE AT 8:30 a.m. EST, Wednesday, November 25, 2026\n"
                      "From the preceding month, the PCE price index for October increased 0.3 percent. "
                      "From the same month one year ago, the PCE price index for October increased 3.8 percent.")
        pages = [first_page, fixture("bea_pce.txt")]

        def fetch_text(url):
            if "rss" in url:
                return ('<item><title>Personal Income and Outlays, October 2026</title>'
                        '<link>https://www.bea.gov/news/2026/pce-oct</link>'
                        '<pubDate>Wed, 25 Nov 2026 08:30:00 EST</pubDate></item>')
            return pages.pop(0) if pages else fixture("bea_pce.txt")

        cal = [{"utc": "2026-11-25T13:30:00Z", "et": "2026-11-25T08:30:00", "kind": "PCE",
                "impact": 3, "title": "Personal Income and Outlays, October 2026", "source": "BEA",
                "url": "x"}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 11, 25, 14, 0, tzinfo=fa.UTC), calendar=cal,
                   fetch_text=fetch_text, fetch_json=lambda u: [])
            first = json.load(open(p))["records"]["2026-11-25T13:30:00Z|PCE"]
            self.assertNotIn("core_pce_mm", first["fields"])
            fa.run(p, fa.datetime(2026, 11, 25, 16, 0, tzinfo=fa.UTC), calendar=cal,
                   fetch_text=fetch_text, fetch_json=lambda u: [])
            second = json.load(open(p))["records"]["2026-11-25T13:30:00Z|PCE"]
        self.assertEqual(second["fields"]["core_pce_mm"]["value"], "0.3")
        self.assertIn("core_pce_mm", second["fields"]["actual"]["value"])

    def test_it_does_not_re_ask_more_than_hourly(self):
        calls = {"n": 0}

        def fetch_text(url):
            if "rss" in url:
                return ('<item><title>t</title><link>https://www.bea.gov/news/2026/pce-oct</link>'
                        '<pubDate>Wed, 25 Nov 2026 08:30:00 EST</pubDate></item>')
            calls["n"] += 1
            return "no figures here"

        cal = [{"utc": "2026-11-25T13:30:00Z", "et": "2026-11-25T08:30:00", "kind": "PCE",
                "impact": 3, "title": "Personal Income and Outlays, October 2026", "source": "BEA",
                "url": "x"}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            for minute in (0, 10, 20):
                fa.run(p, fa.datetime(2026, 11, 25, 14, minute, tzinfo=fa.UTC), calendar=cal,
                       fetch_text=fetch_text, fetch_json=lambda u: [])
        self.assertEqual(calls["n"], 1)


class TestStatus(unittest.TestCase):
    def test_an_actual_without_a_forecast_is_marked_apart(self):
        now = fa.datetime(2026, 12, 24, tzinfo=fa.UTC)
        r = rec(fields={"actual": {"value": {"core_pce_mm": "0.3"}}})
        self.assertEqual(fa.settle_status(r, now), "actual_no_forecast")
        r["fields"]["forecast"] = {"value": "0.2%"}
        self.assertEqual(fa.settle_status(r, now), "complete")

    def test_a_past_release_with_a_forecast_waits_for_its_actual(self):
        r = rec(fields={"forecast": {"value": "0.2%"}})
        self.assertEqual(fa.settle_status(r, fa.datetime(2026, 12, 24, tzinfo=fa.UTC)), "awaiting_actual")

    def test_a_missed_forecast_is_named_as_such(self):
        r = rec(fields={})
        self.assertEqual(fa.settle_status(r, fa.datetime(2026, 12, 24, tzinfo=fa.UTC)), "forecast_missing")


class TestBEAMatching(unittest.TestCase):
    ITEMS = [{"title": "Personal Income and Outlays, November 2026", "link": "pce",
              "pub_utc": "2026-12-23T13:30:00Z"},
             {"title": "GDP, (Third Estimate) and Corporate Profits, 3rd Quarter 2026", "link": "gdp",
              "pub_utc": "2026-12-23T13:30:00Z"}]

    def test_pce_and_gdp_in_the_same_minute_are_told_apart_by_title(self):
        self.assertEqual(fa.bea_release_for("2026-12-23T13:30:00Z", self.ITEMS, "PCE")["link"], "pce")
        self.assertEqual(fa.bea_release_for("2026-12-23T13:30:00Z", self.ITEMS, "GDP")["link"], "gdp")

    def test_a_minute_with_no_item_returns_none(self):
        self.assertIsNone(fa.bea_release_for("2026-12-23T15:00:00Z", self.ITEMS, "PCE"))


class TestWrongReleaseGuard(unittest.TestCase):
    def test_a_page_for_another_release_is_refused(self):
        # A CPI page published 10 December must not be recorded against a CPI released 13 November.
        self.assertFalse(fa.describes_this_release("2026-12-10T13:30:00Z", "2026-11-13T13:30:00Z"))
        self.assertTrue(fa.describes_this_release("2026-12-10T13:30:00Z", "2026-12-10T13:30:00Z"))
        self.assertTrue(fa.describes_this_release("2026-12-10T14:05:00Z", "2026-12-10T13:30:00Z"))

    def test_no_publication_time_cannot_be_confirmed(self):
        self.assertFalse(fa.describes_this_release(None, "2026-12-10T13:30:00Z"))

    def test_a_stale_bls_page_records_nothing(self):
        def fetch_text(url):
            return fixture("bls_cpi.txt")          # published 2026-12-10
        def fetch_json(url):
            return []
        cal = [{"utc": "2026-11-13T13:30:00Z", "et": "2026-11-13T08:30:00", "kind": "CPI",
                "impact": 3, "title": "CPI, October 2026", "source": "BLS", "url": "x"}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 11, 20, 0, 0, tzinfo=fa.UTC), calendar=cal,
                   fetch_text=fetch_text, fetch_json=fetch_json)
            r = json.load(open(p))["records"]["2026-11-13T13:30:00Z|CPI"]
        self.assertNotIn("actual", r["fields"])
        self.assertIn("different release", r["attempts"]["actual"]["detail"])


class TestForecastSelection(unittest.TestCase):
    AT = [{"title": "Core PCE Price Index m/m", "forecast": "0.2%", "previous": "0.3%", "impact": "High"},
          {"title": "Personal Income m/m", "forecast": "0.3%", "previous": "0.7%", "impact": "Low"}]

    def test_pce_uses_core_pce(self):
        primary, _ = fa.pick_primary("PCE", "Personal Income and Outlays, November 2026", self.AT)
        self.assertEqual(primary["title"], "Core PCE Price Index m/m")

    def test_gdp_picks_the_series_matching_the_estimate(self):
        at = [{"title": "Final GDP q/q", "forecast": "4.3%", "previous": "4.3%", "impact": "High"},
              {"title": "Prelim GDP q/q", "forecast": "4.1%", "previous": "4.0%", "impact": "High"}]
        primary, method = fa.pick_primary("GDP", "GDP (Third Estimate), Industries, 3rd Quarter 2026", at)
        self.assertEqual(primary["title"], "Final GDP q/q")
        self.assertIn("mapped", method)

    def test_no_series_returns_none(self):
        primary, method = fa.pick_primary("PCE", "t", [])
        self.assertIsNone(primary)
        self.assertIn("no series", method)


class TestRun(unittest.TestCase):
    """The whole pass, with the network replaced by fixtures."""

    CAL = [{"utc": "2026-12-23T13:30:00Z", "et": "2026-12-23T08:30:00", "kind": "PCE", "impact": 3,
            "title": "Personal Income and Outlays, November 2026", "source": "BEA", "url": "bea"}]

    def _fetchers(self, actual_ready):
        ff = [{"title": "Core PCE Price Index m/m", "country": "USD", "impact": "High",
               "date": "2026-12-23T08:30:00-05:00", "forecast": "0.2%", "previous": "0.3%"}]

        def fetch_json(url):
            return ff

        def fetch_text(url):
            if "rss" in url:
                return ('<item><title>Personal Income and Outlays, November 2026</title>'
                        '<link>https://www.bea.gov/news/2026/pce-nov</link>'
                        '<pubDate>Wed, 23 Dec 2026 08:30:00 EST</pubDate></item>')
            if not actual_ready:
                raise RuntimeError("not published yet")
            # Same wording as the real page, dated to this test's release so the wrong-release guard
            # sees the page it expects.
            return fixture("bea_pce.txt").replace("Wednesday, November 25, 2026",
                                                  "Wednesday, December 23, 2026")
        return fetch_text, fetch_json

    def test_first_run_records_the_forecast_before_the_release(self):
        ft, fj = self._fetchers(actual_ready=False)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 12, 23, 13, 0, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=ft, fetch_json=fj)
            r = json.load(open(p))["records"]["2026-12-23T13:30:00Z|PCE"]
        self.assertEqual(r["fields"]["forecast"]["value"], "0.2%")
        self.assertEqual(r["fields"]["previous"]["value"], "0.3%")
        self.assertEqual(r["status"], "upcoming")
        self.assertNotIn("actual", r["fields"])

    def test_a_release_that_is_not_out_yet_leaves_the_actual_empty(self):
        ft, fj = self._fetchers(actual_ready=False)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 12, 23, 14, 0, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=ft, fetch_json=fj)
            r = json.load(open(p))["records"]["2026-12-23T13:30:00Z|PCE"]
        self.assertEqual(r["status"], "awaiting_actual")
        self.assertNotIn("actual", r["fields"])
        self.assertFalse(r["attempts"]["actual"]["ok"])

    def test_after_the_release_the_actual_and_its_publication_time_are_recorded(self):
        ft, fj = self._fetchers(actual_ready=True)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 12, 23, 14, 0, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=ft, fetch_json=fj)
            r = json.load(open(p))["records"]["2026-12-23T13:30:00Z|PCE"]
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["fields"]["actual"]["value"]["core_pce_mm"], "0.3")
        self.assertEqual(r["fields"]["actual"]["confidence"], "official")
        self.assertEqual(r["fields"]["published_at"]["value"], "2026-12-23T13:30:00Z")

    def test_running_twice_changes_nothing(self):
        ft, fj = self._fetchers(actual_ready=True)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 12, 23, 14, 0, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=ft, fetch_json=fj)
            first = json.load(open(p))["records"]
            fa.run(p, fa.datetime(2026, 12, 23, 14, 30, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=ft, fetch_json=fj)
            second = json.load(open(p))["records"]
        def values(recs):
            return {k: {f: v["value"] for f, v in r["fields"].items()} for k, r in recs.items()}
        self.assertEqual(values(first), values(second))

    def test_bea_publication_time_is_read_from_the_rss_pubdate(self):
        items = fa.parse_rss('<item><title>t</title><link>u</link>'
                             '<pubDate>Wed, 23 Dec 2026 08:30:00 EST</pubDate></item>')
        self.assertEqual(items[0]["pub_utc"], "2026-12-23T13:30:00Z")
        items = fa.parse_rss('<item><title>t</title><link>u</link>'
                             '<pubDate>Thu, 11 Jun 2026 08:30:00 EDT</pubDate></item>')
        self.assertEqual(items[0]["pub_utc"], "2026-06-11T12:30:00Z")

    def test_a_broken_source_is_recorded_against_the_record(self):
        def boom(url, timeout=30):
            raise RuntimeError("503 from the source")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            fa.run(p, fa.datetime(2026, 12, 23, 14, 0, tzinfo=fa.UTC), calendar=self.CAL,
                   fetch_text=boom, fetch_json=boom)
            r = json.load(open(p))["records"]["2026-12-23T13:30:00Z|PCE"]
        self.assertIn("error", r["attempts"]["forecast"])
        self.assertNotIn("forecast", r["fields"])
        self.assertEqual(r["status"], "forecast_missing")


if __name__ == "__main__":
    unittest.main()


def fred_csv(levels):
    """A FRED CSV body for the series id in the URL, from {series_id: (prev, new)}."""
    import re as _re
    def fetch(url, timeout=30):
        sid = _re.search(r"id=([A-Z0-9]+)", url).group(1)
        prev, new = levels.get(sid, (None, None))
        if prev is None:
            return "observation_date,%s\n" % sid
        return "observation_date,%s\n2026-10-01,%s\n2026-11-01,%s\n" % (sid, prev, new)
    return fetch


FRED_AGREES = {"CPIAUCSL": (337.476, 337.196), "CPILFESL": (339.900, 340.732)}


class BlsApiFill(unittest.TestCase):
    """The BLS API path: published series, figure computed from the published levels, cross-checked."""

    REL = "2026-12-10T13:30:00Z"          # the November CPI, released in December

    def post(self, url, body, timeout=40):
        return {"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": [
            {"seriesID": "CUSR0000SA0", "data": [
                {"year": "2026", "period": "M11", "value": "337.196"},
                {"year": "2026", "period": "M10", "value": "337.476"},
                {"year": "2026", "period": "M13", "value": "336.000"}]},
            {"seriesID": "CUSR0000SA0L1E", "data": [
                {"year": "2026", "period": "M11", "value": "340.732"},
                {"year": "2026", "period": "M10", "value": "339.900"}]}]}}

    def setUp(self):
        import unittest.mock as m
        self._patches = [m.patch.object(fa, "post_json", self.post),
                         m.patch.object(fa, "_fetch_text", fred_csv(FRED_AGREES))]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    def rec(self):
        return {"key": self.REL + "|CPI", "release_utc": self.REL, "kind": "CPI", "title": "US CPI inflation",
                "impact": "high", "calendar_source": {}, "fields": {}, "related": [], "conflicts": [],
                "notes": [], "attempts": {}, "status": "awaiting_actual", "first_seen": None, "last_run": None}

    def now(self):
        return dt("2026-12-10T14:00:00Z")

    def test_monthly_observations_are_parsed_and_annual_averages_skipped(self):
        cache = {}
        obs = fa.bls_observations(cache, post=self.post)
        self.assertEqual([d for d, _ in obs["CUSR0000SA0"]], ["2026-11-01", "2026-10-01"])

    def test_the_percentage_is_computed_from_the_published_levels(self):
        r = self.rec()
        detail = fa.fill_actual_from_bls_api(r, "CPI", self.now(), {}, lambda url, timeout=30: {})
        self.assertIn("from the BLS API", detail)
        f = r["fields"]["cpi_mm"]
        self.assertEqual(f["value"], -0.08)
        self.assertEqual(f["series_id"], "CUSR0000SA0")
        self.assertEqual(f["observation_date"], "2026-11-01")
        self.assertIn("computed here", f["method"])
        self.assertIn("published index level", f["value_basis"])
        self.assertEqual(r["fields"]["core_cpi_mm"]["value"], 0.24)

    def test_an_observation_from_the_wrong_month_is_not_used(self):
        r = self.rec()
        r["release_utc"] = "2027-01-13T13:30:00Z"     # needs the December observation
        detail = fa.fill_actual_from_bls_api(r, "CPI", dt("2027-01-13T14:00:00Z"), {}, lambda url, timeout=30: {})
        self.assertIn("no fill", detail)
        self.assertNotIn("cpi_mm", r["fields"])

    def test_a_disagreement_with_fred_is_kept_as_a_conflict(self):
        import unittest.mock as m
        levels = {"CPIAUCSL": (337.476, 338.900), "CPILFESL": (339.900, 340.732)}
        r = self.rec()
        with m.patch.object(fa, "_fetch_text", fred_csv(levels)):
            fa.fill_actual_from_bls_api(r, "CPI", self.now(), {}, lambda url, timeout=30: {})
        self.assertEqual(r["fields"]["cpi_mm"]["value"], -0.08)      # BLS keeps the field
        fields = [c["field"] for c in r["conflicts"]]
        self.assertIn("cpi_mm_cross_check", fields)
        self.assertEqual(fa.settle_status(r, self.now()), "needs_review")

    def test_agreement_with_fred_is_not_a_conflict(self):
        r = self.rec()
        fa.fill_actual_from_bls_api(r, "CPI", self.now(), {}, lambda url, timeout=30: {})
        self.assertEqual(r["conflicts"], [])

    def test_it_does_not_query_again_within_the_hour_limit(self):
        r = self.rec()
        fa.fill_actual_from_bls_api(r, "CPI", self.now(), {}, lambda url, timeout=30: {})
        detail = fa.fill_actual_from_bls_api(r, "CPI", dt("2026-12-10T15:00:00Z"), {}, lambda url, timeout=30: {})
        self.assertEqual(detail, "")

    def test_payrolls_are_a_difference_not_a_percentage(self):
        def post(url, body):
            return {"status": "REQUEST_SUCCEEDED", "Results": {"series": [
                {"seriesID": "CES0000000001", "data": [
                    {"year": "2026", "period": "M11", "value": "159209"},
                    {"year": "2026", "period": "M10", "value": "159215"}]}]}}
        r = {"key": "x", "release_utc": "2026-12-04T13:30:00Z", "kind": "NFP", "fields": {}, "conflicts": [],
             "attempts": {}, "status": "awaiting_actual", "notes": [], "related": []}
        fa.bls_observations({}, post=post)
        cache = {}
        obs = fa.bls_observations(cache, post=post)
        self.assertEqual(obs["CES0000000001"][0][1], 159209.0)
        r2 = dict(r)
        # the shared cache means the fake post is used once, then the parsed rows are reused
        import unittest.mock as m
        with m.patch.object(fa, "bls_observations", lambda cache, post=None: obs):
            fa.fill_actual_from_bls_api(r2, "NFP", dt("2026-12-04T14:00:00Z"), {}, lambda url, timeout=30: {})
        self.assertEqual(r2["fields"]["payrolls_k"]["value"], -6.0)
