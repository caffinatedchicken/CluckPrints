# The Vault — Alpha.3

Vault is an optional unencrypted SQLite database selected explicitly for each
session. No account, hidden history, startup database, file contents, or network
lookup. Create a new filename (existing files are refused), or open the database
you already own. Disconnecting or closing CluckPrints does not remove it.
Keep it on trusted local storage; ordinary access permissions apply.

- Inspect compares an observation against the selected database. Remember is
  an explicit action; it refuses a mismatched/invalid supplied checksum and
  never replaces a baseline. A local file is keyed by its absolute path.
- Fetch can opt in separately for each run. After staging and verifying published
  references, the Vault checks repository, exact tag and case-normalized asset name before
  publishing the destination. A change to a previously recorded SHA-256,
  SHA-512 or size blocks the entire transfer even when source checksums agree.
  New baselines are inserted as a single transaction after copy and re-read,
  while the incomplete marker still exists. The database and destination are
  separate filesystems: a crash just after database commit can leave a baseline
  for verified bytes and an incomplete destination, not a completed transfer.
  Cancellation before commit and failed verification do not add records.
- Copy & Verify uses the local absolute source path or explicitly selected HTTPS origin and path (no query). An HTTPS URL with a query string is not eligible for Vault retention, and credentials are not retained. The same source identity with different observed bytes is blocked.
- A matching previous fingerprint confirms observed bytes only. The first
  observation might already contain malware. No publisher signature or
  attestation is verified. Dates are stored as metadata, not trusted evidence.
- Up to 100,000 first-observation baselines, with up to 500 visible in the list.
  A matching repeat is not duplicated. A difference is reported and refused,
  not accepted as a new baseline. A genuinely rebuilt same-version release
  needs manual review; baseline replacement/history management is not yet built.
- A database is not tamper-proof against processes with access to it. Do not
  import untrusted Vaults. This preview does not encrypt the database, including
  its rollback journal. Use a protected local volume if needed. Password-based
  encryption requires a separately reviewed solution; no custom cryptography.

The Vault contains source/path, tag, file name, size, SHA-256, SHA-512, evidence
type, publication date for releases, and first-seen UTC time. It does not record
raw file bytes or URL credentials. To remove an entire Vault, disconnect, close
CluckPrints and delete the database manually; ordinary deletion is not secure
erasure. Select an existing Vault again after restarting.

Deferred: date consistency heuristics, Private Vault, folder audits, SFTP and WebDAV browsing, proxy profiles and individually enforced network lock.
