# SPDX-License-Identifier: GPL-3.0-or-later
"""One explicit, bounded public GitHub repository search. No downloads."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import webbrowser
from urllib.parse import urlencode

from .core import InspectionError, check_cancel, safe_display
from .fetch import GitHubTransport, Repo, parse_repo
from .watch import repo_url

# One publisher-supplied topic per category. Colors classify, not rank safety.
CATEGORIES = {
    "Any": ("", "#a9a7ae"),
    "Music & audio": ("music-player", "#91baff"),
    "Security": ("security", "#9cdaa8"),
    "Networking": ("networking", "#cbb1fa"),
    "File management": ("file-manager", "#e7b66c"),
    "Video": ("video-player", "#f4a8b7"),
    "System utilities": ("system-tools", "#f3d37e"),
    "Productivity": ("productivity", "#a0d9d4"),
}
SORTS = ("Most starred", "Recently updated", "Hidden eggs")
MAX_RESULTS = 25


class DiscoveryError(InspectionError):
    pass


@dataclass(frozen=True)
class Repository:
    repo: Repo
    category: str
    stars: int
    created: str
    pushed: str
    license: str
    archived: bool
    fork: bool
    description: str

    @property
    def url(self):
        return repo_url(self.repo)

    @property
    def key(self):
        return (self.repo.owner + "/" + self.repo.name).lower()


@dataclass(frozen=True)
class SearchResult:
    repositories: tuple[Repository, ...]
    total: int
    incomplete: bool
    skipped: int


def search_url(words, category, order, archived=False, top=False, today=None):
    if category not in CATEGORIES or order not in SORTS:
        raise DiscoveryError("Choose a category and sort order.")
    if not isinstance(words,str) or len(words)>120:
        raise DiscoveryError("Use up to 120 characters of search terms.")
    tokens=words.split()
    if len(tokens)>8 or any(not t[0].isalnum() or any(not (c.isalnum() or c in "-_.+") for c in t) for t in tokens):
        raise DiscoveryError("Use ordinary search words, not URLs or advanced qualifiers (up to 8 words).")
    topic=CATEGORIES[category][0]
    if not tokens and not topic:
        raise DiscoveryError("Enter search words or select a category.")
    q=tokens + ["is:public", "fork:true"]
    if tokens:
        q.append("in:name,description")
    if topic:
        q.append("topic:"+topic)
    if not archived:
        q.append("archived:false")
    if top:
        order="Most starred"
    if order=="Hidden eggs":
        date=today if today is not None else datetime.now(timezone.utc).date()
        q.extend(("stars:0..499", "pushed:>="+(date-timedelta(days=365)).isoformat()))
    sort="updated" if order=="Recently updated" else "stars"
    return "https://api.github.com/search/repositories?"+urlencode({
        "q":" ".join(q), "sort":sort,"order":"desc","per_page":10 if top else MAX_RESULTS,"page":1})


def _date(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",value):
        return "Unknown"
    try:
        return datetime.fromisoformat(value.replace("Z","+00:00")).date().isoformat()
    except ValueError:
        return "Unknown"


def _row(item, category):
    if not isinstance(item,dict) or item.get("private") is not False or item.get("visibility","public")!="public":
        raise DiscoveryError("Invalid public repository.")
    name=item.get("full_name")
    if not isinstance(name,str) or not 3<=len(name)<=140:
        raise DiscoveryError("Invalid repository name.")
    repo=parse_repo("https://github.com/"+name)
    if repo.tag is not None or name!=repo.owner+"/"+repo.name:
        raise DiscoveryError("Invalid repository name.")
    stars=item.get("stargazers_count")
    if type(stars) is not int or not 0<=stars<2**31 or type(item.get("archived")) is not bool or type(item.get("fork")) is not bool:
        raise DiscoveryError("Invalid repository metadata.")
    if category=="Any":
        topics=item.get("topics",[])
        topics=topics[:100] if isinstance(topics,list) else []
        category=next((k for k,(t,_) in CATEGORIES.items() if t and t in topics),"Any")
    license=item.get("license")
    spdx=license.get("spdx_id") if isinstance(license,dict) else None
    if not isinstance(spdx,str) or not re.fullmatch(r"[A-Za-z0-9.+-]{1,60}",spdx) or spdx=="NOASSERTION":
        spdx="Unknown"
    description=item.get("description")
    return Repository(repo,category,stars,_date(item.get("created_at")),_date(item.get("pushed_at")),
                      spdx,item["archived"],item["fork"],safe_display(description,180) if isinstance(description,str) else "No description")


def search(words, category, order, archived=False, top=False, cancel=None, transport=None):
    url=search_url(words,category,order,archived,top)
    check_cancel(cancel)
    transport=transport if transport is not None else GitHubTransport()
    data=transport.metadata(url,cancel)
    check_cancel(cancel)
    if (not isinstance(data,dict) or type(data.get("total_count")) is not int or data["total_count"]<0
        or type(data.get("incomplete_results")) is not bool or not isinstance(data.get("items"),list)
        or len(data["items"])>(10 if top else MAX_RESULTS)):
        raise DiscoveryError("Invalid or oversized search response.")
    rows=[]
    seen=set()
    skipped=0
    for item in data["items"]:
        check_cancel(cancel)
        try:
            row=_row(item,category)
            if row.key in seen or (row.archived and not archived):
                raise DiscoveryError("Duplicate or excluded repository.")
        except InspectionError:
            skipped+=1
            continue
        seen.add(row.key)
        rows.append(row)
    return SearchResult(tuple(rows),data["total_count"],data["incomplete_results"],skipped)


def similar_names(rows):
    """Shallow in-page name resemblance only. Never calls this impersonation."""
    groups={}
    for r in rows:
        name=re.sub(r"[-_.]", "", r.repo.name.lower()).removesuffix("official").replace("1","i")
        if len(name)>=3:
            groups.setdefault(name,[]).append(r.key)
    return {key for values in groups.values() if len(values)>1 for key in values}


def open_project(repo):
    """Only open a canonical public repository page, never a supplied link."""
    try:
        if not isinstance(repo,Repo) or repo.tag is not None:
            raise DiscoveryError("Choose a public repository.")
        url=repo_url(repo)
        if parse_repo(url)!=repo:
            raise DiscoveryError("Invalid repository identity.")
    except InspectionError:
        return "Invalid repository. No browser requested."
    try:
        opened=webbrowser.open(url,new=2)
    except (OSError,webbrowser.Error):
        opened=False
    return ("Browser requested · review the project's own GitHub page."
            if opened else "Could not open browser. Search for the displayed owner/repository manually.")
