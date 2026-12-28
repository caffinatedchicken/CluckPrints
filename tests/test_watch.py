# SPDX-License-Identifier: GPL-3.0-or-later
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from cluckprints import fetch, watch
from cluckprints.core import Cancelled

REPO=fetch.Repo("fixture","Example")


def release(tag="v1",rid=1,asset_id=5,digest="a"*64,published="2026-12-01T12:00:00Z",
            created="2026-12-01T12:00:00Z",updated="2026-12-01T12:00:00Z",
            ref_date="2026-12-01T12:00:00Z"):
    return fetch.Release(REPO,rid,tag,published,(
        fetch.Asset(asset_id,"app.exe",50,digest,created,updated),
        fetch.Asset(asset_id+1,"app.exe.sha256",80,"b"*64,ref_date,ref_date),
    ),False)


class Transport:
    def __init__(self,latest,old=()):
        self.latest=latest
        self.by_tag={r.tag:r for r in (latest,*old)}
        self.by_id={r.id:r for r in (latest,*old)}
        self.calls=[]
    def metadata(self,url,cancel=None):
        self.calls.append(url)
        if url.endswith("/releases/latest"):
            r=self.latest
        elif "/releases/tags/" in url:
            tag=url.rsplit("/",1)[1]
            if tag not in self.by_tag:
                raise fetch.FetchError("Not found.")
            r=self.by_tag[tag]
        elif "/assets?" in url:
            rid=int(url.split("/releases/")[1].split("/")[0])
            return [dict(id=a.id,name=a.name,size=a.size,digest="sha256:"+a.digest if a.digest else None,
                        created_at=a.created,updated_at=a.updated,state="uploaded") for a in self.by_id[rid].assets]
        else:
            raise AssertionError("Unexpected endpoint")
        return {"id":r.id,"tag_name":r.tag,"draft":False,"prerelease":False,"published_at":r.published}


class WatchTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"watch.sqlite3"

    def new(self):
        w=watch.Watchlist.create(self.path)
        w.add("https://github.com/fixture/Example")
        return w

    def test_explicit_creation_selection_and_duplicates(self):
        with self.assertRaises(watch.WatchError):
            watch.Watchlist(self.path)
        self.assertFalse(self.path.exists())
        w=self.new()
        self.assertEqual(len(w.entries()),1)
        self.assertEqual(watch.Watchlist(self.path).entries()[0].key,"fixture/example")
        with self.assertRaises(watch.WatchError):
            w.add("https://github.com/FIXTURE/EXAMPLE")
        with self.assertRaises(watch.WatchError):
            w.add("https://github.com/fixture/Example/releases/tag/v1")
        with self.assertRaises(watch.WatchError):
            watch.Watchlist.create(self.path)

    def test_first_observation_then_fetched_and_new_version(self):
        w=self.new()
        v1=release()
        t=Transport(v1)
        result=watch.check(w.entries()[0],w,t)
        self.assertTrue(result.allowed)
        self.assertEqual(result.status,"Available")
        self.assertEqual(len(t.calls),2)
        self.assertEqual(w.entries()[0].fetched,"")
        w.mark_fetched(result.release,self.path.parent)
        self.assertEqual(w.entries()[0].fetched,"v1")
        self.assertEqual(watch.check(w.entries()[0],w,Transport(v1)).status,"Previously fetched")
        v2=release("v2",2,8)
        t=Transport(v2,(v1,))
        result=watch.check(w.entries()[0],w,t)
        self.assertTrue(result.allowed)
        self.assertEqual(result.status,"Different latest")
        self.assertEqual(len(t.calls),4)
        self.assertTrue(any("/releases/tags/v1" in u for u in t.calls))
        self.assertEqual(w.entries()[0].fetched,"v1")
        self.assertEqual(watch.Watchlist(self.path).entries()[0].latest,"v2")
        self.assertEqual(w.entries()[0].destination,str(self.path.parent))

    def test_same_tag_replaced_snapshot_never_overwritten(self):
        w=self.new()
        v1=release()
        self.assertTrue(watch.check(w.entries()[0],w,Transport(v1)).allowed)
        for replacement in (release(rid=9),release(asset_id=11),release(digest="c"*64),
                            release(updated="2026-12-02T00:00:00Z")):
            with self.subTest(replacement=replacement):
                result=watch.check(w.entries()[0],w,Transport(replacement))
                self.assertFalse(result.allowed)
                self.assertEqual(result.status,"Release changed")
                with self.assertRaises(watch.WatchError):
                    w.mark_fetched(replacement,self.path.parent)
        self.assertTrue(watch.check(w.entries()[0],w,Transport(v1)).allowed)

    def test_old_fetched_release_changed_or_missing_blocks_update(self):
        w=self.new()
        v1=release()
        original=watch.check(w.entries()[0],w,Transport(v1))
        w.mark_fetched(original.release,self.path.parent)
        v2=release("v2",2,9)
        bad=watch.check(w.entries()[0],w,Transport(v2,(release(digest="f"*64),)))
        self.assertFalse(bad.allowed)
        self.assertEqual(bad.status,"Release changed")
        self.assertEqual(w.entries()[0].latest,"v1")
        unavailable=watch.check(w.entries()[0],w,Transport(v2))
        self.assertFalse(unavailable.allowed)
        self.assertEqual(unavailable.status,"Prior release unavailable")
        self.assertTrue(watch.check(w.entries()[0],w,Transport(v2,(v1,))).allowed)

    def test_pinned_fetch_revalidates_exact_tag(self):
        v1=release()
        t=Transport(release("v2",2,9),(v1,))
        watch.confirm_snapshot(v1,t)
        self.assertIn("/releases/tags/v1",t.calls[0])
        t=Transport(release(digest="c"*64))
        with self.assertRaisesRegex(watch.WatchError,"metadata changed"):
            watch.confirm_snapshot(v1,t)

    def test_snapshot_ignores_asset_listing_order(self):
        w=self.new()
        v1=release()
        self.assertTrue(watch.check(w.entries()[0],w,Transport(v1)).allowed)
        reordered=replace(v1,assets=tuple(reversed(v1.assets)))
        self.assertTrue(watch.check(w.entries()[0],w,Transport(reordered)).allowed)

    def test_date_warning_never_blocks_by_itself(self):
        w=self.new()
        v1=release(ref_date="2026-09-01T12:00:00Z")
        self.assertEqual(watch.date_warnings(v1),1)
        r=watch.check(w.entries()[0],w,Transport(v1))
        self.assertTrue(r.allowed)
        self.assertIn("Date gap",r.detail)

    def test_cancellation_and_removal(self):
        w=self.new()
        token=threading.Event()
        token.set()
        t=Transport(release())
        with self.assertRaises(Cancelled):
            watch.check(w.entries()[0],w,t,token)
        self.assertEqual(t.calls,[])
        v1=release()
        res=watch.check(w.entries()[0],w,Transport(v1))
        w.remove(REPO)
        self.assertEqual(w.entries(),[])
        with self.assertRaises(watch.WatchError):
            w.mark_fetched(res.release,self.path.parent)
        w.add("https://github.com/fixture/Example")
        self.assertTrue(watch.check(w.entries()[0],w,Transport(release(digest="e"*64))).allowed)

    def test_limits_and_malformed_timestamp(self):
        w=self.new()
        with patch.object(watch,"MAX_WATCH",1):
            with self.assertRaises(watch.WatchError):
                w.add("https://github.com/fixture/Other")
        with patch.object(watch,"MAX_OBSERVATIONS",0):
            with self.assertRaises(watch.WatchError):
                watch.check(w.entries()[0],w,Transport(release()))
        bad=release(updated="2026-99-99T12:00:00Z")
        with self.assertRaises(fetch.FetchError):
            watch.check(w.entries()[0],w,Transport(bad))


if __name__=="__main__":
    unittest.main()
