# Verify existing files — Alpha.7

- From **Fetch & Verify…**, choose **Verify existing files…**. No release
  lookup is required. Choose the saved version folder that contains
  `CluckPrints-report.json`. If a release and destination are already selected,
  its version folder is prefilled.
- In **CluckWatch**, open your existing Watchlist, select a previously fetched
  repository and click **Verify saved…**. That opens the last fetched version
  and checks its recorded first-seen Watch metadata (including any API
  SHA-256 values). No online check is needed.
- **Verify offline** rereads the report-listed payloads and checksum files.
  Both SHA-256 and SHA-512 and the size must match. Missing, changed, unreadable
  and conflicting history are shown per file. A connected Vault's recorded
  GitHub payload fingerprints are compared read-only, even if a replacement
  report agrees with the replacement bytes. Absent Vault records are not
  automatically created; report-only matches are labelled accordingly.
- No original receipt, file, Vault baseline, Watchlist or fetched status is
  rewritten. No file is downloaded, extracted, installed or deleted. A check
  is cancellable and only complete results are displayed.
- This supports completed GitHub Fetch receipts (format 1, including earlier
  previews). Copy & Verify receipts have another shape and are not yet
  supported. Incomplete folders, missing or malformed receipts, unsafe
  components, colliding names, links/reparse points, and over-limit reports
  are refused or flagged. Only report-listed files are checked; unrelated
  files or extracted contents are not scanned.
- The receipt itself is an ordinary local JSON file, not a signed attestation.
  If both it and the downloaded file are modified, a report-only check cannot
  detect that. A retained Vault or API digest in Watch provides additional
  evidence where present, not proof of authenticity or malware safety.
