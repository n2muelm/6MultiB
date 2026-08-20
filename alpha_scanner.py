# ============================================================
# FILE: main.py
# ALPHA SCANNER v4.0 – WITH TRADINGVIEW WATCHLIST INTEGRATION
#
# What's new in v4.0:
# ✅ Auto-generates TradingView watchlist .txt file
# ✅ Scans only companies with fresh NSE/BSE result filings
# ✅ Syncs the single 4★+ 6MultiB list across TV accounts; legacy 99AllResults is deleted
# ✅ Keeps internal 3★ / 4★ / 5★ results; only ⭐️⭐️⭐️✅ EXC enter 6MultiB
# ✅ Preserves pre-existing/manual TradingView symbols
# ✅ Duplicate filing protection and managed-symbol expiry
# ============================================================

import argparse
import io
import requests

import in_technical
import json
import time
import threading
import sqlite3
import hashlib
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from typing import List, Optional, Dict
from http.server import HTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from pypdf import PdfReader

from intelligence import (
    OrderBookEngine,
    OutcomeLedger,
    apply_confidence_cap,
    evaluate_financial_confidence,
)

# ============================================================
# CONFIGURATION
# ============================================================

class Config:
    """Runtime configuration. Credentials are read only from environment variables."""

    ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

    # Polling / scan window
    NSE_POLL_INTERVAL = int(os.environ.get("NSE_POLL_INTERVAL", "300"))
    BSE_POLL_INTERVAL = int(os.environ.get("BSE_POLL_INTERVAL", "300"))
    SCAN_LOOKBACK_DAYS = max(1, int(os.environ.get("SCAN_LOOKBACK_DAYS", "5")))
    MAX_FILINGS_PER_EXCHANGE = max(
        1, int(os.environ.get("MAX_FILINGS_PER_EXCHANGE", "50"))
    )
    REQUEST_DELAY_SECONDS = float(os.environ.get("REQUEST_DELAY_SECONDS", "0.10"))
    ENABLE_ORDER_BOOK_LOOKUP = os.environ.get(
        "ENABLE_ORDER_BOOK_LOOKUP", "true"
    ).strip().lower() in {"1", "true", "yes", "on"}
    MAX_ORDER_FILINGS = max(
        1, int(os.environ.get("MAX_ORDER_FILINGS", "15"))
    )
    ENABLE_PRICE_LOOKUP = os.environ.get(
        "ENABLE_PRICE_LOOKUP", "false"
    ).strip().lower() in {"1", "true", "yes", "on"}

    # NSE
    NSE_BASE = "https://www.nseindia.com"
    NSE_ANNOUNCEMENTS = f"{NSE_BASE}/api/corporate-announcements"
    # NSE retired the endpoint used by the original v4 script. Screener.in is
    # now the primary quarterly-data source; BSE remains the fallback.
    NSE_FINANCIAL_RESULTS = ""
    NSE_QUOTE = f"{NSE_BASE}/api/quote-equity"

    # BSE
    BSE_BASE = "https://api.bseindia.com/BseIndiaAPI/api"
    BSE_ANNOUNCEMENTS = f"{BSE_BASE}/AnnSubCategoryGetData/w"
    BSE_FINANCIAL = (
        f"{BSE_BASE}/FinancialResult/FinancialResultData"
    )

    # Screener
    SCREENER_URL = "https://www.screener.in/company/{}/"

    # Rating Thresholds
    FIVE_STAR = {"sales": 60, "profit": 120, "margin_bps": 300}
    FOUR_STAR = {"sales": 40, "profit": 70, "margin_bps": 150}
    THREE_STAR = {"sales": 25, "profit": 40, "margin_bps": 0}

    # Order Book
    ORDER_BOOK_EXCEPTIONAL = 5000
    ORDER_BOOK_STRONG = 2000
    ORDER_BOOK_RATIO = 3.0

    # TradingView. Up to ten accounts are supported using TV_SESSIONID,
    # TV_SESSIONID_2, ... and matching TV_SESSIONID_SIGN variables.
    TV_SEPARATOR_MARK = "🔶"
    TV_SEPARATOR_LEN = 22
    TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "6MultiB").strip() or "6MultiB"
    # Legacy second list ("99AllResults") is retired: 4★/5★ now live together on
    # the single 6MultiB list. The name is kept only as a delete target so any
    # stale copy on TradingView is removed permanently.
    TV_LEGACY_ALL_RESULTS_NAME = (
        os.environ.get("TV_WATCHLIST_NAME_ALL", "99AllResults").strip()
        or "99AllResults"
    )
    TV_WATCHLIST_MAX_SYMBOLS = max(
        1, int(os.environ.get("TV_WATCHLIST_MAX_SYMBOLS", "1000"))
    )
    TV_ACCOUNTS_MAX = max(1, int(os.environ.get("TV_ACCOUNTS_MAX", "10")))
    TV_CUSTOM_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/custom/"
    TV_SCANNER_API = "https://scanner.tradingview.com/india/scan"
    TV_PRESERVE_EXISTING = os.environ.get(
        "TV_PRESERVE_EXISTING", "true"
    ).strip().lower() in {"1", "true", "yes", "on"}
    TV_DRY_RUN = os.environ.get("TV_DRY_RUN", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    TV_SYNC_ON_ADD = os.environ.get("TV_SYNC_ON_ADD", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    TV_FORCE_SYNC = os.environ.get("TV_FORCE_SYNC", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    TV_SYNC_MAX_AGE_HOURS = max(
        1, int(os.environ.get("TV_SYNC_MAX_AGE_HOURS", "6"))
    )

    # Files / state
    OUTPUT_DIR = os.environ.get(
        "ALPHA_OUTPUT_DIR", os.path.join(ROOT_DIR, "output")
    )
    STATE_DIR = os.environ.get(
        "ALPHA_STATE_DIR", os.path.join(ROOT_DIR, "state")
    )
    TV_FILE_5STAR = os.path.join(OUTPUT_DIR, "watchlist_5star.txt")
    TV_FILE_4STAR = os.path.join(OUTPUT_DIR, "watchlist_4star.txt")
    TV_FILE_3STAR = os.path.join(OUTPUT_DIR, "watchlist_3star.txt")
    TV_FILE_ALL = os.path.join(OUTPUT_DIR, "watchlist_6MultiB.txt")
    TV_FILE_EXC = os.path.join(OUTPUT_DIR, "watchlist_exc.txt")
    TV_FILE_ALL_RESULTS = os.path.join(OUTPUT_DIR, "watchlist_99AllResults.txt")
    LATEST_ALERTS_PATH = os.path.join(OUTPUT_DIR, "latest_alerts.json")
    OUTCOME_REPORT_PATH = os.path.join(OUTPUT_DIR, "outcome_calibration.json")
    DB_PATH = os.environ.get(
        "ALPHA_DB_PATH", os.path.join(STATE_DIR, "alpha_v4.db")
    )
    LOG_PATH = os.environ.get(
        "ALPHA_LOG_PATH", os.path.join(OUTPUT_DIR, "alpha_v4.log")
    )

    # Auto-remove scanner-managed stocks older than N days. Existing manual
    # symbols are preserved unless TV_PRESERVE_EXISTING=false.
    WATCHLIST_EXPIRY_DAYS = max(
        1, int(os.environ.get("WATCHLIST_EXPIRY_DAYS", "3650"))
    )

    # Optional Telegram delivery for newly qualified results.
    TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    # NSE Headers
    NSE_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": (
            "https://www.nseindia.com/companies-listing/"
            "corporate-filings-announcements"
        ),
    }

    # API Server
    API_PORT = int(os.environ.get("ALPHA_API_PORT", "8080"))


# ============================================================
# LOGGING
# ============================================================

os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
os.makedirs(Config.STATE_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.FileHandler(Config.LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("AlphaV4")


def display_stars(internal_rating: int, exceptional: bool = False) -> str:
    """Uniform ⭐ rating: ⭐⭐⭐ Outstanding/Excellent · ⭐⭐ Good · ⭐ Average · 🔴 Reject.
    (No ✅ suffix — uniform across all repos, APTrade and TV watchlists.)"""
    st = int(internal_rating or 0)
    if st >= 5:
        return "⭐⭐⭐"
    if st == 4:
        return "⭐⭐"
    if st == 3:
        return "⭐"
    return "🔴"


# ============================================================
# DATA MODELS
# ============================================================

@dataclass
class QuarterlyNumbers:
    revenue: float = 0.0
    revenue_prev_year: float = 0.0
    net_profit: float = 0.0
    net_profit_prev_year: float = 0.0
    operating_profit: float = 0.0
    operating_profit_prev_year: float = 0.0
    opm_pct: float = 0.0
    opm_prev_year: float = 0.0
    eps_basic: float = 0.0
    eps_prev_year: float = 0.0
    revenue_growth_yoy: float = 0.0
    profit_growth_yoy: float = 0.0
    opm_change_bps: float = 0.0
    quarter: str = ""
    period_end: str = ""
    resolved_nse_symbol: str = ""
    resolved_bse_symbol: str = ""
    current_price: float = 0.0
    stock_pe: float = 0.0
    market_cap_cr: float = 0.0
    cash_from_operations: float = 0.0
    cash_from_operations_prev: float = 0.0
    promoter_holding: float = 0.0
    promoter_holding_prev: float = 0.0
    parsed_successfully: bool = False
    parse_source: str = ""


@dataclass
class OrderBookData:
    total_order_book_cr: float = 0.0
    new_orders_cr: float = 0.0
    order_to_revenue_ratio: float = 0.0
    revenue_visibility_years: float = 0.0
    export_orders_cr: float = 0.0
    govt_orders_cr: float = 0.0
    order_book_rating: str = ""
    is_exceptional: bool = False
    notable_orders: List[str] = field(default_factory=list)
    detection_confidence: str = "LOW"


@dataclass
class FinancialResult:
    company_name: str
    symbol: str
    bse_code: str = ""
    bse_symbol: str = ""
    source: str = "NSE"
    filing_time: str = ""
    financials: QuarterlyNumbers = field(
        default_factory=QuarterlyNumbers
    )
    order_book: OrderBookData = field(
        default_factory=OrderBookData
    )
    star_rating: int = 0
    rating_label: str = ""
    why_exceptional: str = ""
    exceptional_tags: List[str] = field(default_factory=list)
    gap_up_signal: str = ""
    conviction_level: str = ""
    suggested_action: str = ""
    price: float = 0.0
    market_cap_cr: float = 0.0
    pdf_link: str = ""
    tv_symbol: str = ""  # e.g. "NSE:MAZDOCK"
    profile_result: str = ""
    valuation_label: str = ""
    recognized_on: str = ""
    profile_cautions: List[str] = field(default_factory=list)
    profile_remark: str = ""
    trigger_type: str = "RESULT"
    exceptional_result: bool = False
    data_confidence: int = 0
    data_confidence_grade: str = ""
    confidence_issues: List[str] = field(default_factory=list)
    result_id: str = ""


# ============================================================
# TRADINGVIEW WATCHLIST MANAGER
# ============================================================

class TradingViewManager:
    """Synchronize the single 4★+ 6MultiB list; legacy 99AllResults is deleted."""

    def __init__(self):
        self._accounts = self._load_accounts()
        self._api_mode = bool(self._accounts)
        self._watchlists = {5: set(), 4: set(), 3: set()}
        self._details = {}
        self._load_existing()
        if self._api_mode:
            logger.info(
                "TradingView: API mode enabled for %d account(s)",
                len(self._accounts),
            )
        else:
            logger.warning(
                "TradingView: no account cookies configured; file-only mode"
            )

    @staticmethod
    def _load_accounts() -> list:
        # Account 1 ONLY (user rule: Account 2 keeps just 1Pre + 2Swing)
        accounts = []
        for idx in range(1, 2):
            sid_key = "TV_SESSIONID" if idx == 1 else f"TV_SESSIONID_{idx}"
            sign_key = (
                "TV_SESSIONID_SIGN"
                if idx == 1
                else f"TV_SESSIONID_SIGN_{idx}"
            )
            session_id = os.environ.get(sid_key, "").strip()
            session_sign = os.environ.get(sign_key, "").strip()
            if session_id:
                accounts.append({
                    "label": f"TradingView Account {idx}",
                    "session_id": session_id,
                    "sessionid_sign": session_sign,
                })
        return accounts

    @property
    def configured_account_count(self) -> int:
        return len(self._accounts)

    @staticmethod
    def recognition_date_label(value: str = "") -> str:
        """Return the filter-recognition date in compact IST form, e.g. 11Aug."""
        observed = datetime.now(timezone.utc)
        if value:
            try:
                observed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if observed.tzinfo is None:
                    observed = observed.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
        observed = observed.astimezone(ZoneInfo("Asia/Kolkata"))
        months = (
            "Jan", "Feb", "Mar", "Apr", "May", "Jun",
            "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
        )
        return f"{observed.day}{months[observed.month - 1]}"

    @staticmethod
    def _entry_is_exceptional(entry: dict, rating: int) -> bool:
        if rating < 5 or int(entry.get("data_confidence") or 0) < 85:
            return False
        financials = entry.get("financials") or {}
        sales = float(financials.get("sales_growth_pct") or 0)
        profit = float(financials.get("profit_growth_pct") or 0)
        margin = float(financials.get("margin_change_bps") or 0)
        return (
            (sales >= 50 and profit >= 200)
            or (sales >= 20 and profit >= 500)
            or (sales >= 100 and profit >= 100)
            or (margin >= 1000 and profit >= 200)
        )

    def _new_session(self, account: dict) -> requests.Session:
        session = requests.Session()
        session.headers.update({
            "User-Agent": Config.NSE_HEADERS["User-Agent"],
            "Accept": "application/json",
            "Origin": "https://www.tradingview.com",
            "Referer": "https://www.tradingview.com/",
            "X-Requested-With": "XMLHttpRequest",
        })
        session.cookies.set(
            "sessionid", account["session_id"], domain=".tradingview.com"
        )
        if account.get("sessionid_sign"):
            session.cookies.set(
                "sessionid_sign",
                account["sessionid_sign"],
                domain=".tradingview.com",
            )
        return session

    def add_stock(self, result: FinancialResult):
        # 3-star and below results are stopped entirely: never queued for
        # TradingView (6MultiB) and never alerted on Telegram.
        if result.star_rating < 4:
            logger.info(
                "TradingView: skipped %s (%d stars) — below 4-star threshold",
                result.company_name,
                result.star_rating,
            )
            return False
        tv_symbol = result.tv_symbol or self.resolve_tv_symbol(result)
        result.tv_symbol = tv_symbol
        if not tv_symbol:
            logger.warning(
                "TradingView: skipped %s because no canonical ticker resolved",
                result.company_name,
            )
            return False
        if result.star_rating == 5:
            self._watchlists[5].add(tv_symbol)
            self._watchlists[4].add(tv_symbol)
            self._watchlists[3].add(tv_symbol)
        elif result.star_rating == 4:
            self._watchlists[4].add(tv_symbol)
            self._watchlists[3].add(tv_symbol)
        self._details[tv_symbol] = {
            "result": result.profile_result,
            "valuation": result.valuation_label,
            "recognized_at": datetime.now(timezone.utc).isoformat(),
            "recognized_on": result.recognized_on,
            "importance": display_stars(
                result.star_rating, result.exceptional_result
            ),
            "exceptional": bool(result.exceptional_result),
            "confidence": result.data_confidence,
            "confidence_grade": result.data_confidence_grade,
            "trigger_type": result.trigger_type,
            "cautions": result.profile_cautions,
            "remark": result.profile_remark,
            "price": result.price,
        }
        destination = Config.TV_WATCHLIST_NAME
        logger.info(
            "TradingView: queued %s for %s (%s)",
            tv_symbol,
            destination,
            "EXC" if result.exceptional_result else (
                "5-star" if result.star_rating == 5 else
                "4-star" if result.star_rating == 4 else "3-star"
            ),
        )
        self._update_files()
        if Config.TV_SYNC_ON_ADD and self._api_mode:
            self.sync()
        return True

    @staticmethod
    def _resolve_bse_ticker(bse_code: str) -> str:
        """Resolve a six-digit BSE code to TradingView's canonical ticker."""
        for suffix in ("consolidated/", ""):
            try:
                response = requests.get(
                    Config.SCREENER_URL.format(bse_code) + suffix,
                    headers={"User-Agent": Config.NSE_HEADERS["User-Agent"]},
                    timeout=10,
                )
                if not response.ok:
                    continue
                soup = BeautifulSoup(response.text, "html.parser")
                top = soup.find(id="top")
                if not top:
                    continue
                for link in top.select(
                    'a[href*="bseindia.com/stock-share-price"]'
                ):
                    parts = [
                        part for part in link.get("href", "").split("/")
                        if part
                    ]
                    if len(parts) >= 2:
                        ticker = parts[-2].strip().upper()
                        if re.fullmatch(r"[A-Z0-9&_-]+", ticker):
                            return ticker
            except requests.RequestException:
                continue
        return ""

    @staticmethod
    def _tradingview_available(symbols) -> set:
        candidates = sorted({symbol for symbol in symbols if symbol})
        if not candidates:
            return set()
        try:
            response = requests.post(
                Config.TV_SCANNER_API,
                json={
                    "symbols": {"tickers": candidates},
                    "columns": ["name", "description", "close", "exchange"],
                },
                headers={"User-Agent": Config.NSE_HEADERS["User-Agent"]},
                timeout=20,
            )
            if response.ok:
                return {
                    row.get("s")
                    for row in response.json().get("data", [])
                    if row.get("s")
                }
        except requests.RequestException:
            pass
        return None

    @staticmethod
    def tradingview_quotes(symbols) -> Dict[str, float]:
        candidates = sorted({symbol for symbol in symbols if symbol})
        if not candidates:
            return {}
        try:
            response = requests.post(
                Config.TV_SCANNER_API,
                json={
                    "symbols": {"tickers": candidates},
                    "columns": ["close"],
                },
                headers={"User-Agent": Config.NSE_HEADERS["User-Agent"]},
                timeout=20,
            )
            if response.ok:
                return {
                    row["s"]: float(row["d"][0])
                    for row in response.json().get("data", [])
                    if row.get("s") and row.get("d") and row["d"][0]
                }
        except (requests.RequestException, TypeError, ValueError):
            pass
        return {}

    def resolve_tv_symbol(self, result: FinancialResult) -> str:
        candidates = []
        symbol = result.symbol.strip().upper()
        if symbol and symbol != "UNKNOWN":
            candidates.append(f"NSE:{symbol}")
        bse_symbol = result.bse_symbol.strip().upper()
        if bse_symbol:
            candidates.append(f"BSE:{bse_symbol}")
        available = self._tradingview_available(candidates)
        if available is None:
            logger.warning("TradingView symbol validation request failed")
            return ""
        for candidate in candidates:
            if candidate in available:
                return candidate
        logger.warning(
            "TradingView has no live symbol for %s (%s)",
            result.company_name,
            ", ".join(candidates) or "no candidates",
        )
        return ""

    def refresh_from_db(self, db):
        """Rebuild managed sets and migrate unavailable exchange symbols."""
        entries = db.get_active_watchlist_entries(
            Config.WATCHLIST_EXPIRY_DAYS
        )
        available_symbols = self._tradingview_available(entries.keys())
        if available_symbols is None:
            available_symbols = set(entries.keys())
        self._watchlists = {5: set(), 4: set(), 3: set()}
        self._details = {}
        for stored_symbol, entry in entries.items():
            symbol = stored_symbol
            numeric_bse = re.fullmatch(r"BSE:(\d{6})", symbol)
            if numeric_bse or symbol not in available_symbols:
                identifier = (
                    numeric_bse.group(1) if numeric_bse
                    else str(entry.get("bse_code") or entry.get("symbol") or "")
                )
                ticker = (
                    str(entry.get("bse_symbol", "")).strip().upper()
                    or self._resolve_bse_ticker(identifier)
                )
                replacement = f"BSE:{ticker}" if ticker else ""
                replacement_available = self._tradingview_available([replacement])
                if (
                    not replacement
                    or replacement_available is None
                    or replacement not in replacement_available
                ):
                    logger.warning(
                        "Skipping unavailable TradingView symbol %s",
                        stored_symbol,
                    )
                    continue
                symbol = replacement
                entry["tv_symbol"] = symbol
                entry["bse_symbol"] = ticker
                db.migrate_tv_symbol(stored_symbol, symbol, ticker)
                logger.info(
                    "Migrated TradingView symbol %s → %s",
                    stored_symbol,
                    symbol,
                )

            rating = int(entry.get("rating", {}).get("stars", 0))
            if rating >= 5:
                self._watchlists[5].add(symbol)
                self._watchlists[4].add(symbol)
                self._watchlists[3].add(symbol)
            elif rating >= 4:
                self._watchlists[4].add(symbol)
                self._watchlists[3].add(symbol)
            else:
                # 3-star and below: never re-adopted — they are dropped from
                # the managed watchlists on the next sync.
                continue
            profile = dict(entry.get("profile") or {})
            profile["price"] = entry.get("price", 0)
            profile["recognized_at"] = (
                profile.get("recognized_at") or entry.get("_created_at", "")
            )
            profile["recognized_on"] = (
                profile.get("recognized_on")
                or self.recognition_date_label(profile["recognized_at"])
            )
            exceptional = bool(
                entry.get("exceptional_result")
                or profile.get("exceptional")
                or self._entry_is_exceptional(entry, rating)
            )
            if exceptional:
                profile["result"] = "Exceptional Results"
                profile["exceptional"] = True
            elif rating == 3 and profile.get("result") in {
                "Not selected", "", None
            }:
                profile["result"] = "Improving Results"
            profile["importance"] = display_stars(rating, exceptional)
            self._details[symbol] = profile
        self._update_files()

    def remove_stale_stocks(self, db):
        stale = set(db.get_stale_tv_symbols(Config.WATCHLIST_EXPIRY_DAYS))
        for symbol in stale:
            self._watchlists[5].discard(symbol)
            self._watchlists[4].discard(symbol)
            self._watchlists[3].discard(symbol)
            self._details.pop(symbol, None)
        if stale:
            self._update_files()
        return stale

    def _is_exceptional_symbol(self, symbol: str) -> bool:
        detail = self._details.get(symbol) or {}
        return bool(
            detail.get("exceptional")
            or detail.get("result") == "Exceptional Results"
        )

    def _exc_symbols(self) -> set:
        return {
            symbol for symbol in self._watchlists[3]
            if self._is_exceptional_symbol(symbol)
        }

    def _rest_symbols(self) -> set:
        # 4★/5★ leftovers (formerly 99AllResults) now live on the same 6MultiB list.
        return self._watchlists[4] - self._exc_symbols()

    def get_watchlist_summary(self) -> dict:
        exc = self._exc_symbols()
        rest = self._rest_symbols()
        return {
            "watchlist_name": Config.TV_WATCHLIST_NAME,
            "legacy_all_results_name": Config.TV_LEGACY_ALL_RESULTS_NAME,
            "account_count": len(self._accounts),
            "exc_count": len(exc),
            "all_results_count": 0,
            "best_results_count": len(self._watchlists[5] - exc),
            "good_results_count": len(
                self._watchlists[4] - self._watchlists[5]
            ),
            "improving_results_count": len(
                self._watchlists[3] - self._watchlists[4]
            ),
            "five_star_count": len(self._watchlists[5]),
            "four_star_count": len(self._watchlists[4] - self._watchlists[5]),
            "three_star_count": len(self._watchlists[3] - self._watchlists[4]),
            "total_count": len(self._watchlists[3]),
            "exc_symbols": sorted(exc),
            "all_results_symbols": sorted(rest),
            "five_star_symbols": sorted(self._watchlists[5]),
            "four_star_symbols": sorted(
                self._watchlists[4] - self._watchlists[5]
            ),
            "three_star_symbols": sorted(
                self._watchlists[3] - self._watchlists[4]
            ),
            "files": {
                "5star": Config.TV_FILE_5STAR,
                "4star": Config.TV_FILE_4STAR,
                "3star": Config.TV_FILE_3STAR,
                "exc": Config.TV_FILE_EXC,
                "all_results": Config.TV_FILE_ALL_RESULTS,
                "all": Config.TV_FILE_ALL,
            },
            "api_mode": self._api_mode,
            "dry_run": Config.TV_DRY_RUN,
            "last_updated": datetime.now(timezone.utc).isoformat(),
        }

    def _update_files(self):
        try:
            os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
            self._write_watchlist_file(
                Config.TV_FILE_5STAR,
                self._watchlists[5],
                "TOP QUARTERLY RESULTS - BEST RESULTS",
            )
            self._write_watchlist_file(
                Config.TV_FILE_4STAR,
                self._watchlists[4] - self._watchlists[5],
                "TOP QUARTERLY RESULTS - GOOD RESULTS",
            )
            self._write_watchlist_file(
                Config.TV_FILE_3STAR,
                self._watchlists[3] - self._watchlists[4],
                "TOP QUARTERLY RESULTS - WATCH RESULTS",
            )
            self._write_watchlist_file(
                Config.TV_FILE_EXC,
                self._exc_symbols(),
                f"TOP QUARTERLY RESULTS - {Config.TV_WATCHLIST_NAME} EXC",
            )
            self._write_watchlist_file(
                Config.TV_FILE_ALL_RESULTS,
                self._rest_symbols(),
                f"ALL QUARTERLY RESULTS - {Config.TV_LEGACY_ALL_RESULTS_NAME}",
            )
            self._write_watchlist_file(
                Config.TV_FILE_ALL,
                self._exc_symbols(),
                f"TOP QUARTERLY RESULTS - {Config.TV_WATCHLIST_NAME}",
            )
        except Exception as exc:
            logger.error("Watchlist file write failed: %s", exc)

    def _symbols_newest_first(self, symbols) -> List[str]:
        def sort_key(symbol: str):
            detail = self._details.get(symbol, {})
            raw_time = str(detail.get("recognized_at", ""))
            try:
                observed = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                if observed.tzinfo is None:
                    observed = observed.replace(tzinfo=timezone.utc)
                timestamp = observed.timestamp()
            except (TypeError, ValueError):
                timestamp = 0.0
            importance = (
                5 if symbol in self._watchlists[5]
                else 4 if symbol in self._watchlists[4]
                else 3
            )
            return timestamp, importance, symbol

        return sorted(symbols, key=sort_key, reverse=True)

    def _write_watchlist_file(self, filepath: str, symbols: set, title: str):
        os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as handle:
            handle.write(f"###{title}\n")
            handle.write(f"{self._tv_separator(0)}\n")
            for symbol in self._symbols_newest_first(symbols):
                handle.write(f"{self._detail_comment(symbol)}\n")
                handle.write(f"{symbol}\n")

    def _load_existing(self):
        for rating, filepath in (
            (5, Config.TV_FILE_5STAR),
            (4, Config.TV_FILE_4STAR),
            (3, Config.TV_FILE_3STAR),
        ):
            if not os.path.exists(filepath):
                continue
            with open(filepath, "r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line and not line.startswith("###") and ":" in line:
                        self._watchlists[rating].add(line)

    @staticmethod
    def _compact_date(value: str) -> str:
        match = re.fullmatch(r"(\d{1,2})([A-Za-z]{3})", str(value or ""))
        if not match:
            return str(value or "")
        months = {
            "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
            "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
            "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
        }
        month = months.get(match.group(2).title())
        return f"{int(match.group(1)):02d}.{month}" if month else value

    @staticmethod
    def _short_result(value: str) -> str:
        return {
            "Exceptional Results": "EXC",
            "Best Results": "BEST",
            "Good Results": "GOOD",
            "Improving Results": "IMP",
        }.get(value, value)

    @staticmethod
    def _short_valuation(value: str) -> str:
        return {
            "Low valuation": "LV",
            "Fair valuation": "FV",
            "High valuation": "HV",
            "Over valuation": "OV",
            "Valuation N/A": "NA",
        }.get(value, value)

    @staticmethod
    def _short_caution(value: str) -> str:
        opm = re.search(r"OPM down ([\d.]+) bps", value, re.IGNORECASE)
        if opm:
            rounded_points = round(float(opm.group(1)) / 100)
            # Extremely large values are usually OCR/sector-format artifacts;
            # keep the warning but suppress a misleading numeric percentage.
            return (
                f"⚠ OPM↓{rounded_points}%"
                if 0 <= rounded_points <= 100
                else "⚠ OPM↓"
            )
        promoter = re.search(
            r"Promoter holding down ([\d.]+) pp", value, re.IGNORECASE
        )
        if promoter:
            return f"⚠ Prom↓{round(float(promoter.group(1)))}%"
        return {
            "Sales down": "⚠ Sales↓",
            "Operating profit down": "⚠ OP↓",
            "Operating cash flow down": "⚠ CFO↓",
            "Operating cash flow negative": "⚠ CFO−",
            "Large cap": "⚠ LargeCap",
        }.get(value, f"⚠ {value}")

    @staticmethod
    def _tv_separator(index: int = 0) -> str:
        """TradingView drops duplicate ### lines, so each bar is a unique length."""
        return "###" + (
            Config.TV_SEPARATOR_MARK * (Config.TV_SEPARATOR_LEN + int(index))
        )

    def _detail_comment(self, symbol: str) -> str:
        detail = self._details.get(symbol, {})
        result_label = detail.get("result") or (
            "Best Results" if symbol in self._watchlists[5]
            else "Good Results" if symbol in self._watchlists[4]
            else "Improving Results"
        )
        recognized_on = self._compact_date(
            detail.get("recognized_on") or self.recognition_date_label()
        )
        exceptional = bool(detail.get("exceptional"))
        importance = detail.get("importance") or display_stars(
            5 if symbol in self._watchlists[5]
            else 4 if symbol in self._watchlists[4]
            else 3,
            exceptional,
        )
        trigger_type = str(detail.get("trigger_type") or "RESULT").upper()
        parts = [recognized_on, importance]
        if trigger_type != "RESULT":
            parts.append(trigger_type)
        parts.append(self._short_result(result_label))
        price = detail.get("price") or 0
        if price:
            price_text = f"{price:,.2f}".rstrip("0").rstrip(".")
            parts.append(f"₹{price_text}")
        valuation = detail.get("valuation")
        if valuation:
            parts.append(self._short_valuation(valuation))
        confidence = detail.get("confidence")
        grade = detail.get("confidence_grade")
        if confidence:
            parts.append(f"C{confidence}{grade}".strip())
        cautions = detail.get("cautions") or []
        parts.extend(self._short_caution(caution) for caution in cautions)
        return "###" + " • ".join(parts)

    def _managed_payload(
        self,
        symbols=None,
        title: str = "Top Quarterly Results",
        empty_note: str = "No ⭐⭐/⭐⭐⭐ quarterly results",
    ) -> list:
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        if symbols is None:
            symbols = self._managed_symbols()
        ranked = self._symbols_newest_first(symbols)[
            : Config.TV_WATCHLIST_MAX_SYMBOLS
        ]
        payload = [
            f"###{title} • Updated: "
            f"{now_ist.strftime('%d.%m.%y %H:%M')} IST",
            self._tv_separator(0),
        ]
        if ranked:
            for symbol in ranked:
                payload.extend([self._detail_comment(symbol), symbol])
        else:
            payload.append(f"###{empty_note}")
        return payload

    def managed_fingerprint(self) -> str:
        """Stable hash of scanner-managed symbols and their displayed details."""
        symbols = sorted(self._watchlists[3])
        content = {
            "managed": sorted(self._managed_symbols()),
            "exc": sorted(self._exc_symbols()),
            "rest": sorted(self._rest_symbols()),
            "best": sorted(self._watchlists[5]),
            "good": sorted(self._watchlists[4] - self._watchlists[5]),
            "watch": sorted(self._watchlists[3] - self._watchlists[4]),
            "details": {
                symbol: self._details.get(symbol, {}) for symbol in symbols
            },
        }
        encoded = json.dumps(
            content, sort_keys=True, separators=(",", ":"), default=str
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def sync(self, remove_symbols=None) -> list:
        """Update the single 6MultiB list (4★+ only) and delete legacy 99AllResults on every account."""
        results = []
        if not self._accounts:
            logger.warning("TradingView sync skipped: no configured accounts")
            return results
        for account in self._accounts:
            results.append(self._sync_account(account))
        return results

    def _list_specs(self) -> list:
        return [
            {
                "name": Config.TV_WATCHLIST_NAME,
                "symbols": self._managed_symbols(),
                "title": "Top Quarterly Results",
                "empty": "No ⭐⭐/⭐⭐⭐ quarterly results",
            }
        ]

    def _managed_symbols(self) -> set:
        """Everything that lands on TradingView: 4★ and 5★ results only."""
        return self._exc_symbols() | self._rest_symbols()

    def _delete_named_list(
        self, session: requests.Session, label: str, watchlists: list, name: str
    ) -> dict:
        """Delete a named watchlist if it still exists on the account."""
        target = next(
            (
                item for item in watchlists
                if str(item.get("name", "")).casefold() == name.casefold()
            ),
            None,
        )
        if target is None:
            return {"name": name, "ok": True, "deleted": False}
        list_id = target.get("id")
        if not list_id:
            return {"name": name, "ok": False, "deleted": False, "error": "no list id"}
        if Config.TV_DRY_RUN:
            return {"name": name, "ok": True, "deleted": False, "dry_run": True}
        try:
            response = session.delete(
                f"{Config.TV_CUSTOM_LIST_API}{list_id}/", timeout=20
            )
        except Exception as exc:
            logger.warning(
                "%s: legacy list '%s' delete failed: %s", label, name, exc
            )
            return {"name": name, "ok": False, "deleted": False, "error": str(exc)}
        if not response.ok:
            logger.warning(
                "%s: legacy list '%s' delete returned HTTP %s",
                label, name, response.status_code,
            )
            return {
                "name": name,
                "ok": False,
                "deleted": False,
                "error": f"HTTP {response.status_code}",
            }
        logger.info("%s: deleted legacy '%s' watchlist", label, name)
        return {"name": name, "ok": True, "deleted": True}

    def _sync_account(self, account: dict) -> dict:
        label = account["label"]
        session = self._new_session(account)
        try:
            response = session.get(Config.TV_CUSTOM_LIST_API, timeout=20)
            if not response.ok:
                raise RuntimeError(f"list request returned HTTP {response.status_code}")
            payload = response.json()
            watchlists = payload if isinstance(payload, list) else []
            list_results = []
            for spec in self._list_specs():
                item = self._replace_named_list(session, label, watchlists, spec)
                list_results.append(item)
                if item.get("created") and item.get("target"):
                    watchlists.append(item["target"])
            legacy = self._delete_named_list(
                session, label, watchlists, Config.TV_LEGACY_ALL_RESULTS_NAME
            )
            ok = bool(list_results) and all(item.get("ok") for item in list_results)
            return {
                "account": label,
                "ok": ok,
                "dry_run": Config.TV_DRY_RUN,
                "lists": [
                    {
                        key: item[key]
                        for key in (
                            "name", "ok", "created", "managed",
                            "preserved", "dry_run", "error",
                        )
                        if key in item
                    }
                    for item in list_results
                ],
                "legacy_deleted": legacy,
            }
        except Exception as exc:
            logger.error("%s: TradingView sync failed: %s", label, exc)
            return {"account": label, "ok": False, "error": str(exc)}
        finally:
            session.close()

    def _replace_named_list(
        self, session: requests.Session, label: str, watchlists: list, spec: dict
    ) -> dict:
        name = spec["name"]
        active = set(spec["symbols"])
        target = next(
            (
                item for item in watchlists
                if str(item.get("name", "")).casefold() == name.casefold()
            ),
            None,
        )
        created = False
        if target is None:
            if Config.TV_DRY_RUN:
                logger.info("%s: dry run would create '%s'", label, name)
                return {
                    "name": name,
                    "ok": True,
                    "dry_run": True,
                    "created": True,
                    "managed": len(active),
                    "preserved": 0,
                }
            create = session.post(
                Config.TV_CUSTOM_LIST_API,
                json={"name": name},
                timeout=20,
            )
            if not create.ok:
                raise RuntimeError(
                    f"create '{name}' returned HTTP {create.status_code}"
                )
            target = create.json()
            target.setdefault("symbols", [])
            created = True

        list_id = target.get("id")
        if not list_id:
            raise RuntimeError(f"TradingView response for '{name}' had no list id")

        existing = target.get("symbols") or []
        preserved = []
        if Config.TV_PRESERVE_EXISTING:
            manual_symbols = self._manual_existing_symbols(existing)
            live_manual = self._tradingview_available(manual_symbols)
            if live_manual is None:
                live_manual = set(manual_symbols)
            for symbol in manual_symbols:
                if (
                    symbol in live_manual
                    and symbol not in active
                    and symbol not in preserved
                ):
                    preserved.append(symbol)

        payload = self._managed_payload(active, spec["title"], spec["empty"])
        if preserved:
            payload.append(self._tv_separator(20))
            payload.append("###PRESERVED EXISTING SYMBOLS")
            payload.extend(sorted(preserved))

        if Config.TV_DRY_RUN:
            logger.info(
                "%s: dry run would update '%s' with %d managed and %d preserved symbols",
                label, name, len(active), len(preserved),
            )
            return {
                "name": name,
                "ok": True,
                "dry_run": True,
                "created": created,
                "managed": len(active),
                "preserved": len(preserved),
                "target": target,
            }

        update_url = f"{Config.TV_CUSTOM_LIST_API}{list_id}/replace/?unsafe=true"
        update = session.post(update_url, json=payload, timeout=20)
        if not update.ok:
            raise RuntimeError(
                f"replace '{name}' returned HTTP {update.status_code}"
            )
        logger.info(
            "%s: updated '%s' (%d managed, %d preserved)",
            label, name, len(active), len(preserved),
        )
        return {
            "name": name,
            "ok": True,
            "created": created,
            "managed": len(active),
            "preserved": len(preserved),
            "target": target,
        }

    @classmethod
    def _manual_existing_symbols(cls, existing: list) -> List[str]:
        """Preserve manual items, not symbols managed by an earlier scan."""
        managed_markers = {"###ALPHA SCANNER", "###TOP QUARTERLY RESULTS", "###ALL QUARTERLY RESULTS"}
        has_managed_section = any(
            isinstance(item, str)
            and any(
                item.strip().upper().startswith(marker)
                for marker in managed_markers
            )
            for item in existing
        )
        preserve_section = not has_managed_section
        symbols = []
        for item in existing:
            if isinstance(item, str) and item.strip().upper() == (
                "###PRESERVED EXISTING SYMBOLS"
            ):
                preserve_section = True
                continue
            if not preserve_section:
                continue
            symbol = cls._normalise_symbol(item)
            if symbol and symbol not in symbols:
                symbols.append(symbol)
        return symbols

    @staticmethod
    def _normalise_symbol(value) -> Optional[str]:
        if not isinstance(value, str):
            return None
        symbol = value.strip().upper()
        if not symbol or symbol.startswith("###"):
            return None
        symbol = symbol.replace(".NS", "").replace(".I", "")
        if symbol.endswith(".BO"):
            return f"BSE:{symbol[:-3]}"
        if symbol.startswith(("NSE:", "BSE:")):
            return symbol
        if re.fullmatch(r"[A-Z0-9&_-]+", symbol):
            return f"NSE:{symbol}"
        return None

    @staticmethod
    def _make_tv_symbol(result: FinancialResult) -> str:
        symbol = result.symbol.strip().upper()
        if symbol and symbol != "UNKNOWN":
            return f"NSE:{symbol}"
        bse_symbol = result.bse_symbol.strip().upper()
        if bse_symbol:
            return f"BSE:{bse_symbol}"
        # Never send a raw numeric BSE scrip code to TradingView: it renders as
        # an unresolved red number instead of a tradable symbol.
        return ""


# ============================================================
# NSE SESSION
# ============================================================

class NSESession:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(Config.NSE_HEADERS)
        self._cookie_time = 0

    def _refresh(self):
        if time.time() - self._cookie_time < 240:
            return
        try:
            self.session.get(Config.NSE_BASE, timeout=10)
            self._cookie_time = time.time()
        except Exception as e:
            logger.error(f"Cookie refresh: {e}")

    def get(self, url, params=None, retries=3):
        for attempt in range(retries):
            try:
                self._refresh()
                time.sleep(0.5)
                r = self.session.get(
                    url, params=params, timeout=15
                )
                if r.status_code == 200:
                    try:
                        return r.json()
                    except Exception:
                        return r.text
                elif r.status_code in (401, 403):
                    self._cookie_time = 0
                    time.sleep(3)
                else:
                    time.sleep(2)
            except Exception as e:
                logger.warning(f"NSE get failed: {e}")
                time.sleep(3)
        return None

    def get_raw(self, url, params=None):
        try:
            self._refresh()
            return self.session.get(url, params=params, timeout=15)
        except Exception:
            return None


class BSESession:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": Config.NSE_HEADERS["User-Agent"],
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.5",
            "Referer": "https://www.bseindia.com/",
            "Origin": "https://www.bseindia.com",
            "Connection": "keep-alive",
        })

    def get(self, url, params=None, retries=3):
        for attempt in range(retries):
            try:
                r = self.session.get(
                    url, params=params, timeout=15
                )
                if r.status_code == 200:
                    return r.json()
                time.sleep(2)
            except Exception as e:
                logger.warning(f"BSE get failed: {e}")
                time.sleep(3)
        return None


# ============================================================
# QUARTERLY RESULT PARSER
# ============================================================

class QuarterlyResultParser:
    """
    Parses real quarterly results from:
    1. NSE Financial Results API
    2. BSE Financial API
    3. Screener.in HTML
    """

    def __init__(self, nse: NSESession, bse: BSESession):
        self.nse = nse
        self.bse = bse
        self.screener = requests.Session()
        self.screener.headers.update({
            "User-Agent": Config.NSE_HEADERS["User-Agent"]
        })
        self._cache = {}

    def parse(
        self, symbol: str, bse_code: str = ""
    ) -> QuarterlyNumbers:
        """Parse quarterly numbers from Screener.in, then BSE fallback."""
        key = f"{symbol}_{bse_code}_{datetime.now().strftime('%Y%m%d')}"
        if (key in self._cache and
                time.time() - self._cache[key]["t"] < 300):
            return self._cache[key]["d"]

        result = QuarterlyNumbers()

        # The original NSE financial-results URL now returns 404. Screener.in
        # provides the current quarter table and is therefore the primary source.
        for identifier in [symbol, bse_code]:
            if not identifier or result.parsed_successfully:
                continue
            parsed = self._from_screener(identifier)
            if parsed:
                result = parsed

        # If Screener has not published the new table yet, leave this filing
        # unseen so a later manual run can retry it. Do not crawl other stocks
        # or call the retired per-company BSE financial endpoint.
        if result.parsed_successfully:
            result = self._calc_growth(result)

        self._cache[key] = {"d": result, "t": time.time()}
        return result

    # ---- NSE ----

    def _from_nse(self, symbol: str) -> Optional[QuarterlyNumbers]:
        try:
            data = self.nse.get(
                Config.NSE_FINANCIAL_RESULTS,
                params={"index": "equities", "symbol": symbol},
            )
            if not data:
                return None

            rows = (
                data if isinstance(data, list)
                else data.get("results", data.get("data", []))
            )
            if not rows or len(rows) < 2:
                return None

            latest = rows[0]
            prev_yr = self._find_yoy(rows, latest)

            q = QuarterlyNumbers()
            q.revenue = self._sf(self._get_revenue(latest))
            q.revenue_prev_year = self._sf(
                self._get_revenue(prev_yr)
            ) if prev_yr else 0

            q.net_profit = self._sf(
                latest.get("netProfit",
                latest.get("proLossAftTax",
                latest.get("pat", 0)))
            )
            q.net_profit_prev_year = self._sf(
                prev_yr.get("netProfit",
                prev_yr.get("proLossAftTax",
                prev_yr.get("pat", 0)))
            ) if prev_yr else 0

            q.operating_profit = self._sf(
                latest.get("operatingProfit",
                latest.get("pbdit", 0))
            )
            q.operating_profit_prev_year = self._sf(
                prev_yr.get("operatingProfit",
                prev_yr.get("pbdit", 0))
            ) if prev_yr else 0

            q.eps_basic = self._sf(
                latest.get("basicEPS",
                latest.get("eps", 0))
            )
            q.eps_prev_year = self._sf(
                prev_yr.get("basicEPS",
                prev_yr.get("eps", 0))
            ) if prev_yr else 0

            if q.revenue > 0:
                q.opm_pct = (q.operating_profit / q.revenue) * 100
            if (prev_yr and q.revenue_prev_year > 0 and
                    q.operating_profit_prev_year > 0):
                q.opm_prev_year = (
                    q.operating_profit_prev_year /
                    q.revenue_prev_year
                ) * 100

            q.period_end = latest.get(
                "re_date", latest.get("toDate", "")
            )
            q.quarter = self._detect_quarter(q.period_end)
            q.parsed_successfully = (
                q.revenue > 0 or q.net_profit != 0
            )
            q.parse_source = "NSE_API"
            return q

        except Exception as e:
            logger.error(f"NSE parse error ({symbol}): {e}")
            return None

    # ---- BSE ----

    def _from_bse(
        self, bse_code: str
    ) -> Optional[QuarterlyNumbers]:
        try:
            data = self.bse.get(
                Config.BSE_FINANCIAL,
                params={"scripcode": bse_code, "flag": "0"},
            )
            if not data:
                return None

            rows = (
                data.get("Table", [])
                if isinstance(data, dict)
                else data
            )
            if not rows:
                return None

            latest = rows[0]
            prev_yr = rows[4] if len(rows) > 4 else (
                rows[-1] if len(rows) > 1 else None
            )

            q = QuarterlyNumbers()
            q.revenue = self._sf(
                latest.get("Income",
                latest.get("NetSales", 0))
            )
            q.net_profit = self._sf(
                latest.get("NetPnL",
                latest.get("NetProfit", 0))
            )
            q.operating_profit = self._sf(
                latest.get("PBDIT",
                latest.get("OperatingProfit", 0))
            )
            q.eps_basic = self._sf(
                latest.get("EPS", latest.get("BasicEPS", 0))
            )

            if prev_yr:
                q.revenue_prev_year = self._sf(
                    prev_yr.get("Income",
                    prev_yr.get("NetSales", 0))
                )
                q.net_profit_prev_year = self._sf(
                    prev_yr.get("NetPnL",
                    prev_yr.get("NetProfit", 0))
                )
                q.operating_profit_prev_year = self._sf(
                    prev_yr.get("PBDIT", 0)
                )
                q.eps_prev_year = self._sf(
                    prev_yr.get("EPS", 0)
                )

            if q.revenue > 0:
                q.opm_pct = (q.operating_profit / q.revenue) * 100
            if (q.revenue_prev_year > 0 and
                    q.operating_profit_prev_year > 0):
                q.opm_prev_year = (
                    q.operating_profit_prev_year /
                    q.revenue_prev_year
                ) * 100

            q.quarter = self._detect_quarter(
                latest.get("ResultDate", "")
            )
            q.parsed_successfully = (
                q.revenue > 0 or q.net_profit != 0
            )
            q.parse_source = "BSE_API"
            return q

        except Exception as e:
            logger.error(f"BSE parse error ({bse_code}): {e}")
            return None

    # ---- SCREENER ----

    def _from_screener(
        self, symbol: str
    ) -> Optional[QuarterlyNumbers]:
        """Parse Screener.in HTML quarterly table."""
        try:
            url = Config.SCREENER_URL.format(symbol)
            for suffix in ["consolidated/", ""]:
                try:
                    r = self.screener.get(
                        url + suffix, timeout=10
                    )
                    if r.status_code == 200:
                        return self._parse_screener_html(
                            r.text
                        )
                except Exception:
                    continue
            return None

        except Exception as e:
            logger.error(f"Screener error ({symbol}): {e}")
            return None

    def _parse_screener_html(
        self, html: str
    ) -> Optional[QuarterlyNumbers]:
        """Extract latest and year-ago values from Screener's quarter table."""
        try:
            soup = BeautifulSoup(html, "html.parser")
            q = QuarterlyNumbers()
            self._populate_screener_metadata(soup, q)
            section = soup.find(id="quarters")
            table = section.find("table") if section else None
            if table is None:
                return q

            headers = [
                cell.get_text(" ", strip=True)
                for cell in table.select("thead th")
            ]
            if len(headers) < 6:
                return q

            rows = {}
            for row in table.select("tbody tr"):
                cells = row.find_all(["th", "td"])
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(" ", strip=True)
                label = label.replace("\xa0", " ").replace("+", "").strip()
                values = [cell.get_text(" ", strip=True) for cell in cells[1:]]
                rows[label.casefold()] = values

            def values_for(*names):
                for name in names:
                    value = rows.get(name.casefold())
                    if value:
                        return value
                return []

            sales = values_for("Sales", "Revenue")
            op = values_for("Operating Profit")
            opm = values_for("OPM %", "OPM")
            profit = values_for("Net Profit")
            eps = values_for("EPS in Rs", "EPS")
            lengths = [len(row) for row in (sales, op, opm, profit, eps) if row]
            if not lengths:
                return None

            latest_idx = min(lengths) - 1
            previous_idx = latest_idx - 4
            if previous_idx < 0:
                return None

            def at(row, index):
                return self._sf(row[index]) if len(row) > index else 0.0

            q.revenue = at(sales, latest_idx)
            q.revenue_prev_year = at(sales, previous_idx)
            q.operating_profit = at(op, latest_idx)
            q.operating_profit_prev_year = at(op, previous_idx)
            q.opm_pct = at(opm, latest_idx)
            q.opm_prev_year = at(opm, previous_idx)
            q.net_profit = at(profit, latest_idx)
            q.net_profit_prev_year = at(profit, previous_idx)
            q.eps_basic = at(eps, latest_idx)
            q.eps_prev_year = at(eps, previous_idx)

            # Header zero is the row label; data headers align with value cells.
            data_headers = headers[1:]
            if len(data_headers) > latest_idx:
                q.period_end = data_headers[latest_idx]
                q.quarter = self._detect_quarter(q.period_end)
            q.parsed_successfully = q.revenue > 0 or q.net_profit != 0
            q.parse_source = "SCREENER"
            return q
        except Exception as exc:
            logger.error("Screener HTML parse error: %s", exc)
            return None

    def _populate_screener_metadata(self, soup, q: QuarterlyNumbers):
        """Populate ticker, CMP and profile fields even if quarters are absent."""
        top = soup.find(id="top")
        if top:
            top_text = top.get_text(" ", strip=True)
            nse_match = re.search(
                r"\bNSE\s*:\s*([A-Z0-9&_-]+)", top_text, re.IGNORECASE
            )
            if nse_match:
                q.resolved_nse_symbol = nse_match.group(1).upper()
            for link in top.select(
                'a[href*="bseindia.com/stock-share-price"]'
            ):
                parts = [
                    part for part in link.get("href", "").split("/") if part
                ]
                if len(parts) >= 2:
                    candidate = parts[-2].strip().upper()
                    if re.fullmatch(r"[A-Z0-9&_-]+", candidate):
                        q.resolved_bse_symbol = candidate
                        break

        top_ratios = {}
        for item in soup.select("#top-ratios li"):
            name_node = item.select_one(".name")
            number_node = item.select_one(".number")
            if name_node and number_node:
                name = name_node.get_text(" ", strip=True).casefold()
                top_ratios[name] = self._sf(
                    number_node.get_text(" ", strip=True)
                )
        q.current_price = top_ratios.get("current price", 0.0)
        q.stock_pe = top_ratios.get("stock p/e", 0.0)
        q.market_cap_cr = top_ratios.get("market cap", 0.0)

        def section_values(section_id, row_name):
            section_node = soup.find(id=section_id)
            section_table = section_node.find("table") if section_node else None
            if section_table is None:
                return []
            for section_row in section_table.select("tbody tr"):
                cells = section_row.find_all(["th", "td"])
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(" ", strip=True)
                label = label.replace("+", "").strip().casefold()
                if label == row_name.casefold():
                    return [
                        self._sf(cell.get_text(" ", strip=True))
                        for cell in cells[1:]
                    ]
            return []

        cash_flow = section_values(
            "cash-flow", "Cash from Operating Activity"
        )
        if cash_flow:
            q.cash_from_operations = cash_flow[-1]
            q.cash_from_operations_prev = (
                cash_flow[-2] if len(cash_flow) > 1 else 0.0
            )
        promoter = section_values("shareholding", "Promoters")
        if promoter:
            q.promoter_holding = promoter[-1]
            q.promoter_holding_prev = (
                promoter[-2] if len(promoter) > 1 else 0.0
            )

    # ---- HELPERS ----

    def _calc_growth(self, q: QuarterlyNumbers) -> QuarterlyNumbers:
        q.revenue_growth_yoy = self._growth(
            q.revenue, q.revenue_prev_year
        )
        q.profit_growth_yoy = self._growth(
            q.net_profit, q.net_profit_prev_year
        )
        q.opm_change_bps = (q.opm_pct - q.opm_prev_year) * 100
        return q

    @staticmethod
    def _growth(curr, prev) -> float:
        if prev == 0:
            return 999.0 if curr > 0 else 0.0
        if prev < 0 and curr > 0:
            return 999.0
        return ((curr - prev) / abs(prev)) * 100

    @staticmethod
    def _get_revenue(row: dict) -> float:
        for key in [
            "turnOver", "income", "totalIncome",
            "revenueFromOperations", "netSales",
            "salesTurnover", "incomeFromOperations",
        ]:
            v = row.get(key, 0)
            if v and float(str(v).replace(",", "") or 0) > 0:
                return float(str(v).replace(",", ""))
        return 0.0

    @staticmethod
    def _find_yoy(rows, latest) -> Optional[dict]:
        try:
            date_str = latest.get("re_date", latest.get("toDate", ""))
            for fmt in ["%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                try:
                    dt = datetime.strptime(
                        str(date_str)[:11], fmt
                    )
                    for r in rows[1:]:
                        rd = r.get(
                            "re_date", r.get("toDate", "")
                        )
                        for f2 in ["%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                            try:
                                rdt = datetime.strptime(
                                    str(rd)[:11], f2
                                )
                                if (rdt.month == dt.month and
                                        dt.year - rdt.year == 1):
                                    return r
                            except Exception:
                                pass
                    break
                except Exception:
                    pass
        except Exception:
            pass
        return rows[4] if len(rows) > 4 else (
            rows[-1] if len(rows) > 1 else None
        )

    @staticmethod
    def _detect_quarter(date_str: str) -> str:
        for fmt in ["%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%b %Y"]:
            try:
                dt = datetime.strptime(str(date_str)[:11].strip(), fmt)
                m = dt.month
                y = dt.year
                if m <= 3:
                    return f"Q4FY{str(y)[2:]}"
                elif m <= 6:
                    return f"Q1FY{str(y+1)[2:]}"
                elif m <= 9:
                    return f"Q2FY{str(y+1)[2:]}"
                else:
                    return f"Q3FY{str(y+1)[2:]}"
            except Exception:
                pass
        return "Q?FY??"

    @staticmethod
    def _sf(v) -> float:
        try:
            if v is None:
                return 0.0
            s = str(v).replace(",", "").replace(
                "%", ""
            ).replace("₹", "").strip()
            if s in ("", "-", "NA", "N/A", "--"):
                return 0.0
            return float(s)
        except Exception:
            return 0.0


# ============================================================
# OFFICIAL EXCHANGE PDF RESULT PARSER
# ============================================================

class OfficialResultPdfParser:
    """Parse newly filed NSE/BSE result PDFs while aggregator tables lag."""

    NUMBER_PATTERN = re.compile(r"\(?-?\d[\d,]*(?:\.\d+)?\)?")

    def __init__(self, quarter_parser: QuarterlyResultParser):
        self.quarter_parser = quarter_parser
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": Config.NSE_HEADERS["User-Agent"],
            "Referer": "https://www.nseindia.com/",
        })

    def extract_pages(self, pdf_url: str, max_pages: int = 12) -> List[str]:
        if not pdf_url or ".pdf" not in pdf_url.lower():
            return []
        response = self.session.get(pdf_url, timeout=(20, 180))
        if not response.ok or len(response.content) > 35 * 1024 * 1024:
            return []
        reader = PdfReader(io.BytesIO(response.content))
        return [
            text for text in (
                (page.extract_text() or "") for page in reader.pages[:max_pages]
            ) if text
        ]

    def parse(
        self, pdf_url: str, announcement_text: str = ""
    ) -> Optional[QuarterlyNumbers]:
        try:
            page_texts = self.extract_pages(pdf_url)
            consolidated = [
                text for text in page_texts
                if re.search(
                    r"Statement\s+of.*?Consolidated.*?Financial\s+Results",
                    text,
                    re.IGNORECASE | re.DOTALL,
                )
                and re.search(r"Quarter\s+Ended", text, re.IGNORECASE)
            ]
            standalone = [
                text for text in page_texts
                if re.search(
                    r"Statement\s+of.*?Standalone.*?Financial\s+Results",
                    text,
                    re.IGNORECASE | re.DOTALL,
                )
                and re.search(r"Quarter\s+Ended", text, re.IGNORECASE)
            ]
            candidates = consolidated or standalone
            for text in candidates:
                parsed = self._parse_text(text, announcement_text)
                if parsed and parsed.parsed_successfully:
                    logger.info(
                        "Parsed fresh financials directly from official filing PDF"
                    )
                    return parsed
        except Exception as exc:
            logger.warning("Official PDF parse failed: %s", exc)
        return None

    def _parse_text(
        self, text: str, announcement_text: str = ""
    ) -> Optional[QuarterlyNumbers]:
        revenue = self._row_values(text, [
            r"\brevenue\s+from\s+operations\b",
            r"\bnet\s+sales\b",
        ])
        if not revenue:
            revenue = self._row_values(text, [r"\btotal\s+income\b"])
        net_profit = self._row_values(text, [
            r"profit\s*/?\s*\(loss\)\s*for\s+the\s+period\s+after\s+tax",
            r"\bprofit\s+for\s+the\s+period",
            r"\bnet\s+profit\b",
        ])
        if not revenue or not net_profit:
            return None

        other_income = self._row_values(text, [r"\bother\s+income\b"])
        finance_cost = self._row_values(text, [
            r"\bfinance\s+costs?\b",
        ])
        depreciation = self._row_values(text, [
            r"\bdepreciation\s+and\s+amortization",
            r"\bdepreciation\b",
        ])
        pbt_before_exceptional = self._row_values(text, [
            r"profit\s*/?\s*\(loss\)\s+before\s+exceptional\s+items\s+and\s+tax",
            r"\bprofit\s+before\s+tax\b",
        ])
        operating_profit = self._row_values(text, [
            r"\boperating\s+profit\b",
        ])
        opm = self._row_values(text, [r"\bopm\s*%"])
        eps = self._row_values(text, [
            r"\(\s*1\s*\)\s*basic\b",
            r"\bbasic\s+eps\b",
        ])

        current_index = 0
        year_ago_index = 2
        if len(revenue) <= year_ago_index or len(net_profit) <= year_ago_index:
            return None

        if re.search(
            r"(?:₹|rs\.?|rupees?|inr).{0,25}(?:in\s+)?lakhs?",
            text,
            re.IGNORECASE,
        ):
            factor = 0.01
        elif re.search(
            r"(?:₹|rs\.?|rupees?|inr).{0,25}(?:in\s+)?mil(?:lions?|tions?)",
            text,
            re.IGNORECASE,
        ):
            factor = 0.10
        else:
            factor = 1.0

        q = QuarterlyNumbers()
        q.revenue = revenue[current_index] * factor
        q.revenue_prev_year = revenue[year_ago_index] * factor
        q.net_profit = net_profit[current_index] * factor
        q.net_profit_prev_year = net_profit[year_ago_index] * factor

        if operating_profit and len(operating_profit) > year_ago_index:
            q.operating_profit = operating_profit[current_index] * factor
            q.operating_profit_prev_year = (
                operating_profit[year_ago_index] * factor
            )
        elif all(
            values and len(values) > year_ago_index
            for values in (
                pbt_before_exceptional,
                other_income,
                finance_cost,
                depreciation,
            )
        ):
            q.operating_profit = (
                pbt_before_exceptional[current_index]
                - other_income[current_index]
                + finance_cost[current_index]
                + depreciation[current_index]
            ) * factor
            q.operating_profit_prev_year = (
                pbt_before_exceptional[year_ago_index]
                - other_income[year_ago_index]
                + finance_cost[year_ago_index]
                + depreciation[year_ago_index]
            ) * factor

        if opm and len(opm) > year_ago_index:
            q.opm_pct = opm[current_index]
            q.opm_prev_year = opm[year_ago_index]
        else:
            if q.revenue:
                q.opm_pct = q.operating_profit / q.revenue * 100
            if q.revenue_prev_year:
                q.opm_prev_year = (
                    q.operating_profit_prev_year
                    / q.revenue_prev_year * 100
                )

        if eps and len(eps) > year_ago_index:
            q.eps_basic = eps[current_index]
            q.eps_prev_year = eps[year_ago_index]

        period_end = self._announced_period_end(announcement_text)
        if not period_end:
            period_end = self._table_period_end(text)
        q.period_end = period_end
        q.quarter = self.quarter_parser._detect_quarter(period_end)
        q.parsed_successfully = q.revenue > 0 or q.net_profit != 0
        q.parse_source = "OFFICIAL_EXCHANGE_PDF"
        return self.quarter_parser._calc_growth(q)

    def _row_values(self, text: str, patterns: List[str]) -> List[float]:
        lines = text.splitlines()
        for index, raw_line in enumerate(lines):
            line = self._normalise_numeric_text(raw_line)
            if not any(re.search(pattern, line, re.IGNORECASE) for pattern in patterns):
                continue
            candidate = line
            values = self._numbers(candidate)
            if len(values) < 3 and index + 1 < len(lines):
                candidate += " " + self._normalise_numeric_text(lines[index + 1])
                values = self._numbers(candidate)
            if len(values) >= 4:
                return values[-4:]
            if len(values) >= 3:
                return values[-3:]
        return []

    def _numbers(self, value: str) -> List[float]:
        numbers = []
        for token in self.NUMBER_PATTERN.findall(value):
            negative = token.startswith("(") and token.endswith(")")
            cleaned = token.strip("()").replace(",", "")
            try:
                number = float(cleaned)
                numbers.append(-number if negative else number)
            except ValueError:
                continue
        return numbers

    @staticmethod
    def _normalise_numeric_text(value: str) -> str:
        value = re.sub(r"(?<=\d)\s*\.\s*(?=\d)", ".", value)
        value = re.sub(r"(?<=\d)\s*,\s*(?=\d)", ",", value)
        return value

    @staticmethod
    def _announced_period_end(text: str) -> str:
        match = re.search(
            r"(?:period|quarter|year)\s+ended\s+"
            r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})",
            text,
            re.IGNORECASE,
        )
        if not match:
            return ""
        return f"{match.group(1)[:3].title()} {match.group(3)}"

    @staticmethod
    def _table_period_end(text: str) -> str:
        match = re.search(
            r"Quarter\s+ended.*?(\d{2})[./-](\d{2})[./-](\d{4})",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return ""
        try:
            date_value = datetime.strptime(
                f"{match.group(1)}-{match.group(2)}-{match.group(3)}",
                "%d-%m-%Y",
            )
            return date_value.strftime("%b %Y")
        except ValueError:
            return ""


# ============================================================
# ORDER BOOK DETECTOR
# ============================================================

class OrderBookDetector:
    """Detects order book data from announcement text."""

    ORDER_KEYWORDS = [
        r"order\s*book\s*(?:stands?\s*at|of|worth)",
        r"total\s*order\s*(?:book|backlog|pipeline)",
        r"outstanding\s*order",
        r"order\s*(?:inflow|intake|received|bagged|secured|won)",
        r"new\s*order(?:s)?\s*(?:of|worth|valued)",
        r"contract\s*(?:awarded|received|won|secured)",
        r"L1\s*(?:status|position|bidder)",
        r"letter\s*of\s*(?:intent|award)",
        r"work\s*order\s*(?:received|awarded)",
        r"TCV\s*of",
        r"deal\s*(?:win|wins|won)",
    ]

    def __init__(self, nse: NSESession):
        self.nse = nse

    def detect(
        self,
        symbol: str,
        announcement_text: str = "",
        revenue: float = 0.0,
    ) -> OrderBookData:
        ob = OrderBookData()

        # The filing text is already available from the exchange feed. Avoid a
        # second per-symbol announcement query unless explicitly enabled.
        texts = [announcement_text]
        if Config.ENABLE_ORDER_BOOK_LOOKUP and symbol:
            texts += self._fetch_recent_announcements(symbol)

        for text in texts:
            if text:
                ob = self._parse_text(text, ob)

        if revenue > 0 and ob.total_order_book_cr > 0:
            ob.order_to_revenue_ratio = (
                ob.total_order_book_cr / (revenue * 4)
            )
            ob.revenue_visibility_years = ob.order_to_revenue_ratio

        ob = self._rate(ob)
        return ob

    def _parse_text(
        self, text: str, ob: OrderBookData
    ) -> OrderBookData:
        t = text.lower()

        if not any(
            re.search(k, t) for k in self.ORDER_KEYWORDS
        ):
            return ob

        # Total order book value
        total_patterns = [
            r"order\s*book\s*(?:of|worth|stands?\s*at)\s*"
            r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*"
            r"(?:cr(?:ore)?s?)",

            r"outstanding\s*order(?:s)?\s*"
            r"(?:of|worth|valued\s*at)\s*"
            r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*"
            r"(?:cr(?:ore)?s?)",
        ]
        for p in total_patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                v = self._pv(m.group(1))
                if v > ob.total_order_book_cr:
                    ob.total_order_book_cr = v

        # New orders
        new_patterns = [
            r"(?:new\s*)?order(?:s)?\s*"
            r"(?:received|bagged|secured|won)\s*"
            r"(?:of|worth|amounting\s*to)?\s*"
            r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*"
            r"(?:cr(?:ore)?s?)",

            r"order\s*inflow\s*(?:of|worth)\s*"
            r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*"
            r"(?:cr(?:ore)?s?)",

            r"TCV\s*of\s*(?:rs\.?|usd|inr|₹)\s*"
            r"([\d,]+(?:\.\d+)?)\s*"
            r"(?:cr(?:ore)?s?|mn|bn|million|billion)",
        ]
        for p in new_patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                ob.new_orders_cr += self._pv(m.group(1))

        # Govt / Export detection
        if any(k in t for k in [
            "defence", "defense", "ministry", "government",
            "psu", "government of india"
        ]):
            ob.govt_orders_cr = ob.new_orders_cr

        if any(k in t for k in [
            "export", "international", "overseas"
        ]):
            ob.export_orders_cr = ob.new_orders_cr

        # Notable entities
        matches = re.findall(
            r"(?:from|by|for|with)\s+"
            r"([A-Z][A-Za-z\s&]{4,50}"
            r"(?:Ltd|Limited|Corp|Ministry|Railways|"
            r"NTPC|NHAI|Army|Navy|DRDO|ISRO))",
            text,
        )
        for m in matches[:3]:
            clean = m.strip()
            if clean not in ob.notable_orders:
                ob.notable_orders.append(clean)

        ob.detection_confidence = (
            "HIGH" if ob.total_order_book_cr > 0
            else "MEDIUM" if ob.new_orders_cr > 0
            else "LOW"
        )
        return ob

    def _fetch_recent_announcements(
        self, symbol: str
    ) -> List[str]:
        texts = []
        try:
            data = self.nse.get(
                Config.NSE_ANNOUNCEMENTS,
                params={
                    "index": "equities",
                    "symbol": symbol,
                    "from_date": (
                        datetime.now() - timedelta(days=30)
                    ).strftime("%d-%m-%Y"),
                    "to_date": datetime.now().strftime("%d-%m-%Y"),
                },
            )
            if data and isinstance(data, list):
                for ann in data[:15]:
                    desc = ann.get("desc", "")
                    sub = ann.get("sub", "")
                    if any(k in (desc + sub).lower() for k in [
                        "order", "contract", "awarded",
                        "L1", "mandate", "deal"
                    ]):
                        texts.append(f"{sub} {desc}")
        except Exception as e:
            logger.debug(f"Ann fetch: {e}")
        return texts

    def _rate(self, ob: OrderBookData) -> OrderBookData:
        score = 0
        if ob.total_order_book_cr >= Config.ORDER_BOOK_EXCEPTIONAL:
            score += 3
        elif ob.total_order_book_cr >= Config.ORDER_BOOK_STRONG:
            score += 2
        if ob.order_to_revenue_ratio >= Config.ORDER_BOOK_RATIO:
            score += 2
        if ob.new_orders_cr > 500:
            score += 1
        if ob.export_orders_cr > 0:
            score += 1
        if ob.govt_orders_cr > 0:
            score += 1

        ob.is_exceptional = score >= 3
        ob.order_book_rating = (
            "🟢 EXCEPTIONAL" if score >= 5
            else "🟡 STRONG" if score >= 3
            else "🔵 MODERATE" if score >= 1
            else "⚪ NO DATA"
        )
        return ob

    @staticmethod
    def _pv(s: str) -> float:
        try:
            return float(s.replace(",", "").strip())
        except Exception:
            return 0.0


# ============================================================
# ALPHA RATING ENGINE
# ============================================================

class AlphaRatingEngine:
    def rate(self, result: FinancialResult) -> FinancialResult:
        f = result.financials
        sg = f.revenue_growth_yoy
        pg = f.profit_growth_yoy
        mg = f.opm_change_bps
        is_turnaround = (
            f.net_profit_prev_year < 0 and f.net_profit > 0
        )
        tags = []
        is5, is4 = False, False

        # 5-Star criteria
        if sg >= 60 and pg >= 120 and mg >= 300:
            is5 = True
            tags.append("ALL-ROUND BLOWOUT 🔥")
        if pg >= 300 and sg >= 15:
            is5 = True
            tags.append("PROFIT EXPLOSION 🚀")
        if sg >= 80 and pg >= 100:
            is5 = True
            tags.append("REVENUE ROCKET 🚀")
        if is_turnaround and sg >= 20:
            is5 = True
            tags.append("MEGA TURNAROUND 🔄")
        if mg >= 1000 and pg >= 100:
            is5 = True
            tags.append("MARGIN EXPLOSION 📈")
        # Selection is based only on quarterly-result figures.

        # 4-Star criteria
        if not is5:
            if sg >= 40 and pg >= 70 and mg >= 150:
                is4 = True
                tags.append("STRONG BEAT")
            if pg >= 100 and sg >= 20:
                is4 = True
                tags.append("HIGH PROFIT GROWTH")
            if is_turnaround and sg >= 10:
                is4 = True
                tags.append("TURNAROUND PLAY 🔄")
            if (f.eps_basic > 0 and f.eps_prev_year > 0 and
                    ((f.eps_basic - f.eps_prev_year) /
                     abs(f.eps_prev_year)) * 100 >= 80):
                is4 = True
                tags.append("EPS SURGE")

        if is5:
            result.star_rating = 5
            result.rating_label = "BEST RESULTS"
            result.conviction_level = "BEST"
            result.suggested_action = "For study purposes only."
        elif is4:
            result.star_rating = 4
            result.rating_label = "GOOD RESULTS"
            result.conviction_level = "GOOD"
            result.suggested_action = "For study purposes only."
        elif sg >= 25 and pg >= 40:
            result.star_rating = 3
            result.rating_label = "IMPROVING RESULTS"
            result.conviction_level = "MODERATE"
            result.suggested_action = "Not selected for 6MultiB."
        else:
            result.star_rating = 2
            result.rating_label = "BELOW RESULT THRESHOLD"
            result.conviction_level = "LOW"
            result.suggested_action = "Not selected for 6MultiB."

        confidence = evaluate_financial_confidence(f)
        result.data_confidence = confidence.score
        result.data_confidence_grade = confidence.grade
        result.confidence_issues = confidence.issues
        provisional_stars = result.star_rating
        result.star_rating = apply_confidence_cap(
            result.star_rating, confidence.score
        )
        if result.star_rating < provisional_stars:
            tags.append(
                f"RATING CAPPED BY DATA CONFIDENCE {confidence.score}%"
            )
            if result.star_rating < 4:
                result.rating_label = "PENDING DATA VERIFICATION"
                result.suggested_action = "Not selected until data confidence improves."
            elif provisional_stars == 5:
                result.rating_label = "GOOD RESULTS • CONFIDENCE-CAPPED"

        result.exceptional_tags = list(dict.fromkeys(tags))
        result.why_exceptional = " | ".join(
            result.exceptional_tags
        )
        self._add_profile_details(result)
        return result

    @staticmethod
    def _valuation_label(financials: QuarterlyNumbers) -> str:
        """Growth-adjusted valuation label matching the profile's output style."""
        pe = financials.stock_pe
        if pe <= 0:
            return "Valuation N/A"
        growth = max(financials.profit_growth_yoy, 1.0)
        # Cap growth at 100 for a conservative, readable PEG-like comparison.
        growth_adjusted = pe / min(growth, 100.0)
        if pe <= 15 or growth_adjusted <= 0.50:
            return "Low valuation"
        if pe <= 30 or growth_adjusted <= 1.00:
            return "Fair valuation"
        if pe <= 60 or growth_adjusted <= 1.50:
            return "High valuation"
        return "Over valuation"

    def _add_profile_details(self, result: FinancialResult):
        financials = result.financials
        exceptional = (
            result.star_rating >= 5
            and result.data_confidence >= 85
            and (
                (
                    financials.revenue_growth_yoy >= 50
                    and financials.profit_growth_yoy >= 200
                )
                or (
                    financials.revenue_growth_yoy >= 20
                    and financials.profit_growth_yoy >= 500
                )
                or (
                    financials.revenue_growth_yoy >= 100
                    and financials.profit_growth_yoy >= 100
                )
                or (
                    financials.opm_change_bps >= 1000
                    and financials.profit_growth_yoy >= 200
                )
            )
        )
        result.exceptional_result = exceptional
        if exceptional:
            result.profile_result = "Exceptional Results"
        elif result.star_rating >= 5:
            result.profile_result = "Best Results"
        elif result.star_rating >= 4:
            result.profile_result = "Good Results"
        elif result.star_rating >= 3:
            result.profile_result = "Improving Results"
        else:
            result.profile_result = "Not selected"

        result.valuation_label = self._valuation_label(financials)
        cautions = []
        if financials.revenue_growth_yoy < 0:
            cautions.append("Sales down")
        if (
            financials.operating_profit_prev_year > 0
            and financials.operating_profit < financials.operating_profit_prev_year
        ):
            cautions.append("Operating profit down")
        if financials.opm_change_bps <= -150:
            cautions.append(
                f"OPM down {abs(financials.opm_change_bps):.0f} bps"
            )
        if financials.cash_from_operations < 0:
            cautions.append("Operating cash flow negative")
        elif (
            financials.cash_from_operations_prev > 0
            and financials.cash_from_operations
            < financials.cash_from_operations_prev * 0.80
        ):
            cautions.append("Operating cash flow down")
        promoter_drop = (
            financials.promoter_holding_prev - financials.promoter_holding
        )
        if financials.promoter_holding > 0 and promoter_drop >= 0.50:
            cautions.append(f"Promoter holding down {promoter_drop:.1f} pp")
        if financials.market_cap_cr >= 50000:
            cautions.append("Large cap")

        result.profile_cautions = cautions
        parts = [result.profile_result, result.valuation_label]
        if cautions:
            parts.append("; ".join(cautions))
        result.profile_remark = " • ".join(parts)


# ============================================================
# DATABASE v4
# ============================================================

class Database:
    def __init__(self):
        db_dir = os.path.dirname(Config.DB_PATH)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self.conn = sqlite3.connect(
            Config.DB_PATH, check_same_thread=False
        )
        self._lock = threading.Lock()
        self._init()

    def _init(self):
        with self._lock:
            self.conn.executescript('''
                CREATE TABLE IF NOT EXISTS results (
                    id TEXT PRIMARY KEY,
                    company TEXT, symbol TEXT,
                    bse_code TEXT, source TEXT,
                    filing_time TEXT,
                    revenue REAL, revenue_prev REAL,
                    sales_growth REAL,
                    profit REAL, profit_prev REAL,
                    profit_growth REAL,
                    opm REAL, margin_bps REAL,
                    eps REAL, quarter TEXT,
                    order_book_cr REAL,
                    new_orders_cr REAL,
                    ob_ratio REAL, ob_rating TEXT,
                    star_rating INTEGER,
                    rating_label TEXT,
                    why TEXT, tags TEXT,
                    gap_up TEXT, conviction TEXT,
                    action TEXT, price REAL,
                    market_cap REAL,
                    tv_symbol TEXT,
                    full_json TEXT,
                    created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS seen (
                    hash TEXT PRIMARY KEY,
                    ts TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_star
                    ON results(star_rating DESC);
                CREATE INDEX IF NOT EXISTS idx_ts
                    ON results(created_at DESC);
            ''')
        OutcomeLedger.init_schema(self.conn)

    def is_seen(self, h: str) -> bool:
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM seen WHERE hash=?", (h,)
            ).fetchone() is not None

    def mark_seen(self, h: str):
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO seen(hash) VALUES(?)", (h,)
            )
            self.conn.commit()

    def get_metadata(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self.conn.execute(
                "SELECT value FROM metadata WHERE key=?", (key,)
            ).fetchone()
        return row[0] if row else default

    def set_metadata(self, key: str, value: str):
        with self._lock:
            self.conn.execute(
                "INSERT INTO metadata(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self.conn.commit()

    def save(self, r: FinancialResult) -> str:
        rid = hashlib.md5(
            f"{r.symbol}{r.filing_time}{r.trigger_type}".encode()
        ).hexdigest()
        r.result_id = rid
        data = self._to_dict(r)
        values = (
            rid, r.company_name, r.symbol, r.bse_code,
            r.source, r.filing_time,
            r.financials.revenue,
            r.financials.revenue_prev_year,
            r.financials.revenue_growth_yoy,
            r.financials.net_profit,
            r.financials.net_profit_prev_year,
            r.financials.profit_growth_yoy,
            r.financials.opm_pct,
            r.financials.opm_change_bps,
            r.financials.eps_basic,
            r.financials.quarter,
            r.order_book.total_order_book_cr,
            r.order_book.new_orders_cr,
            r.order_book.order_to_revenue_ratio,
            r.order_book.order_book_rating,
            r.star_rating, r.rating_label,
            r.why_exceptional,
            json.dumps(r.exceptional_tags),
            r.gap_up_signal, r.conviction_level,
            r.suggested_action, r.price,
            r.market_cap_cr, r.tv_symbol,
            json.dumps(data, default=str),
            datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            placeholders = ",".join("?" for _ in values)
            self.conn.execute(
                f"INSERT OR REPLACE INTO results VALUES ({placeholders})",
                values,
            )
            self.conn.commit()
        return rid

    def get_top(self, min_rating=4, limit=50):
        with self._lock:
            rows = self.conn.execute(
                "SELECT full_json FROM results "
                "WHERE star_rating >= ? "
                "ORDER BY star_rating DESC, created_at DESC "
                "LIMIT ?",
                (min_rating, limit),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def get_tv_symbols(self, min_rating=4) -> List[str]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT DISTINCT tv_symbol FROM results "
                "WHERE star_rating >= ? AND tv_symbol != '' "
                "ORDER BY created_at DESC",
                (min_rating,),
            ).fetchall()
        return [row[0] for row in rows if row[0]]

    def get_active_tv_symbols(self, days: int) -> Dict[str, int]:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).isoformat()
        with self._lock:
            rows = self.conn.execute(
                "SELECT tv_symbol, MAX(star_rating) FROM results "
                "WHERE star_rating >= 4 AND tv_symbol != '' "
                "AND created_at >= ? GROUP BY tv_symbol",
                (cutoff,),
            ).fetchall()
        return {row[0]: int(row[1]) for row in rows if row[0]}

    def get_active_watchlist_entries(self, days: int) -> Dict[str, dict]:
        """Return the latest structured result for each active TV symbol."""
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).isoformat()
        with self._lock:
            rows = self.conn.execute(
                "SELECT tv_symbol, full_json, created_at FROM results "
                "WHERE star_rating >= 4 AND tv_symbol != '' "
                "AND created_at >= ? ORDER BY created_at DESC",
                (cutoff,),
            ).fetchall()
        entries = {}
        for symbol, raw_json, created_at in rows:
            if not symbol or symbol in entries:
                continue
            try:
                entries[symbol] = json.loads(raw_json)
                entries[symbol]["_created_at"] = created_at
            except (TypeError, json.JSONDecodeError):
                continue
        return entries

    def migrate_tv_symbol(
        self, old_symbol: str, new_symbol: str, bse_symbol: str = ""
    ):
        """Persist a canonical ticker migration in columns and JSON payloads."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, full_json FROM results WHERE tv_symbol=?",
                (old_symbol,),
            ).fetchall()
            for result_id, raw_json in rows:
                try:
                    payload = json.loads(raw_json)
                    payload["tv_symbol"] = new_symbol
                    if bse_symbol:
                        payload["bse_symbol"] = bse_symbol
                    raw_json = json.dumps(payload, default=str)
                except (TypeError, json.JSONDecodeError):
                    pass
                self.conn.execute(
                    "UPDATE results SET tv_symbol=?, full_json=? WHERE id=?",
                    (new_symbol, raw_json, result_id),
                )
            self.conn.commit()

    def backfill_outcome_events(self, days: int):
        entries = self.get_active_watchlist_entries(days)
        with self._lock:
            for symbol, payload in entries.items():
                event_id = payload.get("result_id") or hashlib.sha256(
                    f"{symbol}|{payload.get('filing_time', '')}|{payload.get('trigger_type', 'RESULT')}".encode()
                ).hexdigest()[:24]
                rating = int(payload.get("rating", {}).get("stars", 0))
                confidence = int(payload.get("data_confidence") or 0)
                self.conn.execute(
                    """INSERT OR IGNORE INTO event_ledger
                       (event_id,tv_symbol,company,trigger_type,detected_at,initial_stars,confidence,entry_price)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        event_id,
                        symbol,
                        payload.get("company", ""),
                        payload.get("trigger_type", "RESULT"),
                        payload.get("_created_at") or datetime.now(timezone.utc).isoformat(),
                        rating,
                        confidence,
                        float(payload.get("price") or 0),
                    ),
                )
                self.conn.execute(
                    "INSERT OR IGNORE INTO paper_trades(event_id,status) VALUES(?, 'PENDING')",
                    (event_id,),
                )
            self.conn.commit()

    def get_stale_tv_symbols(self, days: int) -> List[str]:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).isoformat()
        with self._lock:
            rows = self.conn.execute(
                "SELECT tv_symbol FROM results "
                "WHERE star_rating >= 4 AND tv_symbol != '' "
                "GROUP BY tv_symbol HAVING MAX(created_at) < ?",
                (cutoff,),
            ).fetchall()
        return [row[0] for row in rows if row[0]]

    @staticmethod
    def _to_dict(r: FinancialResult) -> dict:
        f = r.financials
        return {
            "result_id": r.result_id,
            "company": r.company_name,
            "symbol": r.symbol,
            "bse_code": r.bse_code,
            "bse_symbol": r.bse_symbol,
            "source": r.source,
            "filing_time": r.filing_time,
            "tv_symbol": r.tv_symbol,
            "trigger_type": r.trigger_type,
            "exceptional_result": r.exceptional_result,
            "data_confidence": r.data_confidence,
            "data_confidence_grade": r.data_confidence_grade,
            "confidence_issues": r.confidence_issues,
            "quarter": f.quarter,
            "financials": {
                "revenue_cr": round(f.revenue, 2),
                "revenue_prev_cr": round(f.revenue_prev_year, 2),
                "sales_growth_pct": round(f.revenue_growth_yoy, 1),
                "profit_cr": round(f.net_profit, 2),
                "profit_prev_cr": round(f.net_profit_prev_year, 2),
                "profit_growth_pct": round(f.profit_growth_yoy, 1),
                "opm_pct": round(f.opm_pct, 1),
                "opm_prev_pct": round(f.opm_prev_year, 1),
                "margin_change_bps": round(f.opm_change_bps, 0),
                "eps": round(f.eps_basic, 2),
                "eps_prev": round(f.eps_prev_year, 2),
                "operating_cash_flow_cr": round(f.cash_from_operations, 2),
                "operating_cash_flow_prev_cr": round(
                    f.cash_from_operations_prev, 2
                ),
                "promoter_holding_pct": round(f.promoter_holding, 2),
                "promoter_holding_prev_pct": round(
                    f.promoter_holding_prev, 2
                ),
                "stock_pe": round(f.stock_pe, 2),
                "parse_source": f.parse_source,
            },
            "rating": {
                "stars": r.star_rating,
                "label": r.rating_label,
                "why": r.why_exceptional,
                "tags": r.exceptional_tags,
            },
            "profile": {
                "result": r.profile_result,
                "importance": display_stars(
                    r.star_rating, r.exceptional_result
                ),
                "exceptional": r.exceptional_result,
                "recognized_on": r.recognized_on,
                "trigger_type": r.trigger_type,
                "confidence": r.data_confidence,
                "confidence_grade": r.data_confidence_grade,
                "valuation": r.valuation_label,
                "cautions": r.profile_cautions,
                "remark": r.profile_remark,
                "study_only": True,
            },
            "price": r.price,
            "market_cap_cr": round(r.market_cap_cr, 0),
        }


# ============================================================
# PRICE FETCHER
# ============================================================

class PriceFetcher:
    def __init__(self, nse: NSESession):
        self.nse = nse
        self._cache = {}

    def fetch(self, symbol: str) -> dict:
        out = {
            "price": 0.0,
            "market_cap_cr": 0.0,
            "volume": 0,
        }
        if (symbol in self._cache and
                time.time() - self._cache[symbol]["t"] < 60):
            return self._cache[symbol]["d"]
        try:
            q = self.nse.get(
                Config.NSE_QUOTE,
                params={"symbol": symbol}
            )
            if q and isinstance(q, dict):
                pi = q.get("priceInfo", {})
                si = q.get("securityInfo", {})
                out["price"] = float(
                    str(pi.get("lastPrice", 0)).replace(",", "")
                    or 0
                )
                issued = float(
                    str(si.get("issuedSize", 0)).replace(",", "")
                    or 0
                )
                if issued and out["price"]:
                    out["market_cap_cr"] = (
                        issued * out["price"]
                    ) / 1e7
        except Exception as e:
            logger.debug(f"Price fetch ({symbol}): {e}")
        self._cache[symbol] = {"d": out, "t": time.time()}
        return out


# ============================================================
# MAIN SCANNER v4
# ============================================================

class AlphaScanner:
    """
    Main engine:
    NSE/BSE polling → Real financial parsing →
    Order book detection → Rating →
    TradingView watchlist update → API
    """

    RESULT_KEYWORDS = [
        "financial result", "quarterly result",
        "un-audited", "audited financial",
        "outcome of board meeting",
        "annual result", "half yearly",
        "statement of financial",
    ]

    def __init__(self):
        self.nse = NSESession()
        self.bse = BSESession()
        self.db = Database()
        self.parser = QuarterlyResultParser(self.nse, self.bse)
        self.official_pdf_parser = OfficialResultPdfParser(self.parser)
        self.order_engine = OrderBookEngine()
        self.ob_detector = OrderBookDetector(self.nse)
        self.rater = AlphaRatingEngine()
        self.pricer = PriceFetcher(self.nse)
        self.tv = TradingViewManager()
        self._running = False
        self._count = 0

    def _is_result(self, text: str) -> bool:
        t = text.lower()
        return any(k in t for k in self.RESULT_KEYWORDS)

    @staticmethod
    def _matches_announced_period(
        financials: QuarterlyNumbers, announcement_text: str
    ) -> bool:
        """Reject a lagging Screener table when the exchange names a newer period."""
        match = re.search(
            r"(?:period|quarter|year)\s+ended\s+"
            r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})",
            announcement_text,
            re.IGNORECASE,
        )
        if not match:
            return True
        expected = None
        for month_format in ("%b %d %Y", "%B %d %Y"):
            try:
                expected = datetime.strptime(
                    f"{match.group(1)} {match.group(2)} {match.group(3)}",
                    month_format,
                )
                break
            except ValueError:
                continue
        if expected is None:
            return True

        actual = None
        for actual_format in ("%b %Y", "%B %Y", "%d-%b-%Y", "%Y-%m-%d"):
            try:
                actual = datetime.strptime(
                    financials.period_end.strip(), actual_format
                )
                break
            except (AttributeError, ValueError):
                continue
        if actual is None:
            return False
        return (actual.year, actual.month) >= (expected.year, expected.month)

    def _hash(self, *parts) -> str:
        return hashlib.md5(
            "_".join(str(p) for p in parts).encode()
        ).hexdigest()

    # ---- POLL NSE ----

    def poll_nse(self):
        """Process only unseen companies with fresh NSE result filings."""
        try:
            now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
            data = self.nse.get(
                Config.NSE_ANNOUNCEMENTS,
                params={
                    "index": "equities",
                    "from_date": (
                        now_ist - timedelta(
                            days=Config.SCAN_LOOKBACK_DAYS - 1
                        )
                    ).strftime("%d-%m-%Y"),
                    "to_date": now_ist.strftime("%d-%m-%Y"),
                },
            )
            if not data:
                logger.info("NSE: no announcements returned")
                return

            announcements = (
                data if isinstance(data, list)
                else data.get("data", data.get("announcements", []))
            )
            processed_symbols = set()
            processed_count = 0

            for announcement in announcements:
                description = (
                    f"{announcement.get('desc', '')} "
                    f"{announcement.get('sub', '')} "
                    f"{announcement.get('attchmntText', '')}"
                ).strip()
                if not self._is_result(description):
                    continue

                symbol = str(announcement.get("symbol", "")).strip().upper()
                if not symbol or symbol in processed_symbols:
                    continue

                filing_time = announcement.get(
                    "an_dt", datetime.now(timezone.utc).isoformat()
                )
                # One financial scan per company per filing day. Exchanges can
                # publish multiple attachments for the same quarterly result.
                filing_day = str(filing_time).split()[0].split("T")[0]
                filing_hash = self._hash("NSE", symbol, filing_day)
                if self.db.is_seen(filing_hash):
                    continue

                processed_symbols.add(symbol)
                self._process(
                    symbol=symbol,
                    company=announcement.get("sm_name", symbol),
                    bse_code=str(announcement.get("bse_code", "")).strip(),
                    filing_time=filing_time,
                    source="NSE",
                    ann_text=description,
                    pdf=announcement.get("attchmntFile", ""),
                    h=filing_hash,
                )
                processed_count += 1
                if processed_count >= Config.MAX_FILINGS_PER_EXCHANGE:
                    break
                time.sleep(Config.REQUEST_DELAY_SECONDS)

            if Config.ENABLE_ORDER_BOOK_LOOKUP:
                self._poll_nse_orders(announcements)
            logger.info(
                "NSE: processed %d unseen result filing(s)", processed_count
            )
        except Exception as exc:
            logger.error("NSE poll failed: %s", exc)

    @staticmethod
    def _is_order_announcement(text: str) -> bool:
        return any(re.search(pattern, text, re.IGNORECASE) for pattern in (
            r"purchase\s+order", r"work\s+order", r"letter\s+of\s+award",
            r"letter\s+of\s+intent", r"\bloa\b", r"\bloi\b",
            r"\bl1\s+bidder", r"lowest\s+bidder", r"signed\s+contract",
            r"memorandum\s+of\s+understanding", r"\bmou\b",
        ))

    def _poll_nse_orders(self, announcements: list):
        processed = 0
        for announcement in announcements:
            if processed >= Config.MAX_ORDER_FILINGS:
                break
            symbol = str(announcement.get("symbol", "")).strip().upper()
            summary = (
                f"{announcement.get('desc', '')} "
                f"{announcement.get('attchmntText', '')}"
            ).strip()
            if not symbol or not self._is_order_announcement(summary):
                continue
            filing_id = announcement.get("seq_id") or announcement.get("an_dt")
            event_hash = self._hash("NSE_ORDER", symbol, filing_id)
            if self.db.is_seen(event_hash):
                continue
            pdf_url = str(announcement.get("attchmntFile", ""))
            try:
                pages = self.official_pdf_parser.extract_pages(pdf_url, 8)
            except Exception as exc:
                logger.warning("Order PDF unavailable for %s: %s", symbol, exc)
                continue
            full_text = "\n".join([summary, *pages])
            metadata = self.parser.parse(symbol)
            ttm_revenue = metadata.revenue * 4 if metadata.revenue > 0 else 0.0
            signal = self.order_engine.evaluate(full_text, ttm_revenue)
            if not signal:
                logger.info("Order announcement for %s lacks executable amount/status", symbol)
                self.db.mark_seen(event_hash)
                continue
            if signal.stars < 4:
                logger.info(
                    "Order signal below threshold: %s %s %d⭐",
                    symbol, signal.status, signal.stars,
                )
                self.db.mark_seen(event_hash)
                continue

            result = FinancialResult(
                company_name=announcement.get("sm_name", symbol),
                symbol=symbol,
                bse_symbol=metadata.resolved_bse_symbol,
                source="NSE_ORDER",
                filing_time=announcement.get(
                    "an_dt", datetime.now(timezone.utc).isoformat()
                ),
                financials=metadata,
                order_book=OrderBookData(
                    total_order_book_cr=signal.amount_cr,
                    new_orders_cr=signal.amount_cr,
                    order_to_revenue_ratio=signal.total_order_ratio,
                    revenue_visibility_years=(signal.execution_months or 12) / 12,
                    order_book_rating=signal.status,
                    detection_confidence=str(signal.confidence),
                ),
                star_rating=signal.stars,
                rating_label=f"{signal.status} ORDER",
                why_exceptional=(
                    f"₹{signal.amount_cr:,.0f} Cr • annual impact "
                    f"{signal.annual_impact_ratio:.2f}x revenue"
                ),
                exceptional_tags=signal.evidence,
                price=metadata.current_price,
                market_cap_cr=metadata.market_cap_cr,
                pdf_link=pdf_url,
                recognized_on=self.tv.recognition_date_label(),
                profile_result=f"{signal.status} Order",
                valuation_label=(
                    f"₹{signal.amount_cr:,.0f} Cr • "
                    f"{signal.annual_impact_ratio:.2f}x annual revenue"
                ),
                profile_cautions=signal.cautions,
                profile_remark=f"Order score {signal.score}/100",
                trigger_type="ORDER",
                data_confidence=signal.confidence,
                data_confidence_grade=(
                    "A" if signal.confidence >= 90 else
                    "B" if signal.confidence >= 80 else
                    "C" if signal.confidence >= 70 else "D"
                ),
            )
            result.tv_symbol = self.tv.resolve_tv_symbol(result)
            self.db.save(result)
            if not result.tv_symbol:
                continue
            OutcomeLedger.register_event(
                self.db.conn, result, result.data_confidence, "ORDER"
            )
            self.db.mark_seen(event_hash)
            self.tv.add_stock(result)
            self._alert(result)
            self._send_telegram_alert(result)
            self._write_json()
            processed += 1

    # ---- POLL BSE ----

    @staticmethod
    def _bse_attachment_url(value: str) -> str:
        value = str(value or "").strip()
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        return (
            "https://www.bseindia.com/xml-data/corpfiling/AttachLive/"
            + value.lstrip("/")
        )

    def poll_bse(self):
        """Process only unseen companies with fresh BSE result filings."""
        try:
            now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
            today = now_ist.strftime("%Y%m%d")
            from_date = (
                now_ist - timedelta(
                    days=Config.SCAN_LOOKBACK_DAYS - 1
                )
            ).strftime("%Y%m%d")

            data = self.bse.get(
                Config.BSE_ANNOUNCEMENTS,
                params={
                    "pageno": 1,
                    "strCat": "Result",
                    "subcategory": "-1",
                    "strPrevDate": from_date,
                    "strToDate": today,
                    "strSearch": "P",
                    "strscrip": None,
                    "strType": "C",
                },
            )
            if not data:
                logger.info("BSE: no announcements returned")
                return

            announcements = (
                data.get("Table", []) if isinstance(data, dict) else data
            )
            processed_codes = set()
            processed_count = 0

            for announcement in announcements:
                subject = str(
                    announcement.get(
                        "NEWSSUB", announcement.get("NEWS_SUBJECT", "")
                    )
                ).strip()
                if not self._is_result(subject):
                    continue

                bse_code = str(announcement.get("SCRIP_CD", "")).strip()
                if not bse_code or bse_code in processed_codes:
                    continue

                filing_time = announcement.get(
                    "NEWS_DT", datetime.now(timezone.utc).isoformat()
                )
                filing_day = str(filing_time).split()[0].split("T")[0]
                filing_hash = self._hash("BSE", bse_code, filing_day)
                if self.db.is_seen(filing_hash):
                    continue

                processed_codes.add(bse_code)
                nse_symbol = str(
                    announcement.get("nsesymbol", "") or ""
                ).strip().upper()
                company = announcement.get(
                    "SLONGNAME", announcement.get("SCRIP_NAME", bse_code)
                )
                self._process(
                    symbol=nse_symbol,
                    company=company,
                    bse_code=bse_code,
                    filing_time=filing_time,
                    source="BSE",
                    ann_text=subject,
                    pdf=self._bse_attachment_url(
                        announcement.get("ATTACHMENTNAME", "")
                    ),
                    h=filing_hash,
                )
                processed_count += 1
                if processed_count >= Config.MAX_FILINGS_PER_EXCHANGE:
                    break
                time.sleep(Config.REQUEST_DELAY_SECONDS)

            if Config.ENABLE_ORDER_BOOK_LOOKUP:
                self._poll_bse_orders(from_date, today)
            logger.info(
                "BSE: processed %d unseen result filing(s)", processed_count
            )
        except Exception as exc:
            logger.error("BSE poll failed: %s", exc)

    def _poll_bse_orders(self, from_date: str, to_date: str):
        data = self.bse.get(
            Config.BSE_ANNOUNCEMENTS,
            params={
                "pageno": 1,
                "strCat": "-1",
                "subcategory": "-1",
                "strPrevDate": from_date,
                "strToDate": to_date,
                "strSearch": "P",
                "strscrip": None,
                "strType": "C",
            },
        )
        announcements = data.get("Table", []) if isinstance(data, dict) else []
        processed = 0
        for announcement in announcements:
            if processed >= Config.MAX_ORDER_FILINGS:
                break
            bse_code = str(announcement.get("SCRIP_CD", "")).strip()
            subject = str(announcement.get("NEWSSUB", "") or "")
            if not bse_code or not self._is_order_announcement(subject):
                continue
            event_hash = self._hash(
                "BSE_ORDER", bse_code,
                announcement.get("NEWSID") or announcement.get("NEWS_DT"),
            )
            if self.db.is_seen(event_hash):
                continue
            pdf_url = self._bse_attachment_url(
                announcement.get("ATTACHMENTNAME", "")
            )
            try:
                pages = self.official_pdf_parser.extract_pages(pdf_url, 8)
            except Exception as exc:
                logger.warning("BSE order PDF unavailable for %s: %s", bse_code, exc)
                continue
            full_text = "\n".join([subject, *pages])
            metadata = self.parser.parse("", bse_code)
            ttm_revenue = metadata.revenue * 4 if metadata.revenue > 0 else 0.0
            signal = self.order_engine.evaluate(full_text, ttm_revenue)
            if not signal:
                self.db.mark_seen(event_hash)
                continue
            if signal.stars < 4:
                logger.info(
                    "BSE order below threshold: %s %s %d⭐",
                    bse_code, signal.status, signal.stars,
                )
                self.db.mark_seen(event_hash)
                continue
            result = FinancialResult(
                company_name=announcement.get("SLONGNAME", bse_code),
                symbol=metadata.resolved_nse_symbol,
                bse_code=bse_code,
                bse_symbol=metadata.resolved_bse_symbol,
                source="BSE_ORDER",
                filing_time=announcement.get(
                    "NEWS_DT", datetime.now(timezone.utc).isoformat()
                ),
                financials=metadata,
                order_book=OrderBookData(
                    total_order_book_cr=signal.amount_cr,
                    new_orders_cr=signal.amount_cr,
                    order_to_revenue_ratio=signal.total_order_ratio,
                    revenue_visibility_years=(signal.execution_months or 12) / 12,
                    order_book_rating=signal.status,
                    detection_confidence=str(signal.confidence),
                ),
                star_rating=signal.stars,
                rating_label=f"{signal.status} ORDER",
                why_exceptional=(
                    f"₹{signal.amount_cr:,.0f} Cr • annual impact "
                    f"{signal.annual_impact_ratio:.2f}x revenue"
                ),
                exceptional_tags=signal.evidence,
                price=metadata.current_price,
                market_cap_cr=metadata.market_cap_cr,
                pdf_link=pdf_url,
                recognized_on=self.tv.recognition_date_label(),
                profile_result=f"{signal.status} Order",
                valuation_label=(
                    f"₹{signal.amount_cr:,.0f} Cr • "
                    f"{signal.annual_impact_ratio:.2f}x annual revenue"
                ),
                profile_cautions=signal.cautions,
                profile_remark=f"Order score {signal.score}/100",
                trigger_type="ORDER",
                data_confidence=signal.confidence,
                data_confidence_grade=(
                    "A" if signal.confidence >= 90 else
                    "B" if signal.confidence >= 80 else
                    "C" if signal.confidence >= 70 else "D"
                ),
            )
            result.tv_symbol = self.tv.resolve_tv_symbol(result)
            self.db.save(result)
            if not result.tv_symbol:
                continue
            OutcomeLedger.register_event(
                self.db.conn, result, result.data_confidence, "ORDER"
            )
            self.db.mark_seen(event_hash)
            self.tv.add_stock(result)
            self._alert(result)
            self._send_telegram_alert(result)
            self._write_json()
            processed += 1

    # ---- CORE PROCESSING ----

    def _process(
        self, symbol, company, bse_code,
        filing_time, source, ann_text, pdf, h
    ):
        logger.info(
            f"📋 [{source}] {company} ({symbol or bse_code})"
        )

        # Parse financials. If the aggregator has not caught up with the
        # exchange filing, parse the official filing PDF immediately.
        aggregator_fin = self.parser.parse(symbol, bse_code)
        aggregator_fresh = (
            aggregator_fin.parsed_successfully
            and self._matches_announced_period(aggregator_fin, ann_text)
        )
        fin = aggregator_fin
        if not aggregator_fresh:
            official_fin = self.official_pdf_parser.parse(pdf, ann_text)
            if official_fin and official_fin.parsed_successfully:
                # Retain market/profile metadata from the company page while
                # using the official PDF's fresh quarterly numbers.
                official_fin.resolved_nse_symbol = (
                    aggregator_fin.resolved_nse_symbol or symbol
                )
                official_fin.resolved_bse_symbol = (
                    aggregator_fin.resolved_bse_symbol
                )
                official_fin.current_price = aggregator_fin.current_price
                official_fin.stock_pe = aggregator_fin.stock_pe
                official_fin.market_cap_cr = aggregator_fin.market_cap_cr
                official_fin.cash_from_operations = (
                    aggregator_fin.cash_from_operations
                )
                official_fin.cash_from_operations_prev = (
                    aggregator_fin.cash_from_operations_prev
                )
                official_fin.promoter_holding = (
                    aggregator_fin.promoter_holding
                )
                official_fin.promoter_holding_prev = (
                    aggregator_fin.promoter_holding_prev
                )
                fin = official_fin
            else:
                logger.warning(
                    "   ⚠️  Fresh official period is not machine-readable yet; "
                    "will retry %s",
                    symbol or bse_code,
                )
                return

        # A BSE filing can resolve to its NSE ticker from the Screener page.
        # Prefer that ticker so dual-listed companies do not appear twice.
        if not symbol and fin.resolved_nse_symbol:
            symbol = fin.resolved_nse_symbol
        bse_symbol = fin.resolved_bse_symbol if bse_code else ""

        logger.info(
            f"   Revenue: ₹{fin.revenue:,.0f} Cr "
            f"(YoY {fin.revenue_growth_yoy:+.1f}%) | "
            f"PAT: ₹{fin.net_profit:,.0f} Cr "
            f"(YoY {fin.profit_growth_yoy:+.1f}%)"
        )

        # This scanner intentionally ignores orders and other developments.
        ob = OrderBookData()

        # CMP and valuation details come from the filing company's page.
        # Keep it opt-in to avoid an extra quote request for every new filing.
        price_data = {
            "price": fin.current_price,
            "market_cap_cr": fin.market_cap_cr,
            "volume": 0,
        }
        if Config.ENABLE_PRICE_LOOKUP and symbol:
            live_price = self.pricer.fetch(symbol)
            if live_price.get("price"):
                price_data["price"] = live_price["price"]
            if live_price.get("market_cap_cr"):
                price_data["market_cap_cr"] = live_price["market_cap_cr"]

        # Build result
        result = FinancialResult(
            company_name=company,
            symbol=symbol,
            bse_code=bse_code,
            bse_symbol=bse_symbol,
            source=source,
            filing_time=filing_time,
            financials=fin,
            order_book=ob,
            price=price_data["price"],
            market_cap_cr=price_data["market_cap_cr"],
            pdf_link=pdf,
            recognized_on=self.tv.recognition_date_label(),
        )

        # Rate and assign the final TradingView symbol before persistence.
        result = self.rater.rate(result)
        result.tv_symbol = (
            self.tv.resolve_tv_symbol(result)
            if result.star_rating >= 4 else self.tv._make_tv_symbol(result)
        )

        # Save. A qualified result without a live TradingView ticker remains
        # unseen so a later run can retry after exchange/symbol activation.
        self.db.save(result)
        if result.star_rating >= 4 and not result.tv_symbol:
            logger.warning(
                "   → Qualified result waiting for a live TradingView ticker"
            )
            return
        if result.star_rating >= 4:
            OutcomeLedger.register_event(
                self.db.conn,
                result,
                result.data_confidence,
                result.trigger_type,
            )
        self.db.mark_seen(h)

        # TradingView + Telegram + Alert — 4 stars and above ONLY.
        # 3-star and below results are stopped entirely (no TV, no Telegram).
        if result.star_rating >= 4:
            self.tv.add_stock(result)
            self._alert(result)
            self._send_telegram_alert(result)
            self._write_json()
        else:
            logger.info(
                "   → %d stars: below threshold. Skipped (no TV, no Telegram).",
                result.star_rating,
            )

    def _alert(self, result: FinancialResult):
        """Print only the profile-style quarterly-result details."""
        self._count += 1
        financials = result.financials
        cautions = (
            "; ".join(result.profile_cautions)
            if result.profile_cautions else "None"
        )
        print(
            f"{self._count:02d}. {result.company_name} ({result.tv_symbol}) | "
            f"CMP ₹{result.price:,.2f} | {result.profile_result} | "
            f"{result.valuation_label} | Sales YoY "
            f"{financials.revenue_growth_yoy:+.1f}% | Profit YoY "
            f"{financials.profit_growth_yoy:+.1f}% | OPM "
            f"{financials.opm_pct:.1f}% | Caution: {cautions}"
        )

    def _send_telegram_alert(self, result: FinancialResult) -> bool:
        if not Config.TELEGRAM_BOT_TOKEN or not Config.TELEGRAM_CHAT_ID:
            logger.info("Telegram alert skipped: credentials are not configured")
            return False
        financials = result.financials
        price_text = (
            f"₹{result.price:,.2f}".rstrip("0").rstrip(".")
            if result.price else "NA"
        )
        importance = display_stars(
            result.star_rating, result.exceptional_result
        )
        confidence = (
            f"C{result.data_confidence}{result.data_confidence_grade}"
            if result.data_confidence else ""
        )
        compact_summary = " • ".join(
            part for part in (
                price_text,
                self.tv._short_valuation(result.valuation_label),
                confidence,
            ) if part
        )
        lines = [
            "6MultiB • Results & Order Intelligence",
            f"{self.tv._compact_date(result.recognized_on)} • "
            f"{importance} • {self.tv._short_result(result.profile_result)}",
            f"{result.tv_symbol} • {result.company_name}",
            compact_summary,
        ]
        if result.trigger_type == "ORDER":
            lines.append(
                f"Status {result.order_book.order_book_rating} • "
                f"Order ₹{result.order_book.new_orders_cr:,.0f} Cr • "
                f"Total ratio {result.order_book.order_to_revenue_ratio:.2f}x"
            )
        else:
            lines.append(
                f"Sales YoY {financials.revenue_growth_yoy:+.1f}% • "
                f"Profit YoY {financials.profit_growth_yoy:+.1f}% • "
                f"OPM {financials.opm_pct:.1f}%"
            )
        if result.profile_cautions:
            lines.append(
                " • ".join(
                    self.tv._short_caution(caution)
                    for caution in result.profile_cautions
                )
            )
        lines.append("For study purposes only")
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{Config.TELEGRAM_BOT_TOKEN}/sendMessage",
                json={
                    "chat_id": Config.TELEGRAM_CHAT_ID,
                    "text": "\n".join(lines),
                    "disable_web_page_preview": True,
                },
                timeout=15,
            )
            if response.ok:
                logger.info("Telegram alert sent for %s", result.tv_symbol)
                return True
            logger.warning(
                "Telegram alert failed for %s: HTTP %s",
                result.tv_symbol,
                response.status_code,
            )
        except requests.RequestException as exc:
            logger.warning("Telegram alert failed: %s", exc)
        return False

    def _write_json(self):
        try:
            alerts = self.db.get_top(min_rating=3, limit=50)
            tv_summary = self.tv.get_watchlist_summary()
            with open(Config.LATEST_ALERTS_PATH, "w", encoding="utf-8") as f:
                json.dump({
                    "status": "ok",
                    "count": len(alerts),
                    "last_updated": datetime.now().isoformat(),
                    "tradingview": tv_summary,
                    "alerts": alerts,
                }, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"JSON write: {e}")

    def run_once(self, sync_tv: bool = True) -> dict:
        """Run one NSE/BSE query cycle, then synchronize both TV accounts."""
        logger.info(
            "Starting one-shot Alpha query (lookback=%d day(s))",
            Config.SCAN_LOOKBACK_DAYS,
        )
        self.poll_nse()
        self.poll_bse()
        self.tv.refresh_from_db(self.db)
        stale = self.tv.remove_stale_stocks(self.db)
        active_symbols = self.tv._watchlists[3]
        self.db.backfill_outcome_events(Config.WATCHLIST_EXPIRY_DAYS)
        quotes = self.tv.tradingview_quotes(active_symbols | {"NSE:NIFTY"})
        OutcomeLedger.snapshot(
            self.db.conn,
            {symbol: price for symbol, price in quotes.items() if symbol != "NSE:NIFTY"},
            quotes.get("NSE:NIFTY", 0.0),
            datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
        )
        with open(Config.OUTCOME_REPORT_PATH, "w", encoding="utf-8") as handle:
            json.dump(OutcomeLedger.export(self.db.conn), handle, indent=2)
        self._write_json()

        # Engine-2 technical tier for 8POS (India positional, weekly VCP).
        # 4★/5★ results AND order events feed the filter (same rule as 4US).
        try:
            alerts4 = self.db.get_top(min_rating=4, limit=100)
            technical = in_technical.classify_events(self.db.conn, alerts4)
            logger.info(
                "8POS technical tier: POSITIONAL %d / WATCH %d",
                len(technical.get("POSITIONAL") or []),
                len(technical.get("WATCH") or []),
            )
        except Exception as exc:
            logger.error("Technical tier failed: %s", exc)
            alerts4 = []
            technical = {"POSITIONAL": [], "WATCH": []}

        with open("latest_results.json", "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "counts": {
                        "positional": len(technical.get("POSITIONAL") or []),
                        "watch": len(technical.get("WATCH") or []),
                        "alerts_4plus": len(alerts4),
                    },
                    "alerts_4plus": alerts4,
                    "technical": technical,
                },
                handle,
                indent=2,
                default=str,
            )

        fingerprint = self.tv.managed_fingerprint()
        previous_fingerprint = self.db.get_metadata("tv_fingerprint")
        last_sync_raw = self.db.get_metadata("last_tv_sync_at")
        periodic_sync_due = True
        if last_sync_raw:
            try:
                last_sync = datetime.fromisoformat(last_sync_raw)
                periodic_sync_due = (
                    datetime.now(timezone.utc) - last_sync
                    >= timedelta(hours=Config.TV_SYNC_MAX_AGE_HOURS)
                )
            except ValueError:
                periodic_sync_due = True

        tv_sync_required = bool(sync_tv) and (
            Config.TV_DRY_RUN
            or Config.TV_FORCE_SYNC
            or fingerprint != previous_fingerprint
            or periodic_sync_due
        )
        tv_results = self.tv.sync(stale) if tv_sync_required else []
        if sync_tv and not tv_sync_required:
            logger.info(
                "TradingView sync skipped: managed watchlist is unchanged"
            )

        sync_succeeded = (
            bool(tv_results)
            and len(tv_results) == self.tv.configured_account_count
            and all(item.get("ok") for item in tv_results)
        )
        if sync_succeeded and not Config.TV_DRY_RUN:
            self.db.set_metadata("tv_fingerprint", fingerprint)
            self.db.set_metadata(
                "last_tv_sync_at", datetime.now(timezone.utc).isoformat()
            )

        summary = {
            "alerts_this_run": self._count,
            "active_results": len(self.db.get_top(min_rating=3, limit=500)),
            "watchlist": self.tv.get_watchlist_summary(),
            "tv_sync_required": tv_sync_required,
            "tv_sync_skipped": bool(sync_tv) and not tv_sync_required,
            "tv_sync": tv_results,
        }
        logger.info(
            "One-shot query complete: %d alert(s), %d TV account result(s)",
            self._count,
            len(tv_results),
        )
        return summary

    # ---- API SERVER ----

    def _start_api(self):
        db_ref = self.db
        tv_ref = self.tv

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]

                if path == "/api/alerts":
                    self._j(200, {
                        "alerts": db_ref.get_top(3, 50)
                    })
                elif path == "/api/watchlist":
                    self._j(200, tv_ref.get_watchlist_summary())
                elif path == "/api/outcomes":
                    self._j(200, OutcomeLedger.export(db_ref.conn))
                elif path == "/api/tv/5star":
                    # Returns symbols ready to paste into TradingView
                    syms = db_ref.get_tv_symbols(5)
                    self._j(200, {
                        "count": len(syms),
                        "symbols": syms,
                        "tradingview_import": "\n".join(syms)
                    })
                elif path == "/api/tv/4star":
                    syms = db_ref.get_tv_symbols(4)
                    self._j(200, {
                        "count": len(syms),
                        "symbols": syms,
                        "tradingview_import": "\n".join(syms)
                    })
                elif path == "/api/tv/3star":
                    syms = db_ref.get_tv_symbols(3)
                    self._j(200, {
                        "count": len(syms),
                        "symbols": syms,
                        "tradingview_import": "\n".join(syms)
                    })
                elif path == "/api/status":
                    self._j(200, {
                        "status": "running",
                        "version": "4.0",
                        "tv_api_mode": tv_ref._api_mode,
                        "tv_accounts": tv_ref.configured_account_count,
                    })
                else:
                    self._j(404, {
                        "endpoints": [
                            "/api/alerts",
                            "/api/watchlist",
                            "/api/outcomes",
                            "/api/tv/5star",
                            "/api/tv/4star",
                            "/api/tv/3star",
                            "/api/status",
                        ]
                    })

            def _j(self, code, data):
                self.send_response(code)
                self.send_header(
                    "Content-Type", "application/json"
                )
                self.send_header(
                    "Access-Control-Allow-Origin", "*"
                )
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        data, indent=2, default=str
                    ).encode()
                )

            def log_message(self, *a):
                pass

        HTTPServer(("0.0.0.0", Config.API_PORT), H).serve_forever()

    # ---- STALE CLEANUP LOOP ----

    def _cleanup_loop(self):
        while self._running:
            time.sleep(3600)  # hourly
            self.tv.remove_stale_stocks(self.db)

    # ---- START ----

    def start(self):
        self._running = True
        self._print_banner()

        threading.Thread(
            target=self._nse_loop, daemon=True, name="NSE"
        ).start()
        threading.Thread(
            target=self._bse_loop, daemon=True, name="BSE"
        ).start()
        threading.Thread(
            target=self._start_api, daemon=True, name="API"
        ).start()
        threading.Thread(
            target=self._cleanup_loop, daemon=True, name="Cleanup"
        ).start()

        logger.info(
            "✅ All threads started. "
            f"API: http://localhost:{Config.API_PORT}"
        )

        try:
            while True:
                time.sleep(120)
                tv = self.tv.get_watchlist_summary()
                print(
                    f"\n📊 [{datetime.now().strftime('%H:%M')}] "
                    f"Alerts: {self._count} | "
                    f"TV ⭐⭐⭐: {tv['five_star_count']} stocks | "
                    f"TV ⭐⭐: {tv['four_star_count']} stocks"
                )
        except KeyboardInterrupt:
            self._running = False
            logger.info("🛑 Stopped.")

    def _nse_loop(self):
        logger.info("🟢 NSE Monitor running")
        while self._running:
            self.poll_nse()
            time.sleep(Config.NSE_POLL_INTERVAL)

    def _bse_loop(self):
        logger.info("🟢 BSE Monitor running")
        while self._running:
            self.poll_bse()
            time.sleep(Config.BSE_POLL_INTERVAL)

    @staticmethod
    def _bse_to_nse(bse_code: str, company: str) -> str:
        overrides = {
            "500325": "RELIANCE", "532540": "TCS",
            "500180": "HDFCBANK", "532174": "ICICIBANK",
            "500209": "INFY", "500112": "SBIN",
        }
        if bse_code in overrides:
            return overrides[bse_code]
        return (
            company.upper()
            .replace(" LIMITED", "")
            .replace(" LTD", "")
            .replace(" LTD.", "")
            .replace(".", "")
            .strip()[:15]
        )

    @staticmethod
    def _print_banner():
        print("""
╔══════════════════════════════════════════════════════════════╗
║                    ALPHA SCANNER v4                         ║
╠══════════════════════════════════════════════════════════════╣
║  Fresh NSE/BSE financial-result filings only                ║
║  Best/Good Results, CMP, valuation and cautions              ║
║  No general developments or PPT/concall tracking             ║
║  TV: 6MultiB = ⭐⭐/⭐⭐⭐ only (EXC + BEST + GOOD)           ║
║  99AllResults retired — deleted from TradingView             ║
║  Existing watchlist symbols preserved                        ║
╚══════════════════════════════════════════════════════════════╝
        """)

# ============================================================
# ENTRY POINT
# ============================================================

def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Alpha Scanner v4")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--once",
        action="store_true",
        help="query NSE/BSE once, sync TradingView, and exit",
    )
    mode.add_argument(
        "--continuous",
        action="store_true",
        help="run the polling service and local status API",
    )
    parser.add_argument(
        "--no-tv",
        action="store_true",
        help="run the scan without calling TradingView",
    )
    parser.add_argument(
        "--dry-run-tv",
        action="store_true",
        help="validate TV access and show intended changes without writing",
    )
    parser.add_argument(
        "--require-tv-success",
        action="store_true",
        help="return a non-zero exit code unless every configured TV account updates",
    )
    return parser


def main(argv=None) -> int:
    args = _build_cli().parse_args(argv)
    if args.dry_run_tv:
        Config.TV_DRY_RUN = True
    scanner = AlphaScanner()

    if args.continuous:
        if args.no_tv:
            scanner.tv._accounts = []
            scanner.tv._api_mode = False
        scanner.start()
        return 0

    # One-shot is the safe default and is used by GitHub Actions.
    summary = scanner.run_once(sync_tv=not args.no_tv)
    print(json.dumps(summary, indent=2, default=str))
    if args.require_tv_success and not args.no_tv:
        expected = scanner.tv.configured_account_count
        if expected == 0:
            logger.error("TradingView requirement failed: no accounts configured")
            return 2
        if summary["tv_sync_required"]:
            successes = sum(
                1 for item in summary["tv_sync"] if item.get("ok")
            )
            if successes != expected:
                logger.error(
                    "TradingView requirement failed: %d/%d accounts succeeded",
                    successes,
                    expected,
                )
                return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
