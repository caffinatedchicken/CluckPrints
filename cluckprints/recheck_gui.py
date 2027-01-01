# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit offline saved-release check, separate from the Fetch worker."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .core import Cancelled, InspectionError, safe_display
from .layout import keep_dialog_minimum
from .recheck import verify_saved


class RecheckWindow:
    def __init__(self,parent,get_vault,folder="",expected=None,watch=None):
        self.win=tk.Toplevel(parent)
        self.win.title("CluckPrints — Verify existing files")
        self.win.geometry("1000x520")
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        self.path=tk.StringVar(value=str(folder))
        self.info=tk.StringVar(value="Choose a completed GitHub Fetch version folder.")
        self.status=tk.StringVar(value="Ready · offline · no files or history changed.")
        self.progress=tk.DoubleVar(value=0)
        self.get_vault=get_vault
        self.expected=expected
        self.watch=watch
        self.worker=None
        self.cancel=None
        self.events=queue.Queue()
        self.closing=False
        self.result=None

        box=ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        box.columnconfigure(0,weight=1)
        box.rowconfigure(2,weight=1)
        ttk.Label(box,text="VERIFY EXISTING FILES",font=("Segoe UI",22,"bold"),
                  foreground="#e7b66c").grid(row=0,column=0,sticky="w",pady=(0,12))
        panel=ttk.Frame(box,style="Panel.TFrame",padding=12)
        panel.grid(row=1,column=0,sticky="ew")
        panel.columnconfigure(0,weight=1)
        ttk.Label(panel,text="Saved release folder (contains CluckPrints-report.json)",
                  style="Panel.TLabel").grid(row=0,column=0,columnspan=3,sticky="w")
        self.entry=ttk.Entry(panel,textvariable=self.path)
        self.entry.grid(row=1,column=0,sticky="ew",pady=(6,0))
        self.browse=ttk.Button(panel,text="Choose folder…",command=self.choose)
        self.browse.grid(row=1,column=1,padx=8,pady=(6,0))
        self.go=ttk.Button(panel,text="Verify offline",style="Accent.TButton",command=self.start)
        self.go.grid(row=1,column=2,pady=(6,0))
        ttk.Label(panel,textvariable=self.info,style="Muted.TLabel",wraplength=680).grid(
            row=2,column=0,columnspan=3,sticky="w",pady=(8,0))

        table=ttk.Frame(box,style="Panel.TFrame",padding=12)
        table.grid(row=2,column=0,sticky="nsew",pady=12)
        table.columnconfigure(0,weight=1)
        table.rowconfigure(0,weight=1)
        self.tree=ttk.Treeview(table,columns=("name","result","evidence"),show="headings",height=3)
        for key,title,width,minimum in (("name","Saved file",350,140),("result","Result",150,125),
                                         ("evidence","Reference / detail",400,190)):
            self.tree.heading(key,text=title)
            self.tree.column(key,width=width,minwidth=minimum,stretch=key!="result")
        y=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        x=ttk.Scrollbar(table,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        y.grid(row=0,column=1,sticky="ns")
        x.grid(row=1,column=0,sticky="ew")
        self.tree.tag_configure("match",foreground="#9cdaa8")
        self.tree.tag_configure("failed",foreground="#ff9292")

        foot=ttk.Frame(box)
        foot.grid(row=3,column=0,sticky="ew")
        foot.columnconfigure(0,weight=1)
        self.progressbar=ttk.Progressbar(foot,maximum=100,variable=self.progress)
        self.progressbar.grid(row=0,column=0,columnspan=2,sticky="ew")
        self.status_label=ttk.Label(foot,textvariable=self.status,wraplength=600)
        self.status_label.grid(row=1,column=0,sticky="ew",pady=(6,0))
        self.stop=ttk.Button(foot,text="Cancel",command=self.stop_job,state="disabled")
        self.stop.grid(row=1,column=1,sticky="e",pady=(6,0))
        self.disclaimer=ttk.Label(foot,text="Only report-listed files are checked. A local report can be altered; a match is not a safety verdict.",
                                 foreground="#a9a7ae",wraplength=680)
        self.disclaimer.grid(row=2,column=0,columnspan=2,sticky="w",pady=(6,0))
        self.path.trace_add("write",self.changed)
        self.changed()
        keep_dialog_minimum(self.win,box,800,400,self.info,self.status)
        self.timer=self.win.after(70,self.poll)

    def changed(self,*_):
        if self.worker is None:
            self.result=None
            self.tree.delete(*self.tree.get_children())
            self.progress.set(0)
            self.status.set("Ready · offline · no files or history changed.")
            self.go.configure(state="normal" if self.path.get().strip() else "disabled")
            self.info.set("Checks the saved report and any connected Vault baseline."
                          + (" Recorded Watch metadata is also checked." if self.watch else ""))

    def choose(self):
        folder=filedialog.askdirectory(parent=self.win,title="Choose the saved version folder",mustexist=True)
        if folder:
            self.path.set(folder)

    def start(self):
        if self.worker is not None or not self.path.get().strip():
            return
        self.changed()
        self.cancel=threading.Event()
        self.worker=threading.Thread(target=self.work,
            args=(self.path.get(),self.cancel,self.get_vault()),daemon=False)
        self.status.set("Rechecking saved files…")
        self.set_busy(True)
        self.worker.start()

    def set_busy(self,busy):
        for widget in (self.entry,self.browse,self.go):
            widget.configure(state="disabled" if busy else "normal")
        self.stop.configure(state="normal" if busy else "disabled")

    def work(self,folder,cancel,vault):
        def progress(done,total,name):
            self.events.put(("progress",(done,total,name)))
        try:
            self.events.put(("result",verify_saved(folder,cancel,progress,vault,self.expected,self.watch)))
        except Cancelled:
            self.events.put(("error","Cancelled. No complete verification result."))
        except InspectionError as e:
            self.events.put(("error",str(e)))
        except Exception:
            self.events.put(("error","Could not complete the saved-file check. Nothing modified."))

    def stop_job(self):
        if self.cancel:
            self.cancel.set()
            self.stop.configure(state="disabled")
            self.status.set("Cancelling…")

    def poll(self):
        self.timer=None
        while True:
            try:
                kind,value=self.events.get_nowait()
            except queue.Empty:
                break
            if kind=="progress":
                done,total,name=value
                self.progress.set(100*done/total if total else 0)
                self.status.set(f"Checked {done}/{total} · "+safe_display(name,100))
                continue
            cancelled=self.cancel is not None and self.cancel.is_set()
            self.worker=None
            self.cancel=None
            if self.closing:
                self.win.destroy()
                return
            self.set_busy(False)
            if cancelled or kind=="error":
                self.progress.set(0)
                self.status.set("Cancelled. No complete verification result." if cancelled else value)
                continue
            self.result=value
            self.info.set(f"{value.repository} · {value.tag}" +
                          (" · recorded Watch metadata matched" if value.watch_checked else ""))
            for r in value.results:
                self.tree.insert("","end",values=(r.name,r.status,r.detail),
                                 tags=("match" if r.matched else "failed",))
            self.progress.set(100)
            total=len(value.results)
            self.status.set(f"{value.matched}/{total} match · {total-value.matched} failed · all files and history left unchanged.")
        self.timer=self.win.after(70,self.poll)

    def close(self):
        if self.worker is not None:
            self.closing=True
            self.stop_job()
            return False
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer=None
        self.win.destroy()
        return True
