import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

# Keep import-time logs and state out of the repository.
_TEMP_ROOT = tempfile.TemporaryDirectory()
os.environ.setdefault("ALPHA_OUTPUT_DIR", str(Path(_TEMP_ROOT.name) / "output"))
os.environ.setdefault("ALPHA_STATE_DIR", str(Path(_TEMP_ROOT.name) / "state"))

import alpha_scanner as alpha


QUARTER_HTML = """
<section id="top">
<a href="https://www.bseindia.com/stock-share-price/example/EXAMPLEBSE/500001/">BSE: 500001</a>
<div id="top-ratios"><ul>
  <li><span class="name">Market Cap</span><span class="number">1,500</span></li>
  <li><span class="name">Current Price</span><span class="number">250</span></li>
  <li><span class="name">Stock P/E</span><span class="number">20</span></li>
</ul></div></section>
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

OFFICIAL_RESULT_TEXT = """
Statement of Consolidated Unaudited Financial Results for the Quarter ended 30th June 2026
Quarter ended Year ended
30.06.2026 31.03.2026 30.06.2025 31.03.2026
Revenue from operations 632.62 575.12 526.60 2,201.85
Other income 15.61 23.47 6.82 63.06
Finance costs 6.62 9.39 6.54 31.59
Depreciation and amortization expenses 29.94 30.61 31.79 125.12
Profit/ (Loss) before exceptional items and tax (III-IV+V) 48.99 31.15 (9.02) 90.52
Profit/ (Loss) for the period after tax (VIII-IX) 41.47 10.91 (10.47) 252.84
(1) Basic 5.89 1.55 (1.49) 35.91
"""

OFFICIAL_MILLION_RESULT_TEXT = """
STATEMENT OF UNAUDITED CONSOLIDATED FINANCIAL RESULTS FOR THE QUARTER ENDED 30 JUNE 2026
(All amount in INR millions, except for earning per share)
Revenue from operations 2,472.47 3,127.91 1,224.67 6,920.03
Other income 13.68 130.14 38.82 197.75
Finance costs 62.02 50.49 69.31 259.78
Depreciation and amortization expense 127.36 114.25 107.41 466.89
Profit before tax 578.48 1,122.32 93.17 1,349.58
Profit for the Period/ Year 426.47 820.08 66.48 982.00
Basic EPS (INR) 4.18 8.08 0.66 9.68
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
        alpha.Config.OUTCOME_REPORT_PATH = str(root / "output" / "outcomes.json")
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
        self.assertEqual(quarter.current_price, 250)
        self.assertEqual(quarter.stock_pe, 20)
        self.assertEqual(quarter.market_cap_cr, 1500)
        self.assertEqual(quarter.resolved_bse_symbol, "EXAMPLEBSE")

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
            eps_basic=3,
            eps_prev_year=1,
            period_end="Mar 2026",
            parse_source="SCREENER",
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
        self.assertEqual(result.profile_result, "Exceptional Results")
        self.assertTrue(result.exceptional_result)
        self.assertEqual(result.valuation_label, "Valuation N/A")

        database = alpha.Database()
        database.save(result)
        self.assertEqual(
            database.get_active_tv_symbols(30), {"NSE:EXAMPLE": 5}
        )
        database.conn.close()

    def test_compact_star_mapping_and_three_star_inclusion(self):
        self.assertEqual(alpha.display_stars(3), "⭐️")
        self.assertEqual(alpha.display_stars(4), "⭐️⭐️")
        self.assertEqual(alpha.display_stars(5), "⭐️⭐️⭐️")
        self.assertEqual(alpha.display_stars(5, True), "⭐️⭐️⭐️✅")

        financials = alpha.QuarterlyNumbers(
            revenue=125,
            revenue_prev_year=100,
            net_profit=14,
            net_profit_prev_year=10,
            operating_profit=25,
            operating_profit_prev_year=20,
            opm_pct=20,
            opm_prev_year=20,
            revenue_growth_yoy=25,
            profit_growth_yoy=40,
            period_end="Jun 2026",
            parse_source="SCREENER",
            parsed_successfully=True,
        )
        result = alpha.AlphaRatingEngine().rate(
            alpha.FinancialResult(
                company_name="Three Star Ltd",
                symbol="THREESTAR",
                financials=financials,
            )
        )
        self.assertEqual(result.star_rating, 3)
        self.assertEqual(result.profile_result, "Improving Results")

    def test_watchlist_payload_puts_newest_result_first(self):
        manager = alpha.TradingViewManager()
        manager._watchlists = {
            5: {"NSE:FIVE"},
            4: {"NSE:FIVE", "BSE:400001"},
            3: {"NSE:FIVE", "BSE:400001"},
        }
        manager._details = {
            "NSE:FIVE": {
                "result": "Best Results",
                "recognized_on": "11Aug",
                "recognized_at": "2026-08-11T10:00:00+00:00",
                "importance": "⭐️⭐️⭐️",
                "confidence": 96,
                "confidence_grade": "A",
                "price": 100,
                "valuation": "Low valuation",
                "cautions": [],
            },
            "BSE:400001": {
                "result": "Good Results",
                "recognized_on": "11Aug",
                "recognized_at": "2026-08-11T11:00:00+00:00",
                "importance": "⭐️⭐️",
                "confidence": 97,
                "confidence_grade": "A",
                "price": 50,
                "valuation": "Fair valuation",
                "cautions": ["OPM down 200 bps"],
            },
        }
        payload = manager._managed_payload(manager._watchlists[3])
        self.assertRegex(
            payload[0],
            r"^###Top Quarterly Results • Updated: "
            r"\d{2}\.\d{2}\.\d{2} \d{2}:\d{2} IST$",
        )
        self.assertNotIn("AM", payload[0])
        self.assertNotIn("PM", payload[0])
        self.assertFalse(any("For study purposes only" in x for x in payload))
        self.assertFalse(any("LATEST RESULTS" in x for x in payload))
        self.assertIn(
            "###11.08 • ⭐️⭐️⭐️ • BEST • ₹100 • LV • C96A",
            payload,
        )
        self.assertIn(
            "###11.08 • ⭐️⭐️ • GOOD • ₹50 • FV • C97A • ⚠ OPM↓2%",
            payload,
        )
        self.assertEqual(payload.count("NSE:FIVE"), 1)
        self.assertEqual(payload.count("BSE:400001"), 1)
        self.assertLess(payload.index("BSE:400001"), payload.index("NSE:FIVE"))

    def test_exc_only_on_6multib_and_leftovers_on_99allresults(self):
        manager = alpha.TradingViewManager()
        manager._watchlists = {
            5: {"NSE:EXC", "NSE:BEST"},
            4: {"NSE:EXC", "NSE:BEST", "NSE:GOOD"},
            3: {"NSE:EXC", "NSE:BEST", "NSE:GOOD", "NSE:IMP"},
        }
        manager._details = {
            "NSE:EXC": {
                "result": "Exceptional Results",
                "exceptional": True,
                "recognized_on": "12Aug",
                "recognized_at": "2026-08-12T10:00:00+00:00",
                "importance": "⭐️⭐️⭐️✅",
                "confidence": 96,
                "confidence_grade": "A",
                "price": 100,
                "valuation": "Low valuation",
            },
            "NSE:BEST": {
                "result": "Best Results",
                "exceptional": False,
                "recognized_on": "12Aug",
                "recognized_at": "2026-08-12T09:00:00+00:00",
                "importance": "⭐️⭐️⭐️",
                "confidence": 96,
                "confidence_grade": "A",
                "price": 80,
                "valuation": "Fair valuation",
            },
            "NSE:GOOD": {
                "result": "Good Results",
                "exceptional": False,
                "recognized_on": "12Aug",
                "recognized_at": "2026-08-12T08:00:00+00:00",
                "importance": "⭐️⭐️",
                "confidence": 83,
                "confidence_grade": "B",
                "price": 25,
                "valuation": "Valuation N/A",
            },
            "NSE:IMP": {
                "result": "Improving Results",
                "exceptional": False,
                "recognized_on": "12Aug",
                "recognized_at": "2026-08-12T07:00:00+00:00",
                "importance": "⭐️",
                "confidence": 96,
                "confidence_grade": "A",
                "price": 1332,
                "valuation": "Over valuation",
                "cautions": [
                    "Operating cash flow negative",
                    "Promoter holding down 5.0 pp",
                ],
            },
        }
        elite = manager._managed_payload()
        rest = manager._managed_payload(
            manager._rest_symbols(),
            "All Quarterly Results",
            "No other quarterly results",
        )
        self.assertIn("NSE:EXC", elite)
        self.assertNotIn("NSE:BEST", elite)
        self.assertNotIn("NSE:GOOD", elite)
        self.assertNotIn("NSE:IMP", elite)
        self.assertIn(
            "###12.08 • ⭐️⭐️⭐️✅ • EXC • ₹100 • LV • C96A", elite
        )
        self.assertTrue(elite[0].startswith("###Top Quarterly Results"))
        self.assertIn("NSE:BEST", rest)
        self.assertIn("NSE:GOOD", rest)
        self.assertIn("NSE:IMP", rest)
        self.assertNotIn("NSE:EXC", rest)
        self.assertTrue(rest[0].startswith("###All Quarterly Results"))
        self.assertIn(
            "###12.08 • ⭐️ • IMP • ₹1,332 • OV • C96A • ⚠ CFO− • ⚠ Prom↓5%",
            rest,
        )
        summary = manager.get_watchlist_summary()
        self.assertEqual(summary["watchlist_name"], "6MultiB")
        self.assertEqual(summary["all_results_watchlist_name"], "99AllResults")
        self.assertEqual(summary["exc_count"], 1)
        self.assertEqual(summary["all_results_count"], 3)

    def test_compact_caution_rounds_bps_to_percentage(self):
        self.assertEqual(
            alpha.TradingViewManager._short_caution("OPM down 932 bps"),
            "⚠ OPM↓9%",
        )
        self.assertEqual(
            alpha.TradingViewManager._short_caution(
                "Operating cash flow negative"
            ),
            "⚠ CFO−",
        )
        self.assertEqual(
            alpha.TradingViewManager._short_caution("OPM down 563400 bps"),
            "⚠ OPM↓",
        )

    def test_official_pdf_text_is_parsed_before_aggregator_updates(self):
        quarter_parser = alpha.QuarterlyResultParser(
            alpha.NSESession(), alpha.BSESession()
        )
        pdf_parser = alpha.OfficialResultPdfParser(quarter_parser)
        result = pdf_parser._parse_text(
            OFFICIAL_RESULT_TEXT,
            "financial results for the period ended Jun 30, 2026",
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.period_end, "Jun 2026")
        self.assertAlmostEqual(result.revenue, 632.62)
        self.assertAlmostEqual(result.revenue_prev_year, 526.60)
        self.assertAlmostEqual(result.operating_profit, 69.94)
        self.assertAlmostEqual(result.operating_profit_prev_year, 22.49)
        self.assertAlmostEqual(result.net_profit, 41.47)
        self.assertAlmostEqual(result.net_profit_prev_year, -10.47)
        self.assertAlmostEqual(result.eps_basic, 5.89)
        self.assertEqual(result.profit_growth_yoy, 999.0)

    def test_official_pdf_million_units_are_converted_to_crores(self):
        quarter_parser = alpha.QuarterlyResultParser(
            alpha.NSESession(), alpha.BSESession()
        )
        pdf_parser = alpha.OfficialResultPdfParser(quarter_parser)
        result = pdf_parser._parse_text(
            OFFICIAL_MILLION_RESULT_TEXT,
            "financial results for the period ended Jun 30, 2026",
        )
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.revenue, 247.247)
        self.assertAlmostEqual(result.revenue_prev_year, 122.467)
        self.assertAlmostEqual(result.net_profit, 42.647)
        self.assertAlmostEqual(result.net_profit_prev_year, 6.648)
        self.assertGreater(result.revenue_growth_yoy, 100)
        self.assertGreater(result.profit_growth_yoy, 500)

    def test_lagging_financial_table_is_retried(self):
        stale = alpha.QuarterlyNumbers(period_end="Mar 2026")
        current = alpha.QuarterlyNumbers(period_end="Jun 2026")
        filing = (
            "financial results for the period ended Jun 30, 2026"
        )
        self.assertFalse(
            alpha.AlphaScanner._matches_announced_period(stale, filing)
        )
        self.assertTrue(
            alpha.AlphaScanner._matches_announced_period(current, filing)
        )
        self.assertTrue(
            alpha.AlphaScanner._matches_announced_period(stale, "Results")
        )

    def test_recognition_date_is_rendered_in_ist(self):
        self.assertEqual(
            alpha.TradingViewManager.recognition_date_label(
                "2026-08-10T20:00:00+00:00"
            ),
            "11Aug",
        )

    def test_growth_adjusted_valuation_labels(self):
        engine = alpha.AlphaRatingEngine()
        financials = alpha.QuarterlyNumbers(
            stock_pe=70, profit_growth_yoy=120
        )
        self.assertEqual(engine._valuation_label(financials), "Fair valuation")
        financials.stock_pe = 65
        financials.profit_growth_yoy = 40
        self.assertEqual(engine._valuation_label(financials), "Over valuation")
        financials.stock_pe = 12
        self.assertEqual(engine._valuation_label(financials), "Low valuation")

    def test_unchanged_watchlist_skips_tv_write(self):
        scanner = alpha.AlphaScanner()
        scanner.poll_nse = lambda: None
        scanner.poll_bse = lambda: None
        scanner._write_json = lambda: None
        scanner.tv._accounts = [{"label": "one"}, {"label": "two"}]
        scanner.tv._api_mode = True
        scanner.tv.refresh_from_db(scanner.db)
        fingerprint = scanner.tv.managed_fingerprint()
        scanner.db.set_metadata("tv_fingerprint", fingerprint)
        scanner.db.set_metadata(
            "last_tv_sync_at",
            alpha.datetime.now(alpha.timezone.utc).isoformat(),
        )
        original_force = alpha.Config.TV_FORCE_SYNC
        original_dry_run = alpha.Config.TV_DRY_RUN
        alpha.Config.TV_FORCE_SYNC = False
        alpha.Config.TV_DRY_RUN = False
        scanner.tv.sync = lambda *_: self.fail("sync should have been skipped")
        try:
            summary = scanner.run_once(sync_tv=True)
        finally:
            alpha.Config.TV_FORCE_SYNC = original_force
            alpha.Config.TV_DRY_RUN = original_dry_run
            scanner.db.conn.close()
        self.assertTrue(summary["tv_sync_skipped"])
        self.assertFalse(summary["tv_sync_required"])

    def test_database_metadata_round_trip(self):
        database = alpha.Database()
        self.assertEqual(database.get_metadata("missing"), "")
        database.set_metadata("tv_fingerprint", "abc123")
        self.assertEqual(database.get_metadata("tv_fingerprint"), "abc123")
        database.conn.close()

    def test_managed_fingerprint_changes_with_details(self):
        manager = alpha.TradingViewManager()
        manager._watchlists = {
            5: {"NSE:ABC"}, 4: {"NSE:ABC"}, 3: {"NSE:ABC"}
        }
        manager._details = {
            "NSE:ABC": {
                "result": "Best Results",
                "price": 100,
                "valuation": "Low valuation",
            }
        }
        before = manager.managed_fingerprint()
        manager._details["NSE:ABC"]["price"] = 101
        self.assertNotEqual(before, manager.managed_fingerprint())

    def test_only_manual_existing_symbols_are_preserved(self):
        existing = [
            "###ALPHA SCANNER",
            "###5-STAR ULTRA ALPHA",
            "NSE:OLD_MANAGED",
            "###PRESERVED EXISTING SYMBOLS",
            "NSE:MANUAL",
        ]
        self.assertEqual(
            alpha.TradingViewManager._manual_existing_symbols(existing),
            ["NSE:MANUAL"],
        )
        self.assertEqual(
            alpha.TradingViewManager._manual_existing_symbols(["NSE:LEGACY"]),
            ["NSE:LEGACY"],
        )
        merged_header = [
            "###Top Quarterly Results • Updated: 11.08.26 14:34 IST",
            "###11Aug • 5⭐ • Best Results",
            "NSE:OLD_MANAGED",
        ]
        self.assertEqual(
            alpha.TradingViewManager._manual_existing_symbols(merged_header),
            [],
        )
        leftover_header = [
            "###All Quarterly Results • Updated: 12.08.26 21:20 IST",
            "###12.08 • ⭐️⭐️ • GOOD • ₹25 • NA • C83B",
            "NSE:OLD_MANAGED",
        ]
        self.assertEqual(
            alpha.TradingViewManager._manual_existing_symbols(leftover_header),
            [],
        )

    def test_numeric_bse_database_symbol_is_migrated(self):
        financials = alpha.QuarterlyNumbers(parsed_successfully=True)
        result = alpha.FinancialResult(
            company_name="GHV Infra",
            symbol="",
            bse_code="505504",
            financials=financials,
            star_rating=5,
            rating_label="BEST RESULTS",
            tv_symbol="BSE:505504",
            profile_result="Best Results",
            valuation_label="Low valuation",
        )
        database = alpha.Database()
        database.save(result)
        manager = alpha.TradingViewManager()
        manager._resolve_bse_ticker = lambda code: "GHVINFRA"
        manager.refresh_from_db(database)
        self.assertIn("BSE:GHVINFRA", manager._watchlists[5])
        self.assertNotIn("BSE:505504", manager._watchlists[5])
        self.assertEqual(
            database.get_active_tv_symbols(30), {"BSE:GHVINFRA": 5}
        )
        database.conn.close()

    def test_unavailable_nse_symbol_falls_back_to_live_bse_ticker(self):
        result = alpha.FinancialResult(
            company_name="Dharani Sugars",
            symbol="DHARSUGAR",
            bse_code="507442",
            bse_symbol="DHARSUGAR",
        )
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "data": [{"s": "BSE:DHARSUGAR", "d": ["DHARSUGAR"]}]
        }
        with patch("alpha_scanner.requests.post", return_value=response):
            manager = alpha.TradingViewManager()
            self.assertEqual(
                manager.resolve_tv_symbol(result), "BSE:DHARSUGAR"
            )

    def test_telegram_alert_contains_result_narration(self):
        scanner = alpha.AlphaScanner()
        result = alpha.FinancialResult(
            company_name="Example Ltd",
            symbol="EXAMPLE",
            tv_symbol="NSE:EXAMPLE",
            recognized_on="11Aug",
            star_rating=5,
            profile_result="Best Results",
            valuation_label="Low valuation",
            price=100,
            financials=alpha.QuarterlyNumbers(
                revenue_growth_yoy=80,
                profit_growth_yoy=150,
                opm_pct=20,
            ),
        )
        old_token = alpha.Config.TELEGRAM_BOT_TOKEN
        old_chat = alpha.Config.TELEGRAM_CHAT_ID
        alpha.Config.TELEGRAM_BOT_TOKEN = "test-token"
        alpha.Config.TELEGRAM_CHAT_ID = "test-chat"
        response = Mock()
        response.ok = True
        try:
            with patch(
                "alpha_scanner.requests.post", return_value=response
            ) as mocked_post:
                self.assertTrue(scanner._send_telegram_alert(result))
                message = mocked_post.call_args.kwargs["json"]["text"]
        finally:
            alpha.Config.TELEGRAM_BOT_TOKEN = old_token
            alpha.Config.TELEGRAM_CHAT_ID = old_chat
            scanner.db.conn.close()
        self.assertIn("11.08 • ⭐️⭐️⭐️ • BEST", message)
        self.assertIn("NSE:EXAMPLE • Example Ltd", message)

    def test_bse_scrip_code_is_replaced_by_canonical_ticker(self):
        result = alpha.FinancialResult(
            company_name="GHV Infra",
            symbol="",
            bse_code="505504",
            bse_symbol="GHVINFRA",
        )
        self.assertEqual(
            alpha.TradingViewManager._make_tv_symbol(result),
            "BSE:GHVINFRA",
        )
        result.bse_symbol = ""
        self.assertEqual(
            alpha.TradingViewManager._make_tv_symbol(result), ""
        )

    def test_symbol_normalisation(self):
        normalise = alpha.TradingViewManager._normalise_symbol
        self.assertEqual(normalise("ABC.NS"), "NSE:ABC")
        self.assertEqual(normalise("500001.BO"), "BSE:500001")
        self.assertEqual(normalise("nse:xyz"), "NSE:XYZ")
        self.assertIsNone(normalise("###heading"))


if __name__ == "__main__":
    unittest.main()
