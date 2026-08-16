# Changelog

All notable changes to **6MultiB** are recorded here.

## 2026-08-16 — 99AllResults retired; single 4★+ 6MultiB list
- `99AllResults` TradingView watchlist updates stopped completely.
- 4★/5★ results (EXC + BEST + GOOD) now all live on the single `6MultiB` list.
- Every sync deletes any stale `99AllResults` list from both TV accounts.
- Telegram unchanged: still only newly qualified 4★/5★ results (3★ never sent).
- 3★ and below remain fully stopped (no TV, no Telegram).

## 2026-08-13 — 🔶 bar on 6MultiB and 99AllResults

- Same `🔶🔶🔶…` separator as the other desks after the header.
- Another bar before any preserved manual symbols.
- Newest-first order is unchanged. Each bar is a unique length (TradingView drops duplicate `###` lines).

## 2026-08-13 — Actions title shows narration

- Scanner / analyze / daily workflows take a **narration** input used as the Actions run title.

## 2026-08-12 — RestorePoint3

- **Tag:** `RestorePoint3` on `f00cda4`
- TradingView `6MultiB` is **EXC only** (`⭐️⭐️⭐️✅`)
- Leftovers (`IMP` / `GOOD` / `BEST` and orders) sync to `99AllResults` (max 1,000)
- SQLite / Telegram / paper ledger still collect every internal 3/4/5 event
- Live fill: 40 EXC on `6MultiB`, 146 leftovers on `99AllResults`

## 2026-08-12 — RestorePoint2

- Compact 3/4/5★ narration, confidence, order intelligence, paper ledger
- On-Demand Co-Pilot (`analyze_single_stock.py`)

## 2026-08-11 — RestorePoint1

- 24x7 five-minute NSE/BSE result scanner
- Official PDF parse, dual-account TradingView sync, Telegram alerts
