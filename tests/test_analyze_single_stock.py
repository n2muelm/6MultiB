"""Tests for the Screener.in quarterly parser in analyze_single_stock.py.

PETRONET-style fixture mirrors Screener.in's #quarters table layout:
right-most column = latest quarter (Jun 2026), left of it = previous (Mar 2026).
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
    <thead><tr><th></th><th>Jun 2023</th><th>Sep 2025</th><th>Dec 2025</th><th>Mar 2026</th><th>Jun 2026</th></tr></thead>
    <tbody>
      <tr><th>Sales +</th><td>11,656</td><td>11,009</td><td>11,164</td><td>9,442</td><td>5,554</td></tr>
      <tr><th>Expenses +</th><td>10,474</td><td>9,500</td><td>9,600</td><td>8,400</td><td>4,900</td></tr>
      <tr><th>Net Profit +</th><td>700</td><td>806</td><td>848</td><td>1,338</td><td>1,133</td></tr>
      <tr><th>EPS in Rs</th><td>2.0</td><td>2.1</td><td>2.2</td><td>3.5</td><td>3.0</td></tr>
    </tbody>
  </table>
</section>
</body></html>
"""


class ScreenerQuarterlyTests(unittest.TestCase):
    def test_parse_latest_vs_previous(self):
        rev, net, date = a._parse_screener_quarters(SCREENER_QUARTERS_HTML)
        # Jun 2026 vs Mar 2026
        self.assertEqual(date, "Jun 2026")
        self.assertAlmostEqual(rev, round((5554 - 9442) / 9442 * 100, 1), places=1)
        self.assertAlmostEqual(net, round((1133 - 1338) / 1338 * 100, 1), places=1)

    def test_sf_num_handles_formats(self):
        self.assertEqual(a._sf_num("11,164"), 11164.0)
        self.assertEqual(a._sf_num("10%"), 10.0)
        self.assertIsNone(a._sf_num("—"))
        self.assertIsNone(a._sf_num(""))

    def test_missing_section_returns_sentinel(self):
        rev, net, date = a._parse_screener_quarters("<html><body></body></html>")
        self.assertEqual((rev, net, date), (0.0, 0.0, ""))

    def test_no_sales_row_sentinel(self):
        html = """
        <section id="quarters"><table>
          <thead><tr><th></th><th>Mar 2026</th><th>Jun 2026</th></tr></thead>
          <tbody><tr><th>EPS in Rs</th><td>3.5</td><td>3.0</td></tr></tbody>
        </table></section>
        """
        rev, net, date = a._parse_screener_quarters(html)
        self.assertEqual((rev, net, date), (0.0, 0.0, ""))


if __name__ == "__main__":
    unittest.main()
