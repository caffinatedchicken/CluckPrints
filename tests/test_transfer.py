# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from cluckprints import transfer
from cluckprints.core import Cancelled, InspectionError
from cluckprints.vault import Vault, VaultError


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Response(io.BytesIO):
    def __init__(self,data,length=None):
        super().__init__(data)
        self.status=200
        self.headers={} if length is None else {"Content-Length":str(length)}


class Fixture:
    def __init__(self,*responses):
        self.responses=list(responses)
        self.calls=[]
    @contextmanager
    def stream(self,url,cancel=None):
        self.calls.append(url)
        response=self.responses.pop(0)
        if isinstance(response,bytes):
            response=Response(response,len(response))
        with response:
            yield response


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.src=self.root/"fixture.bin"
        self.src.write_bytes(b"synthetic file")
        self.dest=self.root/"destination"
        self.dest.mkdir()
        self.remote=transfer.parse_remote("https://nas.example:5006/books/fixture.bin")
        self.final=self.dest/"fixture.bin.verified"
        self.stage=self.root/"staging"
        self.stage.mkdir()
        p=patch("tempfile.tempdir",str(self.stage))
        p.start()
        self.addCleanup(p.stop)

    def report(self):
        return json.loads((self.final/"CluckPrints-report.json").read_text())

    def assert_clean(self):
        self.assertFalse(self.final.exists())
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_local_copy_and_no_overwrite(self):
        r=transfer.copy_file(self.src,self.dest)
        self.assertEqual(r.folder,self.final)
        self.assertEqual(r.sha256,sha(b"synthetic file"))
        self.assertEqual((self.final/"fixture.bin").read_bytes(),self.src.read_bytes())
        self.assertEqual(self.report()["source_evidence"],"local source re-read matched")
        self.assertTrue(self.report()["files"][0]["destination_identical"])
        with self.assertRaisesRegex(InspectionError,"already exists"):
            transfer.copy_file(self.src,self.dest)
        self.assertEqual(self.src.read_bytes(),b"synthetic file")

    def test_local_bad_reference_and_cancel(self):
        with self.assertRaisesRegex(InspectionError,"supplied checksum"):
            transfer.copy_file(self.src,self.dest,"0"*64)
        self.assert_clean()
        stop=threading.Event()
        with self.assertRaises(Cancelled):
            transfer.copy_file(self.src,self.dest,cancel=stop,
                progress=lambda phase,*_:stop.set() if phase=="Staging local source" else None)
        self.assert_clean()

    def test_local_source_changed_after_staging(self):
        stage=transfer._stage_local
        def changed(*args):
            stage(*args)
            self.src.write_bytes(b"another value!")
        with patch.object(transfer,"_stage_local",side_effect=changed):
            with self.assertRaisesRegex(InspectionError,"source changed"):
                transfer.copy_file(self.src,self.dest)
        self.assert_clean()

    def test_https_without_reference_reads_twice(self):
        t=Fixture(b"remote",b"remote")
        result=transfer.copy_file("",self.dest,remote=self.remote,transport=t)
        self.assertEqual(t.calls,[self.remote.url,self.remote.url])
        self.assertEqual(result.sha256,sha(b"remote"))
        self.assertEqual(self.report()["source_evidence"],"two HTTPS responses identical")
        self.assertFalse(self.report()["supplied_checksum_matched"])
        self.assertTrue(self.report()["files"][0]["destination_identical"])

    def test_https_known_checksum_one_read_and_query_redacted(self):
        remote=transfer.parse_remote("https://nas.example/secret/fixture.bin?token=private")
        t=Fixture(b"remote")
        transfer.copy_file("",self.dest,sha(b"remote"),remote=remote,transport=t)
        self.assertEqual(t.calls,[remote.url])
        report=self.report()
        self.assertTrue(report["supplied_checksum_matched"])
        self.assertNotIn("private",json.dumps(report))
        self.assertNotIn("/secret/",json.dumps(report))
        self.assertEqual(report["source_origin"],"https://nas.example")

    def test_https_changed_second_response_wrong_hash_and_bad_length(self):
        for t,expected in ((Fixture(b"a",b"b"),""),
                           (Fixture(b"a"),"0"*64),
                           (Fixture(Response(b"short",10)),""),
                           (Fixture(Response(b"long",1)),"")):
            with self.subTest(expected=expected), self.assertRaises(InspectionError):
                transfer.copy_file("",self.dest,expected,remote=self.remote,transport=t)
            self.assert_clean()

    def test_https_unknown_length_limit_and_cancel(self):
        with patch.object(transfer,"MAX_ASSET",3):
            with self.assertRaisesRegex(InspectionError,"limit"):
                transfer.copy_file("",self.dest,remote=self.remote,transport=Fixture(Response(b"long")))
        self.assert_clean()
        stop=threading.Event()
        with self.assertRaises(Cancelled):
            transfer.copy_file("",self.dest,remote=self.remote,transport=Fixture(b"abc"),cancel=stop,
                               progress=lambda *args:stop.set())
        self.assert_clean()

    def test_vault_change_blocks_matching_replacement_checksum(self):
        v=Vault.create(self.root/"vault.sqlite3")
        transfer.copy_file("",self.dest,sha(b"original"),remote=self.remote,transport=Fixture(b"original"),vault=v)
        self.assertEqual(v.listing()[0],1)
        import shutil
        shutil.rmtree(self.final)
        with self.assertRaisesRegex(VaultError,"Vault mismatch"):
            transfer.copy_file("",self.dest,sha(b"replacement"),remote=self.remote,transport=Fixture(b"replacement"),vault=v)
        self.assert_clean()
        self.assertEqual(v.listing()[1][0][5],sha(b"original"))
        remote=transfer.parse_remote("https://nas.example/fixture.bin?secret=token")
        t=Fixture(b"secret")
        with self.assertRaisesRegex(InspectionError,"query"):
            transfer.copy_file("",self.dest,remote=remote,transport=t,vault=v)
        self.assertEqual(t.calls,[])

    def test_local_vault_and_cancelled_copy(self):
        v=Vault.create(self.root/"vault.sqlite3")
        stop=threading.Event()
        with self.assertRaises(Cancelled):
            transfer.copy_file(self.src,self.dest,vault=v,cancel=stop,
                progress=lambda phase,name,done,total:stop.set() if phase=="Copying" else None)
        self.assert_clean()
        self.assertEqual(v.listing()[0],0)
        transfer.copy_file(self.src,self.dest,vault=v)
        self.assertEqual(v.listing()[0],1)

    def test_url_validation(self):
        for value in ("http://nas.example/file","ftp://nas.example/file",
                       "https://u:p@nas.example/file","https://nas.example/file#fragment",
                       "https://nas.example:0/file","https://nas.example/",
                       "https://nas.example/a%2Fb","https://nas.example/CON",
                       "https://nas.example/file%ZZ","https://nas.example/a\\file",
                       "https://nas.example/file\nother"):
            with self.subTest(value=value), self.assertRaises(InspectionError):
                transfer.parse_remote(value)
        self.assertEqual(transfer.parse_remote("https://[::1]:8443/file").origin,"https://[::1]:8443")
        self.assertEqual(transfer.parse_remote("https://NAS.example:443/a%20b").name,"a b")

    def test_same_origin_redirect_no_credentials_leak(self):
        class Opener:
            def __init__(self,target):
                self.target=target
                self.requests=[]
            def open(self,request,timeout):
                self.requests.append(request)
                if len(self.requests)==1:
                    raise HTTPError(request.full_url,302,"redirect",{"Location":self.target},io.BytesIO())
                return Response(b"ok",2)

        for target in ("https://other.example/file","http://nas.example:5006/file",
                       "https://nas.example/file","https://user@nas.example:5006/file"):
            t=transfer.DirectHTTPS(self.remote,"user","pass")
            t.opener=Opener(target)
            with self.assertRaises(InspectionError), t.stream(self.remote.url):
                pass
            self.assertEqual(len(t.opener.requests),1)
        t=transfer.DirectHTTPS(self.remote,"user","pass")
        t.opener=Opener("/new/file")
        with t.stream(self.remote.url) as response:
            self.assertEqual(response.read(),b"ok")
        self.assertEqual(len(t.opener.requests),2)
        for request in t.opener.requests:
            self.assertEqual(request.get_header("Authorization"),"Basic dXNlcjpwYXNz")
        # No proxy inherited by the explicitly Direct route.
        t=transfer.DirectHTTPS(self.remote)
        self.assertFalse(any(isinstance(h,transfer.ProxyHandler) and h.proxies for h in t.opener.handlers))

    def test_invalid_expected_rejected_before_connection(self):
        t=Fixture(b"a")
        with self.assertRaisesRegex(InspectionError,"hexadecimal"):
            transfer.copy_file("",self.dest,"bad",remote=self.remote,transport=t)
        self.assertEqual(t.calls,[])
        self.assert_clean()


if __name__=="__main__":
    unittest.main()
