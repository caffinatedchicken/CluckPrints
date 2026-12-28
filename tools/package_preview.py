# SPDX-License-Identifier: GPL-3.0-or-later
"""Package the previously built preview; do not download anything."""
import hashlib
from pathlib import Path
import importlib.metadata
import os
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "CluckPrints"
OUT = ROOT / "candidate"


def main():
    if not (DIST / "CluckPrints.exe").is_file():
        raise SystemExit("Build CluckPrints first.")
    base = Path(sys.base_prefix)
    candidates = [base / "LICENSE.txt", base / "LICENSE", base / "Lib" / "LICENSE.txt"]
    interpreter_license = next((p for p in candidates if p.is_file()), None)
    if interpreter_license is None:
        raise SystemExit("Could not locate Python runtime license; not packaging.")
    OUT.mkdir(exist_ok=True)
    artifact = OUT / "CluckPrints-preview-win-x64.zip"
    source_files = [ROOT / x for x in ("LICENSE", "README.md", "AGENTS.md", "launcher.py",
                                         "requirements-build.txt", ".gitignore")]
    for d, pattern in (("cluckprints", "*.py"), ("tests", "*.py"), ("tools", "*.py"),
                       ("docs", "*.md"), (".github/workflows", "*.yml")):
        source_files.extend(sorted((ROOT / d).glob(pattern)))
    with zipfile.ZipFile(artifact, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(DIST.rglob("*")):
            if path.is_file():
                z.write(path, "CluckPrints/" + path.relative_to(DIST).as_posix())
        z.write(ROOT / "README.md", "CluckPrints/README.md")
        z.write(ROOT / "LICENSE", "CluckPrints/LICENSE")
        z.write(interpreter_license, "CluckPrints/notices/Python-LICENSE.txt")
        packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
        build = f"Python: {sys.version}\nCI commit: {os.environ.get('GITHUB_SHA', 'local build')}\nBuild environment packages:\n"
        z.writestr("CluckPrints/BUILD-INFO.txt", build + "\n".join(packages) + "\n")
        for path in sorted((base / "tcl").rglob("license.terms")) if (base / "tcl").is_dir() else []:
            z.write(path, "CluckPrints/notices/" + path.relative_to(base).as_posix())
        for path in source_files:
            z.write(path, "CluckPrints/source/" + path.relative_to(ROOT).as_posix())
    with artifact.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    artifact.with_suffix(".zip.sha256").write_text(f"{digest}  {artifact.name}\n", encoding="ascii")
    print(f"Preview: {artifact.name} ({artifact.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
