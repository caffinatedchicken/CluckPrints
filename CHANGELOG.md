# Changelog

## 0.1.0-rc.2 — runtime maintenance candidate

- Build with pinned CPython 3.14.11 (official Windows OpenSSL 3.5.10 and Tcl/Tk 9.0.5).
- Windows 10/11 system CRT and separately installed Microsoft Visual C++ v14 x64 runtime; no standalone Microsoft runtime DLLs in the package.
- Check toolchain versions, native binary origin and separate license notices; include exact runtime inventory.
- No new application functions, networking, data collection or automatic installation.
- Windows CI and review of the resulting bundle still required before release.

## 0.1.0-rc.1 — first release candidate

- Offline file inspection: SHA-256 / SHA-512, reference comparison, bounded ZIP metadata preview and optional explicitly opened VirusTotal hash report.
- Fetch & Verify: public GitHub release assets, checksum references, staged downloads, fresh version directories and destination read-back.
- Copy & Verify: explicit local/NAS or HTTPS/WebDAV file transfer.
- Optional local Vault, saved-file recheck and same-version baseline comparison.
- CluckWatch: explicit release subscriptions and optional session-only monitoring.
- Cluck Discovery: public topic/keyword search, stars, metadata and canonical project-page shortcut.
- Versioned portable Windows candidate with source, checksum, build information and runtime inventory.

No application behavior changes relative to alpha.13. No automatic installation,
malware verdict, signature verification, startup monitoring or shared cloud database.
The candidate is unsigned and awaits Windows validation, distribution-license
review and owner approval before any public release.
