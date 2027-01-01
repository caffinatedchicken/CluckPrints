# CluckPrints
**Every file leaves a print.** Local file fingerprints, verification and read-only archive previews.

A Windows-first GPL-3.0-or-later desktop utility from BAWK Collective.
CluckPrints complements your antivirus; it does not replace it.

## Release candidate: 0.1.0-rc.2

Unsigned Windows test candidate; not a public release. See [release checklist](docs/RELEASE.md) and [changelog](CHANGELOG.md).

- Compute SHA-256 and SHA-512 of one explicitly selected regular file, using bounded streaming reads.
- Paste a reference checksum of exactly 64 or 128 hex digits to compare bytes. Uppercase and surrounding whitespace are accepted. Compare against a separately authenticated reference from the publisher, not a random checksum on the internet.
- Browse ZIP central-directory metadata without decompressing, extracting, or executing a member. Flag suspicious paths, colliding Windows names, symbolic links, control characters, encryption, executable/script suffixes and unusually high declared compression ratios. These observations are not malware detections.
- A background worker keeps the desktop responsive, reports progress, supports cancel and refuses a completed fingerprint when detectable file changes occur during inspection.
- **Inspect** remains offline. **Fetch & Verify** is a separately initiated public GitHub release workflow; it downloads only selected payloads and relevant checksum assets, stages them temporarily, compares published references, copies into a fresh repository/version folder and rehashes the destination files. No tokens, account, telemetry, upload or implicit networking. Optional Watch monitoring is separately enabled. No automatic history by default. Hashes can be explicitly copied to the clipboard.

Alpha.12 fixes contrast in readonly dropdown fields and their expanded lists across Discovery, Watch and Copy & Verify. No networking or verification behavior changed.

Alpha.10 keeps the Inspect footer, safety notice and controls visible at the measured minimum window size, including longer messages and larger text scaling. Only the ZIP list expands; no verification behavior changed.

## Try it

With Python 3.14 and Tk installed, from the repository root:

```sh
python launcher.py
python -m unittest discover -s tests -v
python launcher.py --self-test
```

Open **Browse…** or enter a path, then **Inspect file**. Paste the trusted reference
in the checksum field; the comparison updates immediately. You can copy either
digest. ZIP contents are listed separately, with flagged entries first.

**Check on VirusTotal… (Alpha.9)** is an optional browser shortcut after a
completed local inspection. Confirm the warning to open the existing detection
report for the computed SHA-256, not a pasted checksum. The destination is
`https://www.virustotal.com/gui/file/<sha256>/detection`. CluckPrints sends no
file contents or paths, makes no API calls, stores no result and never uploads
files. The browser sends the hash to VirusTotal, whose service may retain or
share queried indicators; do not use confidential files. An unknown report or
zero detections is not a safety guarantee. Inspect, integrity and Vault results
remain independent of this external lookup.

For a public GitHub repo, click **Fetch & Verify…**, paste its repository link (latest stable release) or exact `/releases/tag/version` link, and click **Find release**. Select the payloads and choose a destination root. The program downloads reference files first, refuses missing/conflicting checksums, and creates a new `repo/version` folder only after all selected payloads verify. Each destination copy is read back and checked again. A local `CluckPrints-report.json` records integrity evidence. See [Fetch workflow and limits](docs/FETCH.md).

A Windows CI run builds an **unsigned** portable preview folder inside a ZIP,
runs synthetic checks against the packaged executable, exercises Inspect, Fetch, Copy & Verify, Vault and Watch windows with a fake release, and launches its desktop window.
Unzip the entire folder and run CluckPrints.exe; keep its internal files alongside it.
The RC.2 Windows x64 package targets Windows 10/11 and uses the installed
Microsoft Visual C++ v14 x64 runtime. If it is missing, install the
[official Microsoft redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) separately. CluckPrints does not bundle, download or install this runtime. No Python installation is needed for the packaged app.
A separately published SHA-256 accompanies the package. Verify the source/commit and
checksums; do not bypass operating-system or antivirus warnings solely because of a match.

## Copy & Verify — local / NAS and HTTPS (Alpha.4)

Select **Copy & Verify…** to transfer one existing file from your PC, an OS-mounted NAS, or an exact HTTPS/WebDAV file URL. Optionally paste a trusted SHA-256 or SHA-512. Without a trusted hash, a remote file is fetched twice and the two responses must match; local files are fingerprinted, staged and re-read. Staging and final destination are checked and no existing destination is overwritten. A fresh `filename.verified` folder contains the file and a local integrity report.

Direct HTTPS uses normal TLS certificate validation, same-origin redirects only and optional per-job Basic username/password. No credential persistence, no HTTP fallback, no automatic proxy use and no app-enforced VPN lock. WebDAV is exact file GET only (no directory listing/upload). The user must supply the file URL, not a landing page. Query strings are never retained in reports or Vault. Each completed transfer may be explicitly recorded in the existing Vault. See [Copy & Verify](docs/TRANSFER.md).

## Cluck Discovery (Alpha.11)

Open **Discover…**, type public search keywords or choose a topic category, then
click **Search** (up to 25 matches) or **Top 10 by stars**. Categories are GitHub
repository topics, not verified software classifications. Sort by popularity,
recent updates, or **Hidden eggs** (fewer than 500 stars, pushed within a year).
Archived projects are excluded unless selected. See the full owner/repository,
stars, last push, creation date, fork/archive state and reported license; unknown
licenses are not assumed open source. Similar names in the same results are a
review hint, not an accusation. GitHub estimates and incomplete results are
shown as such. Stars are not reviews, a safety verdict, or proof of authenticity.

**Open project on GitHub… (Alpha.13)** opens the selected canonical repository page in the default browser on explicit click. Read the README and Issues or star the project using your existing browser session. No CluckPrints login or automatic starring.

Each explicit search uses one bounded metadata GET to GitHub; no login, tokens,
query persistence, automatic searching or downloading. **Prepare Fetch…** and
**Prepare subscription…** fill the selected repository URL into the existing
windows. You still choose Find release or Subscribe there; no changes to history
or automatic subscriptions. Existing in-flight/prepared workflows are not replaced.
No code inspection, OS compatibility or release/asset availability claim is made
from search metadata alone. [Discovery details](docs/DISCOVERY.md).

## CluckWatch — repository subscriptions (Alpha.5)

Alpha.6 makes the file and repository tables resize within their dialogs,
keeping the destination, action buttons and status text visible at smaller
window sizes and larger font scales. No download or verification behavior changed.

Open **Watch…** and explicitly create or open a local unencrypted Watchlist.
Subscribe to public GitHub repository URLs, then use **Check selected** or
**Check all**. No account or startup networking. Optional in-session scheduling is off by default. It remembers
the first observed release and asset IDs, hashes, sizes and dates for each seen
tag. A changed known tag is blocked rather than silently updating the
observation. It also rechecks the last fetched release when latest differs.
A 30-day payload/checksum date gap is reported as a warning, not proof of tampering.

**Fetch & verify…** opens the same Fetch workflow with the checked release pinned,
payloads selected and the previous destination prefilled if available. The release
metadata is rechecked before downloading. Only a completed verified transfer
updates the last-fetched version. A fresh version folder is always used. No
automatic install, overwrite or release activation. For optional byte history
select an existing Vault in Fetch; the Watchlist by itself tracks metadata.
See [CluckWatch](docs/WATCH.md).

## The Watchin' BAWK (Alpha.8)

Start monitoring from an explicitly opened CluckWatch Watchlist. Choose every
2, 4 or 24 hours (4 hours default). It checks now, then at the selected interval
while the window remains open, including minimized. It stops on toggle-off or
close and never restarts automatically. It uses only bounded public GitHub
metadata requests. New/different releases, changed metadata, date warnings and
unavailable checks are reported once per unchanged alert in a session. Windows
notification area delivery is best effort; the Watch window always has the
results. No automatic download, installation, advisory lookup or Windows startup
registration. [Monitoring details](docs/WATCH.md).

## Verify existing files (Alpha.7)

Use **Verify existing files…** in Fetch, or **Verify saved…** in CluckWatch.
Recheck completed GitHub Fetch folders entirely offline. Size and both hashes
must match the original local report; any connected Vault baseline and, from
Watch, the recorded release metadata provide additional historical evidence.
No downloads, baseline updates or overwrites. See [saved-file recheck](docs/RECHECK.md).

## The Vault (optional)
Open **Vault…** and explicitly create or open a local SQLite database. Inspect compares a completed local fingerprint with the selected Vault; click **Remember inspected file** in the Vault window to save its first observation. Local identity is the absolute file path. Disconnect leaves the database unchanged.

For Fetch, check **Compare and remember in selected Vault** before the transfer. Prior verified bytes are matched by repository, exact release tag and case-normalized asset name (not asset ID). A changed same-version asset is blocked even if its replacement published checksums match. New fingerprints are recorded only after checksum and destination re-read succeed. Cancelled or failed verification does not add a baseline. No existing baseline is silently overwritten. A repeat matching fingerprint does not duplicate its baseline. A new version is independent.

**Standard Vault is unencrypted** and contains local paths, source names, versions, dates, sizes and checksums, not file contents. No automatic creation, retention or upload. Open an existing database again after restarting. Private/password-encrypted Vault is future work; use a trusted local encrypted volume if needed. The first observation cannot prove authenticity, and a process with write access to the database can tamper with it. See [Vault details](docs/VAULT.md).

## Limits

- A matching checksum only says the selected bytes match the reference. It does not certify trust, safety, authorship, or provenance.
- Signatures are **not** verified in this milestone. Neither are actual archive payloads, CRCs, file types or the contents of encrypted archives.
- ZIP preview supports regular single-disk ZIP (not ZIP64, split, or self-extracting archives). It rejects malformed directory records, over 8 MiB of directory metadata, or over 10,000 members. Hashing still works if preview is unavailable. The UI displays up to 500 members with observations first, and shows the full count.
- File metadata is checked before and after the read to catch ordinary concurrent changes. On Windows, fresh read-only handles provide consistent path and file-handle identity and timestamps; path-level creation time is not compared with handle-level change time. This is not a filesystem snapshot or a security boundary against a hostile process; do not verify a file while another program is rewriting it.
- Only files the user selects are opened. If you explicitly select a network-mounted or cloud-placeholder file, Windows/the filesystem may access the backing provider. Inspect itself makes no network requests. Fetch and direct HTTPS Copy & Verify connect only after user initiation. There is no automatic cloud scan.
- OS file dialogs and clipboard follow platform policy; no clipboard copy is automatic. No general batch inspection, shell integration or signature verification yet. Reputation reports are only viewed manually in the browser.

## Next milestones (not implemented)

- SFTP, WebDAV browsing, additional source protocols, proxy profiles and independent network lock.
- Portable update rollback and further detailed indicators.

1. Windows Authenticode verification with a clear distinction between embedded signature, signer trust, revocation checking and offline status.
2. Compare a file against a SHA-256 manifest and read-only batch verification; keep manifests portable and validate paths.
3. Private Vault, baseline review/history management, and read-only folder change snapshots.
4. CluckingFiles integration via an explicit local action. Never require either program to run.

## Build the Windows preview

See [docs/BUILD.md](docs/BUILD.md) and [docs/RESEARCH.md](docs/RESEARCH.md). Source is GPL-3.0-or-later; see LICENSE. Preview packages include the project's corresponding source, build instructions and runtime notices. No official release yet.
