# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit public GitHub release fetch. No login, execution or file upload."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import ssl
import stat
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, unquote
from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler, Request

from . import __version__
from .core import BLOCK, Cancelled, InspectionError, check_cancel, fingerprint
from .vault import release_record

MAX_JSON = 2 * BLOCK
MAX_CHECKSUM = BLOCK
MAX_ASSET = 2 * 1024**3
MAX_TOTAL = 8 * 1024**3
MAX_SELECTED = 25
MAX_ASSETS = 500
TIMEOUT = 15
API_HOST = "api.github.com"
ASSET_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com",
                         "objects.githubusercontent.com", "github-releases.githubusercontent.com"})
MANIFESTS = frozenset({"sha256sums", "sha256sums.txt", "sha512sums", "sha512sums.txt",
                        "checksums.txt", "checksums.sha256", "checksums.sha512"})
SUFFIXES = (".sha256", ".sha256sum", ".sha512", ".sha512sum", ".sha")
RESERVED_REPORTS = frozenset({"cluckprints-report.json", ".cluckprints-incomplete"})
HEX = re.compile(r"[0-9a-fA-F]+\Z")
OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
WINDOWS_DEVICES = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\Z", re.I)


class FetchError(InspectionError):
    pass


@dataclass(frozen=True)
class Repo:
    owner: str
    name: str
    tag: str | None = None

    @property
    def api(self):
        return f"https://{API_HOST}/repos/{self.owner}/{self.name}"


@dataclass(frozen=True)
class Asset:
    id: int
    name: str
    size: int
    digest: str | None
    created: str | None = None
    updated: str | None = None

    @property
    def reference(self):
        return self.name.lower() in MANIFESTS or self.name.lower().endswith(SUFFIXES)


@dataclass(frozen=True)
class Release:
    repo: Repo
    id: int
    tag: str
    published: str
    assets: tuple[Asset, ...]
    prerelease: bool


@dataclass(frozen=True)
class Transfer:
    folder: Path
    files: int
    references: int


def safe_component(value, limit=180):
    # Portable single components only. Refuse rather than "sanitize" ambiguous
    # names, case collisions, device paths, ADS, separators and control chars.
    if not isinstance(value, str) or not 1 <= len(value) <= limit:
        raise FetchError("Release contains an unsupported file or version name.")
    if (value in (".", "..") or value[-1] in " ." or value[0] == " " or
        any(not 32 <= ord(c) < 127 or c in '<>:"/\\|?*' for c in value) or
        WINDOWS_DEVICES.fullmatch(value.split(".")[0].rstrip(" ")) or
        value.lower() in RESERVED_REPORTS):
        raise FetchError("Release contains an unsafe file or version name.")
    return value


def checked_url(value, hosts, allow_query=True):
    if not isinstance(value, str) or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise FetchError("Refused an invalid HTTPS URL.")
    try:
        u = urlsplit(value)
        valid = (u.scheme == "https" and u.hostname in hosts and u.port in (None,443)
                 and not u.username and not u.password and not u.fragment
                 and (allow_query or not u.query)
                 and u.netloc.lower() in {u.hostname, u.hostname + ":443"})
    except ValueError:
        valid = False
    if not valid:
        raise FetchError("Refused a URL outside the approved HTTPS destinations.")
    return u


def parse_repo(value):
    value = value.strip()
    if value.startswith("github.com/"):
        value = "https://" + value
    u = checked_url(value, {"github.com"}, allow_query=False)
    parts = u.path.rstrip("/").split("/")[1:]
    if len(parts) not in (2,5) or any(not p for p in parts):
        raise FetchError("Enter a GitHub repository URL or an exact /releases/tag/version URL.")
    owner, name = parts[:2]
    if not OWNER.fullmatch(owner) or not REPO.fullmatch(name):
        raise FetchError("Unsupported GitHub repository name.")
    safe_component(name,100)
    tag = None
    if len(parts) == 5:
        if parts[2:4] != ["releases","tag"]:
            raise FetchError("Only repository and exact release URLs are supported.")
        try:
            tag = safe_component(unquote(parts[4], errors="strict"),128)
        except UnicodeError:
            raise FetchError("Unsupported release tag.") from None
    return Repo(owner,name,tag)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubTransport:
    """One explicit, credential-free HTTPS transaction at a time."""
    def __init__(self):
        # Normal certificate verification; OS/environment proxy settings are
        # retained. Do not copy cookies, authorization headers or credentials.
        self.opener = build_opener(_NoRedirect(),
                                   HTTPSHandler(context=ssl.create_default_context()))

    @contextmanager
    def stream(self,url,kind,cancel=None):
        data = kind == "asset"
        allowed = ASSET_HOSTS if data else {API_HOST}
        if data and checked_url(url,allowed).hostname != "github.com":
            raise FetchError("Asset downloads must begin at github.com.")
        for hop in range(5):
            check_cancel(cancel)
            checked_url(url,allowed)
            h = {"User-Agent":"CluckPrints/"+__version__, "Accept-Encoding":"identity",
                 "Accept":"application/octet-stream" if data else "application/vnd.github+json"}
            if not data:
                h["X-GitHub-Api-Version"] = "2022-11-28"
            try:
                response = self.opener.open(Request(url,headers=h,method="GET"),timeout=TIMEOUT)
            except HTTPError as e:
                location = e.headers.get("Location")
                code = e.code
                e.close()
                if data and code in (301,302,303,307,308) and location and hop < 4:
                    url = urljoin(url,location)
                    checked_url(url,allowed)
                    continue
                if code == 404:
                    raise FetchError("Public release or asset not found. Use an exact release URL for prereleases.") from None
                if code in (403,429):
                    raise FetchError("GitHub refused or rate-limited the request. Try later.") from None
                raise FetchError(f"GitHub request failed (HTTP {code}).") from None
            except (URLError, OSError, ValueError):
                raise FetchError("HTTPS request failed. Check your connection or proxy settings.") from None
            with response:
                if response.status != 200:
                    raise FetchError("Unexpected HTTP response.")
                if response.headers.get("Content-Encoding","identity").lower() != "identity":
                    raise FetchError("Unsupported response encoding.")
                yield response
                return
        raise FetchError("Too many download redirects.")

    def metadata(self,url,cancel=None):
        with self.stream(url,"metadata",cancel) as r:
            data = bytearray()
            while True:
                check_cancel(cancel)
                try:
                    chunk = getattr(r,"read1",r.read)(64*1024)
                except (OSError,ValueError):
                    raise FetchError("GitHub response could not be read.") from None
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > MAX_JSON:
                    raise FetchError("GitHub metadata exceeds the preview limit.")
            try:
                return json.loads(data)
            except (UnicodeError,ValueError,RecursionError):
                raise FetchError("Invalid GitHub metadata.") from None


def _integer(value,low,high):
    if type(value) is not int or not low <= value <= high:
        raise FetchError("Invalid GitHub release metadata.")
    return value


def _asset(obj):
    if not isinstance(obj,dict):
        raise FetchError("Invalid GitHub asset metadata.")
    name = safe_component(obj.get("name"))
    aid = _integer(obj.get("id"),1,2**63-1)
    size = _integer(obj.get("size"),0,2**63-1)
    digest = obj.get("digest")
    if digest is not None and digest != "":
        if not isinstance(digest,str) or not digest.startswith("sha256:") or len(digest)!=71 or not HEX.fullmatch(digest[7:]):
            raise FetchError("GitHub supplied an unsupported asset digest.")
        digest = digest[7:].lower()
    else:
        digest = None
    if obj.get("state","uploaded") != "uploaded":
        raise FetchError("Release has assets that are not completely uploaded.")
    def timestamp(key):
        value=obj.get(key)
        if value is None:
            return None
        if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",value):
            raise FetchError("Invalid asset timestamp.")
        try:
            datetime.fromisoformat(value.replace("Z","+00:00"))
        except ValueError:
            raise FetchError("Invalid asset timestamp.") from None
        return value
    return Asset(aid,name,size,digest,timestamp("created_at"),timestamp("updated_at"))


def find_release(repo, transport, cancel=None):
    if repo.tag:
        endpoint = repo.api + "/releases/tags/" + quote(repo.tag,safe="")
    else:
        endpoint = repo.api + "/releases/latest"
    data = transport.metadata(endpoint,cancel)
    if not isinstance(data,dict) or data.get("draft") is not False:
        raise FetchError("No published release found.")
    tag = safe_component(data.get("tag_name"),128)
    if repo.tag and tag != repo.tag:
        raise FetchError("GitHub returned a different release tag.")
    prerelease = data.get("prerelease")
    if type(prerelease) is not bool or (not repo.tag and prerelease):
        raise FetchError("Unexpected release type.")
    rid = _integer(data.get("id"),1,2**63-1)
    published = data.get("published_at")
    if not isinstance(published,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",published):
        raise FetchError("Invalid release publication date.")
    assets = []
    names, ids = set(),set()
    for page in range(1,7):
        check_cancel(cancel)
        listing = transport.metadata(f"{repo.api}/releases/{rid}/assets?per_page=100&page={page}",cancel)
        if not isinstance(listing,list) or len(listing)>100:
            raise FetchError("Invalid GitHub asset listing.")
        for item in listing:
            a = _asset(item)
            if a.name.lower() in names or a.id in ids:
                raise FetchError("Release has duplicate or colliding asset names.")
            names.add(a.name.lower())
            ids.add(a.id)
            assets.append(a)
            if len(assets)>MAX_ASSETS:
                raise FetchError("Release exceeds the 500-asset listing limit.")
        if len(listing)<100:
            return Release(repo,rid,tag,published,tuple(assets),prerelease)
    raise FetchError("Release asset list exceeded its limit.")


def asset_url(release,asset):
    # Construct the public download URL from validated components. Never follow
    # arbitrary browser_download_url, links, or URLs in manifest contents.
    return ("https://github.com/"+release.repo.owner+"/"+release.repo.name+
            "/releases/download/"+quote(release.tag,safe="")+"/"+quote(asset.name,safe=""))


def manifest_digests(data, target, raw_allowed, expected_algo=None):
    try:
        value = data.decode("utf-8-sig")
    except UnicodeError:
        raise FetchError("Checksum file is not valid UTF-8.") from None
    result = {}
    seen = 0
    for line in value.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        seen += 1
        gnu = re.fullmatch(r"([0-9A-Fa-f]{64}|[0-9A-Fa-f]{128})[ \t]+\*?(.+)",line)
        bsd = re.fullmatch(r"SHA(256|512) \((.+)\) = ([0-9A-Fa-f]+)",line,re.I)
        if gnu:
            digest, name = gnu.groups()
        elif bsd:
            bits,name,digest = bsd.groups()
            if len(digest)!=int(bits)//4:
                raise FetchError("Invalid checksum algorithm length.")
        elif raw_allowed and len(line) in (64,128) and HEX.fullmatch(line):
            digest,name = line,target
        else:
            raise FetchError("Unsupported checksum file format.")
        algo = "sha256" if len(digest)==64 else "sha512"
        if expected_algo and expected_algo != algo:
            raise FetchError("Checksum length conflicts with its published algorithm.")
        if name == target:
            digest = digest.lower()
            if algo in result and result[algo]!=digest:
                raise FetchError("Conflicting checksums in publisher manifest.")
            result[algo] = digest
    if raw_allowed and (not seen or not result):
        raise FetchError("Sidecar does not contain a checksum for its asset.")
    return result


def _related(asset, payload):
    lower = asset.name.lower()
    return lower in MANIFESTS or (asset.name.startswith(payload.name) and asset.name[len(payload.name):].lower() in SUFFIXES)


def _download(release, asset, stage, transport, cancel, progress):
    if asset.size > MAX_ASSET or (asset.reference and asset.size>MAX_CHECKSUM):
        raise FetchError("Selected asset exceeds the download limit.")
    path = stage / asset.name
    done = 0
    with transport.stream(asset_url(release,asset),"asset",cancel) as r, path.open("xb") as f:
        length = r.headers.get("Content-Length")
        if length is not None and (not re.fullmatch(r"[0-9]{1,20}",length) or int(length)!=asset.size):
            raise FetchError("Download Content-Length does not match release metadata.")
        while True:
            check_cancel(cancel)
            try:
                chunk = getattr(r,"read1",r.read)(BLOCK)
            except (OSError,ValueError):
                raise FetchError("Download was interrupted.") from None
            if not chunk:
                break
            done += len(chunk)
            if done > asset.size:
                raise FetchError("Download exceeded the published asset size.")
            f.write(chunk)
            if progress:
                progress("Downloading",asset.name,done,asset.size)
    if done != asset.size:
        raise FetchError("Download ended before the published asset size.")
    fp = fingerprint(path,cancel)
    if fp.size != asset.size:
        raise FetchError("Staged file size changed.")
    if asset.digest and fp.sha256!=asset.digest:
        raise FetchError("Downloaded bytes disagree with the GitHub asset digest.")
    return fp


def _merge_reference(refs, more, source):
    for algo,digest in more.items():
        if algo in refs and refs[algo][0]!=digest:
            raise FetchError("Published checksum sources disagree; nothing copied.")
        if algo not in refs:
            refs[algo] = (digest,[])
        refs[algo][1].append(source)


def _path_is_plain_dir(path):
    try:
        s=path.lstat()
        return (stat.S_ISDIR(s.st_mode) and not stat.S_ISLNK(s.st_mode) and
                not (getattr(s,"st_file_attributes",0) & 0x400))
    except OSError:
        return False


def _copy_verified(src,dst,original,cancel,progress,created):
    check_cancel(cancel)
    done=0
    with src.open("rb") as f, dst.open("xb") as out:
        created.append(dst)
        while True:
            check_cancel(cancel)
            block=f.read(BLOCK)
            if not block:
                break
            done+=len(block)
            if done>original.size:
                raise FetchError("Source changed during copy.")
            out.write(block)
            if progress:
                progress("Copying",dst.name,done,original.size)
        out.flush()
        os.fsync(out.fileno())
    if progress:
        progress("Verifying destination",dst.name,0,original.size)
    copied=fingerprint(dst,cancel)
    if (copied.size,copied.sha256,copied.sha512)!=(original.size,original.sha256,original.sha512):
        raise FetchError("Destination checksum mismatch.")


def transfer_release(release,selected_ids,destination,transport,cancel=None,progress=None,vault=None):
    """Stage selected assets locally, verify publisher references, copy and rehash.

    Exclusively create a new destination version folder after all downloaded
    payloads pass reference verification. A marker indicates incomplete work.
    No pre-existing file is overwritten; report is written only on success.
    """
    check_cancel(cancel)
    selected_ids=set(selected_ids)
    payloads=[a for a in release.assets if a.id in selected_ids and not a.reference]
    if not payloads or len(payloads)!=len(selected_ids) or len(payloads)>MAX_SELECTED:
        raise FetchError("Select 1–25 payload assets; checksum files are included automatically.")
    related=[a for a in release.assets if a.reference and any(_related(a,p) for p in payloads)]
    if len(related)>100 or any(a.size>MAX_CHECKSUM for a in related):
        raise FetchError("Checksum assets exceed the preview limits.")
    if any(a.size>MAX_ASSET for a in payloads) or sum(a.size for a in payloads+related)>MAX_TOTAL:
        raise FetchError("Selection exceeds the 2 GiB per asset / 8 GiB total limit.")

    root=Path(destination)
    if not root.is_dir():
        raise FetchError("Choose an existing destination directory.")
    repo_dir=root/safe_component(release.repo.name,100)
    final=repo_dir/safe_component(release.tag,128)
    if os.path.lexists(repo_dir) and not _path_is_plain_dir(repo_dir):
        raise FetchError("Destination repository directory is a link or unsupported path.")
    if os.path.lexists(final):
        raise FetchError("Destination version already exists. Nothing overwritten.")
    # Only open paths derived from validated asset names and created by this job.
    with tempfile.TemporaryDirectory(prefix="CluckPrints-") as directory, ExitStack() as stack:
        stage=Path(directory)
        fingerprints={}
        manifest_data={}
        for a in related:
            check_cancel(cancel)
            fingerprints[a.id]=_download(release,a,stage,transport,cancel,progress)
            manifest_data[a.id]=(stage/a.name).read_bytes()
        references={}
        for a in payloads:
            refs={}
            if a.digest:
                _merge_reference(refs,{"sha256":a.digest},"GitHub asset digest")
            for m in related:
                if _related(m,a):
                    sidecar=m.name.lower() not in MANIFESTS
                    hint=m.name[len(a.name):].lower() if sidecar else m.name.lower()
                    expected_algo="sha256" if "sha256" in hint else "sha512" if "sha512" in hint else None
                    _merge_reference(refs,manifest_digests(manifest_data[m.id],a.name,sidecar,expected_algo),m.name)
            if not refs:
                raise FetchError("A selected file has no published SHA-256/SHA-512 reference. Nothing copied.")
            references[a.id]=refs

        for a in payloads:
            check_cancel(cancel)
            fp=_download(release,a,stage,transport,cancel,progress)
            for algo,(expected,_) in references[a.id].items():
                if getattr(fp,algo)!=expected:
                    raise FetchError("Downloaded file does not match its published checksum. Nothing copied.")
            fingerprints[a.id]=fp

        check_cancel(cancel)
        # Hold a single Vault guard through copy and re-read. No new history
        # is recorded on cancellation, bad reference or incomplete copy.
        remember = None
        if vault is not None:
            remember = stack.enter_context(vault.guard([release_record(release,a,fingerprints[a.id]) for a in payloads]))
        check_cancel(cancel)
        repo_dir.mkdir(exist_ok=True)
        if not _path_is_plain_dir(repo_dir):
            raise FetchError("Destination repository directory is a link or unsupported path.")
        # mkdir is exclusive even where rename() would replace an empty directory.
        try:
            final.mkdir()
        except FileExistsError:
            raise FetchError("Destination version already exists. Nothing overwritten.") from None
        created=[]
        marker=final/".cluckprints-incomplete"
        finished=False
        try:
            with marker.open("x",encoding="utf-8") as f:
                created.append(marker)
                f.write("Transfer has not completed. Do not treat this folder as verified.\n")
            rows=[]
            for a in payloads+related:
                check_cancel(cancel)
                fp=fingerprints[a.id]
                _copy_verified(stage/a.name,final/a.name,fp,cancel,progress,created)
                refs=references.get(a.id,{})
                if a.reference and a.digest:
                    refs={"sha256":(a.digest,["GitHub asset digest"])}
                rows.append({"name":a.name,"asset_id":a.id,"asset_created_at":a.created,"asset_updated_at":a.updated,
                             "bytes":fp.size,"sha256":fp.sha256,
                             "sha512":fp.sha512,"role":"checksum reference" if a.reference else "payload",
                             "reference_checks":{k:{"expected":v[0],"sources":v[1]} for k,v in refs.items()},
                             "publisher_reference_matched":bool(refs),"destination_identical":True,
                             "zip_members":len(fp.archive.entries) if fp.archive else None,
                             "zip_observations":fp.archive.flagged if fp.archive else None,
                             "zip_preview_error":fp.archive_error})
            check_cancel(cancel)
            report={"format":1,"tool_version":__version__,"repository":release.repo.owner+"/"+release.repo.name,
                    "release_id":release.id,"tag":release.tag,"prerelease":release.prerelease,
                    "published_at":release.published,"verified_at":datetime.now(timezone.utc).isoformat(),
                    "status":"integrity checks passed","note":"References from the same GitHub release are not independent trust evidence. No malware or signature verdict.",
                    "files":rows}
            report_path=final/"CluckPrints-report.json"
            with report_path.open("x",encoding="utf-8") as f:
                created.append(report_path)
                json.dump(report,f,indent=2,ensure_ascii=True)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            check_cancel(cancel)
            if remember is not None:
                remember()
            marker.unlink()
            finished=True
            return Transfer(final,len(payloads),len(related))
        finally:
            if not finished:
                # The exclusive folder is ours; remove known outputs only.
                # Never recursively delete an existing or user-populated folder.
                for path in reversed(created):
                    if path!=marker:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
                try:
                    others=[p for p in final.iterdir() if p!=marker]
                    if not others:
                        marker.unlink(missing_ok=True)
                        final.rmdir()
                except OSError:
                    pass
