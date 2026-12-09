# Public release boundary

The original source repository stays private. Its six-commit history contains
operational account/instance identifiers and private staging reports. Removing
files at the tip would not remove that history. The public release repository
is initialized independently from an audited allowlist and contains no source
Git objects, remote-tracking references, approval receipts or operational logs.

The initial snapshot includes authored packs, test fixtures, public artwork,
engineering/contract/environment guidance and generic operational scripts.
Machine-specific mission notes and historical plans/reports are excluded.
Tracked historical reports are retained locally and ignored in the source tree.

Audit method: inspect all reachable source-history blobs for credential patterns,
private identifiers, email/phone and private operational URLs; review matches by
file category without reproducing private values. Scan each exported text file
and PNG metadata separately (compressed pixels are not text records). The only
email-like source fixture is an intentional example.com URL-userinfo rejection
test. The creator avatar is an intentionally public asset URL. Loopback addresses
are required service/test contracts. Recheck the public root commit and all its
files before publishing; never import private source history into this repository.

This review reduces accidental disclosure; it is not a guarantee that a pattern
scanner can detect every possible secret. Future releases require the same manual
review and allowlist boundary. Household state and updater backups stay outside Git.
