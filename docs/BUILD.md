# Preview build

The app source uses the Python 3.14 standard library (including Tcl/Tk supplied
with desktop Python). No application-level package dependencies. For Windows
x64 CI we use an isolated Python environment and PyInstaller only at build time.

From the repo root on Windows PowerShell:
```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --name CluckPrints launcher.py
.\.venv\Scripts\python.exe tools\package_preview.py --prepare-runtime
& .\dist\CluckPrints\CluckPrints.exe --self-test
.\.venv\Scripts\python.exe tools\package_preview.py
```

The packaged smoke check uses a synthetic ZIP and exits 0 on success.
The workflow additionally exercises the packaged Fetch, Copy & Verify, Vault and Watch UI with a synthetic release and local file, no actual network, and checks that the real GUI starts, has a window and closes.
See `.github/workflows/preview.yml` for the tested sequence. The preview is an
unsigned test artifact, not a release or independent security certification.
The package script emits the SHA-256 of the entire ZIP; the adjacent text file
is not itself signed. Source and notices are included. Before a public release,
audit the exact runtime redistributables and license notices and record the build dependencies.

The candidate ZIP filename includes the application version. BUILD-INFO.txt
records the actual Python version, runtime library versions, build packages and
CI checkout/source commit. RUNTIME-INVENTORY.txt lists each bundled runtime
file with its byte size and SHA-256. These records are review evidence, not a
completed distribution-license audit or a reproducibility guarantee. See
[release checklist](RELEASE.md).

RC.2 pins Python 3.14.11 and requires OpenSSL 3.5.10 or later in the 3.5 LTS
series. The preparation step removes separately collected Microsoft runtime
DLLs before the packaged tests; it never edits the OS or Python installation.
The target is Windows 10/11 x64 with the current Microsoft Visual C++ v14 x64
runtime installed if Windows does not already have it. No silent installation.
The packager refuses a residual standalone Microsoft runtime DLL or a native
library not byte-identical to one in the build interpreter's runtime folders.
See [RUNTIME-LICENSES.md](RUNTIME-LICENSES.md) for precise terms and source URLs.
