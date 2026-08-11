import os
import tempfile
import unittest
from pathlib import Path

# Keep import-time logs and state out of the repository.
_TEMP_ROOT = tempfile.TemporaryDirectory()
os.environ.setdefault("ALPHA_OUTPUT_DIR", str(Path(_TEMP_ROOT.name) / "output"))
os.environ.setdefault("ALPHA_STATE_DIR", str(Path(_TEMP_ROOT.name) / "state"))

import alpha_scanner as alpha


QUARTER_HTML = """
<section id="quarters">
  <table>
    <thead><tr>
      <th></th><th>Mar 2025</th><th>Jun 2025</th><th>Sep 2025</th>
      <th>Dec 2025</th><th>Mar 2026</th>
    </tr></thead>
    <tbody>
      <tr><td>Sales +</td><td>100</td><td>110</td><td>120</td><td>130</td><td>180</td></tr>
      <tr><td>Operating Profit</td><td>10</td><td>12</td><td>13</td><td>15</td><td>36</td></tr>
      <tr><td>OPM %</td><td>10%</td><td>11%</td><td>11%</td><td>12%</td><td>20%</td></tr>
      <tr><td>Net Profit +</td><td>5</td><td>7</td><td>8</td><td>9</td><td>15</td></tr>
      <tr><td>EPS in Rs</td><td>1</td><td>1.4</td><td>1.6</td><td>1.8</td><td>3</td></tr>
    </tbody>
  </table>
</section>
"""


class AlphaScannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        alpha.Config.OUTPUT_DIR = str(root / "output")
        alpha.Config.STATE_DIR = str(root / "state")
        alpha.Config.DB_PATH = str(root / "state" / "alpha.db")
        alpha.Config.LOG_PATH = str(root / "output" / "alpha.log")
        alpha.Config.TV_FILE_5STAR = str(root / "output" / "five.txt")
        alpha.Config.TV_FILE_4STAR = str(root / "output" / "four.txt")
        alpha.Config.TV_FILE_ALL = str(root / "output" / "all.txt")
        alpha.Config.LATEST_ALERTS_PATH = str(root / "output" / "latest.json")
        Path(alpha.Config.OUTPUT_DIR).mkdir(parents=True, exist_ok=True)
        Path(alpha.Config.STATE_DIR).mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_screener_quarter_parser_uses_latest_and_year_ago(self):
        parser = alpha.QuarterlyResultParser(
            alpha.NSESession(), alpha.BSESession()
        )
        quarter = parser._parse_screener_html(QUARTER_HTML)
        self.assertTrue(quarter.parsed_successfully)
        self.assertEqual(quarter.revenue, 180)
        self.assertEqual(quarter.revenue_prev_year, 100)
        self.assertEqual(quarter.net_profit, 15)
        self.assertEqual(quarter.net_profit_prev_year, 5)
        self.assertEqual(quarter.quarter, "Q4FY26")

    def test_rating_and_database_keep_tv_symbol(self):
        financials = alpha.QuarterlyNumbers(
            revenue=180,
            revenue_prev_year=100,
            net_profit=15,
            net_profit_prev_year=5,
            operating_profit=36,
            operating_profit_prev_year=10,
            opm_pct=20,
            opm_prev_year=10,
            revenue_growth_yoy=80,
            profit_growth_yoy=200,
            opm_change_bps=1000,
            parsed_successfully=True,
        )
        result = alpha.FinancialResult(
            company_name="Example Ltd",
            symbol="EXAMPLE",
            financials=financials,
            tv_symbol="NSE:EXAMPLE",
        )
        result = alpha.AlphaRatingEngine().rate(result)
        self.assertEqual(result.star_rating, 5)

        database = alpha.Database()
        database.save(result)
        self.assertEqual(
            database.get_active_tv_symbols(30), {"NSE:EXAMPLE": 5}
        )
        database.conn.close()

    def test_watchlist_payload_has_separate_four_and_five_star_sections(self):
        manager = alpha.TradingViewManager()
        manager._watchlists = {
            5: {"NSE:FIVE"},
            4: {"NSE:FIVE", "BSE:400001"},
        }
        payload = manager._managed_payload()
        self.assertIn("###5-STAR ULTRA ALPHA", payload)
        self.assertIn("###4-STAR HIGH ALPHA", payload)
        self.assertEqual(payload.count("NSE:FIVE"), 1)
        self.assertEqual(payload.count("BSE:400001"), 1)

    def test_symbol_normalisation(self):
        normalise = alpha.TradingViewManager._normalise_symbol
        self.assertEqual(normalise("ABC.NS"), "NSE:ABC")
        self.assertEqual(normalise("500001.BO"), "BSE:500001")
        self.assertEqual(normalise("nse:xyz"), "NSE:XYZ")
        self.assertIsNone(normalise("###heading"))


if __name__ == "__main__":
    unittest.main()
