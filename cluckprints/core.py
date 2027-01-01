# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only local inspection. Archive data is never extracted or executed."""
from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import struct
import unicodedata
import zipfile

_WINDOWS = os.name == "nt"
BLOCK = 1024 * 1024
MAX_CENTRAL = 8 * 1024 * 1024
MAX_MEMBERS = 10_000
MAX_NAME_DISPLAY = 320
EXECUTABLE = frozenset({
    ".exe", ".dll", ".com", ".scr", ".msi", ".msp", ".bat", ".cmd",
    ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
    ".hta", ".lnk", ".cpl", ".reg", ".sys", ".jar", ".py", ".sh",
})


class Cancelled(Exception):
    pass


class InspectionError(Exception):
    pass


@dataclass(frozen=True)
class ArchiveEntry:
    name: str
    size: int
    compressed: int
    flags: tuple[str, ...]


@dataclass(frozen=True)
class Archive:
    entries: tuple[ArchiveEntry, ...]
    expanded_bytes: int
    flagged: int


@dataclass(frozen=True)
class Fingerprint:
    size: int
    sha256: str
    sha512: str
    archive: Archive | None
    archive_error: str | None


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("Cancelled; no complete fingerprint was produced.")


def safe_display(value: str, limit: int = MAX_NAME_DISPLAY) -> str:
    """Escape controls, direction overrides, surrogates and invisible formatting."""
    result = []
    for c in value[:limit]:
        if unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            result.append(f"\\u{ord(c):04x}")
        else:
            result.append(c)
    if len(value) > limit:
        result.append("…")
    return "".join(result)


def compare_hash(result: Fingerprint, expected: str) -> tuple[str, str]:
    """Accept only a complete raw hex digest, with surrounding whitespace allowed."""
    value = expected.strip()
    if not value:
        return "missing", "No reference checksum supplied."
    if len(value) not in (64, 128) or re.fullmatch(r"[0-9a-fA-F]+", value) is None:
        return "invalid", "Paste exactly 64 (SHA-256) or 128 (SHA-512) hexadecimal digits."
    algo, actual = ("SHA-256", result.sha256) if len(value) == 64 else ("SHA-512", result.sha512)
    if actual == value.lower():
        return "match", f"{algo} matches the supplied reference. This does not prove safety."
    return "mismatch", f"{algo} does NOT match the supplied reference."


def _identity(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _open_readonly(path):
    # O_NONBLOCK avoids hanging on a POSIX FIFO substituted before open.
    return os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))


def _path_stat(path):
    """Snapshot the file currently at a path, using comparable metadata.

    Windows CPython can expose creation time in path.stat().st_ctime_ns
    but NTFS change time in os.fstat().st_ctime_ns. Never compare the two
    representations. Open a fresh read-only handle for each Windows path
    snapshot. Keep the handle-based identity, size, mtime AND ctime checks.
    """
    s = path.stat()
    if not stat.S_ISREG(s.st_mode):
        raise InspectionError("Choose a regular file, not a directory or device.")
    if not _WINDOWS:
        return s
    fd = _open_readonly(path)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode):
            raise InspectionError("Choose a regular file, not a directory or device.")
        return s
    finally:
        os.close(fd)


def _preflight(f, size, cancel):
    """Bound ZIP central-directory resources BEFORE zipfile constructs its index.

    This preview supports single-disk regular ZIPs. ZIP64 and unfamiliar layouts
    are explicitly not inspected; hashing remains independent.
    """
    if size < 22:
        raise InspectionError("No complete ZIP end record.")
    f.seek(max(0, size - 65557))
    tail = f.read(min(size, 65557))
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or i + 22 > len(tail):
        raise InspectionError("No complete ZIP end record.")
    sig, disk, cd_disk, disk_count, count, length, offset, comment = struct.unpack_from("<4s4H2LH", tail, i)
    if i + 22 + comment != len(tail):
        raise InspectionError("Unsupported ZIP end-record layout.")
    if disk or cd_disk or disk_count != count:
        raise InspectionError("Multi-disk ZIP preview is not supported.")
    end = size - len(tail) + i
    locator = False
    if end >= 20:
        f.seek(end - 20)
        locator = f.read(4) == b"PK\x06\x07"
    if count == 0xFFFF or length == 0xFFFFFFFF or offset == 0xFFFFFFFF or locator:
        raise InspectionError("ZIP64 preview is not supported in this version.")
    if length > MAX_CENTRAL or count > MAX_MEMBERS:
        raise InspectionError("ZIP directory exceeds the 8 MiB / 10,000-member preview limit.")
    if offset + length != end:
        raise InspectionError("Unsupported or damaged ZIP directory offsets.")
    f.seek(offset)
    data = f.read(length)
    if len(data) != length:
        raise InspectionError("Incomplete ZIP directory.")
    pos = 0
    # Count the actual records, not just the untrusted claimed entry count.
    for _ in range(count):
        check_cancel(cancel)
        if pos + 46 > length or data[pos:pos+4] != b"PK\x01\x02":
            raise InspectionError("Invalid ZIP directory record.")
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", data, pos + 28)
        start = pos + 46
        pos = start + name_len + extra_len + comment_len
        if not name_len or pos > length or b"\x00" in data[start:start+name_len]:
            raise InspectionError("Invalid ZIP directory name or length.")
    if pos != length:
        raise InspectionError("ZIP member count does not match the directory.")
    return count, data


def _flags(info, seen):
    name = info.orig_filename.replace("\\", "/")
    parts = name.split("/")
    flags = []
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in parts or any(":" in p for p in parts):
        flags.append("unsafe path")
    canonical = "/".join(p.rstrip(" .").casefold() for p in parts if p and p != ".")
    if canonical in seen:
        flags.append("duplicate Windows path")
    seen.add(canonical)
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in name):
        flags.append("control/invisible character")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        flags.append("symbolic link")
    if Path(name.rstrip("/")).suffix.lower() in EXECUTABLE:
        flags.append("executable/script suffix")
    if info.flag_bits & 1:
        flags.append("encrypted")
    if info.file_size >= 10 * BLOCK and info.file_size > 1000 * max(1, info.compress_size):
        flags.append("large declared compression ratio")
    return tuple(flags)


def inspect_zip(f, size: int, cancel=None) -> Archive:
    count, data = _preflight(f, size, cancel)
    # Parse a bounded in-memory snapshot of the directory, not the underlying
    # file a second time. Local member offsets are immaterial: we never open
    # members. A concurrent rewrite cannot enlarge zipfile's own allocation.
    end = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, count, count, len(data), 0, 0)
    try:
        # Metadata only: do not call .open(), .read(), .extract() or .testzip().
        with zipfile.ZipFile(io.BytesIO(data + end), mode="r") as z:
            infos = z.infolist()
            if len(infos) != count:
                raise InspectionError("ZIP directory count changed or is inconsistent.")
            entries = []
            seen = set()
            total = flagged = 0
            for info in infos:
                check_cancel(cancel)
                flags = _flags(info, seen)
                total += info.file_size
                flagged += bool(flags)
                entries.append(ArchiveEntry(safe_display(info.orig_filename), info.file_size,
                                            info.compress_size, flags))
            return Archive(tuple(entries), total, flagged)
    except (zipfile.BadZipFile, UnicodeError, NotImplementedError, ValueError, OSError, struct.error):
        raise InspectionError("Damaged or unsupported ZIP metadata.") from None


def fingerprint(path, cancel=None, progress=None) -> Fingerprint:
    """Read one explicitly selected regular file; publish results only on completion."""
    p = Path(path)
    check_cancel(cancel)
    before_path = _path_stat(p)
    fd = _open_readonly(p)
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or _identity(before) != _identity(before_path):
            raise InspectionError("File changed before reading. Try again.")
        size = before.st_size
        sha256, sha512 = hashlib.sha256(), hashlib.sha512()
        done = 0
        if progress:
            progress(0, size)
        while True:
            check_cancel(cancel)
            data = f.read(BLOCK)
            if not data:
                break
            done += len(data)
            if done > size:
                raise InspectionError("File grew during reading. Try again.")
            sha256.update(data)
            sha512.update(data)
            if progress:
                progress(done, size)
        check_cancel(cancel)
        archive = None
        archive_error = None
        if p.suffix.lower() == ".zip":
            try:
                archive = inspect_zip(f, size, cancel)
            except InspectionError as e:
                archive_error = str(e)
        check_cancel(cancel)
        if done != size or _identity(os.fstat(f.fileno())) != _identity(before) or _identity(_path_stat(p)) != _identity(before):
            raise InspectionError("File changed while being read. Try again.")
        return Fingerprint(size, sha256.hexdigest(), sha512.hexdigest(), archive, archive_error)
