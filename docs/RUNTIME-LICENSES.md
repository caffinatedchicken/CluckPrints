# Windows runtime distribution review — RC.2 (2027-01-01)

## What is distributed

CluckPrints source is GPL-3.0-or-later. The ZIP is a collection of the
application, the unmodified binary libraries from the pinned CPython desktop
installation, the PyInstaller loader, the project source and separate third-party
notices. The applications/libraries retain their respective licenses; the
CluckPrints GPL does not relicense third-party binaries. The package is unsigned.

RC.1 (GitHub Actions run 53144425919, artifact 18403189875) was inspected:
the outer artifact SHA-256 matched GitHub's published digest and the inner ZIP
matched its included sidecar. Actual Python 3.12.10 / OpenSSL 3.0.16 and
standalone Microsoft runtime DLLs were found, so RC.1 is not the final release.
RC.2 pins CPython 3.14.11 (official Windows OpenSSL 3.5.10 and Tcl/Tk 9.0.5).
The Windows build checks these versions, tests the actual executable after
removing standalone Microsoft runtime DLLs, and requires each distributed
DLL/PYD to match a file from the exact build interpreter by SHA-256.
The new bundle is not approved until its actual inventory has been reviewed.

## Component and notice map

Exact source pins are from CPython's Windows build configuration:
https://github.com/python/cpython/blob/v3.14.11/PCbuild/python.props ,
https://github.com/python/cpython/blob/v3.14.11/PCbuild/tcltk.props and
https://github.com/python/cpython/blob/v3.14.11/PCbuild/get_externals.bat .
The official x64 installer and its SPDX bill of materials can be obtained from
https://www.python.org/downloads/release/python-31411/ .
The list below covers the expected runtime, not an assertion that all these
components are present in every frozen build. Compare with BINARY-PROVENANCE.txt
and RUNTIME-INVENTORY.txt. Upstream license/copyright notices are copied into
notices/upstream/ and retained in third_party/notices/ in the provided source.
The original installed Python LICENSE.txt is also included unmodified.

| Component | License and notice | Exact upstream source / notice |
| --- | --- | --- |
| CPython 3.14.11, standard library and PYD extensions | PSF and incorporated notices; installed Python-LICENSE.txt | https://github.com/python/cpython/tree/v3.14.11 and https://docs.python.org/3.14/license.html |
| OpenSSL 3.5.10 | Apache-2.0; OpenSSL-3.5.10-license.txt | https://github.com/python/cpython-source-deps/blob/openssl-3.5.10/LICENSE.txt |
| Tcl 9.0.5 | Tcl/Tk permissive terms; Tcl-9.0.5-license.txt | https://github.com/python/cpython-source-deps/blob/tcl-9.0.5.0/license.terms |
| Tk 9.0.5 | Tcl/Tk permissive terms; Tk-9.0.5-license.txt | https://github.com/python/cpython-source-deps/blob/tk-9.0.5.0/license.terms |
| LibTomMath (Tcl) | public-domain dedication/fallback license; LibTomMath-license.txt | https://github.com/python/cpython-source-deps/blob/tcl-9.0.5.0/libtommath/LICENSE |
| SQLite 3.50.4 | Public domain; SQLite copyright declaration | https://sqlite.org/copyright.html and https://github.com/python/cpython-source-deps/tree/sqlite-3.50.4.0 |
| libffi 3.4.4 | MIT; libffi-3.4.4-license.txt | https://github.com/python/cpython-source-deps/blob/libffi-3.4.4/LICENSE |
| bzip2 1.0.8 | bzip2 permissive license; bzip2-1.0.8-license.txt | https://github.com/python/cpython-source-deps/blob/bzip2-1.0.8/LICENSE |
| liblzma (XZ 5.2.5) | public domain for liblzma; XZ-5.2.5-COPYING.txt; no XZ command-line tools are intended to ship | https://github.com/python/cpython-source-deps/blob/xz-5.2.5/COPYING |
| mpdecimal 4.0.0 | BSD-2-Clause; mpdecimal-4.0.0-copyright.txt | https://github.com/python/cpython-source-deps/blob/mpdecimal-4.0.0/COPYRIGHT.txt |
| zlib-ng 2.2.5 | zlib license; zlib-ng-2.2.5-license.txt | https://github.com/python/cpython-source-deps/blob/zlib-ng-2.2.5/LICENSE.md |
| Zstandard 1.6.0 (if collected) and its xxHash component | BSD option of dual BSD/GPL-2.0 license; Zstandard-1.6.0-BSD-license.txt and xxHash-notice.txt | https://github.com/python/cpython-source-deps/blob/zstd-1.6.0/LICENSE and https://github.com/python/cpython-source-deps/blob/zstd-1.6.0/lib/common/xxhash.h |
| Expat (CPython bundled version) | MIT; Expat-license.txt | https://github.com/python/cpython/blob/v3.14.11/Modules/expat/COPYING |
| HACL* SHA-2 fallback (CPython) | MIT; HACL-SHA2-license.txt (verbatim license header) | https://github.com/python/cpython/blob/v3.14.11/Modules/_hacl/Hacl_Hash_SHA2.c |
| PyInstaller 6.22.3 | GPL-2.0 with bundle exception, some Apache-2.0 files. The unchanged generated loader may be distributed with the application under its license, subject to all dependencies' terms; no PyInstaller acknowledgments required by the exception. | https://pyinstaller.org/en/stable/license.html and https://github.com/pyinstaller/pyinstaller/tree/v6.22.3 |

Additional notices available in the installed Tcl tree are copied too. The
listed permissive/public-domain components permit binary distribution subject
to their particular copyright and notice requirements. Zstandard's BSD
alternative is selected. There are no intended changes to these libraries.

## Microsoft runtime boundary

Microsoft documents the Universal CRT as an OS-serviced component on Windows
10/11. Shipping an app-local UCRT is unnecessary for those systems. We remove
standalone UCRT, API-set forwarder and recognized Visual C++ runtime DLLs from
the generated build before running its tests. We refuse them at packaging
time, and refuse native libraries which cannot be matched to the desktop
Python installation. No system DLL is copied into the package to replace them.

The portable app needs the current Visual C++ v14 x64 Runtime to be installed
on Windows if not already present. Users obtain it separately from Microsoft.
CluckPrints never bundles the installer, downloads it, changes the host or
installs it. The RC smoke test runs without the build interpreter on PATH.
A genuinely clean Windows machine without the runtime is not covered by that
test, and may initially report a missing runtime DLL.

Important: removing standalone Microsoft DLLs does **not** remove any
Microsoft distributable code embedded by the upstream Windows toolchain.
CPython's installed LICENSE describes the Windows binary build's additional
Microsoft conditions; they continue to apply to that embedded code, not to
CluckPrints or the Python source itself. Preserve that license and its notices.
This review makes no blanket assertion that Microsoft's proprietary code is
GPL-licensed, or that removing separate DLLs settles every legal question.

Official references:
- https://learn.microsoft.com/cpp/windows/universal-crt-deployment
- https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files
- https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist
- https://docs.python.org/3.14/license.html

## Remaining release gate

Inspect the RC.2 artifact's actual library names, hashes, installed notices,
and provenance after the Windows build. Review any new component or bundled
Tcl package not covered in the table; do not assume provenance proves the
license, integrity, or safety of the upstream installation. Keep the complete
corresponding CluckPrints source and build instructions. Verify the exact
Windows test results and get the owner's approval before a final release.
