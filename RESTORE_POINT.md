# 6MultiB Restore Points

## RestorePoint2 *(current)*

Stable snapshot of production `main`:

- **Tag:** `RestorePoint2`
- **Commit:** `30c7f9d44cb3f122cf5ae50d85fea59683a29b17`
- **Created:** 12 August 2026, 21:43:23 IST
- **Release:** [RestorePoint2 — Stable 6MultiB](https://github.com/n2mu2/6MultiB/releases/tag/RestorePoint2)

Includes RestorePoint1 plus:

- Internal 3/4/5 ratings with compact star narration (`⭐️` / `⭐️⭐️` / `⭐️⭐️⭐️` / `⭐️⭐️⭐️✅`)
- Confidence grades, order-book intelligence and paper-trade outcome ledger
- Compact TradingView + Telegram comments (`IMP` / `GOOD` / `BEST` / `EXC`, `LV`/`FV`/`HV`/`OV`, `C96A`)
- Implausible OPM percentages suppressed in cautions
- On-Demand Co-Pilot (`analyze_single_stock.py`) and related workflows

## RestorePoint1

Earlier stable snapshot:

- **Tag:** `RestorePoint1`
- **Commit:** `5a928da488862dcb33adf9a6525da8e11fdf15e9`
- **Created:** 11 August 2026, 19:17 IST
- **Release:** [RestorePoint1 — Stable 6MultiB](https://github.com/n2mu2/6MultiB/releases/tag/RestorePoint1)

## Create a recovery branch

Run these commands from a local clone of `n2mu2/6MultiB`:

```bash
git fetch --tags
git switch -c restore-restorepoint2 RestorePoint2
```

Or recover the previous snapshot:

```bash
git fetch --tags
git switch -c restore-restorepoint1 RestorePoint1
```

This creates a new branch from the chosen restore point without changing `main`.

## Return to the current production branch

```bash
git switch main
```

> Do not reset or force-push `main` unless restoration has been explicitly approved and the recovery branch has been verified.
