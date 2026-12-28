# CluckPrints development

- Local first. No accounts, telemetry, file uploads, background network activity or implicit reputation checks. New networking requires separate owner approval.
- Read only by default: never run, extract, quarantine, delete, rewrite or upload a file being inspected. File names and checksums are user data; do not log them or retain them automatically.
- Report evidence, not verdicts. A checksum match is not a malware or safety determination. Never treat a missing reputation result as clean. Make unsupported file/signature/archive formats visible.
- Keep untrusted parsing bounded and cancellable. Never expand ZIP members for metadata previews. Use synthetic fixtures only in tests.
- Run the core regression tests and packaged Windows smoke test before any release. No release without owner approval; audit runtime distribution licenses and record the precise toolchain.
- Keep the existing BAWK projects independent. No required shared background services.
