# SPDX-License-Identifier: GPL-3.0-or-later
"""Package the previously built candidate; do not download anything."""
import hashlib
from pathlib import Path
import importlib.metadata
import os
import platform
import runpy
import sqlite3
import ssl
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "CluckPrints"
OUT = ROOT / "candidate"


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build_info(version, notices):
    import tkinter
    root = tkinter.Tk()
    try:
        root.withdraw()
        tcl = root.tk.call("info", "patchlevel")
        tk = root.tk.call("package", "provide", "Tk")
    finally:
        root.destroy()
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
    if not (DIST / "CluckPrints.exe").is_file():
        raise SystemExit("Build CluckPrints first.")
    version = runpy.run_path(str(ROOT / "cluckprints" / "__init__.py"))["__version__"]
    base = Path(sys.base_prefix)
    candidates = [base / "LICENSE.txt", base / "LICENSE", base / "Lib" / "LICENSE.txt"]
    interpreter_license = next((p for p in candidates if p.is_file()), None)
    if interpreter_license is None:
        raise SystemExit("Could not locate Python runtime license; not packaging.")
    notices = {"Python-LICENSE.txt": interpreter_license}
    for path in sorted((base / "tcl").rglob("license.terms")) if (base / "tcl").is_dir() else []:
        notices[path.relative_to(base).as_posix()] = path

    OUT.mkdir(exist_ok=True)
    artifact = OUT / f"CluckPrints-{version}-Windows-x64.zip"
    source_files = [ROOT / x for x in ("LICENSE", "README.md", "CHANGELOG.md", "AGENTS.md", "launcher.py",
                                         "requirements-build.txt", ".gitignore")]
    for d, pattern in (("cluckprints", "*.py"), ("tests", "*.py"), ("tools", "*.py"),
                       ("docs", "*.md"), (".github/workflows", "*.yml")):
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
        for path in source_files:
            z.write(path, "CluckPrints/source/" + path.relative_to(ROOT).as_posix())
    artifact.with_suffix(".zip.sha256").write_text(f"{sha256(artifact)}  {artifact.name}\n", encoding="ascii")
    (OUT / "BUILD-INFO.txt").write_text(build, encoding="utf-8")
    (OUT / "RUNTIME-INVENTORY.txt").write_text(inventory, encoding="utf-8")
    print(f"Candidate: {artifact.name} ({artifact.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
