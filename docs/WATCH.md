# CluckWatch — Alpha.5

A separate, optional local Watchlist for public GitHub software releases.
No login, tokens, startup scan, notification daemon or telemetry. Optional
session-only scheduling is explicitly enabled, never implicit.

1. Open **Watch…**, then explicitly create or open a Watchlist database. It is
   standard, unencrypted SQLite, separate from Vault. Nothing is retained if
   you do not create/open one. It can be opened again after restarting.
2. Subscribe to an exact public repository URL (not a tag URL). Adding an
   entry is offline. Up to 20 subscriptions. Check selected or Check all
   starts a user-initiated cancellable worker; public GitHub API limits apply.
3. The first observation stores release ID, tag, publication date, prerelease
   flag, and asset IDs/names/sizes/API SHA-256/creation and update dates
   (where provided). Order changes alone are not changes. Up to 100 distinct
   first-seen tags per repository; no automatic deletion or baseline replacement.
4. Any difference in a recorded tag is a conservative **Release changed**
   warning and disables Fetch from the Watch window. Legitimate metadata
   edits can also cause this. If the last fetched tag differs from latest,
   it is rechecked; a change or an unavailable prior release blocks Fetch
   from this check. Earlier tags are retained but not all polled each time.
   A tag that appears as latest again is compared against its stored snapshot.
5. The latest tag returned by GitHub is not necessarily semantically newer.
   **Available**, **Previously fetched**, and **Different latest** describe
   observed tags and successful transfers, not installed software. A
   payload/checksum update-date difference of at least 30 days (or both creation
   dates if update dates are absent) is an informational warning.
6. **Fetch & verify…** pins the exact checked release in the existing Fetch
   dialog and preselects supported payloads. Select destination (the previous
   root is prefilled if present) and confirm. The pinned release is fetched
   again as metadata immediately before downloading; a changed snapshot
   blocks download. The existing public checksum requirement, temporary
   staging, optional explicit Vault comparison, exclusive version directory
   creation and destination re-read are unchanged. Only a successfully
   completed verified transfer updates last-fetched tag and destination root.
   Last fetched means at least one selected payload, not necessarily every
   release asset, and never an installed version.
7. Removing a subscription with confirmation deletes that repository's
   Watchlist metadata, not Vault baselines or downloaded files. To investigate
   a legitimate re-upload, review the differences independently; no automatic
   approval or baseline replacement is supported in Alpha.5.

**Alpha.7:** After a successful Fetch, **Verify saved…** checks the last
version folder offline against its saved report and existing Watch metadata;
any connected Vault is consulted read-only. See [recheck](RECHECK.md).

A Watchlist observation is not an authenticated publisher fingerprint or an
antivirus result. An attacker controlling the initial release can publish both
malicious bytes and matching checksums. Compare with separately trusted
signatures or references where available. The local database is not tamper-proof
against processes with write access to it.

The Watchlist stores repository names, observed release metadata and the
destination root of the latest completed watched Fetch. It never contains
raw downloads, credentials, query strings or URLs with embedded tokens.
Keep it on trusted local storage. Watchlist and Vault do not upload history.
## Alpha.8 — The Watchin' BAWK

1. Open a Watchlist, subscribe to the repositories you choose and select
   **2 hours**, **4 hours** (default), or **24 hours**. Click **Start monitoring**
   and confirm the network scope. A first check runs now. After each batch the
   next check is scheduled at the selected interval.
2. While the Watch window is open (minimized is fine), the same existing
   read-only GitHub release lookup and immutable metadata comparisons run.
   No asset downloads. At most one automatic batch at a time; it defers
   while a Fetch job is in progress, does not queue missed checks and limits
   each automatic batch to 45 metadata requests. On budget exhaustion or a
   GitHub rate-limit/refusal it stops the batch, labels uncompleted checks and
   starts with deferred repositories next time. No rapid retries.
3. New available tags, changed release metadata, date gaps and failed/unavailable
   checks are shown in the list and summarized once per unchanged alert in
   this monitoring session. Notification area messages contain only counts,
   not names or local paths; open CluckWatch for details. Native Windows
   notification delivery is best effort (Explorer, notification settings and
   Do Not Disturb can prevent display). The icon is a status indicator, not a
   tray-only application; use the normal taskbar to restore the window.
4. **Stop monitoring** cancels an active automatic batch and removes its tray
   icon. Closing the window also stops monitoring. Changing Watchlists requires
   stopping first. Restarting never reopens a database or automatically connects.
   No autostart, background service, separate daemon, auto-install or automatic
   security advisory scanning in this preview.
5. The report is metadata evidence, not proof of authenticity or byte
   verification. Failures are not claims of a compromise, and silence is not
   a malware verdict. GitHub public API limits still apply.

