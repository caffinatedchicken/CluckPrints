# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from cluckprints import fetch
from cluckprints.core import Cancelled

def digest(data):
    return hashlib.sha256(data).hexdigest()


class Response(io.BytesIO):
    def __init__(self,data,length=None):
        super().__init__(data)
        self.status=200
        self.headers={"Content-Length":str(len(data) if length is None else length)}


class FakeTransport:
    def __init__(self,data,assets,hook=None):
        self.data=data
        self.assets=assets
        self.calls=[]
        self.hook=hook

    def metadata(self,url,cancel=None):
        self.calls.append(url)
        if url.endswith("/releases/latest") or "/releases/tags/" in url:
            return dict(id=14,tag_name="v1.2.3",draft=False,prerelease=False,published_at="2026-12-27T12:00:00Z")
        if url.endswith("/releases/14/assets?per_page=100&page=1"):
            return [dict(id=a.id,name=a.name,size=a.size,digest="sha256:"+a.digest if a.digest else None,
                         state="uploaded",browser_download_url="https://evil.invalid/ignored") for a in self.assets]
        raise AssertionError("Unexpected metadata endpoint")

    @contextmanager
    def stream(self,url,kind,cancel=None):
        self.calls.append(url)
        if self.hook:
            self.hook(url)
        assert kind=="asset" and url.startswith("https://github.com/test/Example/releases/download/v1.2.3/")
        a=next(a for a in self.assets if url.endswith("/"+fetch.quote(a.name,safe="")))
        with Response(self.data[a.name]) as r:
            yield r


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.dest=self.root/"destination"
        self.dest.mkdir()
        self.stage=self.root/"staging"
        self.stage.mkdir()
        p=patch("tempfile.tempdir",str(self.stage))
        p.start()
        self.addCleanup(p.stop)
        self.repo=fetch.parse_repo("https://github.com/test/Example")
        self.final=self.dest/"Example"/"v1.2.3"

    def fixture(self,api=True,sidecar=True,wrong=False,manifest=False):
        data={"Player.zip":b"synthetic download"}
        payload=data["Player.zip"]
        if sidecar:
            h=("9"*64 if wrong else digest(payload))
            data["Player.zip.sha256"]=(h+"  Player.zip\n").encode()
        if manifest:
            data["SHA512SUMS"]=(hashlib.sha512(payload).hexdigest()+" *Player.zip\n").encode()
        assets=tuple(fetch.Asset(i+1,n,len(b),digest(b) if api else None) for i,(n,b) in enumerate(data.items()))
        rel=fetch.Release(self.repo,14,"v1.2.3","2026-12-27T12:00:00Z",assets,False)
        return rel,FakeTransport(data,assets,lambda url:self.assertFalse(self.final.exists()))

    def assert_clean(self):
        self.assertFalse(self.final.exists())
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_repo_urls_and_path_guard(self):
        self.assertEqual(fetch.parse_repo("github.com/test/Example/").name,"Example")
        self.assertEqual(fetch.parse_repo("https://github.com/test/Example/releases/tag/v1.2.3").tag,"v1.2.3")
        for value in ("https://evil.invalid/test/Example","http://github.com/test/Example",
                      "https://github.com@evil.invalid/test/Example","https://github.com:81/test/Example",
                      "https://github.com/test/../evil","https://github.com/test/Example?token=x",
                      "https://github.com/test/Example/releases/tag/..",
                      "https://github.com/test/Example/releases/tag/a%2Fb",
                      "https://github.com/test/CON"):
            with self.subTest(value=value),self.assertRaises(fetch.FetchError):
                fetch.parse_repo(value)
        for bad in ("..","NUL.txt","COM1.zip","a/b","a\\b","a:b","b. ","b.","\x00bad","CluckPrints-report.json"):
            with self.subTest(name=bad), self.assertRaises(fetch.FetchError):
                fetch.safe_component(bad)

    def test_latest_metadata_ignores_untrusted_download_links(self):
        rel,transport=self.fixture()
        result=fetch.find_release(self.repo,transport)
        self.assertEqual(result.assets, rel.assets)
        self.assertEqual(transport.calls,
            ["https://api.github.com/repos/test/Example/releases/latest",
             "https://api.github.com/repos/test/Example/releases/14/assets?per_page=100&page=1"])
        self.assertEqual(fetch.asset_url(result,result.assets[0]),
                         "https://github.com/test/Example/releases/download/v1.2.3/Player.zip")

    def test_success_reference_and_destination_checks(self):
        rel,transport=self.fixture(manifest=True)
        result=fetch.transfer_release(rel,[1],self.dest,transport)
        self.assertEqual(result.folder,self.final)
        self.assertEqual((result.files,result.references),(1,2))
        self.assertEqual(list(self.stage.iterdir()),[])
        self.assertFalse((self.final/".cluckprints-incomplete").exists())
        self.assertEqual((self.final/"Player.zip").read_bytes(),transport.data["Player.zip"])
        self.assertEqual((self.final/"Player.zip.sha256").read_bytes(),transport.data["Player.zip.sha256"])
        report=json.loads((self.final/"CluckPrints-report.json").read_text())
        self.assertEqual(report["status"],"integrity checks passed")
        self.assertTrue(report["files"][0]["destination_identical"])
        self.assertEqual(set(report["files"][0]["reference_checks"]),{"sha256","sha512"})
        self.assertEqual(report["files"][0]["reference_checks"]["sha256"]["sources"],
                         ["GitHub asset digest","Player.zip.sha256"])
        self.assertEqual(transport.calls[0].split("/")[-1],"Player.zip.sha256")
        self.assertEqual(transport.calls[-1].split("/")[-1],"Player.zip")
        self.assertIn("No malware",report["note"])

    def test_sidecar_only_and_digest_only(self):
        rel,transport=self.fixture(api=False)
        fetch.transfer_release(rel,[1],self.dest,transport)
        report=json.loads((self.final/"CluckPrints-report.json").read_text())
        self.assertTrue(report["files"][0]["publisher_reference_matched"])
        self.assertFalse(report["files"][1]["publisher_reference_matched"])
        import shutil
        shutil.rmtree(self.final)
        rel,transport=self.fixture(sidecar=False)
        fetch.transfer_release(rel,[1],self.dest,transport)
        self.assertEqual(len(list(self.final.iterdir())),2)

    def test_missing_and_conflicting_references_no_payload_download(self):
        rel,t=self.fixture(api=False,sidecar=False)
        with self.assertRaisesRegex(fetch.FetchError,"no published"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assertEqual(t.calls,[])
        self.assert_clean()
        rel,t=self.fixture(wrong=True)
        with self.assertRaisesRegex(fetch.FetchError,"disagree"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assertEqual(len(t.calls),1)
        self.assert_clean()

    def test_bad_payload_discarded_before_destination(self):
        rel,t=self.fixture(api=False,wrong=True)
        with self.assertRaisesRegex(fetch.FetchError,"does not match"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assert_clean()
        rel,t=self.fixture(sidecar=False)
        t.data["Player.zip"]=b"x"*rel.assets[0].size
        with self.assertRaisesRegex(fetch.FetchError,"asset digest"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assert_clean()

    def test_wrong_size_and_cancel_discard_staging(self):
        rel,t=self.fixture(sidecar=False)
        t.data["Player.zip"]=b"short"
        with self.assertRaisesRegex(fetch.FetchError,"Content-Length"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assert_clean()
        rel,t=self.fixture(sidecar=False)
        token=threading.Event()
        with self.assertRaises(Cancelled):
            fetch.transfer_release(rel,[1],self.dest,t,cancel=token,
                  progress=lambda phase,name,done,total:token.set())
        self.assert_clean()

    def test_destination_mismatch_and_cancel_after_copy_cleanup(self):
        rel,t=self.fixture()
        actual=fetch.fingerprint
        def corrupt(path,*args,**kwargs):
            result=actual(path,*args,**kwargs)
            return replace(result,sha256="0"*64) if Path(path).parent==self.final else result
        with patch("cluckprints.fetch.fingerprint",side_effect=corrupt):
            with self.assertRaisesRegex(fetch.FetchError,"Destination checksum mismatch"):
                fetch.transfer_release(rel,[1],self.dest,t)
        self.assert_clean()
        token=threading.Event()
        with self.assertRaises(Cancelled):
            fetch.transfer_release(rel,[1],self.dest,t,cancel=token,
                  progress=lambda phase,*_: token.set() if phase=="Copying" else None)
        self.assert_clean()

    def test_no_overwrite_and_link(self):
        self.final.mkdir(parents=True)
        existing=self.final/"Player.zip"
        existing.write_bytes(b"old")
        rel,t=self.fixture()
        with self.assertRaisesRegex(fetch.FetchError,"already exists"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assertEqual(existing.read_bytes(),b"old")
        self.assertEqual(t.calls,[])
        self.assertEqual(list(self.stage.iterdir()),[])
        import shutil
        shutil.rmtree(self.dest/"Example")
        target=self.root/"elsewhere"
        target.mkdir()
        try:
            (self.dest/"Example").symlink_to(target,target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        with self.assertRaisesRegex(fetch.FetchError,"link"):
            fetch.transfer_release(rel,[1],self.dest,t)
        self.assertEqual(list(target.iterdir()),[])

    def test_vault_rejects_replaced_release_even_with_new_matching_hash(self):
        from cluckprints.vault import Vault, VaultError
        import shutil
        v=Vault.create(self.root/"vault.sqlite3")
        rel,t=self.fixture()
        fetch.transfer_release(rel,[1],self.dest,t,vault=v)
        self.assertEqual(v.listing()[0],1)
        baseline=v.listing()[1][0][5]
        shutil.rmtree(self.final)
        rel,t=self.fixture()
        new=b"changed but internally consistent"
        t.data["Player.zip"]=new
        t.data["Player.zip.sha256"]=(digest(new)+"  Player.zip\n").encode()
        # Even asset ID changed. The repository + version + asset name stays.
        assets=tuple(replace(a,id=a.id+20,size=len(t.data[a.name]),digest=digest(t.data[a.name])) for a in rel.assets)
        rel=replace(rel,assets=assets,id=15)
        t.assets=assets
        with self.assertRaisesRegex(VaultError,"Vault mismatch"):
            fetch.transfer_release(rel,[21],self.dest,t,vault=v)
        self.assert_clean()
        self.assertEqual(v.listing()[1][0][5],baseline)
        # A new version gets a distinct baseline.
        rel,t=self.fixture()
        rel=replace(rel,tag="v1.2.4")
        class NewTagTransport(FakeTransport):
            @contextmanager
            def stream(self,url,kind,cancel=None):
                with super().stream(url.replace("v1.2.4","v1.2.3"),kind,cancel) as response:
                    yield response
        fetch.transfer_release(rel,[1],self.dest,NewTagTransport(t.data,t.assets),vault=v)
        self.assertEqual(v.listing()[0],2)

    def test_vault_cancel_during_destination_copy_adds_no_history(self):
        from cluckprints.vault import Vault
        v=Vault.create(self.root/"vault.sqlite3")
        rel,t=self.fixture()
        token=threading.Event()
        with self.assertRaises(Cancelled):
            fetch.transfer_release(rel,[1],self.dest,t,token,
                lambda phase,*_: token.set() if phase=="Copying" else None,vault=v)
        self.assertEqual(v.listing()[0],0)
        self.assert_clean()

    def test_manifest_variations(self):
        a="a"*64
        b="b"*128
        self.assertEqual(fetch.manifest_digests((a+"\n").encode(),"x",True),{"sha256":a})
        self.assertEqual(fetch.manifest_digests(("SHA512 (x) = "+b+"\n").encode(),"x",False),{"sha512":b})
        self.assertEqual(fetch.manifest_digests((a+" *other\n").encode(),"x",False),{})
        for content in ((a+"  other\n").encode(),b"bogus",b"\xff", (a+"  x\n"+"b"*64+"  x\n").encode()):
            with self.assertRaises(fetch.FetchError):
                fetch.manifest_digests(content,"x",True)
        with self.assertRaises(fetch.FetchError):
            fetch.manifest_digests(b.encode(),"x",True,"sha256")

    def test_bad_metadata_and_limits(self):
        rel,t=self.fixture()
        t.assets=(rel.assets[0],fetch.Asset(2,"player.ZIP",1,None))
        with self.assertRaisesRegex(fetch.FetchError,"colliding"):
            fetch.find_release(self.repo,t)
        t.assets=(fetch.Asset(1,"../escape.zip",1,None),)
        with self.assertRaisesRegex(fetch.FetchError,"unsafe"):
            fetch.find_release(self.repo,t)
        too_big=replace(rel,assets=(replace(rel.assets[0],size=fetch.MAX_ASSET+1),))
        with self.assertRaisesRegex(fetch.FetchError,"limit"):
            fetch.transfer_release(too_big,[1],self.dest,t)
        self.assert_clean()

    def test_redirect_policy(self):
        class Opener:
            def __init__(self,location):
                self.location=location
                self.calls=[]
            def open(self,request,timeout):
                self.calls.append(request.full_url)
                if len(self.calls)==1:
                    raise HTTPError(request.full_url,302,"redirect",{"Location":self.location},io.BytesIO())
                return Response(b"ok")
        for target in ("https://example.net/private", "http://objects.githubusercontent.com/x",
                       "https://release-assets.githubusercontent.com@evil.invalid/x",
                       "file:///etc/passwd"):
            c=fetch.GitHubTransport()
            c.opener=Opener(target)
            with self.assertRaises(fetch.FetchError), c.stream("https://github.com/test/Example/releases/download/v1/x","asset"):
                pass
            self.assertEqual(len(c.opener.calls),1)
        c=fetch.GitHubTransport()
        c.opener=Opener("https://release-assets.githubusercontent.com/x?signature=temporary")
        with c.stream("https://github.com/test/Example/releases/download/v1/x","asset") as r:
            self.assertEqual(r.read(),b"ok")
        self.assertEqual(len(c.opener.calls),2)
        c=fetch.GitHubTransport()
        c.opener=Opener("https://api.github.com/another")
        with self.assertRaises(fetch.FetchError):
            c.metadata("https://api.github.com/repos/test/Example/releases/latest")
        self.assertEqual(len(c.opener.calls),1)


if __name__=="__main__":
    unittest.main()
