# Component notes

| Component | Purpose | License / reason |
| --- | --- | --- |
| CPython 3.14.11 + standard library | Streaming SHA-256/512, ZIP metadata, background threads, direct HTTPS and local copy | Python Software Foundation license and incorporated runtime notices. Avoid custom cryptography and avoid extra runtime Python packages. |
| SQLite via Python sqlite3 | Explicit local Vault and Watchlist | SQLite is public domain; bundled Python runtime, no added application package. Password encryption is not part of standard SQLite; no custom crypto. |
| Tcl/Tk via tkinter | Local desktop UI | Tcl/Tk permissive license; use the copy provided by desktop Python. |
| PyInstaller 6.22.3 | Windows folder-bundle build tool | GPL with bundling exception and some Apache-licensed files; build-only. The upstream exception explicitly permits distribution of generated bundles subject to underlying runtime licenses. Do not mix this up with a review of every bundled runtime DLL. |

References:
- https://docs.python.org/3.14/license.html
- https://pypi.org/project/pyinstaller/6.22.3/
- https://pyinstaller.org/en/stable/license.html

Preview distinction: the toolchain uses downloads on CI to prepare a build;
the installed application starts offline; the user-started Fetch and Copy & Verify routes are described in FETCH.md and TRANSFER.md. No further runtime dependencies were added in Alpha.4. A release must have a
complete corresponding-source and runtime notice audit. The CI package includes
the interpreter license/available Tcl/Tk notices, project source and instructions.

## Alpha.9: manual external report shortcut

No new dependency: Python standard-library `webbrowser` passes a fixed HTTPS
URL with the computed SHA-256 to the OS/browser after per-click confirmation.
No API requests, scraping, result persistence or file upload. Official report
URL format: https://docs.virustotal.com/docs/most-recent-report ; query privacy
and usage limitations: https://docs.virustotal.com/docs/searching . The browser
may use its own network settings and history. No antivirus verdict is inferred.

## RC.2 runtime maintenance

The RC.1 artifact actually contained CPython 3.12.10 and OpenSSL 3.0.16.
Python 3.12 no longer publishes updated Windows installers and OpenSSL 3.0
reached the end of public support in September 2026. RC.2 pins the available
Windows x64 CPython 3.14.11 release, whose Windows build updates OpenSSL to
3.5.10 (LTS) and Tcl/Tk to 9.0.5. PyInstaller 6.22.3 already supports these
versions. No new application dependency.

- https://www.python.org/downloads/release/python-31411/
- https://docs.python.org/3.14/whatsnew/changelog.html
- https://openssl-library.org/news/openssl-3.5-notes/
- https://openssl-library.org/post/2025-02-20-openssl-3.5-lts/
- https://pyinstaller.org/en/stable/CHANGES.html

The Windows CRT is serviced by Windows 10/11; the separate Microsoft VC++
runtime, if needed, is obtained directly from Microsoft, not CluckPrints.
See [runtime distribution review](RUNTIME-LICENSES.md).
