# RestorePoint2 — 6MultiB (16 Aug 2026)

Verified-working snapshot.

## What this contains
- Quarterly results scanner: internal 4★/5★ gate, 99AllResults RETIRED —
  all 4★/5★ live on the single '6MultiB' list; legacy 99AllResults deleted
  from both TV accounts on every sync
- India positional technical tier (weekly VCP, NIFTY regime + RS)
- Cron: hourly · Telegram: only new 4★/5★ alerts (3★ never sent)
- 37/37 tests green · last live run: both accounts updated (318 symbols), legacy list deleted

## How to roll back
```bash
git fetch --all --tags
git reset --hard RestorePoint2
```

## Secrets needed
GH_PAT_FOR_SECRETS, GH_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
TV_SESSIONID, TV_SESSIONID_SIGN, TV_SESSIONID_2, TV_SESSIONID_SIGN_2
