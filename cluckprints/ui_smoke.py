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
from unittest.mock import patch

from .gui import App
from . import fetch_gui

PAYLOAD=b"CluckPrints synthetic fixture; not executable"
NAME="fixture.bin"
CHECKSUM=hashlib.sha256(PAYLOAD).hexdigest()


class FixtureTransport:
    def __init__(self):
        self.calls=0

    def metadata(self,url,cancel=None):
        self.calls+=1
        if url.endswith("/releases/latest"):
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
                assert app.vault.listing()[0]==1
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
                path.write_bytes(b"changed")
                app.start()
                wait(lambda:app.worker is None)
                assert "differs" in app.vault_status.get()
                assert not app.remember_vault()
                assert not errors, errors
        return 0
    finally:
        root.destroy()
