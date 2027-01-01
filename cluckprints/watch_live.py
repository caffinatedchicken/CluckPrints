# SPDX-License-Identifier: GPL-3.0-or-later
"""Session-only opt-in scheduling and deduplicated metadata alerts."""
from dataclasses import dataclass

from .core import check_cancel
from .watch import MetadataBudget

INTERVALS={"2 hours":7200,"4 hours":14400,"24 hours":86400}
MAX_AUTO_REQUESTS=45


class Schedule:
    def __init__(self):
        self.enabled=False
        self.interval=0
        self.next_due=None

    def enable(self,choice,now):
        self.interval=INTERVALS[choice]
        self.enabled=True
        self.next_due=now

    def claim(self,now,busy=False):
        if not self.enabled or busy or self.next_due is None or now<self.next_due:
            return False
        self.next_due=None
        return True

    def finish(self,now):
        if self.enabled:
            self.next_due=now+self.interval

    def stop(self):
        self.enabled=False
        self.next_due=None


class MetadataOnly:
    """An automatic job can ask for metadata, never download asset bytes."""
    def __init__(self,transport,limit=MAX_AUTO_REQUESTS):
        self.transport=transport
        self.remaining=limit

    def metadata(self,url,cancel=None):
        check_cancel(cancel)
        if self.remaining<=0:
            raise MetadataBudget("Automatic request budget reached. Remaining repositories deferred.")
        self.remaining-=1
        return self.transport.metadata(url,cancel)


@dataclass(frozen=True)
class Notice:
    kind: str
    repo: str
    detail: str


class Notices:
    """Remember alerts only for this monitoring session; no disk log."""
    def __init__(self):
        self.last={}

    def clear(self):
        self.last.clear()

    def forget(self,key):
        self.last.pop(key,None)

    def update(self,entry,result):
        label=entry.repo.owner+"/"+entry.repo.name
        tag=result.release.tag if result.release else ""
        if result.status=="Check deferred":
            # A skipped check is not recovery from a prior warning.
            return None
        if not result.allowed:
            # Distinguish inability to check from evidence of metadata change.
            kind="changed" if result.status=="Release changed" else "unavailable"
            notice=Notice(kind,label,result.status)
            signature=(kind,result.status,tag,result.detail)
        elif result.detail.startswith("Date gap"):
            notice=Notice("warning",label,"Payload/checksum date gap · "+tag)
            signature=("warning",tag,result.detail)
        elif tag and tag!=entry.fetched:
            notice=Notice("available",label,tag+" observed · bytes not verified")
            signature=("available",tag)
        else:
            self.forget(entry.key)
            return None
        if self.last.get(entry.key)==signature:
            return None
        self.last[entry.key]=signature
        return notice


def summarize(notices):
    counts={kind:sum(n.kind==kind for n in notices)
            for kind in ("changed","unavailable","warning","available")}
    labels={"changed":"release changed","unavailable":"check unavailable",
            "warning":"date warning","available":"release available"}
    return " · ".join(f"{n} {labels[k]}" for k,n in counts.items() if n)
