# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic packaging checks; no executable runs or downloads."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import package_preview as pack


class PackageTests(unittest.TestCase):
    def test_candidate_bundle_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            dist = root / "dist" / "CluckPrints"
            out = root / "candidate"
            base = Path(tmp) / "python"
            dist.mkdir(parents=True)
            base.mkdir()
            (base / "LICENSE.txt").write_text("synthetic license", encoding="utf-8")
            (base / "tcl" / "tk").mkdir(parents=True)
            (base / "tcl" / "tk" / "license.terms").write_text("synthetic Tk terms", encoding="utf-8")
            for name in ("LICENSE", "README.md", "CHANGELOG.md", "AGENTS.md", "launcher.py",
                         "requirements-build.txt", ".gitignore"):
                (root / name).write_text("fixture", encoding="utf-8")
            (root / "cluckprints").mkdir()
            (root / "cluckprints" / "__init__.py").write_text('__version__ = "0.1.0-rc.1"\n', encoding="utf-8")
            (dist / "CluckPrints.exe").write_bytes(b"synthetic executable")
            (dist / "_internal").mkdir()
            (dist / "_internal" / "fixture.dll").write_bytes(b"synthetic dll")
            with patch.multiple(pack, ROOT=root, DIST=dist, OUT=out), patch.object(pack.sys, "base_prefix", str(base)), patch.object(pack, "build_info", return_value="fixture build\n"):
                pack.main()
                archive = out / "CluckPrints-0.1.0-rc.1-Windows-x64.zip"
                self.assertEqual(archive.with_suffix(".zip.sha256").read_text().split()[0],
                                 hashlib.sha256(archive.read_bytes()).hexdigest())
                with zipfile.ZipFile(archive) as z:
                    self.assertIsNone(z.testzip())
                    self.assertIn("CluckPrints/source/CHANGELOG.md", z.namelist())
                    self.assertIn("CluckPrints/notices/Python-LICENSE.txt", z.namelist())
                    self.assertIn("CluckPrints/notices/tcl/tk/license.terms", z.namelist())
                    inv = z.read("CluckPrints/RUNTIME-INVENTORY.txt").decode()
                    self.assertEqual(inv, (out / "RUNTIME-INVENTORY.txt").read_text())
                    self.assertEqual(len(inv.splitlines()), 3)
                    for line in inv.splitlines()[1:]:
                        digest, size, name = line.split("\t")
                        data = z.read("CluckPrints/" + name)
                        self.assertEqual(digest, hashlib.sha256(data).hexdigest())
                        self.assertEqual(int(size), len(data))

    def test_missing_python_license_refuses_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "CluckPrints.exe").touch()
            (root / "cluckprints").mkdir()
            (root / "cluckprints" / "__init__.py").write_text('__version__ = "0.1.0-rc.1"\n')
            with patch.multiple(pack, ROOT=root, DIST=dist, OUT=root / "candidate"), patch.object(pack.sys, "base_prefix", str(root)):
                with self.assertRaisesRegex(SystemExit, "Python runtime license"):
                    pack.main()
            self.assertFalse((root / "candidate").exists())
