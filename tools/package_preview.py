# SPDX-License-Identifier: GPL-3.0-or-later
"""Package the previously built candidate; do not download anything."""
import hashlib
from pathlib import Path
import importlib.metadata
import os
import platform
import re
import runpy
import sqlite3
import ssl
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "CluckPrints"
OUT = ROOT / "candidate"
sys.path.insert(0, str(ROOT))
from cluckprints.build_runtime import validate_runtime

# Standalone Windows runtime files. Windows 10/11 provides the UCRT and
# API sets; the user obtains the VC v14 runtime from Microsoft if needed.
MS_RUNTIME = re.compile(
    r"(?:api-ms-win-.*|ext-ms-win-.*|ucrtbase(?:d)?|"
    r"(?:vcruntime|msvcp|msvcr|concrt|vcomp|vcamp|vccorlib)[0-9]+d?(?:_[a-z0-9]+)*)\.dll"
)
UPSTREAM_NOTICES = (
    "Tcl-9.0.5-license.txt", "Tk-9.0.5-license.txt",
    "LibTomMath-license.txt", "zlib-ng-2.2.5-license.txt",
    "Zstandard-1.6.0-BSD-license.txt", "XZ-5.2.5-COPYING.txt",
    "libffi-3.4.4-license.txt", "bzip2-1.0.8-license.txt",
    "OpenSSL-3.5.10-license.txt", "mpdecimal-4.0.0-copyright.txt",
    "Expat-license.txt", "HACL-SHA2-license.txt", "xxHash-notice.txt",
)


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def is_ms_runtime(path):
    return MS_RUNTIME.fullmatch(path.name.casefold()) is not None


def require_dist(dist):
    if not (dist / "CluckPrints.exe").is_file():
        raise SystemExit("Build CluckPrints first.")


def prepare_runtime(dist):
    # This operates only on the already generated local distribution, never
    # the operating system, Python installation or any selected user file.
    require_dist(dist)
    removed = []
    for path in sorted(dist.rglob("*")):
        if path.is_file() and is_ms_runtime(path):
            removed.append(path.relative_to(dist).as_posix())
            path.unlink()
    return removed


def native_provenance(dist, base):
    # No UPX or stripping: all non-launcher PE libraries must be unchanged
    # files from this exact installed CPython desktop distribution.
    origins = {}
    locations = list(base.iterdir())
    for directory in (base / "DLLs", base / "tcl"):
        if directory.is_dir():
            locations.extend(directory.rglob("*"))
    for path in locations:
        if path.is_file() and path.suffix.casefold() in (".dll", ".pyd"):
            origins.setdefault(path.name.casefold(), []).append(path)
    lines = ["SHA-256\tBundle path\tPath relative to CPython installation"]
    for path in sorted(dist.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(dist).as_posix()
        if path.is_symlink():
            raise SystemExit(f"Unexpected symlink in distribution: {rel}")
        if is_ms_runtime(path):
            raise SystemExit(f"Standalone Microsoft runtime must not ship: {rel}")
        if path.suffix.casefold() == ".exe":
            if rel != "CluckPrints.exe":
                raise SystemExit(f"Unexpected executable: {rel}")
            continue
        if path.suffix.casefold() not in (".dll", ".pyd"):
            continue
        digest = sha256(path)
        matches = [p for p in origins.get(path.name.casefold(), ()) if sha256(p) == digest]
        if not matches:
            raise SystemExit(f"Native library not matched to build interpreter: {rel}")
        lines.append(f"{digest}\t{rel}\t{matches[0].relative_to(base).as_posix()}")
    return "\n".join(lines) + "\n"


def build_info(version, notices):
    import tkinter
    root = tkinter.Tk()
    try:
        root.withdraw()
        tcl = root.tk.call("info", "patchlevel")
        tk = root.tk.call("package", "provide", "Tk")
    finally:
        root.destroy()
    if str(tcl) != "9.0.5" or str(tk) != "9.0.5":
        raise SystemExit("Unexpected Tcl/Tk version; review its notices before packaging.")
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    return "\n".join([
        f"CluckPrints: {version}",
        f"Python: {sys.version}",
        f"Platform: {platform.platform()} ({platform.machine()})",
        f"CI checkout SHA: {os.environ.get('GITHUB_SHA', 'local build')}",
        f"CI source SHA: {os.environ.get('CLUCKPRINTS_SOURCE_SHA', 'local build')}",
        f"CI runner image: {os.environ.get('ImageOS', 'unknown')} {os.environ.get('ImageVersion', '')}",
        f"Tcl: {tcl}",
        f"Tk: {tk}",
        f"SQLite: {sqlite3.sqlite_version}",
        f"OpenSSL: {ssl.OPENSSL_VERSION}",
        "Build environment packages:", *packages,
        "Included runtime notices:", *notices,
        "Distribution-license audit: pending review of the exact bundle.",
        "",
    ])


def main():
    require_dist(DIST)
    version = runpy.run_path(str(ROOT / "cluckprints" / "__init__.py"))["__version__"]
    base = Path(sys.base_prefix)
    candidates = [base / "LICENSE.txt", base / "LICENSE", base / "Lib" / "LICENSE.txt"]
    interpreter_license = next((p for p in candidates if p.is_file()), None)
    if interpreter_license is None:
        raise SystemExit("Could not locate Python runtime license; not packaging.")
    validate_runtime()
    notices = {"Python-LICENSE.txt": interpreter_license}
    for name in UPSTREAM_NOTICES:
        path = ROOT / "third_party" / "notices" / name
        if not path.is_file() or path.stat().st_size == 0:
            raise SystemExit(f"Missing upstream license notice: {name}")
        notices["upstream/" + name] = path
    for path in sorted((base / "tcl").rglob("license.terms")) if (base / "tcl").is_dir() else []:
        notices[path.relative_to(base).as_posix()] = path

    provenance = native_provenance(DIST, base)
    OUT.mkdir(exist_ok=True)
    artifact = OUT / f"CluckPrints-{version}-Windows-x64.zip"
    source_files = [ROOT / x for x in ("LICENSE", "README.md", "CHANGELOG.md", "AGENTS.md", "launcher.py",
                                         "requirements-build.txt", ".gitignore")]
    for d, pattern in (("cluckprints", "*.py"), ("tests", "*.py"), ("tools", "*.py"),
                       ("docs", "*.md"), (".github/workflows", "*.yml"),
                       ("third_party/notices", "*.txt")):
        source_files.extend(sorted((ROOT / d).glob(pattern)))
    runtime_files = [p for p in sorted(DIST.rglob("*")) if p.is_file()]
    inventory = "SHA-256\tBytes\tRelative package path\n" + "".join(
        f"{sha256(p)}\t{p.stat().st_size}\t{p.relative_to(DIST).as_posix()}\n"
        for p in runtime_files)
    build = build_info(version, sorted(notices))
    with zipfile.ZipFile(artifact, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in runtime_files:
            z.write(path, "CluckPrints/" + path.relative_to(DIST).as_posix())
        for name in ("README.md", "LICENSE", "CHANGELOG.md"):
            z.write(ROOT / name, "CluckPrints/" + name)
        for name, path in notices.items():
            z.write(path, "CluckPrints/notices/" + name)
        z.writestr("CluckPrints/BUILD-INFO.txt", build)
        z.writestr("CluckPrints/RUNTIME-INVENTORY.txt", inventory)
        z.writestr("CluckPrints/BINARY-PROVENANCE.txt", provenance)
        z.write(ROOT / "docs" / "RUNTIME-LICENSES.md", "CluckPrints/notices/RUNTIME-LICENSES.md")
        for path in source_files:
            z.write(path, "CluckPrints/source/" + path.relative_to(ROOT).as_posix())
    artifact.with_suffix(".zip.sha256").write_text(f"{sha256(artifact)}  {artifact.name}\n", encoding="ascii")
    (OUT / "BUILD-INFO.txt").write_text(build, encoding="utf-8")
    (OUT / "RUNTIME-INVENTORY.txt").write_text(inventory, encoding="utf-8")
    (OUT / "BINARY-PROVENANCE.txt").write_text(provenance, encoding="utf-8")
    print(f"Candidate: {artifact.name} ({artifact.stat().st_size:,} bytes)")


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare-runtime"]:
        validate_runtime()
        removed = prepare_runtime(DIST)
        print(f"Removed {len(removed)} standalone Microsoft runtime DLL(s) before smoke tests.")
        print("\n".join(removed))
        native_provenance(DIST, Path(sys.base_prefix))
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Usage: package_preview.py [--prepare-runtime]")
