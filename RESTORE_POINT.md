# 6MultiB Restore Points

## RestorePoint3 *(current)*

Stable snapshot of production `main`:

- **Tag:** `RestorePoint3`
- **Commit:** `f00cda43430f883232e905fb0277692c39a430ea`
- **Created:** 12 August 2026, 22:09:13 IST
- **Release:** [RestorePoint3 — Stable 6MultiB](https://github.com/n2mu2/6MultiB/releases/tag/RestorePoint3)

Includes RestorePoint2 plus:

- TradingView `6MultiB` holds only `⭐️⭐️⭐️✅ EXC`
- Leftovers (`IMP` / `GOOD` / `BEST` and orders) sync to `99AllResults` (max 1,000 newest)
- SQLite / Telegram / paper ledger still collect every internal 3/4/5 event
- Dual-account sync of both lists; `99AllResults` is created if missing

Verified live fill on 12 Aug 2026: 40 EXC on `6MultiB`, 146 leftovers on `99AllResults`.

## RestorePoint2

Previous stable snapshot:

- **Tag:** `RestorePoint2`
- **Commit:** `30c7f9d44cb3f122cf5ae50d85fea59683a29b17`
- **Created:** 12 August 2026, 21:43:23 IST
- **Release:** [RestorePoint2 — Stable 6MultiB](https://github.com/n2mu2/6MultiB/releases/tag/RestorePoint2)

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
git switch -c restore-restorepoint3 RestorePoint3
```

Or recover an earlier snapshot:

```bash
git fetch --tags
git switch -c restore-restorepoint2 RestorePoint2
git switch -c restore-restorepoint1 RestorePoint1
```

This creates a new branch from the chosen restore point without changing `main`.

## Return to the current production branch

```bash
git switch main
```

> Do not reset or force-push `main` unless restoration has been explicitly approved and the recovery branch has been verified.
