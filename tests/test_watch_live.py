# SPDX-License-Identifier: GPL-3.0-or-later
import threading
import unittest
from dataclasses import replace

from cluckprints.core import Cancelled
from cluckprints.fetch import Repo, Release, Asset
from cluckprints.watch import Check, Entry, MetadataBudget
from cluckprints.watch_live import Schedule, Notices, MetadataOnly, summarize
from cluckprints.tray_notice import TrayNotice


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.repo=Repo("test","Example")
        self.entry=Entry(self.repo,"v1","v1","")
        self.release=Release(self.repo,3,"v2","2026-12-29T00:00:00Z",
                             (Asset(7,"test.bin",1,"a"*64),),False)

    def test_schedule_off_opt_in_no_overlap_or_catchup(self):
        s=Schedule()
        self.assertFalse(s.claim(0))
        self.assertFalse(s.claim(999999))
        s.enable("4 hours",100)
        self.assertFalse(s.claim(100,busy=True))
        self.assertTrue(s.claim(101))
        self.assertFalse(s.claim(999999)) # job outstanding
        s.finish(200)
        self.assertFalse(s.claim(14599))
        self.assertTrue(s.claim(14600))
        s.finish(90000) # resumes once after a long sleep
        self.assertFalse(s.claim(90000))
        s.stop()
        s.finish(90001) # worker completed after stop
        self.assertFalse(s.claim(9999999))

    def test_never_notifies_same_update_twice(self):
        n=Notices()
        same=Check(replace(self.release,tag="v1"),"Previously fetched","Metadata observed",True)
        available=Check(self.release,"Different latest","Metadata observed",True)
        self.assertIsNone(n.update(self.entry,same))
        self.assertEqual(n.update(self.entry,available).kind,"available")
        self.assertIsNone(n.update(replace(self.entry,latest="v2"),available))
        self.assertEqual(n.update(self.entry,replace(available,release=replace(self.release,tag="v3"))).kind,"available")
        self.assertEqual(n.update(self.entry,Check(self.release,"Release changed","Recorded release v1 changed",False)).kind,"changed")
        self.assertIsNone(n.update(self.entry,Check(self.release,"Release changed","Recorded release v1 changed",False)))

    def test_unavailable_is_not_compromise_deferred_not_recovery(self):
        n=Notices()
        failed=Check(None,"Check failed","rate-limited",False)
        deferred=Check(None,"Check deferred","budget",False)
        self.assertEqual(n.update(self.entry,failed).kind,"unavailable")
        self.assertIsNone(n.update(self.entry,deferred))
        self.assertIsNone(n.update(self.entry,failed))
        self.assertEqual(n.update(self.entry,Check(self.release,"Prior release unavailable","Could not check",False)).kind,"unavailable")
        warn=Check(self.release,"Different latest","Date gap ≥30 days",True)
        alert=n.update(self.entry,warn)
        self.assertEqual(alert.kind,"warning")
        self.assertIn("1 date warning",summarize([alert]))
        self.assertIsNone(n.update(self.entry,warn))
        n.clear()
        self.assertEqual(n.update(self.entry,warn).kind,"warning")

    def test_metadata_budget_no_asset_interface_and_cancel(self):
        class Fake:
            calls=0
            def metadata(self,url,cancel):
                self.calls+=1
                return {}
        f=Fake()
        wrapper=MetadataOnly(f,limit=2)
        self.assertFalse(hasattr(wrapper,"stream"))
        wrapper.metadata("one")
        wrapper.metadata("two")
        with self.assertRaises(MetadataBudget):
            wrapper.metadata("three")
        self.assertEqual(f.calls,2)
        cancel=threading.Event()
        cancel.set()
        with self.assertRaises(Cancelled):
            wrapper.metadata("four",cancel)

    def test_native_notification_wrapper_cleanup_without_shell(self):
        # Exercise message flags, failure and removal without calling the real
        # OS in unit tests. GUI smoke separately tries native open/close.
        class Data:
            pass
        calls=[]
        tray=TrayNotice(None)
        tray.data=Data()
        tray.api=lambda code:(calls.append(code) or True)
        self.assertTrue(tray.open())
        self.assertTrue(tray.notify("Example","fixture",True))
        self.assertEqual(tray.data.dwInfoFlags,2)
        tray.close()
        tray.close()
        self.assertFalse(tray.active)
        self.assertEqual(calls,[0,1,2])
