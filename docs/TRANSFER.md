# Copy & Verify (Alpha.4)

This separate window does not change the existing public GitHub workflow.
Choose a **Local file / NAS** (including an explicitly selected UNC path or
mounted share) or an **HTTPS / WebDAV file** (an exact URL with a file name).

1. Choose one source file and a destination root. If necessary supply Basic
   username/password for an HTTPS GET; never embed them in the URL.
2. Paste a trusted SHA-256 or SHA-512 if available. A known mismatch is a hard
   refusal. With no supplied hash, HTTPS makes two GET requests and compares
   SHA-256, SHA-512 and length. Local files are hashed, copied to temporary
   staging and the original is re-read. None of these checks proves authorship.
3. Optionally select your existing unencrypted Vault and opt in to retaining a
   baseline. A previously observed source with changed bytes is refused.
4. Click Copy & verify. No destination is created until staging, source
   consistency/reference and optional Vault checks pass. The new
   `filename.verified` folder contains the copied file and a local
   CluckPrints-report.json. A re-read checks the final bytes before completion.

No automatic network access, execution, archive extraction or source editing.
Existing destinations are refused. On failed verification or cancellation,
known outputs are removed from the job's exclusive destination directory and
temporary staging is cleaned. Ordinary deletion is not secure erase. An
incomplete marker denotes interrupted publication. Source and destination
metadata checks are not a security boundary against a hostile local process.

## Direct HTTPS

- Uses default TLS certificate verification, no system/environment proxy,
  no custom CA override, no insecure mode and no fallback to plaintext HTTP.
  OS routing/VPN may still affect the connection. Not a VPN kill switch.
- Same-origin HTTPS redirects only (scheme, hostname and effective port);
  a maximum of five requests per read. Filehost redirects to another origin
  are refused. Basic credentials are sent only to that selected origin, not
  recorded; username remains in the current window and password is cleared
  from its UI when the job starts. Memory is not guaranteed securely erased.
- An exact file GET works with compatible WebDAV servers; directory listing,
  uploads, browser/login flows, OAuth, FTP and SFTP are out of scope.
  Without a trusted checksum a server could return the same unrelated
  content (such as a login page) twice: this is not authenticated content.
- Query URLs are accepted for one-shot transfers but cannot be retained in
  the Vault. Reports include only origin and filename, not raw URL paths,
  query strings, credentials or redirect URLs. With a query-free URL,
  explicit Vault opt-in records its origin/path and observed checksum.
- The limit is 2 GiB per file, one hour per HTTPS read and a 15-second
  connection/read timeout. No resume yet. A checksum-free remote transfer
  uses roughly twice the network traffic. Unknown response lengths are
  bounded. File names use the existing portable ASCII component rules.
  No automatic checksum-file download for this direct route; paste the
  expected hash. No general file-host scraping or directory traversal.

The local report distinguishes a supplied reference from two agreeing
remote responses or an original local source re-read. It is not a malware
scan, signature or attestation verdict.
