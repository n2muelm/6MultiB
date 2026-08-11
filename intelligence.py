"""Research-quality confidence, outcome, order-book and paper-trade engines.

This module intentionally contains no broker API integration. All trade records are
paper trades until an explicit, separately reviewed execution layer is approved.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional


@dataclass
class ConfidenceReport:
    score: int
    grade: str
    source: str
    field_scores: Dict[str, int] = field(default_factory=dict)
    issues: List[str] = field(default_factory=list)


def evaluate_financial_confidence(financials: Any) -> ConfidenceReport:
    """Assign confidence using source quality, completeness and reconciliation."""
    source = str(getattr(financials, "parse_source", "") or "UNKNOWN")
    source_base = {
        "NSE_API": 78,
        "BSE_API": 75,
        "OFFICIAL_EXCHANGE_PDF": 72,
        "SCREENER": 68,
    }.get(source, 55)
    score = source_base
    fields: Dict[str, int] = {}
    issues: List[str] = []

    def add(name: str, passed: bool, points: int, issue: str):
        nonlocal score
        fields[name] = points if passed else 0
        if passed:
            score += points
        else:
            issues.append(issue)

    add("period", bool(getattr(financials, "period_end", "")), 5, "Financial period is unclear")
    add(
        "revenue_pair",
        getattr(financials, "revenue", 0) > 0
        and getattr(financials, "revenue_prev_year", 0) > 0,
        6,
        "Current/year-ago revenue pair is incomplete",
    )
    add(
        "profit_pair",
        getattr(financials, "net_profit", None) is not None
        and getattr(financials, "net_profit_prev_year", None) is not None,
        5,
        "Current/year-ago profit pair is incomplete",
    )
    add(
        "operating_pair",
        getattr(financials, "operating_profit", 0) != 0
        or getattr(financials, "opm_pct", 0) != 0,
        5,
        "Operating profit or margin is unavailable",
    )
    add(
        "eps_pair",
        getattr(financials, "eps_basic", 0) != 0
        or getattr(financials, "eps_prev_year", 0) != 0,
        3,
        "EPS comparison is unavailable",
    )

    revenue = float(getattr(financials, "revenue", 0) or 0)
    operating_profit = float(getattr(financials, "operating_profit", 0) or 0)
    stated_opm = float(getattr(financials, "opm_pct", 0) or 0)
    if revenue > 0 and operating_profit != 0 and stated_opm != 0:
        calculated_opm = operating_profit / revenue * 100
        opm_error = abs(calculated_opm - stated_opm)
        add(
            "opm_reconciliation",
            opm_error <= 0.75,
            4,
            f"OPM does not reconcile ({opm_error:.2f} percentage-point difference)",
        )
    else:
        fields["opm_reconciliation"] = 0

    # Penalize common OCR symptoms without pretending to know the true digit.
    if source == "OFFICIAL_EXCHANGE_PDF":
        previous_opm = float(getattr(financials, "opm_prev_year", 0) or 0)
        if stated_opm > 80 or previous_opm > 80:
            score -= 15
            issues.append("Implausible OPM suggests PDF/OCR column damage")
        if abs(float(getattr(financials, "profit_growth_yoy", 0) or 0)) > 5000:
            score -= 10
            issues.append("Extreme growth requires low-base/manual verification")

    score = max(0, min(100, round(score)))
    grade = "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 50 else "REJECT"
    return ConfidenceReport(score, grade, source, fields, issues)


def apply_confidence_cap(stars: int, confidence: int) -> int:
    """A definitive 5-star/4-star label requires reliable critical fields."""
    if confidence < 50:
        return min(stars, 2)
    if confidence < 75:
        return min(stars, 3)
    if confidence < 85:
        return min(stars, 4)
    return stars


@dataclass
class OrderBookSignal:
    status: str
    amount_cr: float
    execution_months: Optional[int]
    customer: str
    customer_type: str
    annualized_revenue_cr: float
    annual_impact_ratio: float
    total_order_ratio: float
    score: int
    stars: int
    confidence: int
    cautions: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)


class OrderBookEngine:
    """Conservative order classifier. L1/LoI/MoU signals are star-capped."""

    STATUS_RULES = (
        ("SIGNED_CONTRACT", (r"signed\s+(?:a\s+)?contract", r"contract\s+(?:has\s+been\s+)?signed"), 15, 5),
        ("PURCHASE_ORDER", (r"purchase\s+order", r"work\s+order"), 14, 5),
        ("LOA", (r"letter\s+of\s+award", r"\bloa\b"), 12, 4),
        ("LOI", (r"letter\s+of\s+intent", r"\bloi\b"), 8, 4),
        ("L1", (r"lowest\s+bidder", r"\bl1\s+bidder", r"declared\s+l1"), 5, 3),
        ("MOU", (r"memorandum\s+of\s+understanding", r"\bmou\b"), 2, 2),
    )

    def evaluate(self, text: str, ttm_revenue_cr: float = 0.0) -> Optional[OrderBookSignal]:
        normalized = " ".join(text.split())
        status = "UNKNOWN"
        status_points = 0
        star_cap = 2
        for name, patterns, points, cap in self.STATUS_RULES:
            if any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns):
                status, status_points, star_cap = name, points, cap
                break
        if status == "UNKNOWN":
            return None

        amount_cr, amount_evidence = self._extract_amount(normalized)
        if amount_cr <= 0:
            return None
        execution_months, duration_evidence = self._extract_duration(normalized)
        years = max((execution_months or 12) / 12, 0.25)
        annualized = amount_cr / years
        total_ratio = amount_cr / ttm_revenue_cr if ttm_revenue_cr > 0 else 0.0
        annual_ratio = annualized / ttm_revenue_cr if ttm_revenue_cr > 0 else 0.0

        score = status_points
        if annual_ratio >= 1.0:
            score += 20
        elif annual_ratio >= 0.5:
            score += 16
        elif annual_ratio >= 0.25:
            score += 12
        elif annual_ratio > 0:
            score += 6

        if execution_months:
            score += 10 if execution_months <= 24 else 7 if execution_months <= 48 else 3
        customer_type = self._customer_type(normalized)
        score += {"GOVERNMENT": 7, "PSU": 7, "PRIVATE": 5, "EXPORT": 6, "UNKNOWN": 2}[customer_type]
        customer = self._extract_customer(normalized)
        if customer:
            score += 4

        cautions = []
        if not execution_months:
            cautions.append("Execution period not disclosed")
        if not customer:
            cautions.append("Customer not reliably extracted")
        if not re.search(r"margin|ebitda", normalized, re.IGNORECASE):
            cautions.append("Expected margin not disclosed")
        if not re.search(r"advance|milestone|payment", normalized, re.IGNORECASE):
            cautions.append("Working-capital/payment terms not disclosed")
        if status in {"L1", "LOI", "MOU"}:
            cautions.append(f"{status} is not a fully executable signed order")

        confidence = 55 + (15 if amount_evidence else 0) + (10 if execution_months else 0) + (10 if customer else 0)
        confidence = min(95, confidence)
        score = max(0, min(100, score + confidence // 4))
        stars = 5 if score >= 80 else 4 if score >= 65 else 3 if score >= 50 else 2
        stars = min(stars, star_cap)
        evidence = [item for item in (amount_evidence, duration_evidence) if item]
        return OrderBookSignal(
            status=status,
            amount_cr=round(amount_cr, 2),
            execution_months=execution_months,
            customer=customer,
            customer_type=customer_type,
            annualized_revenue_cr=round(annualized, 2),
            annual_impact_ratio=round(annual_ratio, 3),
            total_order_ratio=round(total_ratio, 3),
            score=score,
            stars=stars,
            confidence=confidence,
            cautions=cautions,
            evidence=evidence,
        )

    @staticmethod
    def _extract_amount(text: str) -> tuple[float, str]:
        patterns = (
            r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(crore|crores|cr\b|million|mn\b|billion|bn\b)",
            r"(?:worth|valued\s+at|value\s+of)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)\s*(crore|crores|cr\b|million|mn\b|billion|bn\b)",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if not match:
                continue
            value = float(match.group(1).replace(",", ""))
            unit = match.group(2).lower()
            if unit.startswith(("million", "mn")):
                value *= 0.1
            elif unit.startswith(("billion", "bn")):
                value *= 100
            return value, match.group(0)
        return 0.0, ""

    @staticmethod
    def _extract_duration(text: str) -> tuple[Optional[int], str]:
        match = re.search(r"(?:within|over|for|period\s+of)\s+(\d+(?:\.\d+)?)\s*(months?|years?)", text, re.IGNORECASE)
        if not match:
            return None, ""
        value = float(match.group(1))
        months = round(value * 12) if match.group(2).lower().startswith("year") else round(value)
        return months, match.group(0)

    @staticmethod
    def _customer_type(text: str) -> str:
        lowered = text.lower()
        if any(word in lowered for word in ("government of india", "ministry", "state government", "railways")):
            return "GOVERNMENT"
        if any(word in lowered for word in ("psu", "public sector undertaking", "ntpc", "nhai")):
            return "PSU"
        if any(word in lowered for word in ("export", "overseas", "international customer")):
            return "EXPORT"
        if re.search(r"(?:from|by|with)\s+[A-Z][A-Za-z& .-]{3,60}(?:Ltd|Limited|Inc|LLC|Corp)", text):
            return "PRIVATE"
        return "UNKNOWN"

    @staticmethod
    def _extract_customer(text: str) -> str:
        match = re.search(r"(?:from|by|with)\s+([A-Z][A-Za-z0-9& .()/-]{3,80}?(?:Ltd|Limited|Inc|LLC|Corporation|Ministry|Railways|NHAI|NTPC))\b", text)
        return match.group(1).strip() if match else ""


class OutcomeLedger:
    HORIZONS = (1, 5, 10, 20)

    @staticmethod
    def init_schema(conn):
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS event_ledger (
                event_id TEXT PRIMARY KEY,
                tv_symbol TEXT NOT NULL,
                company TEXT,
                trigger_type TEXT NOT NULL,
                detected_at TEXT NOT NULL,
                initial_stars INTEGER NOT NULL,
                confidence INTEGER NOT NULL,
                entry_price REAL NOT NULL,
                benchmark_symbol TEXT NOT NULL DEFAULT 'NSE:NIFTY'
            );
            CREATE TABLE IF NOT EXISTS outcome_snapshots (
                event_id TEXT NOT NULL,
                snapshot_date TEXT NOT NULL,
                days_elapsed INTEGER NOT NULL,
                price REAL NOT NULL,
                benchmark_price REAL,
                return_pct REAL,
                excess_return_pct REAL,
                PRIMARY KEY(event_id, snapshot_date)
            );
            CREATE TABLE IF NOT EXISTS paper_trades (
                event_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                entry_date TEXT,
                entry_price REAL,
                quantity INTEGER,
                stop_price REAL,
                target_price REAL,
                exit_date TEXT,
                exit_price REAL,
                exit_reason TEXT,
                pnl REAL
            );
            """
        )
        conn.commit()

    @staticmethod
    def register_event(conn, result: Any, confidence: int, trigger_type: str = "RESULT"):
        event_id = str(getattr(result, "result_id", "") or "")
        if not event_id:
            raw = f"{getattr(result, 'tv_symbol', '')}|{getattr(result, 'filing_time', '')}|{trigger_type}"
            import hashlib
            event_id = hashlib.sha256(raw.encode()).hexdigest()[:24]
        detected_at = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT OR IGNORE INTO event_ledger
               (event_id,tv_symbol,company,trigger_type,detected_at,initial_stars,confidence,entry_price)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                event_id,
                getattr(result, "tv_symbol", ""),
                getattr(result, "company_name", ""),
                trigger_type,
                detected_at,
                int(getattr(result, "star_rating", 0)),
                int(confidence),
                float(getattr(result, "price", 0) or 0),
            ),
        )
        conn.execute("INSERT OR IGNORE INTO paper_trades(event_id,status) VALUES(?, 'PENDING')", (event_id,))
        conn.commit()
        return event_id

    @staticmethod
    def snapshot(conn, quotes: Dict[str, float], benchmark_price: float, snapshot_date: str):
        rows = conn.execute("SELECT * FROM event_ledger").fetchall()
        columns = [item[1] for item in conn.execute("PRAGMA table_info(event_ledger)").fetchall()]
        for row in rows:
            event = dict(zip(columns, row))
            price = float(quotes.get(event["tv_symbol"], 0) or 0)
            if price <= 0:
                continue
            detected = datetime.fromisoformat(event["detected_at"]).date()
            current_date = datetime.fromisoformat(snapshot_date).date()
            if current_date.weekday() >= 5:
                continue
            days_elapsed = OutcomeLedger._business_days_between(
                detected, current_date
            )
            initial = float(event["entry_price"] or 0)
            return_pct = ((price / initial) - 1) * 100 if initial > 0 else None
            bench_return = None
            if benchmark_price > 0:
                first_bench = conn.execute(
                    "SELECT benchmark_price FROM outcome_snapshots WHERE event_id=? AND benchmark_price>0 ORDER BY snapshot_date LIMIT 1",
                    (event["event_id"],),
                ).fetchone()
                base_bench = float(first_bench[0]) if first_bench else benchmark_price
                bench_return = ((benchmark_price / base_bench) - 1) * 100
            excess = return_pct - bench_return if return_pct is not None and bench_return is not None else None
            conn.execute(
                """INSERT OR REPLACE INTO outcome_snapshots
                   (event_id,snapshot_date,days_elapsed,price,benchmark_price,return_pct,excess_return_pct)
                   VALUES(?,?,?,?,?,?,?)""",
                (event["event_id"], snapshot_date, days_elapsed, price, benchmark_price, return_pct, excess),
            )
            OutcomeLedger._update_paper_trade(conn, event, price, snapshot_date, days_elapsed)
        conn.commit()

    @staticmethod
    def _business_days_between(start, end) -> int:
        if end <= start:
            return 0
        days = 0
        cursor = start
        from datetime import timedelta
        while cursor < end:
            cursor += timedelta(days=1)
            if cursor.weekday() < 5:
                days += 1
        return days

    @staticmethod
    def _update_paper_trade(conn, event: Dict[str, Any], price: float, date: str, days: int):
        row = conn.execute("SELECT * FROM paper_trades WHERE event_id=?", (event["event_id"],)).fetchone()
        if not row:
            return
        columns = [item[1] for item in conn.execute("PRAGMA table_info(paper_trades)").fetchall()]
        trade = dict(zip(columns, row))
        if trade["status"] == "PENDING" and days >= 1:
            risk = 5000.0
            stop_distance = price * 0.05
            quantity = max(0, math.floor(risk / stop_distance)) if stop_distance > 0 else 0
            conn.execute(
                """UPDATE paper_trades SET status='OPEN',entry_date=?,entry_price=?,quantity=?,stop_price=?,target_price=? WHERE event_id=?""",
                (date, price, quantity, price * 0.95, price * 1.125, event["event_id"]),
            )
        elif trade["status"] == "OPEN":
            reason = None
            if price <= float(trade["stop_price"]):
                reason = "CLOSE_BELOW_STOP"
            elif price >= float(trade["target_price"]):
                reason = "TARGET_REACHED"
            elif days >= 10:
                reason = "MAX_HOLD_10D"
            if reason:
                pnl = (price - float(trade["entry_price"])) * int(trade["quantity"])
                conn.execute(
                    """UPDATE paper_trades SET status='CLOSED',exit_date=?,exit_price=?,exit_reason=?,pnl=? WHERE event_id=?""",
                    (date, price, reason, pnl, event["event_id"]),
                )

    @staticmethod
    def calibration_report(conn) -> Dict[str, Any]:
        report: Dict[str, Any] = {"status": "collecting", "minimum_samples_per_tier": 100, "tiers": {}}
        for stars in (3, 4, 5):
            events = conn.execute("SELECT event_id FROM event_ledger WHERE initial_stars=?", (stars,)).fetchall()
            tier: Dict[str, Any] = {"events": len(events), "horizons": {}}
            for horizon in OutcomeLedger.HORIZONS:
                returns = []
                excess = []
                for (event_id,) in events:
                    row = conn.execute(
                        """SELECT return_pct,excess_return_pct FROM outcome_snapshots
                           WHERE event_id=? AND days_elapsed>=? ORDER BY days_elapsed LIMIT 1""",
                        (event_id, horizon),
                    ).fetchone()
                    if row and row[0] is not None:
                        returns.append(float(row[0]))
                        if row[1] is not None:
                            excess.append(float(row[1]))
                tier["horizons"][f"D{horizon}"] = {
                    "samples": len(returns),
                    "win_rate_pct": round(sum(value > 0 for value in returns) / len(returns) * 100, 1) if returns else None,
                    "mean_return_pct": round(statistics.mean(returns), 2) if returns else None,
                    "median_return_pct": round(statistics.median(returns), 2) if returns else None,
                    "mean_excess_pct": round(statistics.mean(excess), 2) if excess else None,
                }
            report["tiers"][str(stars)] = tier
        if all(report["tiers"][str(stars)]["events"] >= 100 for stars in (3, 4, 5)):
            report["status"] = "ready_for_review"
        return report

    @staticmethod
    def export(conn) -> Dict[str, Any]:
        report = OutcomeLedger.calibration_report(conn)
        paper = conn.execute(
            "SELECT status,COUNT(*),COALESCE(SUM(pnl),0) FROM paper_trades GROUP BY status"
        ).fetchall()
        report["paper_trades"] = {
            status: {"count": count, "pnl": round(float(pnl), 2)}
            for status, count, pnl in paper
        }
        return report
