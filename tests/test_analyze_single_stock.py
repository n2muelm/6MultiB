"""Tests for the Screener.in quarterly parser + fundamental QoQ rating engine
in analyze_single_stock.py.

Fixture mirrors Screener.in's #quarters table layout:
right-most column = latest quarter (Jun 2026), left of it = previous (Mar 2026),
before that = prev-prev (Dec 2025).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analyze_single_stock as a

SCREENER_QUARTERS_HTML = """
<html><body>
<section id="quarters">
  <table class="data-table">
    <thead><tr><th></th><th>Sep 2025</th><th>Dec 2025</th><th>Mar 2026</th><th>Jun 2026</th></tr></thead>
    <tbody>
      <tr><th>Sales +</th><td>11,009</td><td>11,164</td><td>9,442</td><td>5,554</td></tr>
      <tr><th>Expenses +</th><td>9,500</td><td>9,600</td><td>8,400</td><td>4,900</td></tr>
      <tr><th>Net Profit +</th><td>806</td><td>848</td><td>1,338</td><td>1,133</td></tr>
      <tr><th>EPS in Rs</th><td>2.1</td><td>2.2</td><td>3.5</td><td>3.0</td></tr>
    </tbody>
  </table>
</section>
</body></html>
"""


class ScreenerQuarterlyTests(unittest.TestCase):
    def test_parse_cur_and_prev(self):
        scr = a._parse_screener_quarters(SCREENER_QUARTERS_HTML)
        self.assertIn("cur", scr)
        self.assertIn("prev", scr)
        self.assertEqual(scr["cur"]["label"], "Jun 2026")
        self.assertEqual(scr["prev"]["label"], "Mar 2026")
        # Jun 2026 vs Mar 2026
        self.assertAlmostEqual(scr["cur"]["sales_qoq"], round((5554 - 9442) / 9442 * 100, 1), places=1)
        self.assertAlmostEqual(scr["cur"]["net_qoq"], round((1133 - 1338) / 1338 * 100, 1), places=1)
        # Mar 2026 vs Dec 2025
        self.assertAlmostEqual(scr["prev"]["sales_qoq"], round((9442 - 11164) / 11164 * 100, 1), places=1)
        self.assertAlmostEqual(scr["prev"]["net_qoq"], round((1338 - 848) / 848 * 100, 1), places=1)

    def test_sf_num_handles_formats(self):
        self.assertEqual(a._sf_num("11,164"), 11164.0)
        self.assertEqual(a._sf_num("10%"), 10.0)
        self.assertIsNone(a._sf_num("—"))
        self.assertIsNone(a._sf_num(""))

    def test_missing_section_returns_empty(self):
        scr = a._parse_screener_quarters("<html><body></body></html>")
        self.assertEqual(scr, {})

    def test_too_few_columns_empty(self):
        html = """
        <section id="quarters"><table>
          <thead><tr><th></th><th>Mar 2026</th><th>Jun 2026</th></tr></thead>
          <tbody><tr><th>Sales +</th><td>9,442</td><td>5,554</td></tr></tbody>
        </table></section>
        """
        self.assertEqual(a._parse_screener_quarters(html), {})


class FundamentalRatingTests(unittest.TestCase):
    def test_strong_quarter_scores_high(self):
        stars = a.fundamental_stars(25.0, 40.0, roe=24.0, de=0.2, pe=15.0)
        self.assertEqual(stars, 5)  # 3 +1 sales +1 net +1 structure(3 strong)

    def test_weak_quarter_scores_low(self):
        stars = a.fundamental_stars(-15.0, -20.0, roe=5.0, de=2.0, pe=60.0)
        self.assertEqual(stars, 1)  # 3 -1 sales -1 net -1 structure(3 weak)

    def test_clamped_to_range(self):
        self.assertEqual(a.fundamental_stars(50.0, 50.0, roe=30.0, de=0.1, pe=10.0), 5)
        self.assertEqual(a.fundamental_stars(-50.0, -50.0, roe=2.0, de=3.0, pe=80.0), 1)

    def test_neutral_missing_inputs(self):
        self.assertEqual(a.fundamental_stars(None, None), 3)

    def test_petronet_style_weakening(self):
        # Jun 2026: sales -41.2, net -15.3 → current
        # Mar 2026: sales -15.4, net +57.8 → prev (was much better)
        structural = {"roe": 20.4, "de": 0.11, "pe": 10.3}
        cur = a.fundamental_stars(-41.2, -15.3, **structural)
        prev = a.fundamental_stars(-15.4, 57.8, **structural)
        self.assertLess(cur, prev)
        self.assertEqual(a.rating_trend(prev, cur), "⬇ WEAKENING")

    def test_trend_labels(self):
        self.assertEqual(a.rating_trend(3, 4), "⬆ IMPROVING")
        self.assertEqual(a.rating_trend(4, 3), "⬇ WEAKENING")
        self.assertEqual(a.rating_trend(4, 4), "➡ STABLE")


if __name__ == "__main__":
    unittest.main()
