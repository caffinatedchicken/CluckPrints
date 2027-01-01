# SPDX-License-Identifier: GPL-3.0-or-later
"""Manual local Watchlist: check metadata, then open the pinned Fetch workflow."""
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .core import Cancelled, InspectionError, safe_display, check_cancel
from .fetch import GitHubTransport, safe_component
from .layout import keep_dialog_minimum
from .watch import Watchlist, Check, check


class WatchWindow:
    def __init__(self,app):
        self.app=app
        self.win=tk.Toplevel(app.root)
        self.win.title("CluckPrints — CluckWatch")
        self.win.geometry("1000x610")
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        self.store=None
        self.entries={}
        self.results={}
        self.worker=None
        self.cancel=None
        self.closing=False
        self.events=queue.Queue()
        self.url=tk.StringVar()
        self.status=tk.StringVar(value="Create or open a local Watchlist.")
        self.detail=tk.StringVar(value="Manual checks only. No background network activity.")

        box=ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        box.columnconfigure(0,weight=1)
        box.rowconfigure(4,weight=1)
        ttk.Label(box,text="CLUCKWATCH",font=("Segoe UI",22,"bold"),foreground="#e7b66c").grid(row=0,column=0,sticky="w",pady=(0,8))
        stores=ttk.Frame(box)
        stores.grid(row=1,column=0,sticky="ew")
        self.new=ttk.Button(stores,text="New Watchlist…",command=self.create)
        self.new.pack(side="left",padx=(0,8))
        self.open_button=ttk.Button(stores,text="Open Watchlist…",command=self.open)
        self.open_button.pack(side="left")
        self.status_label=ttk.Label(box,textvariable=self.status,wraplength=650)
        self.status_label.grid(row=2,column=0,sticky="ew",pady=(6,10))

        bar=ttk.Frame(box,style="Panel.TFrame",padding=12)
        bar.grid(row=3,column=0,sticky="ew")
        bar.columnconfigure(0,weight=1)
        ttk.Label(bar,text="Public GitHub repository URL",style="Panel.TLabel").grid(row=0,column=0,columnspan=3,sticky="w")
        self.entry=ttk.Entry(bar,textvariable=self.url)
        self.entry.grid(row=1,column=0,sticky="ew",pady=(4,0))
        self.add_button=ttk.Button(bar,text="Subscribe",command=self.add)
        self.add_button.grid(row=1,column=1,padx=(8,0),pady=(4,0))
        self.remove_button=ttk.Button(bar,text="Remove selected",command=self.remove)
        self.remove_button.grid(row=1,column=2,padx=(8,0),pady=(4,0))
        self.entry.bind("<Return>",lambda _:self.add())

        panel=ttk.Frame(box,style="Panel.TFrame",padding=12)
        panel.grid(row=4,column=0,sticky="nsew",pady=12)
        table=ttk.Frame(panel,style="Panel.TFrame")
        table.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(table,columns=("repo","fetched","latest","status"),show="headings",selectmode="browse",height=2)
        for c,title,w in (("repo","Repository",340),("fetched","Last fetched",130),("latest","Latest observed",150),("status","Check result",230)):
            self.tree.heading(c,text=title)
            self.tree.column(c,width=w,minwidth=90)
        sc=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=sc.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        sc.grid(row=0,column=1,sticky="ns")
        table.columnconfigure(0,weight=1)
        table.rowconfigure(0,weight=1)
        self.tree.tag_configure("blocked",foreground="#ff9292")
        self.tree.tag_configure("good",foreground="#9cdaa8")
        self.tree.bind("<<TreeviewSelect>>",lambda _:self.selection())

        controls=ttk.Frame(panel,style="Panel.TFrame")
        controls.pack(fill="x",pady=(10,0))
        self.check_one=ttk.Button(controls,text="Check selected",command=lambda:self.start(False))
        self.check_one.pack(side="left")
        self.check_all=ttk.Button(controls,text="Check all",command=lambda:self.start(True))
        self.check_all.pack(side="left",padx=8)
        self.stop_button=ttk.Button(controls,text="Cancel",command=self.stop)
        self.stop_button.pack(side="left")
        self.fetch_button=ttk.Button(controls,text="Fetch & verify…",style="Accent.TButton",command=self.open_fetch)
        self.fetch_button.pack(side="right")
        self.recheck_button=ttk.Button(controls,text="Verify saved…",command=self.open_recheck)
        self.recheck_button.pack(side="right",padx=(8,8))
        self.detail_label=ttk.Label(box,textvariable=self.detail,wraplength=650)
        self.detail_label.grid(row=5,column=0,sticky="ew")
        self.disclaimer=ttk.Label(box,text="Release metadata is not a verified download. No automatic installation. Public API limits apply.",foreground="#a9a7ae",wraplength=650)
        self.disclaimer.grid(row=6,column=0,sticky="ew",pady=(5,0))
        self.refresh()
        keep_dialog_minimum(self.win,box,760,480,self.status,self.detail)
        self.timer=self.win.after(70,self.poll)

    def choose(self,new):
        if self.worker is not None:
            return
        if new:
            path=filedialog.asksaveasfilename(parent=self.win,title="Create an unencrypted local Watchlist",
                defaultextension=".sqlite3",initialfile="CluckPrints-watch.sqlite3",filetypes=[("Watchlist","*.sqlite3")])
        else:
            path=filedialog.askopenfilename(parent=self.win,title="Open a local Watchlist",
                filetypes=[("Watchlist","*.sqlite3"),("All files","*.*")])
        if path:
            self.select_store(path,new)

    def create(self):
        self.choose(True)

    def open(self):
        self.choose(False)

    def select_store(self,path,new=False):
        if self.worker is not None:
            return
        try:
            self.store=Watchlist.create(path) if new else Watchlist(path)
            self.results.clear()
            self.refresh()
        except InspectionError as e:
            self.status.set(str(e))

    def add(self):
        if self.store is None or self.worker is not None:
            return
        try:
            self.store.add(self.url.get())
            self.url.set("")
            self.refresh()
        except InspectionError as e:
            self.status.set(str(e))

    def selected(self):
        sel=self.tree.selection()
        return self.entries.get(sel[0]) if sel else None

    def remove(self):
        e=self.selected()
        if self.store is None or self.worker is not None or not e:
            return
        if not messagebox.askyesno("Remove subscription",
            f"Remove {e.repo.owner}/{e.repo.name} and its recorded release metadata?\n"
            "Downloaded files and Vault baselines are not removed.",parent=self.win):
            return
        try:
            self.store.remove(e.repo)
            self.results.pop(e.key,None)
            self.refresh()
        except InspectionError as err:
            self.status.set(str(err))

    def refresh(self):
        sel=self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        self.entries.clear()
        if self.store:
            try:
                self.entries={e.key:e for e in self.store.entries()}
                self.status.set(f"{safe_display(str(self.store.path),220)} · {len(self.entries)} repositories")
            except InspectionError as e:
                self.status.set(str(e))
        for k,e in self.entries.items():
            r=self.results.get(k)
            latest=r.release.tag if r and r.release else e.latest
            label=r.status if r else "Not checked in this session"
            self.tree.insert("","end",iid=k,values=(e.repo.owner+"/"+e.repo.name,e.fetched or "—",latest or "—",label),
                             tags=(("good",) if r.allowed else ("blocked",)) if r else ())
        if sel and sel[0] in self.entries:
            self.tree.selection_set(sel[0])
        self.selection()

    def selection(self):
        e=self.selected()
        r=self.results.get(e.key) if e else None
        self.detail.set(r.detail if r else "Choose a repository and check its public release metadata.")
        ready=self.store is not None and self.worker is None
        for c in (self.new,self.open_button):
            c.configure(state="normal" if self.worker is None else "disabled")
        for c in (self.entry,self.add_button):
            c.configure(state="normal" if ready else "disabled")
        self.remove_button.configure(state="normal" if ready and e else "disabled")
        self.check_one.configure(state="normal" if ready and e else "disabled")
        self.check_all.configure(state="normal" if ready and self.entries else "disabled")
        self.fetch_button.configure(state="normal" if ready and r and r.allowed and r.release else "disabled")
        self.stop_button.configure(state="normal" if self.worker else "disabled")
        self.recheck_button.configure(state="normal" if ready and e and e.fetched and e.destination else "disabled")

    def start(self,all_entries):
        if self.worker is not None or not self.store:
            return
        e=self.selected()
        entries=list(self.entries.values()) if all_entries else [e] if e else []
        if not entries:
            return
        for item in entries:
            self.results.pop(item.key,None)
        self.cancel=threading.Event()
        self.worker=threading.Thread(target=self.work,args=(self.store,entries,self.cancel),daemon=False)
        self.refresh()
        self.status.set("Checking GitHub release metadata…")
        self.worker.start()

    def work(self,store,entries,cancel):
        try:
            transport=GitHubTransport()
            for e in entries:
                check_cancel(cancel)
                try:
                    result=check(e,store,transport,cancel)
                except InspectionError as err:
                    result=Check(None,"Check failed",str(err),False)
                self.events.put(("result",(e.key,result)))
                # Do not keep requesting public API data after an observed rate limit.
                if result.status=="Check failed" and "rate-limited" in result.detail:
                    break
            self.events.put(("done","Metadata check finished."))
        except Cancelled:
            self.events.put(("done","Check cancelled."))
        except Exception:
            self.events.put(("done","Check stopped. No additional results verified."))

    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.status.set("Cancelling…")
            self.stop_button.configure(state="disabled")

    def poll(self):
        self.timer=None
        while True:
            try:
                kind,value=self.events.get_nowait()
            except queue.Empty:
                break
            if kind=="result":
                k,r=value
                self.results[k]=r
                self.refresh()
            else:
                self.worker=None
                self.cancel=None
                self.refresh()
                self.status.set(value)
                if self.closing:
                    self.win.destroy()
                    return
        self.timer=self.win.after(70,self.poll)

    def open_recheck(self):
        e=self.selected()
        if self.worker or not e or not e.fetched or not e.destination:
            return
        try:
            folder=Path(e.destination)/safe_component(e.repo.name,100)/safe_component(e.fetched,128)
            if not self.app.open_recheck(folder,(e.key,e.fetched),self.store):
                self.status.set("A saved-file recheck is already running.")
        except InspectionError as err:
            self.status.set(str(err))

    def open_fetch(self):
        e=self.selected()
        r=self.results.get(e.key) if e else None
        if self.worker or not r or not r.allowed or not r.release:
            return
        if not self.app.open_watched_fetch(self.store,e,r.release,self):
            self.status.set("Close the existing Fetch window before opening this checked release.")

    def fetched(self,store,release):
        if self.store is store and self.win.winfo_exists():
            # Recheck on next Fetch from this list; the fetched version persists.
            self.results.pop((release.repo.owner+"/"+release.repo.name).lower(),None)
            self.refresh()

    def close(self):
        if self.worker is not None:
            self.closing=True
            self.stop()
            return False
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer=None
        self.win.destroy()
        return True
