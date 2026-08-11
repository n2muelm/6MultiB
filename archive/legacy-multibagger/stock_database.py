#!/usr/bin/env python3
# ==============================================================================
# 🔒 LOCKED FILE — DO NOT MODIFY 🔒
# Verified strategy math, 1-5⭐️ EMA star rating, Multiple of 10 Qty, and narration
# formatting locked on 2026-08-08 to protect against accidental modification.
# ==============================================================================
"""
stock_database.py — Unified Master Ticker Database for US Equities, NSE F&O Lot Sizes, and Swing Stocks
Provides clean access to:
  1. US NASDAQ & NYSE Equities (`data/us_tickers.txt`, 172 symbols)
  2. NSE F&O Symbols and Lot Sizes (`data/Dhan - Nse Fno Lot Size.csv`, 215 symbols)
  3. Indian Swing Stocks (`data/Swings Stocks.csv`, 962 mid/small/large cap symbols)
"""

import os
import csv
from typing import List, Dict, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

def _get_data_path(filename: str) -> str:
    path = os.path.join(DATA_DIR, filename)
    if os.path.exists(path):
        return path
    # Fallback to current working directory or workspace root /home/user/data
    alt_path = os.path.join("/home/user/data", filename)
    if os.path.exists(alt_path):
        return alt_path
    return filename

# ---------------------------------------------------------------------------
# 1. US EQUITIES DATABASE (data/us_tickers.txt)
# ---------------------------------------------------------------------------
def get_us_stocks_db() -> List[str]:
    """Returns the curated list of US NASDAQ & NYSE symbols from data/us_tickers.txt."""
    path = _get_data_path("us_tickers.txt")
    symbols = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    symbols.append(s.upper())
    return sorted(list(set(symbols)))

# ---------------------------------------------------------------------------
# 2. NSE F&O LOT SIZES & SYMBOLS (data/Dhan - Nse Fno Lot Size.csv)
# ---------------------------------------------------------------------------
def get_nse_fno_lot_sizes() -> Dict[str, int]:
    """
    Parses data/Dhan - Nse Fno Lot Size.csv and returns a dictionary mapping
    symbol (e.g. 'RELIANCE', 'TCS', 'BANKNIFTY') to its current lot size.
    """
    path = _get_data_path("Dhan - Nse Fno Lot Size.csv")
    lot_sizes = {}
    if not os.path.exists(path):
        return lot_sizes

    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if i == 0 or len(row) < 4:
                continue
            symbol = row[2].strip().upper()
            try:
                lot = int(row[3].strip())
                lot_sizes[symbol] = lot
            except ValueError:
                continue
    return lot_sizes

def get_fno_symbols(include_indices: bool = False) -> List[str]:
    """Returns a sorted list of all NSE F&O stock symbols."""
    lot_sizes = get_nse_fno_lot_sizes()
    indices = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
    symbols = []
    for s in lot_sizes.keys():
        if not include_indices and s in indices:
            continue
        symbols.append(s)
    return sorted(symbols)

# ---------------------------------------------------------------------------
# 3. INDIAN SWING STOCKS DATABASE (data/Swings Stocks.csv)
# ---------------------------------------------------------------------------
def get_swings_stocks_db() -> List[Dict[str, str]]:
    """
    Parses data/Swings Stocks.csv and returns a list of dictionaries with keys:
    Name, Price, Day Price Change, Change %, Volume, P/E Ratio, Market Cap
    """
    path = _get_data_path("Swings Stocks.csv")
    records = []
    if not os.path.exists(path):
        return records

    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("Name"):
                records.append(dict(row))
    return records

def get_swings_symbols() -> List[str]:
    """Returns all 962 company names/symbols from Swings Stocks.csv."""
    records = get_swings_stocks_db()
    return sorted([r["Name"].strip() for r in records if r.get("Name")])

if __name__ == "__main__":
    us_syms = get_us_stocks_db()
    fno_lots = get_nse_fno_lot_sizes()
    swing_recs = get_swings_stocks_db()
    print(f"✅ US Stocks DB: {len(us_syms)} symbols loaded.")
    print(f"✅ NSE F&O DB: {len(fno_lots)} F&O symbols loaded.")
    print(f"✅ Indian Swings DB: {len(swing_recs)} swing stocks loaded.")
