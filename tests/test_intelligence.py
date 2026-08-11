import sqlite3
import unittest
from dataclasses import dataclass

from intelligence import (
    OrderBookEngine,
    OutcomeLedger,
    apply_confidence_cap,
    evaluate_financial_confidence,
)


@dataclass
class FinancialFixture:
    parse_source: str = "OFFICIAL_EXCHANGE_PDF"
    period_end: str = "Jun 2026"
    revenue: float = 200
    revenue_prev_year: float = 100
    net_profit: float = 30
    net_profit_prev_year: float = 10
    operating_profit: float = 50
    operating_profit_prev_year: float = 20
    opm_pct: float = 25
    opm_prev_year: float = 20
    eps_basic: float = 3
    eps_prev_year: float = 1
    profit_growth_yoy: float = 200


class ConfidenceTests(unittest.TestCase):
    def test_clean_official_result_gets_high_confidence(self):
        report = evaluate_financial_confidence(FinancialFixture())
        self.assertGreaterEqual(report.score, 90)
        self.assertIn(report.grade, {"A", "B"})

    def test_missing_critical_fields_caps_rating(self):
        fixture = FinancialFixture(
            period_end="",
            revenue_prev_year=0,
            operating_profit=0,
            opm_pct=0,
            eps_basic=0,
            eps_prev_year=0,
        )
        report = evaluate_financial_confidence(fixture)
        self.assertLess(report.score, 85)
        self.assertLessEqual(apply_confidence_cap(5, report.score), 4)


class OrderBookTests(unittest.TestCase):
    def setUp(self):
        self.engine = OrderBookEngine()

    def test_confirmed_order_can_reach_high_rating(self):
        text = (
            "The company has signed a contract with National Highways Authority "
            "of India worth Rs. 1,200 crore, to be executed over 18 months. "
            "Milestone payments and an advance are provided. EBITDA margin is 15%."
        )
        signal = self.engine.evaluate(text, ttm_revenue_cr=800)
        self.assertIsNotNone(signal)
        self.assertEqual(signal.status, "SIGNED_CONTRACT")
        self.assertGreaterEqual(signal.stars, 4)
        self.assertGreater(signal.annual_impact_ratio, 0.5)

    def test_l1_is_capped_at_three_stars(self):
        text = "Company declared L1 bidder for an order worth Rs 900 crore over 2 years."
        signal = self.engine.evaluate(text, ttm_revenue_cr=300)
        self.assertIsNotNone(signal)
        self.assertLessEqual(signal.stars, 3)
        self.assertIn("not a fully executable", " ".join(signal.cautions))

    def test_mou_is_capped_at_two_stars(self):
        text = "Signed an MoU with Example Limited valued at INR 2,000 crore for 5 years."
        signal = self.engine.evaluate(text, ttm_revenue_cr=400)
        self.assertIsNotNone(signal)
        self.assertLessEqual(signal.stars, 2)


class OutcomeLedgerTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        OutcomeLedger.init_schema(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_outcomes_and_paper_trade_are_recorded(self):
        class Result:
            result_id = "event-1"
            tv_symbol = "NSE:EXAMPLE"
            company_name = "Example Ltd"
            filing_time = "2026-08-10T10:00:00+00:00"
            star_rating = 5
            price = 100

        OutcomeLedger.register_event(self.conn, Result(), 92, "RESULT")
        self.conn.execute(
            "UPDATE event_ledger SET detected_at='2026-08-10T10:00:00+00:00' WHERE event_id='event-1'"
        )
        self.conn.commit()
        OutcomeLedger.snapshot(
            self.conn,
            {"NSE:EXAMPLE": 103},
            25000,
            "2026-08-11",
        )
        snapshot = self.conn.execute(
            "SELECT days_elapsed,return_pct FROM outcome_snapshots WHERE event_id='event-1'"
        ).fetchone()
        self.assertEqual(snapshot[0], 1)
        self.assertAlmostEqual(snapshot[1], 3.0)
        trade = self.conn.execute(
            "SELECT status,entry_price,stop_price,target_price FROM paper_trades WHERE event_id='event-1'"
        ).fetchone()
        self.assertEqual(trade[0], "OPEN")
        self.assertAlmostEqual(trade[1], 103)
        self.assertAlmostEqual(trade[2], 97.85)
        self.assertAlmostEqual(trade[3], 115.875)

    def test_outcome_horizons_skip_weekends(self):
        from datetime import date
        self.assertEqual(
            OutcomeLedger._business_days_between(
                date(2026, 8, 7), date(2026, 8, 10)
            ),
            1,
        )

    def test_calibration_waits_for_minimum_sample(self):
        report = OutcomeLedger.calibration_report(self.conn)
        self.assertEqual(report["status"], "collecting")
        self.assertEqual(report["minimum_samples_per_tier"], 100)


if __name__ == "__main__":
    unittest.main()
