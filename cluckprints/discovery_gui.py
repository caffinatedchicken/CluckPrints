# SPDX-License-Identifier: GPL-3.0-or-later
"""In-session GitHub discovery. Only Search/Top 10 starts a metadata request."""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .core import Cancelled, InspectionError
from .discovery import CATEGORIES, SORTS, search, search_url, similar_names, open_project
from .layout import keep_dialog_minimum
from .fetch import GitHubTransport


class DiscoveryWindow:
    def __init__(self,app):
        self.app=app
        self.win=tk.Toplevel(app.root)
        self.win.title("CluckPrints — Discovery")
        self.win.geometry("1080x620")
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        self.words=tk.StringVar()
        self.category=tk.StringVar(value="Any")
        self.order=tk.StringVar(value=SORTS[0])
        self.archived=tk.BooleanVar(value=False)
        self.summary=tk.StringVar(value="Enter keywords or select a category. Nothing has connected.")
        self.detail=tk.StringVar(value="Select a result to inspect its public repository metadata.")
        self.rows={}
        self.similar=set()
        self.worker=None
        self.cancel=None
        self.closing=False
        self.events=queue.Queue()
        box=ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        box.columnconfigure(0,weight=1)
        box.rowconfigure(2,weight=1)
        ttk.Label(box,text="CLUCK DISCOVERY",font=("Segoe UI",22,"bold"),foreground="#e7b66c").grid(row=0,column=0,sticky="w",pady=(0,12))
        panel=ttk.Frame(box,style="Panel.TFrame",padding=12)
        panel.grid(row=1,column=0,sticky="ew")
        panel.columnconfigure(0,weight=1)
        ttk.Label(panel,text="Public GitHub search · keywords are sent to GitHub only on request",style="Panel.TLabel",wraplength=680).grid(row=0,column=0,columnspan=3,sticky="w")
        self.entry=ttk.Entry(panel,textvariable=self.words)
        self.entry.grid(row=1,column=0,sticky="ew",pady=6)
        self.search_button=ttk.Button(panel,text="Search",style="Accent.TButton",command=lambda:self.start(False))
        self.search_button.grid(row=1,column=1,padx=8,pady=6)
        self.top_button=ttk.Button(panel,text="Top 10 by stars",command=lambda:self.start(True))
        self.top_button.grid(row=1,column=2,pady=6)
        self.entry.bind("<Return>",lambda _:self.start(False))
        filters=ttk.Frame(panel,style="Panel.TFrame")
        filters.grid(row=2,column=0,columnspan=3,sticky="ew")
        self.category_box=ttk.Combobox(filters,textvariable=self.category,values=tuple(CATEGORIES),state="readonly",width=19)
        self.category_box.pack(side="left",padx=(0,8))
        self.sort_box=ttk.Combobox(filters,textvariable=self.order,values=SORTS,state="readonly",width=19)
        self.sort_box.pack(side="left",padx=(0,8))
        self.archive_check=ttk.Checkbutton(filters,text="Include archived",variable=self.archived)
        self.archive_check.pack(side="left")
        self.status_label=ttk.Label(panel,textvariable=self.summary,style="Muted.TLabel",wraplength=680)
        self.status_label.grid(row=3,column=0,columnspan=3,sticky="w",pady=(8,0))
        table=ttk.Frame(box,style="Panel.TFrame",padding=12)
        table.grid(row=2,column=0,sticky="nsew",pady=12)
        table.columnconfigure(0,weight=1)
        table.rowconfigure(0,weight=1)
        self.tree=ttk.Treeview(table,columns=("repo","category","stars","pushed","status","license"),show="headings",selectmode="browse",height=4)
        for col,title,w,minimum in (("repo","Repository",280,140),("category","Topic category",145,105),("stars","Stars",90,75),
                ("pushed","Last push",110,95),("status","Repository state",160,120),("license","License (reported)",120,105)):
            self.tree.heading(col,text=title)
            self.tree.column(col,width=w,minwidth=minimum,anchor="e" if col=="stars" else "w")
        for c,(_,color) in CATEGORIES.items():
            self.tree.tag_configure(c,foreground=color)
        y=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        x=ttk.Scrollbar(table,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        y.grid(row=0,column=1,sticky="ns")
        x.grid(row=1,column=0,sticky="ew")
        self.tree.bind("<<TreeviewSelect>>",lambda _:self.selection())
        self.detail_label=ttk.Label(box,textvariable=self.detail,wraplength=680)
        self.detail_label.grid(row=3,column=0,sticky="ew")
        controls=ttk.Frame(box)
        controls.grid(row=4,column=0,sticky="ew",pady=(8,0))
        self.stop_button=ttk.Button(controls,text="Cancel",command=self.stop)
        self.stop_button.pack(side="left")
        self.fetch_button=ttk.Button(controls,text="Prepare Fetch…",style="Accent.TButton",command=lambda:self.handoff(False))
        self.fetch_button.pack(side="right")
        self.watch_button=ttk.Button(controls,text="Prepare subscription…",command=lambda:self.handoff(True))
        self.watch_button.pack(side="right",padx=(0,8))
        self.project_button=ttk.Button(controls,text="Open project on GitHub…",command=self.visit)
        self.project_button.pack(side="right",padx=(0,8))
        self.disclaimer=ttk.Label(box,text="Stars, topics and repository metadata are not reviews or safety checks. No files downloaded. Search limits apply.",foreground="#a9a7ae",wraplength=680)
        self.disclaimer.grid(row=5,column=0,sticky="w",pady=(6,0))
        self.refresh_buttons()
        keep_dialog_minimum(self.win,box,800,520,self.summary,self.detail,fit_width=True)
        self.timer=self.win.after(70,self.poll)

    def selected(self):
        sel=self.tree.selection()
        return self.rows.get(sel[0]) if sel else None

    def refresh_buttons(self):
        busy=self.worker is not None
        row=self.selected()
        for widget in (self.entry,self.archive_check,self.search_button,self.top_button):
            widget.configure(state="disabled" if busy else "normal")
        for widget in (self.category_box,self.sort_box):
            widget.configure(state="disabled" if busy else "readonly")
        for widget in (self.fetch_button,self.watch_button,self.project_button):
            widget.configure(state="normal" if row and not busy else "disabled")
        self.stop_button.configure(state="normal" if busy else "disabled")

    def selection(self):
        row=self.selected()
        if row:
            caution=" · Similar name in these results; check owner." if row.key in self.similar else ""
            self.detail.set(f"{row.repo.owner}/{row.repo.name} · Created {row.created} · Last push {row.pushed} · {row.license}{caution}\n{row.description}")
        else:
            self.detail.set("Select a result to inspect its public repository metadata.")
        self.refresh_buttons()

    def start(self,top):
        if self.worker is not None:
            return
        if top:
            self.order.set(SORTS[0])
        args=(self.words.get(),self.category.get(),self.order.get(),self.archived.get(),top)
        try:
            search_url(*args)
        except InspectionError as e:
            self.summary.set(str(e))
            return
        self.rows.clear()
        self.similar.clear()
        self.tree.delete(*self.tree.get_children())
        self.selection()
        self.cancel=threading.Event()
        self.worker=threading.Thread(target=self.work,args=(args,self.cancel),daemon=False)
        self.summary.set("Searching public GitHub repositories…")
        self.refresh_buttons()
        self.worker.start()

    def work(self,args,cancel):
        try:
            self.events.put(("result",search(*args,cancel=cancel,transport=GitHubTransport())))
        except Cancelled:
            self.events.put(("error","Search cancelled. No results retained."))
        except InspectionError as e:
            self.events.put(("error",str(e)))
        except Exception:
            self.events.put(("error","Could not complete the search."))

    def show(self,result):
        self.rows={r.key:r for r in result.repositories}
        self.similar=similar_names(result.repositories)
        for r in result.repositories:
            state=("Archived" if r.archived else "Not archived") + (" · Fork" if r.fork else "")
            if r.key in self.similar:
                state+=" · Similar name"
            self.tree.insert("","end",iid=r.key,values=(r.repo.owner+"/"+r.repo.name,
                "Other" if r.category=="Any" else r.category,f"{r.stars:,}",r.pushed,state,r.license),tags=(r.category,))
        self.summary.set(f"{len(self.rows)} shown · {result.total:,} matching (GitHub estimate)"
            + (f" · {result.skipped} skipped" if result.skipped else "")
            + (" · Incomplete GitHub results" if result.incomplete else ""))
        if self.rows:
            self.tree.selection_set(next(iter(self.rows)))
        self.selection()

    def visit(self):
        row=self.selected()
        if self.worker is None and row is not None:
            self.summary.set(open_project(row.repo))

    def handoff(self,watch):
        row=self.selected()
        if self.worker is not None or row is None:
            return
        self.summary.set(self.app.prepare_discovery(row.url,watch))

    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.summary.set("Cancelling…")
            self.stop_button.configure(state="disabled")

    def poll(self):
        self.timer=None
        try:
            kind,value=self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            cancelled=self.cancel is not None and self.cancel.is_set()
            self.worker=None
            self.cancel=None
            if self.closing:
                self.win.destroy()
                return
            if cancelled or kind=="error":
                self.summary.set("Search cancelled. No results retained." if cancelled else value)
                self.refresh_buttons()
            else:
                self.show(value)
        self.timer=self.win.after(70,self.poll)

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
