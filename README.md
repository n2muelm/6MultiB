# 6MultiB — Alpha Scanner

`6MultiB` now runs only the **Alpha Scanner**. It watches the latest NSE and BSE
financial-result filings, evaluates only the companies that filed, and copies
qualifying **4-star and 5-star** results into the TradingView watchlist named
`6MultiB` in both configured TradingView accounts.

The previous multibagger engine and workflows are retained under
[`archive/legacy-multibagger/`](archive/legacy-multibagger/) and do not run.

## What the active scanner does

1. Requests recent corporate announcements from NSE and BSE.
2. Keeps only quarterly/annual financial-result filings.
3. Deduplicates by exchange, company, and filing day.
4. Fetches quarterly figures only for those newly filing companies.
5. Calculates YoY sales, profit, margin and EPS changes.
6. Rates each filing with the Alpha Scanner rules.
7. Adds active 4-star and 5-star symbols to `6MultiB` in TradingView account 1
   and account 2.
8. Preserves symbols that were already in either account's `6MultiB` list.

It does **not** crawl a stock universe, run the old EMA/CANSLIM scanner, send
Telegram messages, or place trades.

## Run from GitHub Actions

Open **Actions → Alpha Scanner — NSE/BSE filings to 6MultiB → Run workflow**.

Inputs:

- `lookback_days`: 1, 2, or 3 calendar days of filings.
- `max_filings_per_exchange`: safety limit for one run.
- `dry_run`: verifies both TradingView sessions without writing.

There is intentionally **no schedule**. The workflow runs manually only.

## Required GitHub Actions secrets

Configure these repository secrets (values are sourced from the private Secrets
repository, never from source code):

- `TV_SESSIONID`
- `TV_SESSIONID_SIGN`
- `TV_SESSIONID_2`
- `TV_SESSIONID_SIGN_2`

The workflow uses `TV_WATCHLIST_NAME=6MultiB` and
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

- `state/alpha_v4.db`: seen filing IDs and active Alpha results. GitHub Actions
  restores/saves it through the Actions cache.
- `output/latest_alerts.json`: latest structured report.
- `output/watchlist_6MultiB.txt`: TradingView-compatible active Alpha symbols.
- `output/alpha_v4.log`: execution log.

State and output are runtime files and are ignored by Git.

## Security

TradingView cookies must remain in GitHub Actions secrets or local environment
variables. Do not commit cookies, GitHub tokens, or Telegram credentials. Session
cookies and tokens should be rotated if they were ever pasted into chat, logs, or
repository history.
