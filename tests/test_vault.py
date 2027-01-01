# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cluckprints.core import fingerprint
from cluckprints.vault import Vault, VaultError, local_record


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.db=self.root/"vault.sqlite3"
        self.path=self.root/"example.exe"
        self.path.write_bytes(b"synthetic file")

    def record(self):
        return local_record(self.path,fingerprint(self.path))

    def test_explicit_creation_and_reopen(self):
        self.assertFalse(self.db.exists())
        with self.assertRaises(VaultError):
            Vault(self.db)
        self.assertFalse(self.db.exists())
        v=Vault.create(self.db)
        r=self.record()
        self.assertEqual(v.compare(r),"new")
        v.remember(r)
        self.assertEqual(Vault(self.db).compare(r),"match")
        v.remember(r)
        self.assertEqual(v.listing()[0],1)
        self.path.write_bytes(b"changed")
        self.assertEqual(v.compare(self.record()),"changed")
        with self.assertRaisesRegex(VaultError,"mismatch"):
            v.remember(self.record())
        self.assertEqual(Vault(self.db).compare(r),"match")

    def test_batch_is_atomic_and_abort_does_not_save(self):
        v=Vault.create(self.db)
        r=self.record()
        with v.guard([r]):
            pass
        self.assertEqual(v.listing()[0],0)
        v.remember(r)
        self.path.write_bytes(b"changed")
        other=self.root/"other"
        other.write_bytes(b"new")
        second=local_record(other,fingerprint(other))
        with self.assertRaises(VaultError), v.guard([second,self.record()]):
            self.fail("mismatch must refuse entire batch")
        self.assertEqual(v.compare(second),"new")
        self.assertEqual(v.compare(r),"match")

    def test_refuse_existing_and_unrelated_db(self):
        self.db.write_bytes(b"not sqlite")
        with self.assertRaises(VaultError):
            Vault.create(self.db)
        with self.assertRaises(VaultError):
            Vault(self.db)
        self.assertEqual(self.db.read_bytes(),b"not sqlite")
        self.db.unlink()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE unrelated(a)")
        with self.assertRaises(VaultError):
            Vault(self.db)
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM unrelated").fetchone()[0],0)

    def test_replaced_schema_is_refused_even_after_opening(self):
        v=Vault.create(self.db)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER unwanted BEFORE INSERT ON prints BEGIN SELECT 1; END")
        with self.assertRaises(VaultError):
            v.remember(self.record())

    def test_removal_does_not_recreate(self):
        v=Vault.create(self.db)
        self.db.unlink()
        with self.assertRaises(VaultError):
            v.remember(self.record())
        self.assertFalse(self.db.exists())


if __name__=="__main__":
    unittest.main()
