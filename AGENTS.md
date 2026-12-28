# CluckPrints development

- Local first. No accounts, telemetry, file uploads, background network activity or implicit reputation checks. Inspect remains offline. Owner-approved Fetch is a separate, explicitly initiated public GitHub HTTPS route only, with bounded downloads, strict URL/redirect allowlists and no credentials. Any new destination or networking feature requires separate owner approval.
- Read only by default: never run, extract, quarantine, delete, rewrite or upload a file being inspected. File names and checksums are user data; do not log them or retain them automatically. Fetch may write its explicit verified destination and local report; never overwrite existing files. Vault is explicit opt-in local retention: never open/create a database at startup or silently enable Fetch history. Never replace a recorded baseline automatically. Standard Vault is unencrypted; do not imply password protection. Temporary staging is not an OS sandbox.
- Report evidence, not verdicts. A checksum match is not a malware or safety determination. Never treat a missing reputation result as clean. Make unsupported file/signature/archive formats visible.
- Keep untrusted parsing bounded and cancellable. Never expand ZIP members for metadata previews. Use synthetic fixtures only in tests.
- Run the core regression tests and packaged Windows smoke test before any release. No release without owner approval; audit runtime distribution licenses and record the precise toolchain.
- Keep the existing BAWK projects independent. No required shared background services.
