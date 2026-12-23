import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import candidates as C

class ReleaseDedupe(unittest.TestCase):
    def test_one_line_per_release(self):
        ev = [{"title": "GDP (Third Estimate), Industries, Corporate Profits, State GDP, and State Personal Income, 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "Personal Income and Outlays, November 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US PCE (Personal Income and Outlays, November)", "start": "2026-12-23T13:30:00Z", "source": "official calendar", "url": "https://www.bea.gov/news/schedule/full"}]
        out = C.dedupe_events(ev)
        self.assertEqual(len(out), 2, "the same release listed twice must become one line")
        self.assertEqual(out[1]["url"], "https://www.bea.gov/news/schedule/full", "the survivor keeps the link")

    def test_different_releases_at_the_same_minute_are_both_kept(self):
        ev = [{"title": "GDP (Third Estimate), 3rd Quarter 2026", "start": "2026-12-23T13:30:00Z", "source": "BEA", "url": ""},
              {"title": "US jobs report (NFP)", "start": "2026-12-23T13:30:00Z", "source": "BLS", "url": ""}]
        self.assertEqual(len(C.dedupe_events(ev)), 2)


if __name__ == "__main__":
    unittest.main()
