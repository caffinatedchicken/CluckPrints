# SPDX-License-Identifier: GPL-3.0-or-later
"""An explicitly opened, local, unencrypted fingerprint history.

A baseline is the first recorded fingerprint, not a publisher trust claim.
No update or deletion of a baseline is performed by this module.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3

from .core import InspectionError

APP_ID = 0x43505254  # CPRT
MAX_RECORDS = 100_000
MAX_LIST = 500


class VaultError(InspectionError):
    pass


@dataclass(frozen=True)
class Record:
    kind: str
    source: str
    version: str
    name: str
    size: int
    sha256: str
    sha512: str
    evidence: str
    published: str = ""

    @property
    def key(self):
        return self.kind, self.source, self.version, self.name

    @property
    def bytes_key(self):
        return self.size, self.sha256, self.sha512


def local_record(path, fp):
    # A new location is a different baseline. Case normalization follows OS.
    path = Path(os.path.abspath(os.fspath(path)))
    return Record("local", os.path.normcase(str(path)), "", os.path.normcase(path.name),
                  fp.size, fp.sha256, fp.sha512, "local observation")


def release_record(release, asset, fp):
    return Record("github", (release.repo.owner+"/"+release.repo.name).lower(),
                  release.tag, asset.name.lower(), fp.size, fp.sha256, fp.sha512,
                  "published checksum matched", release.published)


def _validate(r):
    if (r.kind not in ("local", "github", "https") or
        any(not isinstance(s,str) or len(s)>32768 or "\x00" in s
            for s in (*r.key, r.evidence, r.published)) or
        type(r.size) is not int or not 0<=r.size<2**63 or
        not re.fullmatch(r"[a-f0-9]{64}", r.sha256) or
        not re.fullmatch(r"[a-f0-9]{128}", r.sha512)):
        raise VaultError("Unsupported Vault record.")


class Vault:
    def __init__(self, path):
        self.path = Path(os.path.abspath(os.fspath(path)))
        with self._connect():
            pass

    @staticmethod
    def _check_schema(db):
        if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise VaultError("Not a supported CluckPrints Vault. No data changed.")
        # Refuse unexpected schemas, triggers or views, even after reopening.
        objects = db.execute("SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 2").fetchall()
        if objects != [("table","prints")] or tuple(r[1] for r in db.execute("PRAGMA table_info(prints)")) != (
            "kind","source","version","name","size","sha256","sha512","evidence","published","first_seen"):
            raise VaultError("Unsupported Vault schema. No data changed.")

    @classmethod
    def create(cls, path):
        path = Path(path)
        # Exclusive creation; never initialize/overwrite a user-selected file.
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except OSError:
            raise VaultError("Could not create a new Vault. Choose a new filename.") from None
        db = None
        try:
            db = sqlite3.connect(path)
            db.executescript(f"""
                PRAGMA application_id={APP_ID};
                PRAGMA user_version=1;
                CREATE TABLE prints(
                    kind TEXT NOT NULL, source TEXT NOT NULL,
                    version TEXT NOT NULL, name TEXT NOT NULL,
                    size INTEGER NOT NULL, sha256 TEXT NOT NULL, sha512 TEXT NOT NULL,
                    evidence TEXT NOT NULL, published TEXT NOT NULL, first_seen TEXT NOT NULL,
                    PRIMARY KEY(kind,source,version,name)
                ) WITHOUT ROWID;
            """)
        except sqlite3.Error:
            raise VaultError("Could not initialize the new Vault.") from None
        finally:
            if db is not None:
                db.close()
        return cls(path)

    @contextmanager
    def _connect(self):
        db = None
        try:
            if not self.path.is_file() or self.path.is_symlink():
                raise VaultError("Vault file missing or unsupported.")
            db = sqlite3.connect(self.path.as_uri()+"?mode=rw", uri=True, timeout=.25)
            db.execute("PRAGMA trusted_schema=OFF")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 256*1024)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 64*1024)
            self._check_schema(db)
            yield db
        except sqlite3.Error:
            raise VaultError("Vault unavailable, busy or damaged. No baseline replaced.") from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _lookup(db, record):
        return db.execute(
            "SELECT size,sha256,sha512 FROM prints WHERE kind=? AND source=? AND version=? AND name=?",
            record.key).fetchone()

    def compare(self, record):
        _validate(record)
        with self._connect() as db:
            previous = self._lookup(db, record)
        return "new" if previous is None else "match" if previous==record.bytes_key else "changed"

    def listing(self):
        with self._connect() as db:
            count = db.execute("SELECT count(*) FROM prints").fetchone()[0]
            rows = db.execute("SELECT kind,source,version,name,size,sha256,evidence,first_seen FROM prints ORDER BY first_seen DESC,source,name LIMIT ?",(MAX_LIST,)).fetchall()
        return count, rows

    @contextmanager
    def guard(self, records):
        """Check all records under one write lock; caller commits after verification.

        A mismatch refuses the entire batch before any destination publication.
        Closing without commit (error/cancel) rolls back new records.
        """
        records = tuple(records)
        if not records or len(records)>25 or len({r.key for r in records})!=len(records):
            raise VaultError("Unsupported Vault record batch.")
        for r in records:
            _validate(r)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            new = []
            for r in records:
                previous = self._lookup(db,r)
                if previous is None:
                    new.append(r)
                elif previous!=r.bytes_key:
                    raise VaultError("Vault mismatch: a previously recorded file has different bytes. Nothing overwritten or approved.")
            count = db.execute("SELECT count(*) FROM prints").fetchone()[0]
            if count+len(new)>MAX_RECORDS:
                raise VaultError("Vault record limit reached. No baseline replaced.")
            def commit():
                now = datetime.now(timezone.utc).isoformat()
                db.executemany("INSERT INTO prints VALUES(?,?,?,?,?,?,?,?,?,?)",
                               [(*r.key,*r.bytes_key,r.evidence,r.published,now) for r in new])
                db.commit()
            yield commit

    def remember(self, record):
        with self.guard([record]) as commit:
            commit()
