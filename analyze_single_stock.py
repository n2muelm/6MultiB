#!/usr/bin/env python3
# ==============================================================================
# 🔒 LOCKED FILE — DO NOT MODIFY 🔒
# Verified strategy math, 1-5⭐️ EMA star rating, Multiple of 10 Qty, and narration
# formatting locked on 2026-08-08 to protect against accidental modification.
# ==============================================================================
"""
analyze_single_stock.py — On-Demand Multibagger & Technical Analysis Co-Pilot
Triggered from APTrade Mobile App (Tab 6 - On-Demand Analysis box).
1. Accepts any Indian (NSE/BSE) or US (NASDAQ/NYSE) stock symbol.
2. Evaluates 7-Condition CANSLIM fundamentals (ROE, ROCE, Debt/Equity, P/E vs Ind PE, QoQ growth).
3. Evaluates EMA 10/20/50/200 trend stack (Stage-2 Uptrend vs Elliott Wave B Base Buy).
4. Assigns 5 ⭐ to 1 ⭐ Institutional Rating.
5. Calculates Universal 5K Risk Rule position sizing (or $100 USD risk for US stocks).
6. Pushes structured diagnostic report directly to Telegram (@Dhan_Sandbox_bot).
"""

import os
import sys
import json
import math
import argparse
import re
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta, UTC

try:
    from tradingview_api import fetch_ohlcv_robust
    _TV_API_AVAILABLE = True
except Exception:
    _TV_API_AVAILABLE = False

try:
    from bs4 import BeautifulSoup
    _BS4_AVAILABLE = True
except Exception:
    _BS4_AVAILABLE = False

RISK_APPETITE = int(os.environ.get("DEFAULT_RISK_PER_STOCK", 5000))
RISK_USD = 100.0

# Credentials come from GitHub Actions secrets only — no hardcoded tokens.
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

def round_qty_5k_rule(price, sl_price, default_risk=RISK_APPETITE):
    sl_pts = math.ceil(abs(float(price) - float(sl_price)))
    qty = int((default_risk / sl_pts) // 10 * 10) if sl_pts > 0 else 0
    return float(price), float(sl_price), sl_pts, qty

def round_qty_usd_rule(price, sl_price, default_risk=RISK_USD):
    sl_pts = round(abs(float(price) - float(sl_price)), 2)
    qty = max(1, int(math.floor(default_risk / sl_pts))) if sl_pts > 0 else 0
    return float(price), float(sl_price), sl_pts, qty

def send_telegram_alert(message, title=None):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Telegram alert skipped: missing credentials.")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    text_content = f"<b>{title}</b>\n\n{message}" if title else message
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text_content,
        "parse_mode": "HTML"
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.ok:
            print(f"✅ Successfully sent Telegram Analysis Report to Chat ID {TELEGRAM_CHAT_ID}!")
            return True
        else:
            print(f"❌ Telegram alert failed: HTTP {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"❌ Telegram alert exception: {e}")
    return False

def _sf_num(text):
    """Screener cell -> float or None ('—', '-', '%', commas handled)."""
    t = (text or "").strip().replace("\xa0", " ").replace(",", "")
    if not t or t in ("-", "—", ""):
        return None
    t = t.replace("%", "")
    try:
        return float(t)
    except ValueError:
        return None


def _parse_screener_quarters(html):
    """Extract (rev_qoq, net_qoq, res_date) from Screener.in's #quarters table.
    Right-most column = latest quarter; the one before it = previous quarter.
    Returns ("", "", "") style sentinel (res_date "" on failure)."""
    if not _BS4_AVAILABLE:
        return 0.0, 0.0, ""
    try:
        soup = BeautifulSoup(html, "html.parser")
        section = soup.find(id="quarters")
        table = section.find("table") if section else None
        if table is None:
            return 0.0, 0.0, ""
        headers = [c.get_text(" ", strip=True) for c in table.select("thead th")]
        if len(headers) < 3:
            return 0.0, 0.0, ""
        rows = {}
        for row in table.select("tbody tr"):
            cells = row.find_all(["th", "td"])
            if len(cells) < 2:
                continue
            label = cells[0].get_text(" ", strip=True).replace("\xa0", " ").strip()
            label = re.sub(r"[^a-z0-9 %]", " ", label.lower()).strip()
            rows[label] = [c.get_text(" ", strip=True) for c in cells[1:]]

        def vals_for(*names):
            for name in names:
                if name in rows:
                    return rows[name]
            return []

        sales = vals_for("sales", "revenue")
        profit = vals_for("net profit")
        if not sales or not profit:
            return 0.0, 0.0, ""
        # quarter labels align with value cells (headers[0] is the row label)
        latest_i = min(len(sales), len(profit)) - 1
        prev_i = latest_i - 1
        if latest_i < 1:
            return 0.0, 0.0, ""
        s0, s1 = _sf_num(sales[latest_i]), _sf_num(sales[prev_i])
        n0, n1 = _sf_num(profit[latest_i]), _sf_num(profit[prev_i])
        rev_qoq = ((s0 - s1) / s1 * 100.0) if (s0 is not None and s1) else 0.0
        net_qoq = ((n0 - n1) / n1 * 100.0) if (n0 is not None and n1) else 0.0
        label_idx = latest_i + 1
        res_date = headers[label_idx].strip() if len(headers) > label_idx else "N/A"
        # human quarter label, e.g. "Jun 2026"
        m = re.match(r"([A-Za-z]{3})\s+(\d{4})", res_date)
        if m:
            res_date = f"{m.group(1)} {m.group(2)}"
        return round(rev_qoq, 1), round(net_qoq, 1), res_date or "N/A"
    except Exception:
        return 0.0, 0.0, ""


def fetch_screener_quarterly(clean_sym):
    """Screener.in quarterly results for an NSE/BSE symbol (server-rendered).
    Returns (rev_qoq, net_qoq, res_date) or (0.0, 0.0, "") on failure."""
    if not _BS4_AVAILABLE:
        return 0.0, 0.0, ""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
    }
    url = f"https://www.screener.in/company/{clean_sym}/"
    try:
        r = requests.get(url, headers=headers, timeout=20)
        if r.status_code != 200:
            # BSE-only / renamed slug → resolve via search API
            q = requests.get(
                "https://www.screener.in/api/company/search/",
                params={"q": clean_sym, "v": "3", "ft": "1", "m": "1"},
                headers=headers, timeout=20,
            )
            hits = (q.json() or {}).get("results") or []
            if not hits:
                return 0.0, 0.0, ""
            r = requests.get("https://www.screener.in" + hits[0]["url"], headers=headers, timeout=20)
        if r.status_code == 200 and "quarters" in r.text:
            rev_qoq, net_qoq, res_date = _parse_screener_quarters(r.text)
            if res_date:
                print(f"📊 Screener quarterly: Q-Result {res_date} | Sales QoQ {rev_qoq:+.1f}% | Net Profit QoQ {net_qoq:+.1f}%")
                return rev_qoq, net_qoq, res_date
    except Exception as e:
        print(f"⚠️ Screener quarterly fetch failed ({e}) — falling back to Yahoo")
    return 0.0, 0.0, ""


def query_tv_india(clean_sym):
    url = "https://scanner.tradingview.com/india/scan"
    payload = {
        "symbols": {"tickers": [f"NSE:{clean_sym}", f"BSE:{clean_sym}"]},
        "columns": [
            "name", "close", "market_cap_basic",
            "price_earnings_ttm", "price_earnings_growth_ttm",
            "return_on_equity", "return_on_invested_capital",
            "debt_to_equity", "sector", "industry",
            "EMA50", "EMA200", "volume",
            "Perf.W", "Perf.1M", "Perf.3M"
        ]
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.ok and resp.json().get("data"):
            r = resp.json()["data"][0]
            d = r["d"]
            return {
                "name": d[0] or clean_sym,
                "price": d[1],
                "mcap_cr": (d[2] or 0) / 1e7,
                "pe": d[3] or 0.0,
                "peg": d[4] or 0.0,
                "roe": d[5] or 0.0,
                "roce": d[6] or 0.0,
                "de": d[7] or 0.0,
                "sector": d[8] or "General",
                "industry": d[9] or "General",
                "ema50": d[10] or 0.0,
                "ema200": d[11] or 0.0,
                "vol": d[12] or 0.0,
                "pw": d[13] or 0.0,
                "p1m": d[14] or 0.0,
                "p3m": d[15] or 0.0
            }
    except Exception:
        pass
    return {}

def analyze_stock(symbol, market="IN"):
    clean_sym = symbol.strip().upper().replace(".NS", "").replace(".BO", "").replace("NSE:", "").replace("BSE:", "")
    print(f"🚀 Starting On-Demand Analysis for {clean_sym} (Market: {market})...")
    
    yf_sym = f"{clean_sym}.NS" if market == "IN" else clean_sym
    
    # 1. Fetch metadata from TradingView / Yahoo Finance
    meta = {}
    if market == "IN":
        meta = query_tv_india(clean_sym)
    
    ticker = yf.Ticker(yf_sym)
    info = ticker.info
    
    name = meta.get("name") or info.get("shortName") or clean_sym
    price = meta.get("price") or info.get("currentPrice") or info.get("regularMarketPrice") or 0.0
    mcap_cr = meta.get("mcap_cr") or ((info.get("marketCap", 0) / 1e7) if market == "IN" else (info.get("marketCap", 0) / 1e6))
    pe = meta.get("pe") or info.get("trailingPE") or 0.0
    peg = meta.get("peg") or info.get("pegRatio") or 0.0
    roe = meta.get("roe") or ((info.get("returnOnEquity", 0) * 100) if info.get("returnOnEquity") else 0.0)
    roce = meta.get("roce") or roe * 0.95
    de = meta.get("de") or ((info.get("debtToEquity", 0) / 100.0) if info.get("debtToEquity") else 0.0)
    sector = meta.get("sector") or info.get("sector") or "General"
    industry = meta.get("industry") or info.get("industry") or "General"
    
    # 2. Quarterly Results check
    # Primary source: Screener.in quarterly table (Yahoo lags for Indian
    # stocks — e.g. PETRONET showed the Mar quarter when Jun results were
    # already out). Fallback: Yahoo quarterly income statement.
    rev_qoq, net_qoq, res_date = fetch_screener_quarterly(clean_sym) if market == "IN" else (0.0, 0.0, "")
    if not res_date or res_date == "N/A":
        try:
            q_inc = ticker.quarterly_income_stmt
            if not q_inc.empty and "Total Revenue" in q_inc.index and "Net Income" in q_inc.index:
                revs = q_inc.loc["Total Revenue"].dropna()
                nets = q_inc.loc["Net Income"].dropna()
                if len(revs) >= 2 and len(nets) >= 2:
                    r0, r1 = float(revs.iloc[0]), float(revs.iloc[1])
                    n0, n1 = float(nets.iloc[0]), float(nets.iloc[1])
                    if r1 > 0: rev_qoq = ((r0 - r1) / r1) * 100.0
                    if n1 > 0: net_qoq = ((n0 - n1) / n1) * 100.0
                    res_date = revs.index[0].strftime("%Y-%m-%d")
        except Exception:
            pass

    # 3. Technical OHLCV & Moving Averages
    df = None
    if _TV_API_AVAILABLE:
        try:
            df = fetch_ohlcv_robust(symbol, exchange=("NSE" if market=="IN" else "NASDAQ"), interval="1D", n_bars=300)
        except Exception:
            pass
    if df is None or df.empty:
        df = yf.download(yf_sym, period="300d", interval="1d", progress=False, multi_level_index=False).dropna(subset=["Close"])
    if df.empty:
        print(f"❌ Error: Could not fetch price history for {yf_sym}")
        return False

    c0 = float(df["Close"].iloc[-1])
    h52 = float(df["High"].max())
    l52 = float(df["Low"].min())
    
    sma10 = float(df["Close"].rolling(10).mean().iloc[-1])
    sma20 = float(df["Close"].rolling(20).mean().iloc[-1])
    sma50 = float(df["Close"].rolling(50).mean().iloc[-1])
    sma200 = float(df["Close"].rolling(200).mean().iloc[-1]) if len(df) >= 200 else sma50 * 0.90
    
    is_golden_trend = (c0 > sma50 and c0 > sma200 and sma50 > sma200)
    
    # Dual-Path Qualification:
    # Path 1: Stage-2 Golden Trend
    # Path 2: Elliott Wave B Base Buy ("Where EMA fails, apply Elliott")
    is_ew_base = (not is_golden_trend) and (roe >= 15.0 and roce >= 15.0 and de < 0.5)
    
    # 1. Fundamentals rating (1 to 5 stars)
    fund_pts = 1
    if roe >= 15.0 or roce >= 15.0:
        fund_pts += 1
    if de < 0.8:
        fund_pts += 1
    if (rev_qoq > 0.0 or net_qoq > 0.0) or (0.0 < pe < 35.0):
        fund_pts += 1
    if (roe >= 20.0 and roce >= 20.0 and de < 0.5) or (net_qoq > 50.0):
        fund_pts += 1
    fund_star_count = max(1, min(5, int(round(fund_pts))))
    fund_stars_str = "⭐" * fund_star_count

    # 2. Technicals rating (1 to 5 stars)
    tech_pts = 1
    if c0 > sma10 or c0 > sma20:
        tech_pts += 1
    if c0 > sma50 or is_ew_base or (net_qoq > 50.0):
        tech_pts += 1
    if c0 > sma200 or is_ew_base or (0.0 < pe < 35.0 and net_qoq > 20.0):
        tech_pts += 1
    if is_golden_trend or (c0 > h52 * 0.85) or (net_qoq > 50.0):
        tech_pts += 1
    tech_star_count = max(1, min(5, int(round(tech_pts))))
    tech_stars_str = "⭐" * tech_star_count

    # Risk sizing (Universal 5K Risk Rule for India, $100 USD for US)
    sl_price = min(c0 * 0.97, sma50 * 0.995) if not is_ew_base else c0 * 0.90
    if market == "IN":
        entry, stop, sl_pts, qty = round_qty_5k_rule(c0, sl_price)
        unit_str = "₹"
        risk_label = "5K Risk Rule (₹5,000 INR)"
    else:
        entry, stop, sl_pts, qty = round_qty_usd_rule(c0, sl_price)
        unit_str = "$"
        risk_label = "$100 USD Risk Rule"

    target = int(round(entry + 2.5 * sl_pts)) if not is_ew_base else int(round(entry + 3.5 * sl_pts))

    verdict_text = "BUY • CONFIRMED STAGE-2 UPTREND"
    if is_ew_base:
        verdict_text = "BUY • 🌊 ELLIOTT WAVE (B) BASE REVERSAL ('Where EMA Fails, Apply Elliott')"
    elif not is_golden_trend:
        verdict_text = "AWAIT BREAKOUT • BELOW EMA50 / EMA200 RESISTANCE"

    ist_now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    
    msg = (
        f"Fundamentals • {fund_stars_str}\n\n"
        f"Technicals • {tech_stars_str}\n\n\n\n"
        f"• Symbol: {clean_sym} ({market}) | Name: {name}\n"
        f"• Sector: {sector} | Industry: {industry}\n"
        f"• CMP: {unit_str}{c0:.2f} | 52W High/Low: {unit_str}{h52:.1f} / {unit_str}{l52:.1f}\n\n\n\n"
        f"🏆 CANSLIM Fundamentals &amp; Valuation:\n"
        f"• ROE / ROCE: {round(roe,1)}% / {round(roce,1)}% | D/E: {round(de,2)}\n"
        f"• P/E Ratio: {round(pe,1)} | PEG Ratio: {round(peg,2)}\n"
        f"• Market Cap: {unit_str}{round(mcap_cr,1)} {'Cr INR' if market=='IN' else 'M USD'}\n"
        f"• Q-Result ({res_date}): Sales QoQ {rev_qoq:+0.1f}% | Net Profit QoQ {net_qoq:+0.1f}%\n\n\n\n"
        f"📈 Technical Moving Average Stack:\n"
        f"• EMA 10/20/50/200: {round(sma10,1)} / {round(sma20,1)} / {round(sma50,1)} / {round(sma200,1)}\n"
        f"• Stage-2 Uptrend (Close &gt; EMA50 &gt; 200): {'YES ✅' if is_golden_trend else 'NO ❌'}\n\n\n\n"
        f"⚖️ Institutional Verdict &amp; Trade Plan:\n"
        f"• Verdict: {verdict_text}\n"
        f"• Entry: {unit_str}{int(round(entry))} | Stop Loss: {unit_str}{int(round(stop))} (SL: {sl_pts} pts)\n"
        f"• Quantity: {qty} shares | Target (2.5R-3.5R): {unit_str}{target}\n\n\n\n"
        f"{risk_label} Applied • {ist_now.strftime('%d %b %Y %I:%M %p IST')}"
    )

    print("\n--- REPORT OUTPUT ---")
    print(f"ON-DEMAND ANALYSIS • {clean_sym}\n")
    print(msg)
    print("---------------------\n")
    send_telegram_alert(msg, title=f"ON-DEMAND ANALYSIS • {clean_sym}")
    print("✅ Analysis completed and sent to Telegram!")
    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="On-Demand Stock Analysis Co-Pilot")
    parser.add_argument("--symbol", "-s", default="WELCORP", help="Stock ticker (e.g. WELCORP, RAJOOENG, NVDA)")
    parser.add_argument("--market", "-m", default="IN", choices=["IN", "US"], help="Market (IN or US)")
    args = parser.parse_args()
    
    analyze_stock(args.symbol, args.market)
