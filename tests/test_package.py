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
            (root / "third_party" / "notices").mkdir(parents=True)
            for name in pack.UPSTREAM_NOTICES:
                (root / "third_party" / "notices" / name).write_text("synthetic notice", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "RUNTIME-LICENSES.md").write_text("synthetic review", encoding="utf-8")
            (root / "cluckprints" / "__init__.py").write_text('__version__ = "0.1.0-rc.2"\n', encoding="utf-8")
            (dist / "CluckPrints.exe").write_bytes(b"synthetic executable")
            (dist / "_internal").mkdir()
            (dist / "_internal" / "fixture.dll").write_bytes(b"synthetic dll")
            (base / "DLLs").mkdir()
            (base / "DLLs" / "fixture.dll").write_bytes(b"synthetic dll")
            (dist / "_internal" / "VCRUNTIME140.dll").write_bytes(b"runtime")
            (dist / "_internal" / "api-ms-win-crt-runtime-l1-1-0.dll").write_bytes(b"runtime")
            with self.assertRaisesRegex(SystemExit, "Microsoft runtime"):
                pack.native_provenance(dist, base)
            self.assertEqual(len(pack.prepare_runtime(dist)), 2)
            self.assertTrue((dist / "_internal" / "fixture.dll").is_file())
            with patch.multiple(pack, ROOT=root, DIST=dist, OUT=out), patch.object(pack.sys, "base_prefix", str(base)), patch.object(pack, "build_info", return_value="fixture build\n"), patch.object(pack, "validate_runtime"):
                pack.main()
                archive = out / "CluckPrints-0.1.0-rc.2-Windows-x64.zip"
                self.assertEqual(archive.with_suffix(".zip.sha256").read_text().split()[0],
                                 hashlib.sha256(archive.read_bytes()).hexdigest())
                with zipfile.ZipFile(archive) as z:
                    self.assertIsNone(z.testzip())
                    self.assertIn("CluckPrints/source/CHANGELOG.md", z.namelist())
                    self.assertIn("CluckPrints/notices/RUNTIME-LICENSES.md", z.namelist())
                    for name in pack.UPSTREAM_NOTICES:
                        self.assertIn("CluckPrints/notices/upstream/" + name, z.namelist())
                        self.assertIn("CluckPrints/source/third_party/notices/" + name, z.namelist())
                    self.assertFalse(any(pack.is_ms_runtime(Path(n)) for n in z.namelist()))
                    provenance = z.read("CluckPrints/BINARY-PROVENANCE.txt").decode()
                    self.assertIn("_internal/fixture.dll\tDLLs/fixture.dll", provenance)
                    self.assertEqual(provenance, (out / "BINARY-PROVENANCE.txt").read_text())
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
            (root / "cluckprints" / "__init__.py").write_text('__version__ = "0.1.0-rc.2"\n')
            with patch.multiple(pack, ROOT=root, DIST=dist, OUT=root / "candidate"), patch.object(pack.sys, "base_prefix", str(root)):
                with self.assertRaisesRegex(SystemExit, "Python runtime license"):
                    pack.main()
            self.assertFalse((root / "candidate").exists())

    def test_native_origin_refuses_unknown_and_changed_dll(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "python"
            dist = root / "dist"
            base.mkdir()
            dist.mkdir()
            (dist / "CluckPrints.exe").touch()
            (dist / "native.dll").write_bytes(b"unknown")
            with self.assertRaisesRegex(SystemExit, "not matched"):
                pack.native_provenance(dist, base)
            (base / "native.dll").write_bytes(b"different")
            with self.assertRaisesRegex(SystemExit, "not matched"):
                pack.native_provenance(dist, base)
            (base / "native.dll").write_bytes(b"unknown")
            self.assertIn("native.dll", pack.native_provenance(dist, base))
            (dist / "surprise.exe").touch()
            with self.assertRaisesRegex(SystemExit, "Unexpected executable"):
                pack.native_provenance(dist, base)

    def test_version_gate(self):
        from cluckprints.build_runtime import validate_versions
        validate_versions((3, 14, 11), (3, 5, 10))
        with self.assertRaisesRegex(RuntimeError, "CPython"):
            validate_versions((3, 12, 10), (3, 5, 10))
        with self.assertRaisesRegex(RuntimeError, "OpenSSL"):
            validate_versions((3, 14, 11), (3, 0, 16))
        with self.assertRaisesRegex(RuntimeError, "OpenSSL"):
            validate_versions((3, 14, 11), (3, 5, 9))

    def test_missing_upstream_notice_refuses_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "CluckPrints.exe").touch()
            (root / "cluckprints").mkdir()
            (root / "cluckprints" / "__init__.py").write_text('__version__ = "0.1.0-rc.2"\n')
            (root / "LICENSE.txt").write_text("synthetic license", encoding="utf-8")
            with patch.multiple(pack, ROOT=root, DIST=dist, OUT=root / "candidate"), patch.object(pack.sys, "base_prefix", str(root)), patch.object(pack, "validate_runtime"):
                with self.assertRaisesRegex(SystemExit, "Missing upstream license notice"):
                    pack.main()
            self.assertFalse((root / "candidate").exists())
