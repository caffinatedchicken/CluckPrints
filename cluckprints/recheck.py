# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline verification of a previously completed GitHub Fetch receipt.

No file, receipt, Watchlist or Vault is modified. A receipt is local evidence,
not a signature. A connected Vault or recorded Watch snapshot supplies extra
first-seen evidence without blessing new bytes.
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat

from .core import InspectionError, check_cancel, fingerprint
from .fetch import (MAX_ASSET, MAX_CHECKSUM, MAX_SELECTED, MAX_TOTAL, MANIFESTS, SUFFIXES,
                    _path_is_plain_dir, safe_component, parse_repo)
from .vault import Record

REPORT = "CluckPrints-report.json"
MAX_RECEIPT = 2 * 1024 * 1024
MAX_ROWS = MAX_SELECTED + 100


class RecheckError(InspectionError):
    pass


@dataclass(frozen=True)
class SavedFile:
    name: str
    size: int
    sha256: str
    sha512: str
    role: str
    asset_id: int
    created: str | None
    updated: str | None


@dataclass(frozen=True)
class Result:
    name: str
    status: str
    detail: str
    matched: bool


@dataclass(frozen=True)
class Audit:
    repository: str
    tag: str
    results: tuple[Result, ...]
    watch_checked: bool

    @property
    def matched(self):
        return sum(row.matched for row in self.results)


def _identity(s):
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns


def _plain_file(path):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or getattr(s,"st_file_attributes",0)&0x400:
        raise RecheckError("Not a plain regular file (link, device or reparse point).")
    return s


def _pairs(items):
    result={}
    for k,v in items:
        if k in result:
            raise RecheckError("Duplicate field in saved report.")
        result[k]=v
    return result


def _is_digest(value,length):
    return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{"+str(length)+r"}",value) is not None


def _report(folder,cancel):
    check_cancel(cancel)
    if not _path_is_plain_dir(folder) or not _path_is_plain_dir(folder.parent):
        raise RecheckError("Choose a plain saved release folder, not a link or reparse point.")
    if os.path.lexists(folder/".cluckprints-incomplete"):
        raise RecheckError("Incomplete transfer marker found. No verification result.")
    path=folder/REPORT
    try:
        before=_plain_file(path)
        if not 0<before.st_size<=MAX_RECEIPT:
            raise RecheckError("Saved report exceeds the size limit or is empty.")
        # Refuse substituted links on platforms supporting O_NOFOLLOW.
        fd=os.open(path,os.O_RDONLY|getattr(os,"O_BINARY",0)|
                   getattr(os,"O_NONBLOCK",0)|getattr(os,"O_NOFOLLOW",0))
        with os.fdopen(fd,"rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise RecheckError("Saved report is not a regular file.")
            raw=f.read(MAX_RECEIPT+1)
        if len(raw)!=before.st_size or _identity(_plain_file(path))!=_identity(before):
            raise RecheckError("Saved report changed while reading.")
    except FileNotFoundError:
        raise RecheckError("No saved CluckPrints report in this folder. No baseline.") from None
    except OSError:
        raise RecheckError("Could not read the saved report.") from None
    check_cancel(cancel)
    try:
        doc=json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs)
    except (ValueError,UnicodeError,RecursionError):
        raise RecheckError("Invalid or unsupported saved report.") from None
    if (not isinstance(doc,dict) or type(doc.get("format")) is not int or doc["format"]!=1
        or doc.get("status")!="integrity checks passed"):
        raise RecheckError("Not a completed CluckPrints Fetch report.")
    repo=doc.get("repository")
    if not isinstance(repo,str) or len(repo)>141:
        raise RecheckError("This recheck supports saved GitHub Fetch folders only.")
    parsed=parse_repo("https://github.com/"+repo)
    if parsed.tag or repo!=parsed.owner+"/"+parsed.name:
        raise RecheckError("Invalid repository in saved report.")
    tag=safe_component(doc.get("tag"),128)
    rid=doc.get("release_id")
    if type(rid) is not int or not 1<=rid<2**63:
        raise RecheckError("Invalid release ID in saved report.")
    rows=doc.get("files")
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_ROWS:
        raise RecheckError("Invalid saved file list or file-count limit exceeded.")
    saved=[]
    names=set()
    ids=set()
    for row in rows:
        check_cancel(cancel)
        if not isinstance(row,dict):
            raise RecheckError("Invalid saved file entry.")
        name=safe_component(row.get("name"))
        aid,size,role=row.get("asset_id"),row.get("bytes"),row.get("role")
        if (role not in ("payload","checksum reference") or type(aid) is not int
            or not 1<=aid<2**63 or aid in ids or name.lower() in names
            or (role=="checksum reference") != (name.lower() in MANIFESTS or name.lower().endswith(SUFFIXES))
            or type(size) is not int or not 0<=size<=(MAX_CHECKSUM if role=="checksum reference" else MAX_ASSET)
            or not _is_digest(row.get("sha256"),64) or not _is_digest(row.get("sha512"),128)
            or row.get("destination_identical") is not True):
            raise RecheckError("Invalid or colliding saved file entry.")
        if role=="payload":
            refs=row.get("reference_checks")
            if (row.get("publisher_reference_matched") is not True or not isinstance(refs,dict)
                or not refs or any(a not in ("sha256","sha512") or not isinstance(v,dict)
                                   or v.get("expected")!=row[a] for a,v in refs.items())):
                raise RecheckError("Saved payload lacks matching published checksum evidence.")
        created,updated=row.get("asset_created_at"),row.get("asset_updated_at")
        if any(v is not None and (not isinstance(v,str) or len(v)>40) for v in (created,updated)):
            raise RecheckError("Invalid saved file timestamp.")
        names.add(name.lower())
        ids.add(aid)
        saved.append(SavedFile(name,size,row["sha256"],row["sha512"],role,aid,created,updated))
    payloads=sum(r.role=="payload" for r in saved)
    if not 1<=payloads<=MAX_SELECTED or len(saved)-payloads>100 or sum(r.size for r in saved)>MAX_TOTAL:
        raise RecheckError("Saved report exceeds the Fetch limits.")
    return parsed,tag,doc,saved


def _watch_compare(doc,saved,body):
    """Match the original observed metadata, including API hashes when present."""
    try:
        old=json.loads(body)
        if (old["id"]!=doc["release_id"] or old["tag"]!=doc["tag"] or
            old["published"]!=doc.get("published_at") or old["prerelease"]!=doc.get("prerelease")):
            raise ValueError()
        assets={a[0]:a for a in old["assets"]}
        for r in saved:
            aid,name,size,digest,created,updated=assets[r.asset_id]
            if ((name,size,created,updated)!=(r.name,r.size,r.created,r.updated)
                or (digest is not None and digest!=r.sha256)):
                raise ValueError()
        return {r.asset_id for r in saved if assets[r.asset_id][3] is not None}
    except (KeyError,ValueError,TypeError,IndexError,RecursionError):
        raise RecheckError("Saved report conflicts with first-seen Watch metadata. Nothing approved.") from None


def verify_saved(folder,cancel=None,progress=None,vault=None,expected=None,watch=None):
    """Verify all report-listed files, not unrelated contents of the folder.

    expected: (canonical repo key, exact tag) for the Watch shortcut.
    watch: explicitly opened Watchlist; read its old snapshot without networking.
    """
    folder=Path(folder)
    repo,tag,doc,saved=_report(folder,cancel)
    key=(repo.owner+"/"+repo.name).lower()
    if expected is not None and (key,tag)!=expected:
        raise RecheckError("Saved report does not match the selected repository/version.")
    watch_hashes=set()
    if watch is not None:
        watch_hashes=_watch_compare(doc,saved,watch.recorded_snapshot(repo,tag))
    results=[]
    for i,r in enumerate(saved):
        check_cancel(cancel)
        if progress:
            progress(i,len(saved),r.name)
        history="Watch SHA-256" if r.asset_id in watch_hashes else ""
        if vault is not None and r.role=="payload":
            record=Record("github",key,tag,r.name.lower(),r.size,r.sha256,r.sha512,"published checksum matched")
            comparison=vault.compare(record)
            if comparison=="changed":
                results.append(Result(r.name,"History mismatch","Saved fingerprint differs from the original Vault record.",False))
                continue
            if comparison=="match":
                history="Vault" + (" + "+history if history else "")
        path=folder/r.name
        try:
            before=_plain_file(path)
            if before.st_size!=r.size:
                results.append(Result(r.name,"Size mismatch","File length differs from the saved report.",False))
                continue
            fp=fingerprint(path,cancel)
            if _identity(_plain_file(path))!=_identity(before):
                raise RecheckError("File changed during recheck.")
            if (fp.size,fp.sha256,fp.sha512)!=(r.size,r.sha256,r.sha512):
                results.append(Result(r.name,"Hash mismatch","SHA-256/SHA-512 or size differs from the saved report.",False))
                continue
            detail=("Saved report + "+history if history else "Saved report only; no independent byte history checked.")
            results.append(Result(r.name,"Match",detail,True))
        except FileNotFoundError:
            results.append(Result(r.name,"Missing","File listed in the saved report was not found.",False))
        except (OSError,InspectionError):
            results.append(Result(r.name,"Unreadable / changed","File could not be read as a stable plain file.",False))
    check_cancel(cancel)
    if progress:
        progress(len(saved),len(saved),"")
    return Audit(repo.owner+"/"+repo.name,tag,tuple(results),watch is not None)
