# Fetch & Verify

Fetch is a separate, explicitly user-initiated network operation. Local Inspect
does not contact GitHub, and opening Fetch does not connect. No login, token,
cookie, account, update checker, automatic scan or file upload.

1. Paste `https://github.com/owner/repo` for the latest stable published release,
   or `https://github.com/owner/repo/releases/tag/v1.2.3` for one exact published
   release (including a prerelease). Repo URLs can omit the HTTPS prefix.
2. **Find release** contacts `api.github.com`, reads bounded release metadata
   and lists up to 500 public uploaded assets. Drafts, source archives generated
   from Git tags, private repos, CI artifacts and general URLs are not supported.
3. Select 1–25 payloads. CluckPrints identifies published GitHub SHA-256 asset
   digests, matching sidecars (`.sha256`, `.sha256sum`, `.sha512`,
   `.sha512sum`, `.sha`), and common SHA256SUMS/SHA512SUMS/checksums.txt
   manifests. Reference assets are included automatically, with no arbitrary
   third-party URLs. Only explicit confirmation of **Fetch & Verify** initiates
   downloading.
4. Reference files are downloaded first into a separate directory under system temporary storage.
   GNU-style filename/digest lines, BSD-style SHA256/SHA512 lines and raw
   digest-only sidecars are supported. Names must match the release filenames
   exactly. An unsupported checksum format, missing reference, conflicting
   references, incomplete size, or checksum mismatch fails closed before any
   payload moves to the destination. SHA-1 and MD5 are intentionally not used.
5. The selected payloads are staged, closed and re-read from disk, then compared
   against all available matching published references. ZIP data is inspected
   as bounded metadata only (no extraction, decompression or execution).
6. After all source checks pass, create a **new** `repo/version` directory under
   the chosen destination root; existing versions are never overwritten.
   Unsafe or colliding path components are refused; this preview permits
   portable ASCII filenames and tags. Copy each payload and related reference,
   flush and re-read the destination. Compare both SHA-256 and SHA-512 to the
   staged files. A report is created only after all copies verify.
7. `CluckPrints-report.json` contains repo, release ID/tag, exact filenames,
   byte sizes, reference origins and expected checksums, destination fingerprints,
   and ZIP observation counts. It stores no credentials or temporary CDN URLs.
   It is local and is not itself a digital signature. No retained report exists
   unless the user completes a transfer.

## What staging means

Staged downloads **do land on temporary disk**, not in RAM or in the chosen
destination. This makes multi-gigabyte downloads practical. Staging is a
separate directory and a read-only inspection workflow, **not an OS
security sandbox or malware quarantine**. No file is launched, extracted, or
opened in an external viewer. The normal cleanup removes temporary files after
match, mismatch, cancellation or error. This is ordinary deletion, not a
guarantee of secure erasure; antivirus locks, process crashes, or interrupted
storage can leave a `CluckPrints-*` directory in system temp. Clear such an
abandoned folder manually after the program has stopped. Destination copies
use exclusive creation and an incomplete marker. A crash or failed cleanup
can leave a partial version folder, marked `.cluckprints-incomplete` (or
without a final report). It is **not** a verified transfer. No auto-overwrite
or recursive cleanup of an existing destination.

## Network and limits

- Normal HTTPS certificate verification and OS/environment proxy settings.
- Metadata only from `api.github.com`. Asset requests start at `github.com`
  and may redirect only to explicitly allowlisted GitHub download hosts:
  `github.com`, `release-assets.githubusercontent.com`,
  `objects.githubusercontent.com`, `github-releases.githubusercontent.com`.
  No HTTP downgrade, URL credentials, arbitrary hosts, authentication,
  arbitrary redirects or URLs found inside metadata/manifests.
- Max 15-second I/O timeout, cancellation checked between reads, up to 2 MiB
  per metadata response, 1 MiB per checksum asset, 2 GiB per payload and 8 GiB
  per selection. No automatic retries or resume.
- The selected destination may be a filesystem mount/cloud/network drive if
  explicitly chosen; its backing provider may perform network I/O. Use a
  local plain destination if you want to avoid that. Repository subfolders
  that are symlinks/reparse points are refused. This is not a security boundary
  against another hostile local process racing file operations.
- A digest supplied by GitHub or by a checksum asset in the same release is an
  integrity reference, not independent publisher identity or a malware verdict.
  Reference assets without their own GitHub digest are labeled as lacking an
  independent reference. No Authenticode validation, VirusTotal, scanning,
  or signature trust is performed. A compromised publisher may publish both
  a malicious payload and a matching digest.
- The tests use fake metadata and streams; actual GitHub endpoint/proxy/CDN
  interoperability remains a manual owner check.

API references:
- https://docs.github.com/en/rest/releases/releases
- https://docs.github.com/en/rest/releases/assets
