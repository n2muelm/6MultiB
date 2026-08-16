# 6MultiB — Top Quarterly Results Scanner

`6MultiB` runs every hour on a GitHub Actions schedule (manual dispatches
anytime for instant freshness). It watches fresh
NSE/BSE financial-result and material order/contract filings, applies confidence-
gated ratings, tracks forward outcomes and paper trades, and automatically updates
the TradingView watchlist named `6MultiB` in both configured accounts.

Its active output follows the **Top Quarterly Results** profile style:

- Stock name and TradingView symbol
- Filter-recognition date in compact format, such as `11.08`
- Compact importance mapping: internal 3 → `⭐️`, 4 → `⭐️⭐️`, 5 → `⭐️⭐️⭐️`
- Compact result labels: `IMP`, `GOOD`, `BEST`, and highlighted
  `⭐️⭐️⭐️✅ EXC`
- Price shown directly as `₹254`
- Valuation shortened to `LV`, `FV`, `HV`, `OV`, or `NA`
- Confidence shortened to `C96A`
- Material cautions such as falling OPM, operating profit, cash flow, or promoter
  holding

The previous multibagger engine and workflows are retained under
[`archive/legacy-multibagger/`](archive/legacy-multibagger/) and do not run.

## What the active scanner does

1. Requests recent corporate announcements from NSE and BSE.
2. Keeps quarterly/annual results plus order events classified as signed contract,
   purchase/work order, LoA, LoI, L1 or MoU.
3. Deduplicates by exchange, company, filing and trigger type.
4. Fetches quarterly figures only for newly filing companies. If an aggregator
   still shows an older quarter, it immediately parses the official exchange PDF
   instead of waiting for the secondary table to update.
5. Compares sales, operating profit, OPM, net profit and EPS with the comparable
   year-ago period.
6. Keeps internal 3/4/5 ratings while hiding internal 1/2 ratings. Watchlist
   narration displays them compactly as one/two/three stars.
7. Reads CMP, P/E, market cap, operating cash flow and promoter holding from the
   same company page.
8. Validates every ticker against TradingView before saving it. If an NSE symbol
   is suspended but its BSE ticker is live, it automatically uses BSE instead
   (for example `NSE:DHARSUGAR` → `BSE:DHARSUGAR`).
9. Resolves BSE scrip codes to canonical TradingView tickers (for example,
   `505504` → `BSE:GHVINFRA`) so BSE-only stocks display correctly.
10. Uses one compact TradingView header in 24-hour IST format, for example
   `Top Quarterly Results • Updated: 11.08.26 14:34 IST`, followed immediately
   by compact stock comments such as `11.08 • ⭐️⭐️⭐️ • BEST • ₹254 • LV • C96A`.
11. Orders scanner results by recognition time: newly detected symbols go to the
    top and older symbols move down; explicitly preserved symbols remain below.
12. Retains qualifying symbols for up to ten years instead of dropping recent
    history after 30 days; TradingView capacity is used as the practical limit.
13. Synchronizes one TradingView list in account 1 and account 2: `6MultiB`
    holds every 4★/5★ result (EXC + BEST + GOOD). The legacy `99AllResults`
    list is retired and deleted from TradingView. Results rated 3★ and below
    are stopped entirely — they are neither pushed to TradingView nor sent to
    Telegram. The SQLite ledger still stores every internal 3/4/5 event for
    history/calibration.
14. Sends an instant Telegram alert for every newly qualified 4★/5★ result
    (3★ and below are never alerted).
15. Polls hourly, retries unavailable data/tickers, and performs a
    safety TradingView reconciliation at least once every six hours.

It does **not** crawl a stock universe, track general corporate developments,
track PPT/concall price movement, run the old EMA/CANSLIM scanner, make buy/sell
recommendations, or place trades.

## Result and valuation labels

- Internal 3-star qualification → `⭐️ • IMP`
- Internal 4-star qualification → `⭐️⭐️ • GOOD`
- Internal 5-star qualification → `⭐️⭐️⭐️ • BEST`
- Multi-fold, high-confidence internal 5-star combination → `⭐️⭐️⭐️✅ • EXC`
- Valuation: Low → `LV`, Fair → `FV`, High → `HV`, Over → `OV`, unavailable → `NA`
- Confidence: 97%, grade A → `C97A`
- Compact cautions include `⚠ OPM↓9%`, `⚠ Sales↓`, `⚠ OP↓`, `⚠ CFO↓`,
  `⚠ CFO−`, and `⚠ Prom↓1%`.

All output is marked **for study purposes only**.

## Data confidence and star calibration

- Every result receives field-level completeness checks and an overall `A/B/C/D`
  confidence grade.
- A definitive internal 5 rating requires confidence ≥85%; internal 4 requires
  confidence ≥75%. Lower-confidence candidates are automatically capped.
- OPM is arithmetically reconciled against operating profit and revenue; OCR
  anomalies create explicit issues rather than silently increasing confidence.
- Each qualified event is recorded in a point-in-time ledger. Daily snapshots
  calculate D1/D5/D10/D20 return, NIFTY-relative excess return, and feed a
  calibration report.
- Star thresholds are not statistically changed until at least 100 events exist
  in each internal 3/4/5 tier.

## Order-book intelligence

Order ratings are separate from result ratings. The engine extracts contract
status, value, execution period, customer class and annualized revenue impact.
Status caps prevent an MoU (maximum 2⭐) or L1 bid (maximum 3⭐) from being treated
like a signed contract. Missing margin, customer, payment/working-capital terms or
execution period are shown as cautions. Internal 3/4/5 order signals enter 6MultiB
with their exact status visible; an L1 signal remains capped at the one-star display.

## Paper-trade outcome model

No broker orders are placed. New events enter a paper ledger at the next daily
snapshot using ₹5,000 simulated risk, a 5% close-based stop, a 12.5% target and a
10-day maximum hold. This exists to validate the rating mechanism before any live
execution layer is considered.

## Hourly GitHub Actions operation

The workflow runs once per hour. Each scheduled run checks five calendar days of
exchange filings and processes at most 50 unseen result filings per exchange.
Persistent cache state prevents previously handled filings from being rescanned.

The hourly cadence keeps the suite comfortably inside the GitHub Free included
minutes (previously the five-minute schedule exceeded them). Manual dispatches
(from the APTrade app or Actions) give instant freshness whenever you need it.

You can also open **Actions → Alpha Scanner — 24x7 NSE/BSE results to 6MultiB →
Run workflow** for a manual run.

Manual inputs:

- `lookback_days`: 1, 2, 3, 5, or 7 calendar days of filings (default: 5).
- `max_filings_per_exchange`: safety limit for one run.
- `dry_run`: verifies both TradingView sessions without writing.

Manual runs force a TradingView reconciliation. Scheduled runs write only when
results change, plus one safety reconciliation every six hours.

> **Actions usage:** the hourly schedule keeps well inside the GitHub Free
> included minutes. A self-hosted runner or small always-on server would allow
> faster cadences without billing.

## Required GitHub Actions secrets

Configure these repository secrets (values are sourced from the private Secrets
repository, never from source code):

- `TV_SESSIONID`
- `TV_SESSIONID_SIGN`
- `TV_SESSIONID_2`
- `TV_SESSIONID_SIGN_2`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

The workflow uses `TV_WATCHLIST_NAME=6MultiB` (single 4★+ list),
`TV_WATCHLIST_NAME_ALL=99AllResults` (legacy delete target only) and
`TV_PRESERVE_EXISTING=true`.

## Local run

```bash
python -m pip install -r requirements.txt
cp .env.example .env  # load it with your preferred environment tool
python alpha_scanner.py --once --dry-run-tv --require-tv-success
python alpha_scanner.py --once --require-tv-success
```

Useful flags:

```text
--once                One query cycle, synchronize TradingView, then exit
--dry-run-tv          Check both accounts without modifying either watchlist
--no-tv               Scan filings without calling TradingView
--require-tv-success  Fail unless every configured account succeeds
--continuous          Optional long-running polling/API mode
```

## State and output

- `state/alpha_v4.db`: seen filing IDs and active result details. GitHub Actions
  restores/saves it through the Actions cache.
- `output/latest_alerts.json`: structured result/order report.
- `output/outcome_calibration.json`: D1/D5/D10/D20 calibration and paper P&L.
- `output/watchlist_6MultiB.txt`: TradingView-compatible symbols and comments.
- `output/alpha_v4.log`: execution log.

State and output are runtime files and are ignored by Git.

## Security

See [`SECURITY.md`](SECURITY.md) for credential rotation, the automated secret/test
gate and the current GitHub-plan branch-protection limitation.

TradingView cookies must remain in GitHub Actions secrets or local environment
variables. Do not commit cookies, GitHub tokens, or Telegram credentials. Session
cookies and tokens should be rotated if they were ever pasted into chat, logs, or
repository history.
