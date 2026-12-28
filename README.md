# CluckPrints
**Every file leaves a print.** Local file fingerprints, verification and read-only archive previews.

A Windows-first GPL-3.0-or-later desktop utility from BAWK Collective.
CluckPrints complements your antivirus; it does not replace it.

## First preview: 0.1.0-alpha.1

- Compute SHA-256 and SHA-512 of one explicitly selected regular file, using bounded streaming reads.
- Paste a reference checksum of exactly 64 or 128 hex digits to compare bytes. Uppercase and surrounding whitespace are accepted. Compare against a separately authenticated reference from the publisher, not a random checksum on the internet.
- Browse ZIP central-directory metadata without decompressing, extracting, or executing a member. Flag suspicious paths, colliding Windows names, symbolic links, control characters, encryption, executable/script suffixes and unusually high declared compression ratios. These observations are not malware detections.
- A background worker keeps the desktop responsive, reports progress, supports cancel and refuses a completed fingerprint when detectable file changes occur during inspection.
- No account, telemetry, upload, update checks, browser or networking code. No history is persisted. Hashes can be explicitly copied to the clipboard.

## Try it

With Python 3.12 and Tk installed, from the repository root:

```sh
python launcher.py
python -m unittest discover -s tests -v
python launcher.py --self-test
```

Open **Browse…** or enter a path, then **Inspect file**. Paste the trusted reference
in the checksum field; the comparison updates immediately. You can copy either
digest. ZIP contents are listed separately, with flagged entries first.

A Windows CI run builds an **unsigned** portable preview folder inside a ZIP,
runs synthetic checks against the packaged executable and launches its desktop window.
Unzip the entire folder and run CluckPrints.exe; keep its internal files alongside it.
A separately published SHA-256 accompanies the package. Verify the source/commit and
checksums; do not bypass operating-system or antivirus warnings solely because of a match.

## Limits

- A matching checksum only says the selected bytes match the reference. It does not certify trust, safety, authorship, or provenance.
- Signatures are **not** verified in this milestone. Neither are actual archive payloads, CRCs, file types or the contents of encrypted archives.
- ZIP preview supports regular single-disk ZIP (not ZIP64, split, or self-extracting archives). It rejects malformed directory records, over 8 MiB of directory metadata, or over 10,000 members. Hashing still works if preview is unavailable. The UI displays up to 500 members with observations first, and shows the full count.
- File metadata is checked before and after the read to catch ordinary concurrent changes. This is not a filesystem snapshot or a security boundary against a hostile process; do not verify a file while another program is rewriting it.
- Only files the user selects are opened. If you explicitly select a network-mounted or cloud-placeholder file, Windows/the filesystem may access the backing provider. CluckPrints itself makes no network requests. There is no automatic cloud scan.
- OS file dialogs and clipboard follow platform policy; no clipboard copy is automatic. No batch scanning, shell integration, smart download or VirusTotal lookup yet.

## Next milestones (not implemented)

1. Windows Authenticode verification with a clear distinction between embedded signature, signer trust, revocation checking and offline status.
2. Compare a file against a SHA-256 manifest and read-only batch verification; keep manifests portable and validate paths.
3. Optional, explicit history and change snapshots, local only; delete and export with user control.
4. An explicitly opted-in **hash-only** reputation lookup, with destination and privacy implications shown before networking. No file upload. This is not a malware verdict.
5. CluckingFiles integration via an explicit local action. Never require either program to run.

## Build the Windows preview

See [docs/BUILD.md](docs/BUILD.md) and [docs/RESEARCH.md](docs/RESEARCH.md). Source is GPL-3.0-or-later; see LICENSE. Preview packages include the project's corresponding source, build instructions and runtime notices. No official release yet.
