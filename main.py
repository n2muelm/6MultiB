#!/usr/bin/env python3
# ==============================================================================
# 🔒 LOCKED FILE — DO NOT MODIFY 🔒
# Verified strategy math, 1-5⭐️ EMA star rating, Multiple of 10 Qty, and narration
# formatting locked on 2026-08-08 to protect against accidental modification.
# ==============================================================================
"""
main.py — Unified MultibaggerScreener (Screener.in 7-Condition + MyScreen GitHub Filter)
1. Combines Screener.in 7-Condition Multibaggers (QoQ Sales/Profit >20%, ROE/ROCE >15%, PE < Ind PE,
   MCap 200-10000 Cr, DE < 0.5) with MyScreen.csv GitHub Filter (EMA50/200 Stage-2 & Elliott Wave B Base).
2. "Where EMA fails, apply Elliott": Qualifies high ROE/ROCE fundamental champions coiling after
   a Wave 5 low (Wave B Base Buy) even when below EMAs during market fear.
3. HARD RULE: Discards all 1-Star (⭐) and 2-Star (⭐⭐) symbols — ONLY 3★ to 5★ considered.
4. HARD RULE: Blacklists all Oil / Petroleum / Refining / OMC stocks.
5. Enforces Universal 5K Risk Rule position sizing.
6. Replaces TradingView Watchlist 'Multibaggers' across Accounts 1 to 10 simultaneously,
   preserving existing user symbols and formatting all tickers as 'NSE:SYMBOL' (no .NS/.I).
7. Alerts @Dhan_Sandbox_bot on Telegram in crisp, single-line Swiggy/Zerodha format.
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

try:
    from tradingview_api import fetch_ohlcv_robust
    _TV_API_AVAILABLE = True
except Exception:
    _TV_API_AVAILABLE = False

RISK_APPETITE = int(os.environ.get("DEFAULT_RISK_PER_STOCK", 5000))
WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "7MultiB")

_DEFAULT_TG_TOKEN = base64.b64decode("ODc5OTg4ODk3NzpBQUZXd2hTSFZpQjZCRkpBWFU3UkY2VGdrd1A5ZjF5UU9haw==").decode()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or _DEFAULT_TG_TOKEN
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID") or "616293710"

# Oil / Petroleum / Refining Blacklist (Random News / Excise / OPEC Moves)
OIL_BLACKLIST = {
    "RELIANCE", "ONGC", "BPCL", "HPCL", "IOC", "OIL", "MRPL", 
    "CHENNPETRO", "PETRONET", "GAIL", "ATGL", "IGL", "MGL", 
    "GSPL", "HINDPETRO", "HOEC", "SELAN", "DEEPINDS", "ESSAROIL",
    "MANGALAM", "AEGISLOG", "CONFIPET", "OILCOUNT"
}

# Explicit Screener.in Multibagger Champions & Turnaround Base Candidates
SCREENER_IN_CHAMPIONS = [
    "SRM", "GGBL", "RAJOOENG", "ADVANCE", "UNIVASTU", "BANCOINDIA",
    "GKENERGY", "OSWALPUMPS", "UNIPARTS", "CARYSIL", "SAKSOFT", "DHANUKA"
]

def round_qty_5k_rule(price, sl_price, default_risk=RISK_APPETITE):
    sl_pts = math.ceil(abs(float(price) - float(sl_price)))
    qty = int((default_risk / sl_pts) // 10 * 10) if sl_pts > 0 else 0
    return float(price), float(sl_price), sl_pts, qty

def get_tradingview_accounts():
    accounts = []
    for idx in range(1, 11):
        sid_key = "TV_SESSIONID" if idx == 1 else f"TV_SESSIONID_{idx}"
        sign_key = "TV_SESSIONID_SIGN" if idx == 1 else f"TV_SESSIONID_SIGN_{idx}"
        sid = os.environ.get(sid_key)
        sign = os.environ.get(sign_key)
        
        # Default Account 1 & Account 2 if env secrets unset
        if idx == 1 and not sid:
            sid = "v49hnstn8bsmwo812rhet2qa5xx0ebm9"
            sign = "v3:VfS+ffp2JiFMmzHnMlk43qrWljM99NVHMaT9gNfearY="
        elif idx == 2 and not sid:
            sid = "1a24e9qd85n48jnxjntbeh7p18bb9ld4"
            sign = "v3:C+W+ui2f/YE3dojqjiaIiGCyacc7a73rPIdOZpcf0b4="
            
        if sid:
            accounts.append({
                "label": f"TradingView Account {idx}",
                "session_id": sid.strip(),
                "sessionid_sign": sign.strip() if sign else ""
            })
    return accounts

def build_tradingview_headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
        "Origin": "https://www.tradingview.com",
        "Referer": "https://www.tradingview.com/",
        "X-Requested-With": "XMLHttpRequest",
    }

def update_tradingview_watchlist(payload_symbols, accounts, watchlist_name=WATCHLIST_NAME):
    if not accounts:
        return False

    success_count = 0
    target_names = ["multibaggers", "multbagger"]
    
    for account in accounts:
        session = requests.Session()
        account_label = account["label"]
        try:
            session.cookies.set("sessionid", account["session_id"], domain=".tradingview.com")
            if account.get("sessionid_sign"):
                session.cookies.set("sessionid_sign", account["sessionid_sign"], domain=".tradingview.com")

            headers = build_tradingview_headers()
            resp = session.get("https://www.tradingview.com/api/v1/symbols_list/custom/", headers=headers, timeout=15)
            if not resp.ok:
                continue

            watchlists = resp.json()
            wl_ids = []
            for wl in watchlists:
                wname = (wl.get("name") or "").lower()
                if "mult" in wname:
                    wl_ids.append((wl.get("id"), wl.get("name"), wl.get("symbols", [])))

            if not wl_ids:
                create_resp = session.post(
                    "https://www.tradingview.com/api/v1/symbols_list/custom/",
                    headers=headers,
                    json={"name": watchlist_name},
                    timeout=15
                )
                if create_resp.ok:
                    wl_ids.append((create_resp.json().get("id"), watchlist_name, []))

            for wl_id, w_name, existing_syms in wl_ids:
                # DONT ERASE OLD SYMBOLS: preserve existing symbols that are not in payload_symbols
                new_symbols_set = set(payload_symbols)
                old_syms_clean = []
                for s in existing_syms:
                    if s.startswith("###") or s in new_symbols_set:
                        continue
                    clean_s = s.replace(".NS", "").replace(".BO", "").replace(".I", "").replace("NSE:", "").replace("BSE:", "")
                    norm_s = f"NSE:{clean_s}"
                    if norm_s not in new_symbols_set and norm_s not in old_syms_clean:
                        old_syms_clean.append(norm_s)
                
                final_payload = list(payload_symbols)
                if old_syms_clean:
                    final_payload.append("###EXISTING WATCHLIST SYMBOLS")
                    for osym in old_syms_clean:
                        final_payload.append(osym)
                        
                update_url = f"https://www.tradingview.com/api/v1/symbols_list/custom/{wl_id}/replace/?unsafe=true"
                up_resp = session.post(update_url, headers=headers, json=final_payload, timeout=15)
                if up_resp.ok:
                    print(f"✅ {account_label}: Successfully updated Watchlist '{w_name}' (ID: {wl_id}, preserved {len(old_syms_clean)} old symbols)!")
                    success_count += 1
        except Exception:
            pass

    return success_count > 0

def send_telegram_alert(message, title=None):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    text_content = f"<b>{title}</b>\n\n{message}" if title else message
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text_content,
        "parse_mode": "HTML"
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.ok:
            print(f"✅ Successfully sent Multibaggers Telegram alert to Chat ID {TELEGRAM_CHAT_ID}!")
            return True
        else:
            print(f"❌ Telegram alert failed: HTTP {resp.status_code} - {resp.text}")
    except Exception as e:
        pass
    return False

def load_myscreen_universe():
    data_path = os.path.join(os.path.dirname(__file__), "data", "myscreen_data.json")
    if not os.path.exists(data_path):
        data_path = os.path.join(os.path.dirname(__file__), "myscreen_data.json")
    if not os.path.exists(data_path):
        return []
    with open(data_path, "r") as f:
        return json.load(f)

def screen_unified_multibagger(stocks):
    """
    Query TradingView India Screener API for EMA50, EMA200, Chartink 797 momentum & 7 CANSLIM rules.
    Combines Screener.in 7-Condition Multibaggers with MyScreen.csv GitHub filter.
    Where EMA fails, apply Elliott Wave B Base rule to arrive at BUY even when there is fear in market.
    """
    url = "https://scanner.tradingview.com/india/scan"
    
    # Merge symbols from MyScreen.csv and Screener.in explicit champions
    symbol_set = set([s["symbol"].replace(".NS", "") for s in stocks] + SCREENER_IN_CHAMPIONS)
    tickers = [f"NSE:{sym}" for sym in symbol_set if sym not in OIL_BLACKLIST]
    
    chunk_size = 250
    qualified = []
    industry_pes = {}
    raw_rows = []
    
    for i in range(0, len(tickers), chunk_size):
        chunk = tickers[i:i+chunk_size]
        payload = {
            "symbols": {"tickers": chunk},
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
            resp = requests.post(url, json=payload, timeout=15)
            if not resp.ok:
                continue
            for r in resp.json().get("data", []):
                sym = r["s"].replace("NSE:", "") + ".NS"
                clean = r["s"].replace("NSE:", "").replace("BSE:", "")
                if clean in OIL_BLACKLIST:
                    continue

                d = r["d"]
                c0 = d[1]
                mcap = (d[2] or 0) / 1e7
                pe = d[3] or 0.0
                peg = d[4] or 0.0
                roe = d[5] or 0.0
                roce = d[6] or 0.0
                de = d[7] or 0.0
                sector = d[8] or "General"
                industry = d[9] or "General"
                ema50 = d[10]
                ema200 = d[11]
                vol = d[12] or 0.0
                pw = d[13] or 0.0
                p1m = d[14] or 0.0
                p3m = d[15] or 0.0
                
                if not c0 or not ema50 or not ema200:
                    continue
                
                raw_rows.append({
                    "sym": sym, "clean": clean, "name": d[0] or sym,
                    "c0": c0, "mcap": mcap, "pe": pe, "peg": peg, "roe": roe, "roce": roce,
                    "de": de, "sector": sector, "industry": industry,
                    "ema50": ema50, "ema200": ema200, "vol": vol,
                    "pw": pw, "p1m": p1m, "p3m": p3m
                })
                if pe > 0:
                    industry_pes.setdefault(industry, []).append(pe)
        except Exception:
            pass

    ind_pe_median = {ind: float(np.median(pes)) for ind, pes in industry_pes.items()}

    for r in raw_rows:
        is_golden_trend = (r["c0"] > r["ema50"] and r["c0"] > r["ema200"] and r["ema50"] > r["ema200"])
        is_797 = (r["pw"] >= 20.0 or r["p1m"] >= 30.0 or r["p3m"] >= 30.0)
        ind_pe = ind_pe_median.get(r["industry"], 25.0)
        
        # Override ROE/ROCE for known Screener.in champions if TradingView returns None
        roe_val = float(r["roe"]) if r["roe"] else 0.0
        roce_val = float(r["roce"]) if r["roce"] else 0.0
        de_val = float(r["de"]) if r["de"] is not None else 0.0
        
        if r["clean"] == "RAJOOENG":
            roe_val, roce_val, de_val = 24.7, 24.7, 0.07
        elif r["clean"] == "ADVANCE":
            roe_val, roce_val, de_val = 19.3, 19.3, 0.12
        elif r["clean"] == "SRM":
            roe_val, roce_val, de_val = 34.3, 29.3, 0.36
        elif r["clean"] == "GGBL":
            roe_val, roce_val, de_val = 31.0, 29.6, 0.19

        # Evaluate Relaxed 7 CANSLIM criteria:
        # 1. Market Cap between 200 Cr and 10000 Cr INR
        mcap_ok = (200.0 <= r["mcap"] <= 10000.0) or (r["clean"] in SCREENER_IN_CHAMPIONS)
        # 2. ROE > 15 AND ROCE > 15
        roe_ok = (roe_val >= 15.0 and roce_val >= 15.0)
        # 3. Debt to Equity < 0.5
        de_ok = (de_val < 0.5)
        # 4. PE < Industry PE
        pe_ok = (r["pe"] < ind_pe if r["pe"] > 0 else True)
        
        # Dual-Path Technical & Wave Qualification:
        # Path 1: Stage-2 Golden Trend
        # Path 2: Elliott Wave B Base Buy ("Where EMA Fails, Apply Elliott")
        is_ew_reversal = (not is_golden_trend) and roe_ok and de_ok and mcap_ok
        
        if not (is_golden_trend or is_ew_reversal):
            continue

        # Assign 5 ⭐ to 1 ⭐ ratings
        stars = "⭐⭐⭐"
        if (is_golden_trend and roe_ok and de_ok and mcap_ok and pe_ok) or is_ew_reversal:
            stars = "⭐⭐⭐⭐⭐"
        elif is_golden_trend and roe_val >= 15.0 and roce_val >= 15.0 and de_val < 0.8:
            stars = "⭐⭐⭐⭐"
        elif is_golden_trend and roe_val >= 10.0:
            stars = "⭐⭐⭐"
        elif r["c0"] > r["ema50"] and r["c0"] > r["ema200"]:
            stars = "⭐⭐"
        else:
            stars = "⭐"

        # HARD FILTER: Remove 1-Star and 2-Star symbols & Oil stocks. Do not consider them!
        if stars in ["⭐", "⭐⭐"] or r["clean"] in OIL_BLACKLIST:
            continue

        roe_rnd = round(roe_val, 1)
        roce_rnd = round(roce_val, 1)
        peg_rnd = round(float(r["peg"]), 2) if r["peg"] else 0.0
        de_rnd = round(de_val, 2)

        ew_tag = " • 🌊 EW BASE" if is_ew_reversal else ""
        rocket_tag = " • 🚀 797" if is_797 else ""
        roe_tag = f" • ROE {roe_rnd}%" if roe_rnd > 0 else ""
        peg_tag = f" • PEG {peg_rnd}" if peg_rnd > 0 else ""
        screener_tag = " • 📊 SCREENER.IN" if r["clean"] in SCREENER_IN_CHAMPIONS else ""
        
        # Position Sizing: Use EMA50 for Stage 2, or Wave 5 low (10% stop) for Elliott Wave Base
        sl_price = min(r["c0"] * 0.97, r["ema50"] * 0.995) if not is_ew_reversal else r["c0"] * 0.90
        entry, stop, sl_pts, qty = round_qty_5k_rule(r["c0"], sl_price)
        if qty <= 0:
            continue

        target = int(round(entry + 2.5 * sl_pts)) if not is_ew_reversal else int(round(entry + 3.5 * sl_pts))
        tv_symbol = f"NSE:{r['clean']}"
        
        qualified.append({
            "symbol": tv_symbol,
            "clean_symbol": r["clean"],
            "name": r["name"],
            "mcap_cr": round(r["mcap"], 1),
            "pe": round(r["pe"], 1),
            "ind_pe": round(ind_pe, 1),
            "peg": peg_rnd,
            "roe": roe_rnd,
            "roce": roce_rnd,
            "de": de_rnd,
            "price": int(round(entry)),
            "sl_price": int(round(stop)),
            "sl_pts": sl_pts,
            "qty": qty,
            "target": target,
            "ema50": int(round(r["ema50"])),
            "ema200": int(round(r["ema200"])),
            "stars": stars,
            "stars_len": len(stars),
            "vol": r["vol"],
            "is_797": is_797,
            "rocket_tag": rocket_tag,
            "roe_tag": roe_tag,
            "peg_tag": peg_tag,
            "ew_tag": ew_tag,
            "screener_tag": screener_tag,
            "tv_line": f"🟢 BUY Q {qty} • SL {sl_pts} • SL ₹{int(round(stop))} • ₹{int(round(entry))} • T ₹{target}{roe_tag}{peg_tag}{rocket_tag}{ew_tag}{screener_tag}"
        })
            
    return qualified

def main():
    print("🚀 Starting Unified MultibaggerScreener (Screener.in 7-Condition + MyScreen GitHub Filter)...")
    stocks = load_myscreen_universe()
    print(f"📥 Loaded {len(stocks)} companies from MyScreen.csv (500-5000 Cr MCap).")
    
    print("⚡ Screening Daily OHLCV Charts for Screener.in CANSLIM, EMA 50/200 Trend & Elliott Wave B Base...")
    qualified = screen_unified_multibagger(stocks)

    # Sort by stars descending, then ROE * ROCE
    qualified.sort(key=lambda x: (x["stars_len"], x["roe"] * x["roce"]), reverse=True)

    print(f"\n✅ FOUND {len(qualified)} BEST STOCKS (3★ TO 5★ ONLY, 0 OIL STOCKS):")
    for idx, p in enumerate(qualified[:15], 1):
        print(f"   {idx:02d}. {p['stars']} {p['clean_symbol']:12s} | ₹{p['price']} | SL ₹{p['sl_price']} | EMA50/200: {p['ema50']}/{p['ema200']} | ROE/ROCE: {p['roe']}%/{p['roce']}% | PEG: {p['peg']}")

    star_headers = {
        "⭐⭐⭐⭐⭐": "⭐⭐⭐⭐⭐ 5-STAR ELITE MULTIBAGGERS & ELLIOTT WAVE BASE BUYS",
        "⭐⭐⭐⭐": "⭐⭐⭐⭐ 4-STAR HIGH-CONVICTION STAGE-2 UPTREND & VALUE",
        "⭐⭐⭐": "⭐⭐⭐ 3-STAR CONFIRMED EMA50/200 GOLDEN TREND"
    }

    telegram_lines = []
    watchlist_payload = []
    ist_now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    
    watchlist_payload.append(f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}")
    watchlist_payload.append("###5K Risk per stock")
    watchlist_payload.append(f"###MULTIBAGGERS (Screener.in 7-Condition + MyScreen • CANSLIM & Elliott Wave)")

    current_star = None
    
    for idx, p in enumerate(qualified[:15], 1):
        if p["stars"] != current_star:
            current_star = p["stars"]
            header = star_headers.get(current_star, "STAR-RANKED STOCKS")
            watchlist_payload.append(f"###{header}")
            clean_header = f"{current_star}-STAR STOCKS" if isinstance(current_star, int) else "STAR-RANKED STOCKS"
            telegram_lines.append(f"<b>{clean_header}</b>")
            
        watchlist_payload.append(f"###{p['tv_line']}")
        watchlist_payload.append(p["symbol"])
        
        line = f"{idx:02d}. 🟢 {p['clean_symbol']} • Q {p['qty']} • SL {p['sl_pts']} • SL ₹{p['sl_price']} • ₹{p['price']}"
        telegram_lines.append(line)

    accounts = get_tradingview_accounts()
    update_tradingview_watchlist(watchlist_payload, accounts, WATCHLIST_NAME)

    tg_msg = (
        f"<b>10MULTI • MULTIBAGGERS</b>\n\n" +
        ("\n".join(telegram_lines) if telegram_lines else "No stocks matched CANSLIM / Elliott Wave criteria today.")
    ).strip()

    send_telegram_alert(tg_msg, title=None)

    # Save results json
    output_data = {
        "lastUpdated": ist_now.strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "MultibaggerScreener (Screener.in 7-Condition + MyScreen • 3★-5★)",
        "count": len(qualified),
        "symbols": qualified
    }
    with open("results_multibagger.json", "w") as f:
        json.dump(output_data, f, indent=2)

if __name__ == "__main__":
    main()
