#!/usr/bin/env python3
# ==============================================================================
# 🔒 LOCKED FILE — DO NOT MODIFY 🔒
# Verified strategy math, 1-5⭐️ EMA star rating, Multiple of 10 Qty, and narration
# formatting locked on 2026-08-08 to protect against accidental modification.
# ==============================================================================
"""
build_stocks_database.py
Parses uploaded stock CSV databases ('Dhan - Nse Fno Lot Size.csv' and 'Swings Stocks.csv')
alongside US tickers ('us_tickers.txt') into standardized JSON databases for use across
US_VCP, 5SwingGH, OptionChainCAS, and other scanners.
"""
import csv
import json
import os

def parse_fno_lot_sizes(csv_path):
    results = {}
    if not os.path.exists(csv_path):
        return results
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            sym = row.get("Symbol", "").strip()
            if not sym:
                continue
            lot = (row.get("Lot Size (Jun 2026)") or row.get("Lot Size (Jul 2026)") or "1").strip()
            try:
                lot_int = int(lot)
            except ValueError:
                lot_int = 1
            results[sym] = {
                "symbol": sym,
                "name": row.get("All Companies", "").strip(),
                "screener_url": row.get("Screener", "").strip(),
                "lot_size": lot_int
            }
    return results

def parse_swings_stocks(csv_path):
    results = []
    if not os.path.exists(csv_path):
        return results
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row.get("Name", "").strip()
            if not name:
                continue
            
            def parse_num(val_str):
                s = val_str.replace(",", "").replace("%", "").strip()
                try:
                    return float(s)
                except ValueError:
                    return 0.0

            results.append({
                "name": name,
                "price": parse_num(row.get("Price", "0")),
                "change_percent": parse_num(row.get("Change %", "0")),
                "volume": int(parse_num(row.get("Volume", "0"))),
                "pe_ratio": parse_num(row.get("P/E Ratio", "0")),
                "market_cap_cr": parse_num(row.get("Market Cap", "0"))
            })
    return results

def parse_us_tickers(txt_path):
    results = []
    if not os.path.exists(txt_path):
        return results
    with open(txt_path, 'r', encoding='utf-8') as f:
        for line in f:
            sym = line.strip()
            if sym and not sym.startswith("#"):
                results.append(sym)
    return results

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    fno_csv = os.path.join(base_dir, "dhan_nse_fno_lot_size.csv")
    swing_csv = os.path.join(base_dir, "swings_stocks.csv")
    us_txt = os.path.join(os.path.dirname(base_dir), "US_VCP", "us_tickers.txt")
    if not os.path.exists(us_txt):
        us_txt = os.path.join(base_dir, "us_tickers.txt")

    fno_db = parse_fno_lot_sizes(fno_csv)
    swing_db = parse_swings_stocks(swing_csv)
    us_db = parse_us_tickers(us_txt)

    fno_json_path = os.path.join(base_dir, "fno_lot_sizes.json")
    swing_json_path = os.path.join(base_dir, "swing_stocks_database.json")
    us_json_path = os.path.join(base_dir, "us_stocks_database.json")
    combined_path = os.path.join(base_dir, "combined_stocks_master.json")

    with open(fno_json_path, "w") as f:
        json.dump(fno_db, f, indent=2)
    with open(swing_json_path, "w") as f:
        json.dump(swing_db, f, indent=2)
    with open(us_json_path, "w") as f:
        json.dump(us_db, f, indent=2)
    with open(combined_path, "w") as f:
        json.dump({
            "fno_symbols_count": len(fno_db),
            "swing_stocks_count": len(swing_db),
            "us_stocks_count": len(us_db),
            "fno_lot_sizes": fno_db,
            "swing_stocks": swing_db,
            "us_stocks": us_db
        }, f, indent=2)

    print(f"✅ Created fno_lot_sizes.json ({len(fno_db)} F&O symbols)")
    print(f"✅ Created swing_stocks_database.json ({len(swing_db)} swing stocks)")
    print(f"✅ Created us_stocks_database.json ({len(us_db)} US stocks)")
    print(f"✅ Created combined_stocks_master.json")

if __name__ == "__main__":
    main()
