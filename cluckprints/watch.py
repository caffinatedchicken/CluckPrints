# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit local repository subscriptions and first-seen release metadata.

No credentials or installation. Explicit session-only polling uses this same
metadata path. A watch
snapshot is observed metadata, not a publisher signature or verified bytes.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

from .core import Cancelled, InspectionError, check_cancel
from .fetch import Repo, Release, parse_repo, find_release, _related

APP_ID=0x43505754 # CPWT
MAX_WATCH=20
MAX_OBSERVATIONS=100
DATE_WARNING_DAYS=30


class WatchError(InspectionError):
    pass


class MetadataBudget(InspectionError):
    pass


@dataclass(frozen=True)
class Entry:
    repo: Repo
    fetched: str
    latest: str
    destination: str

    @property
    def key(self):
        return (self.repo.owner+"/"+self.repo.name).lower()


@dataclass(frozen=True)
class Check:
    release: Release | None
    status: str
    detail: str
    allowed: bool


def key(repo):
    return (repo.owner+"/"+repo.name).lower()


def repo_url(repo):
    return "https://github.com/"+repo.owner+"/"+repo.name


def snapshot(release):
    # Canonical ordering: API pagination/order changes alone are not changes.
    return json.dumps({"id":release.id,"tag":release.tag,"published":release.published,
        "prerelease":release.prerelease,
        "assets":[[a.id,a.name,a.size,a.digest,a.created,a.updated]
                  for a in sorted(release.assets,key=lambda a:a.name.lower())]},
        sort_keys=True,separators=(",",":"),ensure_ascii=True)


def date_warnings(release):
    """Report large date gaps as observations only, never automatic rejection."""
    payloads=[a for a in release.assets if not a.reference]
    refs=[a for a in release.assets if a.reference]
    n=0
    for p in payloads:
        for r in refs:
            if not _related(r,p):
                continue
            try:
                # Compare the same type of timestamp; no mixing creation with update.
                a,b=(p.updated,r.updated) if p.updated and r.updated else (p.created,r.created)
                if a and b and abs((datetime.fromisoformat(a.replace("Z","+00:00"))-
                                   datetime.fromisoformat(b.replace("Z","+00:00"))).total_seconds()) >= DATE_WARNING_DAYS*86400:
                    n+=1
            except ValueError:
                pass
    return n


class Watchlist:
    def __init__(self,path):
        self.path=Path(os.path.abspath(os.fspath(path)))
        with self.connect():
            pass

    @classmethod
    def create(cls,path):
        path=Path(path)
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd)
        except OSError:
            raise WatchError("Choose a new Watchlist filename. No existing file overwritten.") from None
        db=None
        try:
            db=sqlite3.connect(path)
            db.executescript(f"""
                PRAGMA application_id={APP_ID};
                PRAGMA user_version=1;
                CREATE TABLE repositories(
                    repo_key TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
                    fetched TEXT NOT NULL DEFAULT '', latest TEXT NOT NULL DEFAULT '',
                    destination TEXT NOT NULL DEFAULT ''
                ) WITHOUT ROWID;
                CREATE TABLE observations(
                    repo_key TEXT NOT NULL, tag TEXT NOT NULL, body TEXT NOT NULL,
                    first_seen TEXT NOT NULL, PRIMARY KEY(repo_key,tag),
                    FOREIGN KEY(repo_key) REFERENCES repositories(repo_key) ON DELETE CASCADE
                ) WITHOUT ROWID;
            """)
        except sqlite3.Error:
            raise WatchError("Could not initialize the new Watchlist.") from None
        finally:
            if db is not None:
                db.close()
        return cls(path)

    @contextmanager
    def connect(self):
        db=None
        try:
            if not self.path.is_file() or self.path.is_symlink():
                raise WatchError("Watchlist file missing or unsupported.")
            db=sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=.25)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,512*1024)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH,64*1024)
            if db.execute("PRAGMA application_id").fetchone()[0]!=APP_ID or db.execute("PRAGMA user_version").fetchone()[0]!=1:
                raise WatchError("Not a supported CluckPrints Watchlist.")
            if db.execute("SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 3").fetchall()!=[("table","observations"),("table","repositories")]:
                raise WatchError("Unsupported Watchlist schema.")
            for table,columns in (("repositories",("repo_key","owner","name","fetched","latest","destination")),
                                  ("observations",("repo_key","tag","body","first_seen"))):
                if tuple(r[1] for r in db.execute("PRAGMA table_info("+table+")"))!=columns:
                    raise WatchError("Unsupported Watchlist schema.")
            yield db
        except sqlite3.Error:
            raise WatchError("Watchlist unavailable, busy or damaged.") from None
        finally:
            if db is not None:
                db.close()

    def entries(self):
        with self.connect() as db:
            rows=db.execute("SELECT owner,name,fetched,latest,destination FROM repositories ORDER BY repo_key LIMIT ?",(MAX_WATCH,)).fetchall()
        ans=[]
        for owner,name,fetched,latest,dest in rows:
            repo=parse_repo("https://github.com/"+owner+"/"+name)
            ans.append(Entry(repo,fetched,latest,dest))
        return ans

    def add(self,url):
        repo=parse_repo(url)
        if repo.tag:
            raise WatchError("Subscribe using a repository URL, not a particular release.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM repositories WHERE repo_key=?",(key(repo),)).fetchone():
                raise WatchError("Repository is already watched.")
            if db.execute("SELECT count(*) FROM repositories").fetchone()[0]>=MAX_WATCH:
                raise WatchError("Watchlist limit is 20 repositories.")
            db.execute("INSERT INTO repositories(repo_key,owner,name) VALUES(?,?,?)",(key(repo),repo.owner,repo.name))
            db.commit()

    def remove(self,repo):
        # Caller confirms removing both subscription and observations.
        with self.connect() as db:
            db.execute("DELETE FROM repositories WHERE repo_key=?",(key(repo),))
            db.commit()

    def observe(self,repo,latest,previous=None):
        """Compare all snapshots first, record only unseen tags on success."""
        k=key(repo)
        if key(latest.repo)!=k or (previous and key(previous.repo)!=k):
            raise WatchError("Release does not belong to watched repository.")
        releases=[latest]+([previous] if previous and previous.tag!=latest.tag else [])
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT fetched FROM repositories WHERE repo_key=?",(k,)).fetchone()
            if row is None:
                raise WatchError("Subscription was removed.")
            # A different previously fetched tag must be checked as well.
            if row[0] and row[0]!=latest.tag and (not previous or previous.tag!=row[0]):
                raise WatchError("Previously fetched release must be rechecked.")
            new=[]
            for r in releases:
                body=snapshot(r)
                old=db.execute("SELECT body FROM observations WHERE repo_key=? AND tag=?",(k,r.tag)).fetchone()
                if old and old[0]!=body:
                    # Do not let a compromised snapshot replace the baseline.
                    return Check(latest,"Release changed","Recorded release "+r.tag+" has different metadata; fetch blocked.",False)
                if not old:
                    new.append((k,r.tag,body,datetime.now(timezone.utc).isoformat()))
            n=db.execute("SELECT count(*) FROM observations WHERE repo_key=?",(k,)).fetchone()[0]
            if n+len(new)>MAX_OBSERVATIONS:
                raise WatchError("Release history limit reached; no observation replaced.")
            db.executemany("INSERT INTO observations VALUES(?,?,?,?)",new)
            db.execute("UPDATE repositories SET latest=? WHERE repo_key=?",(latest.tag,k))
            db.commit()
        state="Available" if not row[0] else "Previously fetched" if row[0]==latest.tag else "Different latest"
        warnings=date_warnings(latest)
        detail=("Date gap ≥30 days between payload and checksum ("+str(warnings)+" pair(s)). " if warnings else "")
        detail+="Metadata observed; bytes not yet verified by this check."
        return Check(latest,state,detail,True)

    def recorded_snapshot(self,repo,tag):
        """Read an existing first-seen snapshot; never create or replace it."""
        with self.connect() as db:
            row=db.execute("SELECT body FROM observations WHERE repo_key=? AND tag=?",
                           (key(repo),tag)).fetchone()
        if row is None:
            raise WatchError("No recorded Watch metadata for this version.")
        return row[0]

    def mark_fetched(self,release,destination):
        """Only called after the existing verified transfer has completed."""
        k=key(release.repo)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT body FROM observations WHERE repo_key=? AND tag=?",(k,release.tag)).fetchone()
            if not old or old[0]!=snapshot(release):
                raise WatchError("Watchlist baseline unavailable or changed; fetched status not updated.")
            if db.execute("UPDATE repositories SET fetched=?,destination=? WHERE repo_key=?",
                          (release.tag,str(destination),k)).rowcount!=1:
                raise WatchError("Subscription was removed; fetched status not updated.")
            db.commit()


def check(entry,watchlist,transport,cancel=None):
    """One explicitly authorized check of latest and last fetched (if distinct)."""
    check_cancel(cancel)
    latest=find_release(entry.repo,transport,cancel)
    previous=None
    if entry.fetched and entry.fetched!=latest.tag:
        try:
            previous=find_release(Repo(entry.repo.owner,entry.repo.name,entry.fetched),transport,cancel)
        except MetadataBudget:
            raise
        except InspectionError as err:
            if "rate-limited" in str(err):
                raise
            return Check(latest,"Prior release unavailable",
                         "Previously fetched release could not be rechecked. Fetch blocked until checked.",False)
    check_cancel(cancel)
    return watchlist.observe(entry.repo,latest,previous)


def confirm_snapshot(release,transport,cancel=None):
    """Refuse a change between Watch check and explicit Fetch."""
    current=find_release(Repo(release.repo.owner,release.repo.name,release.tag),transport,cancel)
    if snapshot(current)!=snapshot(release):
        raise WatchError("Release metadata changed after Watch check. Nothing downloaded; check again.")
