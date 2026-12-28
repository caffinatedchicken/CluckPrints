# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
from types import SimpleNamespace
from unittest.mock import patch
import io
from pathlib import Path
import random
import stat
import struct
import tempfile
import threading
import unittest
import warnings
import zipfile

from cluckprints import core
from cluckprints.core import (
    BLOCK, MAX_CENTRAL, MAX_MEMBERS, Cancelled, InspectionError,
    compare_hash, fingerprint, inspect_zip, safe_display,
)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_hash_and_compare(self):
        p = self.root / "example.txt"
        p.write_bytes(b"abc")
        r = fingerprint(p)
        self.assertEqual(r.size, 3)
        self.assertEqual(r.sha256, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(r.sha512, hashlib.sha512(b"abc").hexdigest())
        self.assertEqual(compare_hash(r, " " + r.sha256.upper() + "\n")[0], "match")
        self.assertEqual(compare_hash(r, r.sha512)[0], "match")
        self.assertEqual(compare_hash(r, "0" * 64)[0], "mismatch")
        self.assertEqual(compare_hash(r, r.sha256 + "  example.txt")[0], "invalid")
        self.assertEqual(compare_hash(r, "a" * 63)[0], "invalid")
        self.assertEqual(compare_hash(r, "g" * 64)[0], "invalid")
        self.assertEqual(compare_hash(r, "")[0], "missing")
        self.assertIsNone(r.archive)

    def test_empty_and_large_file(self):
        p = self.root / "empty"
        p.touch()
        self.assertEqual(fingerprint(p).sha256, hashlib.sha256(b"").hexdigest())
        data = bytes(range(256)) * (BLOCK // 256 * 3)
        p.write_bytes(data)
        ticks = []
        r = fingerprint(p, progress=lambda a,b: ticks.append((a,b)))
        self.assertEqual(r.sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual(r.sha512, hashlib.sha512(data).hexdigest())
        self.assertEqual(ticks[0], (0, len(data)))
        self.assertEqual(ticks[-1], (len(data), len(data)))

    def test_cancel_and_mutation(self):
        p = self.root / "big"
        p.write_bytes(b"x" * (2 * BLOCK))
        stop = threading.Event()
        with self.assertRaises(Cancelled):
            fingerprint(p, stop, lambda done, total: stop.set() if done else None)
        def mutate(done, total):
            if done == BLOCK:
                with p.open("ab") as f:
                    f.write(b"x")
        with self.assertRaises(InspectionError):
            fingerprint(p, progress=mutate)
        with self.assertRaises(InspectionError):
            fingerprint(self.root)

    def test_windows_path_and_handle_timestamp_representations(self):
        p = self.root / "example"
        p.write_bytes(b"synthetic file")
        real_stat = Path.stat

        def path_stat_with_different_ctime(path, *args, **kwargs):
            s = real_stat(path, *args, **kwargs)
            return SimpleNamespace(st_mode=s.st_mode, st_size=s.st_size,
                st_dev=s.st_dev, st_ino=s.st_ino, st_mtime_ns=s.st_mtime_ns,
                st_ctime_ns=s.st_ctime_ns+123456789)

        # Model the Windows path-vs-handle ctime discrepancy on any CI host.
        # All full comparisons must still use the handle metadata.
        with patch.object(core,"_WINDOWS",True), patch.object(Path,"stat",path_stat_with_different_ctime):
            self.assertEqual(fingerprint(p).sha256, hashlib.sha256(b"synthetic file").hexdigest())

    def test_windows_handle_path_replacement_still_rejected(self):
        p = self.root / "example"
        p.write_bytes(b"synthetic file")
        real_path_stat = core._path_stat
        snapshots = 0

        def replaced_path(path):
            nonlocal snapshots
            snapshots += 1
            s = real_path_stat(path)
            if snapshots == 2:
                return SimpleNamespace(st_mode=s.st_mode, st_size=s.st_size,
                    st_dev=s.st_dev, st_ino=s.st_ino+1, st_mtime_ns=s.st_mtime_ns,
                    st_ctime_ns=s.st_ctime_ns)
            return s

        with patch.object(core,"_WINDOWS",True), patch.object(core,"_path_stat",replaced_path):
            with self.assertRaisesRegex(InspectionError,"File changed while"):
                fingerprint(p)
        self.assertEqual(snapshots,2)

    def zip_data(self):
        out = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("safe/readme.txt", "hello")
                z.writestr("../outside.txt", "dangerous name only")
                z.writestr("C:\\bad.txt", "name only")
                z.writestr("Folder/A.EXE", "not a real program")
                z.writestr("folder/a.exe", "collision")
                z.writestr("picture\u202egpj.exe", "invisible character")
                link = zipfile.ZipInfo("link")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(link, "../outside.txt")
                z.writestr("big.txt", b"0" * (11 * BLOCK))
        return out.getvalue()

    def test_zip_metadata_only(self):
        p = self.root / "sample.ZIP"
        data = self.zip_data()
        p.write_bytes(data)
        r = fingerprint(p)
        self.assertEqual(r.sha256, hashlib.sha256(data).hexdigest())
        self.assertIsNone(r.archive_error)
        entries = r.archive.entries
        self.assertEqual(len(entries), 8)
        self.assertEqual(r.archive.flagged, 7)
        self.assertIn("unsafe path", entries[1].flags)
        self.assertIn("unsafe path", entries[2].flags)
        self.assertIn("executable/script suffix", entries[3].flags)
        self.assertIn("duplicate Windows path", entries[4].flags)
        self.assertIn("control/invisible character", entries[5].flags)
        self.assertIn("\\u202e", entries[5].name)
        self.assertIn("symbolic link", entries[6].flags)
        self.assertIn("large declared compression ratio", entries[7].flags)
        self.assertEqual([x.name for x in self.root.iterdir()], [p.name])
        self.assertEqual(p.read_bytes(), data)

    def test_empty_zip_and_broken_zip_preserve_hash(self):
        p = self.root / "empty.zip"
        with zipfile.ZipFile(p, "w"):
            pass
        self.assertEqual(fingerprint(p).archive.entries, ())
        p.write_bytes(b"not a zip")
        r = fingerprint(p)
        self.assertTrue(r.archive_error)
        self.assertIsNone(r.archive)
        self.assertEqual(r.sha256, hashlib.sha256(b"not a zip").hexdigest())

    def test_limits_and_spoofed_counts(self):
        data = self.zip_data()
        e = data.rfind(b"PK\x05\x06")
        for field, value, fmt in ((8, MAX_MEMBERS + 1, "<H"), (10, 0, "<H"),
                                  (12, MAX_CENTRAL + 1, "<L"), (16, 0xFFFFFFFF, "<L")):
            mutated = bytearray(data)
            struct.pack_into(fmt, mutated, e + field, value)
            with self.assertRaises(InspectionError):
                inspect_zip(io.BytesIO(mutated), len(mutated))
        mutated = bytearray(data)
        struct.pack_into("<HH", mutated, e+8, MAX_MEMBERS+1, MAX_MEMBERS+1)
        with self.assertRaisesRegex(InspectionError,"preview limit"):
            inspect_zip(io.BytesIO(mutated), len(mutated))
        # ZIP64 locator, even when the ordinary end record has non-sentinel values.
        mutated = data[:e] + b"PK\x06\x07" + bytes(16) + data[e:]
        with self.assertRaises(InspectionError):
            inspect_zip(io.BytesIO(mutated), len(mutated))

    def test_encrypted_flag_and_long_comment(self):
        data = bytearray(self.zip_data())
        end = data.rfind(b"PK\x05\x06")
        central = struct.unpack_from("<L",data,end+16)[0]
        flags = struct.unpack_from("<H",data,central+8)[0]
        struct.pack_into("<H",data,central+8,flags|1)
        self.assertIn("encrypted", inspect_zip(io.BytesIO(data),len(data)).entries[0].flags)
        # EOCD is at the very beginning of the maximum comment-sized tail.
        # The ZIP64 locator must still be detected outside that tail.
        struct.pack_into("<H",data,end+20,65535)
        data = data[:end] + b"PK\x06\x07" + bytes(16) + data[end:] + b"x"*65535
        with self.assertRaisesRegex(InspectionError,"ZIP64"):
            inspect_zip(io.BytesIO(data),len(data))

    def test_hostile_metadata_mutations(self):
        rng = random.Random(343)
        data = self.zip_data()
        # Focus on central metadata and end record, not decompressed bytes.
        for _ in range(300):
            if rng.randrange(2):
                mutant = data[:rng.randrange(len(data))]
            else:
                mutant = bytearray(data)
                pos = rng.randrange(max(0,len(data)-2000),len(data))
                mutant[pos] ^= 1 << rng.randrange(8)
            try:
                result = inspect_zip(io.BytesIO(mutant), len(mutant))
            except InspectionError:
                continue
            self.assertLessEqual(len(result.entries), MAX_MEMBERS)

    def test_display(self):
        self.assertEqual(safe_display("x\ny\u202e"), "x\\u000ay\\u202e")
        self.assertTrue(safe_display("a"*1000).endswith("…"))


if __name__ == "__main__":
    unittest.main()
