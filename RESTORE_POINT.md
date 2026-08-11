# 6MultiB Restore Point

## RestorePoint1

Stable snapshot:

- **Tag:** `RestorePoint1`
- **Commit:** `5a928da488862dcb33adf9a6525da8e11fdf15e9`
- **Release:** [RestorePoint1 — Stable 6MultiB](https://github.com/n2mu2/6MultiB/releases/tag/RestorePoint1)

## Create a recovery branch

Run these commands from a local clone of `n2mu2/6MultiB`:

```bash
git fetch --tags
git switch -c restore-restorepoint1 RestorePoint1
```

This creates a new branch from the stable restore point without changing `main`.

## Return to the current production branch

```bash
git switch main
```

> Do not reset or force-push `main` unless restoration has been explicitly approved and the recovery branch has been verified.
