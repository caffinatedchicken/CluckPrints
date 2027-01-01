# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from cluckprints.core import Cancelled, InspectionError
from cluckprints.fetch import Asset, Release, parse_repo, transfer_release
from cluckprints.recheck import verify_saved, REPORT, MAX_RECEIPT
from cluckprints.vault import Vault
from cluckprints.watch import Watchlist
from test_fetch import FakeTransport


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.vault=Vault.create(self.root/"vault.sqlite3")
        self.watch=Watchlist.create(self.root/"watch.sqlite3")
        self.repo=parse_repo("https://github.com/test/Example")
        self.name="Player.bin"
        self.payload=b"original data"
        self.sidecar=(hashlib.sha256(self.payload).hexdigest()+"  "+self.name+"\n").encode()
        files={self.name:self.payload,self.name+".sha256":self.sidecar}
        assets=tuple(Asset(i+1,n,len(b),hashlib.sha256(b).hexdigest()) for i,(n,b) in enumerate(files.items()))
        rel=Release(self.repo,14,"v1.2.3","2026-12-27T12:00:00Z",assets,False)
        self.watch.add("https://github.com/test/Example")
        self.assertTrue(self.watch.observe(self.repo,rel).allowed)
        transfer=transfer_release(rel,[1],self.root,FakeTransport(files,assets),vault=self.vault)
        self.folder=transfer.folder
        self.watch.mark_fetched(rel,self.root)
        self.receipt=self.folder/REPORT
        self.old=self.receipt.read_bytes()

    def audit(self,**kwargs):
        return verify_saved(self.folder,**kwargs)

    def edit_report(self,callback):
        doc=json.loads(self.old)
        callback(doc)
        self.receipt.write_text(json.dumps(doc),encoding="utf-8")

    def test_exact_match_offline_keeps_evidence_and_database(self):
        v=self.vault.path.read_bytes()
        w=self.watch.path.read_bytes()
        result=self.audit(vault=self.vault,watch=self.watch,expected=("test/example","v1.2.3"))
        self.assertEqual(result.matched,2)
        self.assertTrue(result.watch_checked)
        self.assertIn("Vault + Watch SHA-256",result.results[0].detail)
        self.assertEqual(self.vault.path.read_bytes(),v)
        self.assertEqual(self.watch.path.read_bytes(),w)
        self.assertEqual(self.receipt.read_bytes(),self.old)
        self.assertIn("report only",self.audit().results[0].detail)

    def test_same_size_modified_and_missing_sidecar(self):
        (self.folder/self.name).write_bytes(b"X"+self.payload[1:])
        (self.folder/(self.name+".sha256")).unlink()
        result=self.audit(vault=self.vault)
        self.assertEqual(result.matched,0)
        self.assertEqual([r.status for r in result.results],["Hash mismatch","Missing"])
        self.assertEqual(self.receipt.read_bytes(),self.old)

    def test_size_and_sidecar_hash(self):
        (self.folder/self.name).write_bytes(self.payload+b"new bytes")
        (self.folder/(self.name+".sha256")).write_bytes(b"x"+self.sidecar[1:])
        self.assertEqual([r.status for r in self.audit().results],["Size mismatch","Hash mismatch"])

    def test_forged_receipt_and_payload_rejected_by_history(self):
        changed=b"X"+self.payload[1:]
        (self.folder/self.name).write_bytes(changed)
        def alter(doc):
            r=doc["files"][0]
            r["sha256"]=hashlib.sha256(changed).hexdigest()
            r["sha512"]=hashlib.sha512(changed).hexdigest()
            r["reference_checks"]["sha256"]["expected"]=r["sha256"]
        self.edit_report(alter)
        self.assertEqual(self.audit().matched,2) # explicitly only local receipt evidence
        before=self.vault.path.read_bytes()
        self.assertEqual(self.audit(vault=self.vault).results[0].status,"History mismatch")
        self.assertEqual(self.vault.path.read_bytes(),before)
        with self.assertRaisesRegex(InspectionError,"Watch metadata"):
            self.audit(watch=self.watch)
        with self.assertRaisesRegex(InspectionError,"repository/version"):
            self.audit(expected=("test/other","v1.2.3"))

    def test_no_report_incomplete_overlimit_invalid(self):
        self.receipt.unlink()
        with self.assertRaisesRegex(InspectionError,"No saved"):
            self.audit()
        self.receipt.write_bytes(self.old)
        marker=self.folder/".cluckprints-incomplete"
        marker.touch()
        with self.assertRaisesRegex(InspectionError,"Incomplete"):
            self.audit()
        marker.unlink()
        self.receipt.write_bytes(b" "*(MAX_RECEIPT+1))
        with self.assertRaises(InspectionError):
            self.audit()
        for malformed in (b'{"format":1,"format":1}',b"\x00",b"["*5000,b"not JSON"):
            self.receipt.write_bytes(malformed)
            with self.assertRaises(InspectionError):
                self.audit()

    def test_unsafe_duplicate_and_roles_refused(self):
        for name in ("../outside","NUL","abc:stream","CluckPrints-report.json"):
            self.edit_report(lambda doc:doc["files"][0].update(name=name))
            with self.assertRaises(InspectionError):
                self.audit()
        self.edit_report(lambda doc:doc["files"][1].update(name=self.name.upper(),role="payload"))
        with self.assertRaises(InspectionError):
            self.audit()
        self.edit_report(lambda doc:doc["files"][0].update(role="checksum reference"))
        with self.assertRaises(InspectionError):
            self.audit()

    def test_symlink_and_extra_file_not_followed(self):
        outside=self.root/"outside.bin"
        outside.write_bytes(self.payload)
        (self.folder/"extra.bin").write_bytes(b"extra")
        self.assertEqual(len(self.audit().results),2)
        path=self.folder/self.name
        path.unlink()
        try:
            path.symlink_to(outside)
        except (OSError,NotImplementedError):
            self.skipTest("Symlink creation unavailable on this system")
        self.assertEqual(self.audit().results[0].status,"Unreadable / changed")
        self.assertEqual(outside.read_bytes(),self.payload)

    def test_cancel_no_partial_result(self):
        cancel=threading.Event()
        def progress(done,total,name):
            cancel.set()
        with self.assertRaises(Cancelled):
            self.audit(cancel=cancel,progress=progress,vault=self.vault)
        self.assertEqual(self.receipt.read_bytes(),self.old)
