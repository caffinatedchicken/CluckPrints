# SPDX-License-Identifier: GPL-3.0-or-later
"""One explicitly selected local/NAS or HTTPS/WebDAV file, staged and rechecked."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import stat
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, Request

from . import __version__
from .core import BLOCK, Fingerprint, InspectionError, check_cancel, fingerprint, _open_readonly
from .fetch import (MAX_ASSET, TIMEOUT, _NoRedirect, _copy_verified,
                    _path_is_plain_dir, safe_component)
from .vault import local_record, Record

MAX_URL = 8192
MAX_SECONDS = 3600


class TransferError(InspectionError):
    pass


@dataclass(frozen=True)
class Remote:
    url: str
    origin: str
    path: str
    name: str
    has_query: bool


@dataclass(frozen=True)
class Result:
    folder: Path
    name: str
    size: int
    sha256: str
    sha512: str
    evidence: str


def _url(value):
    if (not isinstance(value,str) or not 1<=len(value)<=MAX_URL or
        any(not 33<=ord(c)<=126 or c=="\\" for c in value) or
        re.search(r"%(?![0-9A-Fa-f]{2})",value)):
        raise TransferError("Enter a valid percent-encoded HTTPS file URL.")
    try:
        u=urlsplit(value)
        host=u.hostname
        port=u.port or 443
        valid=u.scheme=="https" and host and not u.username and not u.password and not u.fragment and 1<=port<=65535
        if not valid or "%" in host:
            raise ValueError()
        if ":" in host:
            ipaddress.IPv6Address(host)
            display="["+host+"]"
        else:
            if not re.fullmatch(r"[a-z0-9.-]{1,253}",host):
                raise ValueError()
            display=host
        if u.netloc.lower() not in (display,display+":"+str(port)):
            raise ValueError()
    except (ValueError,TypeError):
        raise TransferError("Only HTTPS URLs without embedded credentials or fragments are allowed.") from None
    origin="https://"+display+(":"+str(port) if port!=443 else "")
    return u,origin


def parse_remote(value):
    u,origin=_url(value.strip())
    try:
        name=safe_component(unquote(u.path.rsplit("/",1)[-1],errors="strict"),140)
    except UnicodeError:
        raise TransferError("Unsupported URL filename.") from None
    return Remote(value.strip(),origin,u.path,name,bool(u.query))


def basic_header(username,password):
    if not username and not password:
        return None
    if (not username or ":" in username or len(username)>1024 or len(password)>4096 or
        any(ord(c)<32 or ord(c)==127 for c in username+password)):
        raise TransferError("Invalid Basic authentication credentials.")
    try:
        return "Basic "+base64.b64encode((username+":"+password).encode("utf-8")).decode("ascii")
    except UnicodeError:
        raise TransferError("Invalid Basic authentication credentials.") from None


class DirectHTTPS:
    """Explicit GET only; same-origin redirects; normal TLS verification.

    No system/environment proxy use for this new direct route. No credentials
    stored or supplied to a different origin; no retry over HTTP.
    """
    def __init__(self,remote,username="",password=""):
        self.origin=remote.origin
        self.authorization=basic_header(username,password)
        self.opener=build_opener(ProxyHandler({}),_NoRedirect(),
                                 HTTPSHandler(context=ssl.create_default_context()))

    @contextmanager
    def stream(self,url,cancel=None):
        for hop in range(5):
            check_cancel(cancel)
            _,origin=_url(url)
            if origin!=self.origin:
                raise TransferError("Redirect to another HTTPS origin refused.")
            h={"User-Agent":"CluckPrints/"+__version__,"Accept-Encoding":"identity"}
            if self.authorization:
                h["Authorization"]=self.authorization
            try:
                response=self.opener.open(Request(url,headers=h,method="GET"),timeout=TIMEOUT)
            except HTTPError as e:
                code=e.code
                location=e.headers.get("Location")
                e.close()
                if code in (301,302,303,307,308) and location and hop<4:
                    url=urljoin(url,location)
                    continue
                if code in (401,403):
                    raise TransferError("HTTPS access denied. Check credentials and permissions.") from None
                raise TransferError(f"HTTPS request failed (HTTP {code}).") from None
            except (URLError,OSError,ValueError):
                raise TransferError("HTTPS request failed. Check connection and certificate.") from None
            with response:
                if response.status!=200 or response.headers.get("Content-Encoding","identity").lower()!="identity":
                    raise TransferError("Unexpected or encoded HTTPS response.")
                yield response
                return
        raise TransferError("Too many HTTPS redirects.")


def _expected(value):
    v=value.strip().lower()
    if not v:
        return None
    if len(v) not in (64,128) or not re.fullmatch(r"[0-9a-f]+",v):
        raise TransferError("Paste exactly 64 or 128 hexadecimal checksum digits.")
    return ("sha256" if len(v)==64 else "sha512",v)


def _check_expected(fp,expected):
    if expected and getattr(fp,expected[0])!=expected[1]:
        raise TransferError("File does not match the supplied checksum. Nothing copied.")


def _same(a,b):
    return (a.size,a.sha256,a.sha512)==(b.size,b.sha256,b.sha512)


def _read_remote(remote,transport,output,cancel,progress,phase):
    deadline=time.monotonic()+MAX_SECONDS
    sha256,sha512=hashlib.sha256(),hashlib.sha512()
    done=0
    with transport.stream(remote.url,cancel) as response:
        header=response.headers.get("Content-Length")
        if header is not None:
            if not re.fullmatch(r"[0-9]{1,20}",header) or int(header)>MAX_ASSET:
                raise TransferError("Invalid or oversized HTTPS Content-Length.")
            size=int(header)
        else:
            size=None
        while True:
            check_cancel(cancel)
            if time.monotonic()>deadline:
                raise TransferError("HTTPS transfer exceeded the one-hour per-read limit.")
            try:
                data=getattr(response,"read1",response.read)(BLOCK)
            except (OSError,ValueError):
                raise TransferError("HTTPS transfer interrupted.") from None
            if not data:
                break
            done+=len(data)
            if done>MAX_ASSET or (size is not None and done>size):
                raise TransferError("HTTPS response exceeded its declared size or transfer limit.")
            if output is not None:
                output.write(data)
            sha256.update(data)
            sha512.update(data)
            if progress:
                progress(phase,remote.name,done,size if size is not None else 0)
        if size is not None and done!=size:
            raise TransferError("HTTPS response ended before its declared size.")
    check_cancel(cancel)
    return Fingerprint(done,sha256.hexdigest(),sha512.hexdigest(),None,None)


def _source_fingerprint(path,name,cancel,progress,phase):
    def tick(done,total):
        if total>MAX_ASSET:
            raise TransferError("Source exceeds the 2 GiB transfer limit.")
        if progress:
            progress(phase,name,done,total)
    return fingerprint(path,cancel,tick)


def _stage_local(source,stage,original,cancel,progress):
    # Source is user-controlled, unlike our staging folder. Nonblocking open
    # and descriptor checks before reading protect against special-file swaps.
    fd=_open_readonly(source)
    with os.fdopen(fd,"rb") as f, stage.open("xb") as output:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_size!=original.size:
            raise TransferError("Local source changed before copying.")
        done=0
        while True:
            check_cancel(cancel)
            data=f.read(BLOCK)
            if not data:
                break
            done+=len(data)
            if done>original.size:
                raise TransferError("Local source grew while copying.")
            output.write(data)
            if progress:
                progress("Staging local source",stage.name,done,original.size)
    staged=fingerprint(stage,cancel)
    if not _same(staged,original):
        raise TransferError("Staged copy does not match local source.")


def _fresh_folder(root,name):
    root=Path(root)
    if not _path_is_plain_dir(root):
        raise TransferError("Choose an existing plain destination directory.")
    final=root/safe_component(name+".verified",160)
    if os.path.lexists(final):
        raise TransferError("Destination already exists. Nothing overwritten.")
    return final


def copy_file(source,destination,expected="",*,remote=None,transport=None,
              cancel=None,progress=None,vault=None):
    """No publication until source/staging checks succeed.

    A remote with no independently supplied hash is read twice; the two
    responses agreeing is source consistency, never publisher authentication.
    Then the destination is copied and reread against the verified staging.
    """
    check_cancel(cancel)
    expected=_expected(expected)
    if remote is not None:
        # Keep the trust boundary here as well: the caller selects exact URL.
        remote=parse_remote(remote.url)
        name=remote.name
        if transport is None:
            raise TransferError("Select an HTTPS connection explicitly.")
        if remote.has_query and vault is not None:
            raise TransferError("URLs containing query strings cannot be retained in Vault.")
    else:
        source=Path(source)
        name=safe_component(source.name,140)
        s=source.stat()
        if not stat.S_ISREG(s.st_mode) or s.st_size>MAX_ASSET:
            raise TransferError("Choose a regular file no larger than 2 GiB.")
    final=_fresh_folder(destination,name)
    with tempfile.TemporaryDirectory(prefix="CluckPrints-") as directory, ExitStack() as stack:
        stage=Path(directory)/name
        if remote:
            with stage.open("xb") as output:
                streamed=_read_remote(remote,transport,output,cancel,progress,"Reading HTTPS source")
            if progress:
                progress("Checking staging",name,0,streamed.size)
            fp=fingerprint(stage,cancel)
            if not _same(streamed,fp):
                raise TransferError("Staged bytes differ from the HTTPS data received.")
            _check_expected(fp,expected)
            if not expected:
                again=_read_remote(remote,transport,None,cancel,progress,"Re-reading HTTPS source")
                if not _same(fp,again):
                    raise TransferError("HTTPS source changed between reads. Nothing copied.")
            evidence="supplied checksum matched" if expected else "two HTTPS responses identical"
            # Report only the explicit origin; name is a separate field. No
            # credentials, redirect targets, raw URL path or query in report.
            origin=remote.origin
            record=Record("https",origin+remote.path,"",name,fp.size,fp.sha256,fp.sha512,evidence) if vault else None
        else:
            fp=_source_fingerprint(source,name,cancel,progress,"Reading source")
            if fp.size>MAX_ASSET:
                raise TransferError("Source exceeds the 2 GiB transfer limit.")
            _check_expected(fp,expected)
            _stage_local(source,stage,fp,cancel,progress)
            # Confirm the original still matches after staging.
            again=_source_fingerprint(source,name,cancel,progress,"Re-reading source")
            if not _same(fp,again):
                raise TransferError("Local source changed between reads. Nothing copied.")
            evidence="local source re-read matched"+(" + supplied checksum" if expected else "")
            origin="local / NAS"
            record=local_record(source,fp) if vault else None

        check_cancel(cancel)
        remember=stack.enter_context(vault.guard([record])) if vault is not None else None
        # The final directory is exclusively created only after verification.
        check_cancel(cancel)
        try:
            final.mkdir()
        except FileExistsError:
            raise TransferError("Destination already exists. Nothing overwritten.") from None
        created=[]
        marker=final/".cluckprints-incomplete"
        finished=False
        try:
            with marker.open("x",encoding="utf-8") as f:
                created.append(marker)
                f.write("Transfer has not completed. Do not treat this folder as verified.\n")
            _copy_verified(stage,final/name,fp,cancel,progress,created)
            check_cancel(cancel)
            report={"format":1,"tool_version":__version__,"status":"integrity checks passed",
                    "source_kind":"https" if remote else "local","source_origin":origin,
                    "verified_at":datetime.now(timezone.utc).isoformat(),
                    "source_evidence":evidence,"supplied_checksum_matched":bool(expected),
                    "note":"Source consistency is not publisher authentication or a malware verdict.",
                    "files":[{"name":name,"bytes":fp.size,"sha256":fp.sha256,"sha512":fp.sha512,
                              "destination_identical":True}]}
            if expected:
                report["files"][0]["reference_checks"]={expected[0]:{"expected":expected[1],"sources":["user supplied"]}}
            report_path=final/"CluckPrints-report.json"
            with report_path.open("x",encoding="utf-8") as f:
                created.append(report_path)
                json.dump(report,f,indent=2,ensure_ascii=True)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            check_cancel(cancel)
            if remember:
                remember()
            marker.unlink()
            finished=True
            return Result(final,name,fp.size,fp.sha256,fp.sha512,evidence)
        finally:
            if not finished:
                for path in reversed(created):
                    if path!=marker:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
                try:
                    if not any(p!=marker for p in final.iterdir()):
                        marker.unlink(missing_ok=True)
                        final.rmdir()
                except OSError:
                    pass
