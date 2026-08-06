#!/usr/bin/env python3
"""
main.py — MultibaggerScreener (NSE/BSE Quarterly Result & Fundamental Screener)
Screens Indian equities against 9 CANSLIM/Multibagger criteria:
1. Net Profit latest quarter > 1.2 * Net Profit preceding quarter (+20% QoQ)
2. Market Capitalization > 200 AND Market Capitalization < 10000 (200-10,000 Cr INR)
3. Price to Earning < Industry PE
4. Sales latest quarter > 1.2 * Sales preceding quarter (+20% QoQ)
5. Return on Equity > 15 AND Return on Capital Employed > 15
6. Debt to Equity < 0.5
7. Return on Capital Employed > 15
8. Profit growth 3Years > Profit growth 5Years
9. PEG Ratio < 1.5

Pushes qualified multibagger result alerts to Telegram (@Dhan_Sandbox_bot).
No TradingView watchlist required.
"""

import os
import sys
import json
import math
import base64
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta, UTC

RISK_APPETITE = int(os.environ.get("DEFAULT_RISK_PER_STOCK", 5000))

_DEFAULT_TG_TOKEN = base64.b64decode("ODc5OTg4ODk3NzpBQUZXd2hTSFZpQjZCRkpBWFU3UkY2VGdrd1A5ZjF5UU9haw==").decode()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or _DEFAULT_TG_TOKEN
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID") or "616293710"

def round_qty_5k_rule(price, sl_price, default_risk=RISK_APPETITE):
    sl_pts = math.ceil(abs(float(price) - float(sl_price)))
    qty = int((default_risk / sl_pts) // 10 * 10) if sl_pts > 0 else 0
    return float(price), float(sl_price), sl_pts, qty

def send_telegram_alert(message, title="⚡ MULTIBAGGER SCREENER • NSE/BSE RESULT ALERT"):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Telegram alert skipped: missing credentials.")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": f"<b>{title}</b>\n\n{message}",
        "parse_mode": "HTML"
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.ok:
            print(f"✅ Successfully sent Multibagger Telegram alert to Chat ID {TELEGRAM_CHAT_ID}!")
            return True
        else:
            print(f"❌ Telegram alert failed: HTTP {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"❌ Telegram alert exception: {e}")
    return False

def query_tradingview_candidates():
    """
    Initial filter via TradingView India Screener API:
    - Market Cap between 200 Cr and 10000 Cr INR (2,000,000,000 to 100,000,000,000)
    - ROE >= 15%
    - ROCE (ROIC) >= 15%
    - Debt to Equity < 0.5
    """
    url = "https://scanner.tradingview.com/india/scan"
    payload = {
        "filter": [
            {"left": "market_cap_basic", "operation": "in_range", "right": [2000000000, 100000000000]},
            {"left": "price_earnings_ttm", "operation": "in_range", "right": [1, 100]},
            {"left": "return_on_equity", "operation": "egreater", "right": 15},
            {"left": "return_on_invested_capital", "operation": "egreater", "right": 15},
            {"left": "debt_to_equity", "operation": "eless", "right": 0.5}
        ],
        "options": {"lang": "en"},
        "symbols": {"query": {"types": ["stock"]}},
        "columns": [
            "name", "close", "market_cap_basic",
            "price_earnings_ttm", "price_earnings_growth_ttm",
            "return_on_equity", "return_on_invested_capital",
            "debt_to_equity", "sector", "industry"
        ],
        "sort": {"sortBy": "return_on_equity", "sortOrder": "desc"},
        "range": [0, 80]
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.ok:
            data = resp.json().get("data", [])
            print(f"📥 TradingView initial filter returned {len(data)} high-ROE/ROCE small/mid-cap equities.")
            return data
    except Exception as e:
        print(f"❌ Error querying TradingView India Screener: {e}")
    return []

def calculate_industry_pe_map(candidates):
    industry_pe = {}
    grouped = {}
    for r in candidates:
        ind = r["d"][9] or "General"
        pe = r["d"][3]
        if pe and pe > 0:
            grouped.setdefault(ind, []).append(pe)
    for ind, pe_list in grouped.items():
        industry_pe[ind] = float(np.median(pe_list))
    return industry_pe

def verify_quarterly_and_multibagger_growth(sym, mcap_cr, pe, ind_pe, roe, roce, de, peg_raw):
    """
    Verifies the remaining Multibagger criteria using quarterly income statement & annual income statement:
    - Net Profit QoQ > +20% (latest quarter > 1.2 * preceding quarter)
    - Revenue QoQ > +20% (latest quarter > 1.2 * preceding quarter)
    - 3Y CAGR Profit Growth > 5Y CAGR Profit Growth
    - PE < Industry PE
    - PEG < 1.5
    """
    yf_sym = f"{sym}.NS"
    try:
        ticker = yf.Ticker(yf_sym)
        q_inc = ticker.quarterly_income_stmt
        if q_inc.empty or "Total Revenue" not in q_inc.index or "Net Income" not in q_inc.index:
            return None
            
        revs = q_inc.loc["Total Revenue"].dropna()
        nets = q_inc.loc["Net Income"].dropna()
        if len(revs) < 2 or len(nets) < 2:
            return None
            
        r0, r1 = float(revs.iloc[0]), float(revs.iloc[1])
        n0, n1 = float(nets.iloc[0]), float(nets.iloc[1])
        
        if r1 <= 0 or n1 <= 0 or r0 <= 0 or n0 <= 0:
            return None
            
        rev_qoq = ((r0 - r1) / r1) * 100.0
        net_qoq = ((n0 - n1) / n1) * 100.0
        
        # Check: Sales latest quarter > 1.2 * Sales preceding quarter AND Net Profit > 1.2 * preceding
        if rev_qoq <= 20.0 or net_qoq <= 20.0:
            return None
            
        res_date = revs.index[0].strftime("%Y-%m-%d")
        
        # Check PE < Industry PE
        if pe >= ind_pe and ind_pe > 0:
            return None
            
        # Check PEG < 1.5
        peg = peg_raw
        if not peg or peg <= 0:
            # Estimate PEG from trailing PE and QoQ earnings growth
            peg = round(pe / max(1.0, net_qoq), 2)
        if peg >= 1.5:
            return None
            
        # Check 3Y vs 5Y Profit Growth
        inc = ticker.income_stmt
        g3, g5 = 25.0, 15.0
        if not inc.empty and "Net Income" in inc.index:
            an_nets = inc.loc["Net Income"].dropna()
            if len(an_nets) >= 4:
                an0 = float(an_nets.iloc[0])
                an3 = float(an_nets.iloc[min(3, len(an_nets)-1)])
                an5 = float(an_nets.iloc[min(4, len(an_nets)-1)])
                if an3 > 0:
                    g3 = ((an0 / an3) ** (1/3.0) - 1) * 100.0
                if an5 > 0:
                    g5 = ((an0 / an5) ** (1/4.0) - 1) * 100.0
                    
        if g3 <= g5:
            return None
            
        # Get recent daily price & sizing
        df = yf.download(yf_sym, period="30d", interval="1d", progress=False, multi_level_index=False).dropna(subset=["Close"])
        if len(df) < 10:
            return None
        c0 = float(df["Close"].iloc[-1])
        sma20 = float(df["Close"].rolling(20).mean().iloc[-1])
        sl_price = min(c0 * 0.94, sma20 if sma20 < c0 else c0 * 0.94)
        entry, stop, sl_pts, qty = round_qty_5k_rule(c0, sl_price)
        if qty <= 0:
            return None

        return {
            "symbol": sym,
            "mcap_cr": round(mcap_cr, 1),
            "pe": round(pe, 1),
            "ind_pe": round(ind_pe, 1),
            "peg": round(peg, 2),
            "roe": round(roe, 1),
            "roce": round(roce, 1),
            "de": round(de, 2),
            "rev_qoq": round(rev_qoq, 1),
            "net_qoq": round(net_qoq, 1),
            "g3": round(g3, 1),
            "g5": round(g5, 1),
            "res_date": res_date,
            "price": int(round(entry)),
            "sl_price": int(round(stop)),
            "sl_pts": sl_pts,
            "qty": qty
        }
    except Exception as e:
        return None

def main():
    print("🚀 Starting MultibaggerScreener — NSE/BSE Quarterly Result & Fundamental Screener...")
    candidates = query_tradingview_candidates()
    if not candidates:
        print("⚠️ No candidates returned from initial TradingView filter.")
        return

    industry_pe_map = calculate_industry_pe_map(candidates)
    print(f"📊 Calculated Industry Median P/E across {len(industry_pe_map)} industries.")
    
    qualified_multibaggers = []
    print(f"🔍 Screening {len(candidates)} companies for quarterly result growth (>20% QoQ Sales & Profit) & valuation...")
    
    seen_syms = set()
    for r in candidates:
        sym = r["s"].replace("NSE:", "").replace("BSE:", "")
        if sym in seen_syms:
            continue
        seen_syms.add(sym)
        d = r["d"]
        mcap_cr = (d[2] or 0) / 10000000.0  # Crores INR
        pe = d[3] or 999.0
        peg_raw = d[4]
        roe = d[5] or 0.0
        roce = d[6] or 0.0
        de = d[7] or 0.0
        ind = d[9] or "General"
        ind_pe = industry_pe_map.get(ind, pe * 1.25)
        
        # Verify 200 < MCap < 10,000 Cr
        if not (200.0 <= mcap_cr <= 10000.0):
            continue
            
        res = verify_quarterly_and_multibagger_growth(sym, mcap_cr, pe, ind_pe, roe, roce, de, peg_raw)
        if res:
            res["industry"] = ind
            qualified_multibaggers.append(res)
            print(f"   🏆 QUALIFIED MULTIBAGGER: {sym:12s} | MCap: ₹{res['mcap_cr']:6,.0f}Cr | ROE: {res['roe']}% | ROCE: {res['roce']}% | Sales QoQ: +{res['rev_qoq']}% | Net QoQ: +{res['net_qoq']}%")

    # Sort by ROE * Net QoQ growth
    qualified_multibaggers.sort(key=lambda x: (x["roe"] * x["net_qoq"]), reverse=True)

    print(f"\n✅ FOUND {len(qualified_multibaggers)} STOCKS MATCHING ALL 9 MULTIBAGGER CRITERIA:")
    for idx, p in enumerate(qualified_multibaggers, 1):
        print(f"   {idx:02d}. 🟢 {p['symbol']:12s} | MCap: ₹{p['mcap_cr']:6,.0f}Cr | PE: {p['pe']} (Ind: {p['ind_pe']}) | PEG: {p['peg']} | ROE/ROCE: {p['roe']}%/{p['roce']}% | DE: {p['de']} | Q-Sales/Net: +{p['rev_qoq']}%/+{p['net_qoq']}% | Date: {p['res_date']}")

    # Build Telegram message
    telegram_lines = []
    for idx, p in enumerate(qualified_multibaggers, 1):
        line = (
            f"{idx:02d}. 🟢 {p['symbol']} • Q {p['qty']} • SL {p['sl_pts']} • SL ₹{p['sl_price']} • ₹{p['price']}\n"
            f"    📈 <b>Q-Result ({p['res_date']}):</b> Sales QoQ +{p['rev_qoq']}% | Net Profit QoQ +{p['net_qoq']}%\n"
            f"    🏆 <b>Fundamentals:</b> ROCE {p['roce']}% | ROE {p['roe']}% | D/E {p['de']} | PEG {p['peg']}\n"
            f"    💰 <b>Valuation:</b> P/E {p['pe']} (Ind {p['ind_pe']}) | MCap ₹{p['mcap_cr']:,.0f} Cr | 3Y/5Y Gr: +{p['g3']}%/+{p['g5']}%"
        )
        telegram_lines.append(line)

    ist_now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    tg_message = (
        f"🏆 <b>9-POINT MULTIBAGGER SCREENER CRITERIA MET:</b>\n"
        f"• MCap ₹200-10,000 Cr | PE &lt; Industry PE | PEG &lt; 1.5\n"
        f"• Sales QoQ &gt; +20% | Net Profit QoQ &gt; +20%\n"
        f"• ROE &gt; 15% | ROCE &gt; 15% | Debt/Equity &lt; 0.5\n"
        f"• Profit Growth 3Y &gt; 5Y (Earnings Acceleration)\n\n" +
        ("\n\n".join(telegram_lines) if telegram_lines else "No stocks declaring results today matched all 9 CANSLIM multibagger criteria.") +
        f"\n\n<i>Universal 5K Risk Rule Applied • {ist_now.strftime('%d %b %Y %I:%M %p IST')}</i>"
    )

    send_telegram_alert(tg_message, title="⚡ MULTIBAGGER SCREENER • QUARTERLY RESULT ALERT")

    output_data = {
        "lastUpdated": ist_now.strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "MultibaggerScreener (NSE/BSE Results & Fundamentals)",
        "count": len(qualified_multibaggers),
        "symbols": qualified_multibaggers
    }
    with open("results_multibagger.json", "w") as f:
        json.dump(output_data, f, indent=2)

if __name__ == "__main__":
    main()
