# Security policy

## Current controls

- Runtime credentials are read only from GitHub Actions secrets/environment variables.
- Every push, pull request and daily security run scans tracked files for common credential patterns.
- Python compilation and the full test suite are required by the security workflow.
- `RestorePoint1` pins the last approved stable scanner snapshot.
- The scanner never writes source-code commits during scheduled runs.

## Branch protection limitation

GitHub's API currently returns HTTP 403 for branch protection/rulesets on this private repository's plan. True all-branch prevention therefore requires one of:

1. Upgrade the owner account to GitHub Pro and enable an all-branch update/deletion rule with no bypass actors.
2. Make the repository public and use free branch protection (not recommended for proprietary logic).
3. Use a separate self-healing guardian that reverts unauthorized refs (detective, not preventive).

Do not archive the repository while the 24x7 scanner is required; archiving stops scheduled Actions.

## Required credential rotation

Credentials ever pasted into chat or committed to Git history must be rotated at their providers. History cleanup does not make an exposed credential safe again.

Recommended production architecture: APTrade mobile app → authenticated backend relay → short-lived GitHub App token. Do not embed a long-lived GitHub PAT in an APK.
