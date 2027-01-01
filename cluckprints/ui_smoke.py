# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic packaged GUI scenario. Only used via the explicit test flag."""
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from .gui import App, FIELD, INK, PANEL, MUTED, GOLD
from . import fetch_gui, transfer_gui, watch_gui, reputation, discovery_gui, discovery
from .tray_notice import TrayNotice


def assert_visible(window, *widgets):
    """Mapped is not enough: a child can be mapped outside its client area."""
    window.update_idletasks()
    for widget in widgets:
        assert widget.winfo_ismapped(), str(widget) + " is not mapped"
        y = widget.winfo_rooty() - window.winfo_rooty()
        x = widget.winfo_rootx() - window.winfo_rootx()
        assert 0 <= y and y + widget.winfo_height() <= window.winfo_height(), (str(widget), y, widget.winfo_height(), window.winfo_height())
        assert 0 <= x and x + widget.winfo_width() <= window.winfo_width(), (str(widget), x, widget.winfo_width(), window.winfo_width())
        assert widget.winfo_height() >= widget.winfo_reqheight(), str(widget) + " is cropped"


def compact_layout(window, *widgets):
    window.update_idletasks()
    width, height = window.minsize()
    window.geometry(f"{width}x{height}")
    window.update()
    assert_visible(window, *widgets)

def assert_dropdown_theme(widget):
    """Check actual ttk style state and the separate Tk listbox used by Tk 8.6."""
    style=ttk.Style(widget)
    rgb=widget.winfo_rgb
    for state,field,ink in ((("readonly",),FIELD,INK),
                            (("readonly","focus"),FIELD,INK),
                            (("readonly","disabled"),PANEL,MUTED)):
        assert rgb(style.lookup("TCombobox","fieldbackground",state))==rgb(field)
        assert rgb(style.lookup("TCombobox","foreground",state))==rgb(ink)
    assert rgb(style.lookup("TCombobox","arrowcolor",("readonly",)))==rgb(GOLD)
    # Configure the real popdown rather than inspecting only the combobox.
    pop=str(widget.tk.call("ttk::combobox::PopdownWindow",str(widget)))
    widget.tk.call("ttk::combobox::ConfigureListbox",str(widget))
    lb=pop+".f.l"
    for option,value in (("-background",FIELD),("-foreground",INK),
                         ("-selectbackground","#5f4755"),("-selectforeground",INK)):
        actual=widget.tk.call(lb,"cget",option)
        assert rgb(actual)==rgb(value), (option,actual,value)
    assert int(widget.tk.call(lb,"size"))==len(widget.cget("values"))


PAYLOAD=b"CluckPrints synthetic fixture; not executable"
NAME="fixture.bin"
CHECKSUM=hashlib.sha256(PAYLOAD).hexdigest()


class FixtureTransport:
    def __init__(self):
        self.calls=0

    def metadata(self,url,cancel=None):
        self.calls+=1
        if url.endswith("/releases/latest") or url.endswith("/releases/tags/v0.1"):
            return {"id":22,"tag_name":"v0.1","draft":False,"prerelease":False,"published_at":"2026-12-27T12:00:00Z"}
        if url.endswith("/releases/22/assets?per_page=100&page=1"):
            return [{"id":1,"name":NAME,"size":len(PAYLOAD),"digest":"sha256:"+CHECKSUM}]
        raise AssertionError("Unexpected synthetic metadata endpoint")

    @contextmanager
    def stream(self,url,kind,cancel=None):
        self.calls+=1
        if not url.endswith("/releases/download/v0.1/"+NAME):
            raise AssertionError("Unexpected synthetic asset endpoint")
        with io.BytesIO(PAYLOAD) as data:
            data.headers={"Content-Length":str(len(PAYLOAD))}
            yield data


def run():
    root=tk.Tk()
    errors=[]
    # A Tcl background error can open a modal window on Windows, hanging CI.
    # Capture it as a failure instead (not merely suppress it).
    root.tk.createcommand("bgerror",lambda message:errors.append(str(message)))
    root.report_callback_exception=lambda exc,value,tb:errors.append(str(value))
    app=App(root)
    transport=FixtureTransport()
    try:
        assert app.reputation_button.instate(["disabled"])
        def wait(predicate):
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                root.update()
                if errors:
                    raise AssertionError("GUI callback failed: "+errors[0])
                if predicate():
                    return
                time.sleep(.025)
            raise AssertionError("Packaged UI fixture did not complete")
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(fetch_gui,"GitHubTransport",return_value=transport), patch.object(fetch_gui.messagebox,"askyesno",return_value=True):
                app.open_vault()
                app.vault_window.select(str(Path(directory)/"vault.sqlite3"),True)
                assert app.vault is not None
                app.open_fetch()
                root.update()
                f=app.fetch_window
                assert f.win.winfo_exists() and transport.calls==0
                f.url.set("https://github.com/fixture/CluckPrints")
                f.lookup()
                wait(lambda:f.worker is None)
                assert f.release and f.tree.exists("1") and transport.calls==2
                compact_layout(f.win,f.select_all,f.dest,f.browse,f.go,f.vault_check,f.recheck_button,f.progressbar,f.status_label,f.stop,f.disclaimer)
                assert f.tree.bbox("1"), "First asset must remain visible"
                f.destination.set(directory)
                f.use_vault.set(True)
                f.tree.selection_set("1")
                f.transfer()
                wait(lambda:f.worker is None)
                folder=Path(directory)/"CluckPrints"/"v0.1"
                assert (folder/NAME).read_bytes()==PAYLOAD
                report=json.loads((folder/"CluckPrints-report.json").read_text())
                assert report["files"][0]["sha256"]==CHECKSUM
                assert report["files"][0]["destination_identical"] and transport.calls==3
                assert_visible(f.win,f.go,f.progressbar,f.status_label,f.stop,f.disclaimer)
                assert app.vault.listing()[0]==1
                f.recheck_button.invoke()
                r=app.recheck_window
                assert r.path.get()==str(folder) and transport.calls==3
                compact_layout(r.win,r.go,r.browse,r.progressbar,r.status_label,r.stop,r.disclaimer)
                r.go.invoke()
                wait(lambda:r.worker is None)
                assert r.result and r.result.matched==1 and "Vault" in r.result.results[0].detail
                assert transport.calls==3 and app.vault.listing()[0]==1
                (folder/NAME).write_bytes(b"X"+PAYLOAD[1:])
                r.go.invoke()
                wait(lambda:r.worker is None)
                assert r.result and r.result.results[0].status=="Hash mismatch"
                assert r.close()
                (folder/NAME).write_bytes(PAYLOAD)
                assert f.close()
                # Process the already scheduled poll while the main window lives.
                # A destroyed Fetch window must not leave a Tcl background error.
                closed=time.monotonic()
                wait(lambda:time.monotonic()-closed>=.15)
                path=Path(directory)/"local.bin"
                path.write_bytes(PAYLOAD)
                app.path.set(str(path))
                app.start()
                wait(lambda:app.worker is None)
                assert app.remember_vault()
                assert app.vault.listing()[0]==2
                # The shortcut sends only the computed digest after explicit consent.
                compact_layout(root,app.discovery_button,app.entry,app.browse,app.start_button,app.stop_button,
                               app.reference,app.reputation_button,app.reputation_label,app.tree,
                               app.progressbar,app.status_label,app.disclaimer)
                root.geometry(f"{root.winfo_width()}x{root.winfo_height()+120}")
                root.update()
                assert_visible(root,app.progressbar,app.status_label,app.disclaimer)
                with patch.object(reputation.webbrowser,"open",return_value=True) as browser:
                    app.expected.set("f"*64)
                    with patch.object(fetch_gui.messagebox,"askyesno",return_value=False):
                        app.reputation_button.invoke()
                    browser.assert_not_called()
                    with patch.object(fetch_gui.messagebox,"askyesno",return_value=True):
                        app.reputation_button.invoke()
                    browser.assert_called_once_with(reputation.report_url(CHECKSUM),new=2)
                    assert app.result.sha256==CHECKSUM and "not checked locally" in app.reputation_label.cget("text")
                    app.path.set("")
                    assert app.reputation_button.instate(["disabled"])
                    app.reputation_button.invoke()
                    assert browser.call_count==1
                    app.path.set(str(path))
                    app.expected.set("")
                path.write_bytes(b"changed")
                app.start()
                wait(lambda:app.worker is None)
                assert "differs" in app.vault_status.get()
                assert not app.remember_vault()
                # Exercise a separate Copy & Verify window on a real local
                # fixture and a fake HTTPS GET; never contact a live server.
                app.open_transfer()
                c=app.transfer_window
                assert_dropdown_theme(c.modebox)
                local=Path(directory)/"copy.bin"
                local.write_bytes(PAYLOAD)
                c.source.set(str(local))
                c.destination.set(directory)
                c.use_vault.set(True)
                c.start()
                wait(lambda:c.worker is None)
                assert (Path(directory)/"copy.bin.verified"/"copy.bin").read_bytes()==PAYLOAD
                assert app.vault.listing()[0]==3
                class FakeHTTPS:
                    calls=0
                    @contextmanager
                    def stream(self,url,cancel=None):
                        assert url=="https://example.invalid/remote.bin"
                        self.calls+=1
                        with io.BytesIO(PAYLOAD) as data:
                            data.headers={"Content-Length":str(len(PAYLOAD))}
                            yield data
                fake=FakeHTTPS()
                c.mode.set(transfer_gui.HTTPS)
                c.mode_changed()
                c.source.set("https://example.invalid/remote.bin")
                with patch.object(transfer_gui,"DirectHTTPS",return_value=fake):
                    c.start()
                    wait(lambda:c.worker is None)
                assert fake.calls==2
                assert (Path(directory)/"remote.bin.verified"/"remote.bin").read_bytes()==PAYLOAD
                assert c.close()
                closed=time.monotonic()
                wait(lambda:time.monotonic()-closed>=.15)
                # Watch subscribe is local; check then pinned fetch revalidates
                # metadata and records only a completed verified destination.
                app.open_watch()
                w=app.watch_window
                assert_dropdown_theme(w.interval_box)
                w.select_store(str(Path(directory)/"watch.sqlite3"),True)
                w.url.set("https://github.com/fixture/CluckPrints")
                w.add()
                wt=FixtureTransport()
                w.tree.selection_set("fixture/cluckprints")
                assert wt.calls==0
                with patch.object(watch_gui,"GitHubTransport",return_value=wt), patch.object(fetch_gui,"GitHubTransport",return_value=wt):
                    w.start(False)
                    wait(lambda:w.worker is None)
                    assert w.results["fixture/cluckprints"].allowed and wt.calls==2
                    compact_layout(w.win,w.check_one,w.check_all,w.stop_button,w.fetch_button,w.recheck_button,w.status_label,w.detail_label,w.disclaimer,w.live_button,w.live_label,w.alert_label)
                    assert w.tree.bbox("fixture/cluckprints")
                    w.tree.selection_set("fixture/cluckprints")
                    w.open_fetch()
                    wf=app.fetch_window
                    assert wf.pinned and not w.store.entries()[0].fetched
                    compact_layout(wf.win,wf.select_all,wf.dest,wf.go,wf.progressbar,wf.status_label,wf.stop,wf.disclaimer)
                    target=Path(directory)/"watched"
                    target.mkdir()
                    wf.destination.set(str(target))
                    wf.transfer()
                    wait(lambda:wf.worker is None)
                    assert (target/"CluckPrints"/"v0.1"/NAME).read_bytes()==PAYLOAD
                    assert w.store.entries()[0].fetched=="v0.1" and wt.calls==5
                    assert wf.close()
                    w.tree.selection_set("fixture/cluckprints")
                    root.update()
                    w.recheck_button.invoke()
                    rr=app.recheck_window
                    assert rr.path.get()==str(target/"CluckPrints"/"v0.1")
                    rr.go.invoke()
                    wait(lambda:rr.worker is None)
                    assert rr.result and rr.result.matched==1 and rr.result.watch_checked
                    assert wt.calls==5
                    assert rr.close()
                    # Native notification area may not exist on CI desktops.
                    # Smoke the actual platform call and cleanup; UI behavior
                    # below uses a synthetic tray, not a notification server.
                    native=TrayNotice(w.win)
                    native.open()
                    native.close()
                    class FakeTray:
                        active=False
                        notices=[]
                        def open(self):
                            self.active=True
                            return True
                        def notify(self,title,message,warning=False):
                            self.notices.append((title,message,warning))
                            return True
                        def close(self):
                            self.active=False
                    w.tray=FakeTray()
                    # Opening a Watchlist does not arm a background job.
                    assert not w.schedule.enabled and wt.calls==5
                    w.interval.set("2 hours")
                    w.live_button.invoke()
                    wait(lambda:w.schedule.enabled and w.schedule.next_due is not None and wt.calls>=7 and w.worker is None)
                    assert wt.calls==7 and not w.tray.notices # last fetched tag unchanged
                    assert "next check" in w.live_text.get()
                    # Synthetic metadata change: same tag, new asset digest.
                    class Replaced(FixtureTransport):
                        def metadata(self,url,cancel=None):
                            data=super().metadata(url,cancel)
                            if isinstance(data,list):
                                data[0]["digest"]="sha256:"+"f"*64
                            return data
                    replacement=Replaced()
                    with patch.object(watch_gui,"GitHubTransport",return_value=replacement):
                        w.schedule.next_due=0
                        wait(lambda:replacement.calls==2 and w.worker is None and w.schedule.next_due is not None)
                        assert len(w.tray.notices)==1 and w.tray.notices[0][2]
                        assert not w.results["fixture/cluckprints"].allowed
                        assert "release changed" in w.last_alert.get()
                        compact_layout(w.win,w.live_button,w.interval_box,w.live_label,w.alert_label,
                                       w.check_one,w.check_all,w.stop_button,w.fetch_button,w.recheck_button,w.disclaimer)
                        w.schedule.next_due=0
                        wait(lambda:replacement.calls==4 and w.worker is None and w.schedule.next_due is not None)
                        assert len(w.tray.notices)==1 # identical warning not repeated
                        w.live_button.invoke()
                        assert not w.schedule.enabled and not w.tray.active
                        before=replacement.calls
                        closed=time.monotonic()
                        wait(lambda:time.monotonic()-closed>=.2)
                        assert replacement.calls==before
                assert w.close()
                closed=time.monotonic()
                wait(lambda:time.monotonic()-closed>=.15)
                # Discovery performs one explicitly requested search, no download.
                class DiscoveryFixture:
                    calls=[]
                    def metadata(self,url,cancel):
                        self.calls.append(url)
                        assert url.startswith("https://api.github.com/search/repositories?")
                        return {"total_count":2,"incomplete_results":False,"items":[
                            {"full_name":"fixture/CluckPrints","private":False,"stargazers_count":20,
                             "archived":False,"fork":False,"topics":["music-player"],
                             "created_at":"2020-01-01T00:00:00Z","pushed_at":"2026-12-27T00:00:00Z",
                             "license":{"spdx_id":"GPL-3.0"},"description":"Synthetic"},
                            {"full_name":"copy/CluckPrints-official","private":False,"stargazers_count":1,
                             "archived":False,"fork":True,"license":None}]}
                dt=DiscoveryFixture()
                with patch.object(discovery_gui,"GitHubTransport",return_value=dt):
                    app.discovery_button.invoke()
                    d=app.discovery_window
                    assert_dropdown_theme(d.category_box)
                    assert_dropdown_theme(d.sort_box)
                    d.category.set("Music & audio")
                    root.update()
                    assert not dt.calls and d.fetch_button.instate(["disabled"])
                    assert d.project_button.instate(["disabled"])
                    d.top_button.invoke()
                    wait(lambda:d.worker is None)
                    assert len(dt.calls)==1 and "per_page=10" in dt.calls[0]
                    assert len(d.rows)==2 and "Similar name" in d.detail.get()
                    compact_layout(d.win,d.entry,d.category_box,d.sort_box,d.archive_check,d.search_button,
                        d.top_button,d.tree,d.status_label,d.detail_label,d.watch_button,d.fetch_button,
                        d.stop_button,d.project_button,d.disclaimer)
                    d.tree.selection_set("fixture/cluckprints")
                    root.update()
                    with patch.object(discovery.webbrowser,"open",return_value=True) as browser:
                        d.project_button.invoke()
                        browser.assert_called_once_with("https://github.com/fixture/CluckPrints",new=2)
                    assert len(dt.calls)==1
                    d.fetch_button.invoke()
                    assert app.fetch_window.url.get()=="https://github.com/fixture/CluckPrints"
                    assert app.fetch_window.release is None and app.fetch_window.worker is None
                    d.tree.selection_set("copy/cluckprints-official")
                    root.update()
                    d.fetch_button.invoke()
                    assert app.fetch_window.url.get()=="https://github.com/fixture/CluckPrints"
                    assert app.fetch_window.close()
                    d.tree.selection_set("fixture/cluckprints")
                    root.update()
                    d.watch_button.invoke()
                    new_watch=app.watch_window
                    assert new_watch.url.get()=="https://github.com/fixture/CluckPrints"
                    assert new_watch.store is None and not new_watch.schedule.enabled
                    assert new_watch.close() and d.close()
                    assert len(dt.calls)==1
                # Exercise a larger font/DPI scale and wrapped status/path
                # text, independently of the test runner display defaults.
                previous_scale=float(root.tk.call("tk","scaling"))
                root.tk.call("tk","scaling",2.0)
                try:
                    app.open_fetch()
                    large=app.fetch_window
                    large.summary.set("Saved and rechecked: "+("synthetic folder / "*18))
                    large.status.set("Synthetic verification warning: "+("file evidence "*15))
                    compact_layout(large.win,large.select_all,large.dest,large.browse,large.go,
                                   large.vault_check,large.recheck_button,large.progressbar,large.status_label,large.stop,large.disclaimer)
                    assert large.close()
                    app.open_watch()
                    bigger=app.watch_window
                    bigger.status.set("Synthetic watchlist: "+("long folder / "*18))
                    bigger.detail.set("Synthetic warning: "+("metadata evidence "*14))
                    compact_layout(bigger.win,bigger.check_one,bigger.check_all,bigger.stop_button,
                                   bigger.fetch_button,bigger.recheck_button,bigger.status_label,bigger.detail_label,bigger.disclaimer,bigger.live_button,bigger.live_label,bigger.alert_label)
                    assert bigger.close()
                    # Instantiate Inspect at increased scaling, not just its dialogs.
                    large_main=App(tk.Toplevel(root))
                    large_main.file_info.set("long file name "*12)
                    large_main.archive_status.set("synthetic ZIP warning "*12)
                    large_main.status.set("synthetic status details "*10)
                    compact_layout(large_main.root,large_main.discovery_button,large_main.entry,large_main.browse,
                        large_main.start_button,large_main.stop_button,large_main.file_info_label,
                        large_main.reference,large_main.reputation_button,large_main.reputation_label,
                        large_main.archive_label,large_main.tree,large_main.progressbar,
                        large_main.status_label,large_main.disclaimer)
                    large_main.open_discovery()
                    large_d=large_main.discovery_window
                    large_d.detail.set("Synthetic repository detail " * 16)
                    compact_layout(large_d.win,large_d.entry,large_d.search_button,large_d.top_button,
                        large_d.category_box,large_d.sort_box,large_d.archive_check,large_d.tree,
                        large_d.status_label,large_d.detail_label,large_d.watch_button,large_d.fetch_button,
                        large_d.stop_button,large_d.project_button,large_d.disclaimer)
                    large_main.close()
                finally:
                    root.tk.call("tk","scaling",previous_scale)
                assert not errors, errors
        return 0
    finally:
        root.destroy()
