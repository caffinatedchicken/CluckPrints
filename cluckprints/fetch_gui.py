# SPDX-License-Identifier: GPL-3.0-or-later
"""User-initiated network and verified destination workflow."""
from pathlib import Path
from urllib.parse import quote
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .core import Cancelled, InspectionError, safe_display
from .layout import keep_dialog_minimum
from .fetch import (GitHubTransport, find_release, parse_repo, transfer_release,
                    MAX_ASSET, MAX_SELECTED, MANIFESTS, SUFFIXES)


class FetchWindow:
    def __init__(self,parent,human_size,get_vault=lambda:None,pinned=None,on_complete=None,watch_path=None,open_recheck=None,watch=None):
        self.parent=parent
        self.human_size=human_size
        self.get_vault=get_vault
        self.pinned=pinned
        self.on_complete=on_complete
        self.watch_path=watch_path
        self.open_recheck=open_recheck
        self.watch=watch
        self.use_vault=tk.BooleanVar(master=parent,value=False)
        self.win=tk.Toplevel(parent)
        self.win.title("CluckPrints — Fetch & Verify")
        self.win.geometry("1000x660")
        self.win.configure(bg="#15151a")
        self.win.protocol("WM_DELETE_WINDOW",self.close)

        self.url=tk.StringVar()
        self.destination=tk.StringVar()
        self.summary=tk.StringVar(value="No network connection until you choose Find release.")
        self.status=tk.StringVar(value="Ready")
        self.progress=tk.DoubleVar(value=0)
        self.events=queue.Queue()
        self.release=None
        self.worker=None
        self.cancel=None
        self.last=0.0
        self.closing=False

        box=ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        # Only the scrollable asset list gets spare height. Fixed controls
        # below it must not be squeezed out by the Treeview request.
        box.columnconfigure(0,weight=1)
        box.rowconfigure(2,weight=1)
        head=ttk.Frame(box)
        head.grid(row=0,column=0,sticky="ew",pady=(0,12))
        tk.Label(head,text="FETCH & VERIFY",font=("Segoe UI",22,"bold"),
                 fg="#e7b66c",bg="#15151a").pack(side="left")
        tk.Label(head,text="PUBLIC GITHUB  /  EXPLICIT HTTPS",font=("Segoe UI",10,"bold"),
                 fg="#a9a7ae",bg="#15151a").pack(side="right",pady=8)
        row=ttk.Frame(box,style="Panel.TFrame",padding=12)
        row.grid(row=1,column=0,sticky="ew")
        row.columnconfigure(0,weight=1)
        ttk.Label(row,text="GitHub repository or exact release URL",style="Panel.TLabel").grid(row=0,column=0,columnspan=2,sticky="w")
        self.entry=ttk.Entry(row,textvariable=self.url)
        self.entry.grid(row=1,column=0,sticky="ew",pady=(5,8))
        self.find=ttk.Button(row,text="Find release",style="Accent.TButton",command=self.lookup)
        self.find.grid(row=1,column=1,padx=(8,0),pady=(5,8))
        ttk.Label(row,textvariable=self.summary,style="Muted.TLabel",wraplength=680).grid(row=2,column=0,columnspan=2,sticky="w")
        self.entry.bind("<Return>",lambda _:self.lookup())

        listbox=ttk.Frame(box,style="Panel.TFrame",padding=12)
        listbox.grid(row=2,column=0,sticky="nsew",pady=12)
        ttk.Label(listbox,text="Select release files (checksum assets included automatically)",style="Panel.TLabel").pack(anchor="w",pady=(0,8))
        pane=ttk.Frame(listbox,style="Panel.TFrame")
        pane.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(pane,columns=("name","size","reference"),show="headings",selectmode="extended",height=2)
        for col,title,width in (("name","Asset",420),("size","Size",120),("reference","Published reference",270)):
            self.tree.heading(col,text=title)
            self.tree.column(col,width=width,minwidth=100,stretch=col!="size")
        self.tree.column("size",anchor="e")
        self.tree.tag_configure("ref",foreground="#a9a7ae")
        self.tree.tag_configure("limit",foreground="#ff9292")
        sc=ttk.Scrollbar(pane,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=sc.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        sc.grid(row=0,column=1,sticky="ns")
        pane.columnconfigure(0,weight=1)
        pane.rowconfigure(0,weight=1)
        self.tree.bind("<<TreeviewSelect>>",lambda _:self.refresh_buttons())
        self.select_all=ttk.Button(listbox,text="Select payloads",command=self.pick_payloads,state="disabled")
        self.select_all.pack(anchor="w",pady=(8,0))

        out=ttk.Frame(box,style="Panel.TFrame",padding=12)
        out.grid(row=3,column=0,sticky="ew")
        out.columnconfigure(0,weight=1)
        ttk.Label(out,text="Destination root (new repository/version folder)",style="Panel.TLabel").grid(row=0,column=0,columnspan=3,sticky="w")
        self.dest=ttk.Entry(out,textvariable=self.destination)
        self.dest.grid(row=1,column=0,sticky="ew",pady=(5,0))
        self.browse=ttk.Button(out,text="Choose folder…",command=self.choose)
        self.browse.grid(row=1,column=1,padx=(8,0),pady=(5,0))
        self.go=ttk.Button(out,text="Fetch & verify",style="Accent.TButton",command=self.transfer,state="disabled")
        self.go.grid(row=1,column=2,padx=(8,0),pady=(5,0))
        self.vault_check=ttk.Checkbutton(out,text="Compare and remember in selected Vault (local history)",variable=self.use_vault)
        self.vault_check.grid(row=2,column=0,columnspan=3,sticky="w",pady=(8,0))
        self.recheck_button=ttk.Button(out,text="Verify existing files…",command=self.recheck)
        self.recheck_button.grid(row=3,column=0,columnspan=3,sticky="w",pady=(6,0))
        self.destination.trace_add("write",lambda *_:self.refresh_buttons())
        self.url.trace_add("write",self.input_changed)
        foot=ttk.Frame(box)
        foot.grid(row=4,column=0,sticky="ew",pady=(12,0))
        self.progressbar=ttk.Progressbar(foot,maximum=100,variable=self.progress)
        self.progressbar.pack(fill="x")
        statusrow=ttk.Frame(foot)
        statusrow.pack(fill="x",pady=(6,0))
        statusrow.columnconfigure(0,weight=1)
        self.status_label=ttk.Label(statusrow,textvariable=self.status,wraplength=520)
        self.status_label.grid(row=0,column=0,sticky="ew",padx=(0,8))
        self.stop=ttk.Button(statusrow,text="Cancel",command=self.cancel_job,state="disabled")
        self.stop.grid(row=0,column=1,sticky="e")
        self.disclaimer=ttk.Label(foot,text="Staged temporarily, copied only on checksum match; re-read at destination. No safety verdict.",
                 foreground="#a9a7ae",wraplength=680)
        self.disclaimer.pack(fill="x",pady=(5,0))
        self.refresh_buttons()
        if self.pinned is not None:
            self.url.set("https://github.com/"+pinned.repo.owner+"/"+pinned.repo.name+"/releases/tag/"+quote(pinned.tag,safe=""))
            self.show_release(pinned)
            self.pick_payloads()
            self.entry.configure(state="disabled")
            self.find.configure(state="disabled")
        keep_dialog_minimum(self.win,box,800,540,self.summary,self.status)
        self.poll_timer=self.win.after(70,self.poll)
        self.entry.focus_set()

    def input_changed(self,*_):
        if self.worker is None:
            self.release=None
            self.tree.delete(*self.tree.get_children())
            self.summary.set("Choose Find release to contact GitHub.")
            self.refresh_buttons()

    def selected(self):
        if self.release is None:
            return []
        chosen=set(self.tree.selection())
        return [a for a in self.release.assets if str(a.id) in chosen and not a.reference]

    def refresh_buttons(self):
        enabled=self.worker is None and self.release is not None
        self.select_all.configure(state="normal" if enabled else "disabled")
        if self.worker is None:
            has_vault=self.get_vault() is not None
            self.vault_check.configure(state="normal" if has_vault else "disabled")
            if not has_vault:
                self.use_vault.set(False)
        count=len(self.selected())
        good=enabled and 0<count<=MAX_SELECTED and bool(self.destination.get().strip())
        self.go.configure(state="normal" if good else "disabled")

    def pick_payloads(self):
        if self.release:
            ids=[str(a.id) for a in self.release.assets if not a.reference and a.size<=MAX_ASSET]
            self.tree.selection_set(ids[:MAX_SELECTED])
            if len(ids)>MAX_SELECTED:
                self.status.set("Selected first 25 payloads. You may adjust the selection.")

    def recheck(self):
        if self.worker is not None or self.open_recheck is None:
            return
        dest=self.destination.get().strip()
        release=self.release
        folder=Path(dest)/release.repo.name/release.tag if dest and release else ""
        expected=((release.repo.owner+"/"+release.repo.name).lower(),release.tag) if release else None
        if not self.open_recheck(folder,expected,self.watch):
            self.status.set("A saved-file recheck is already running.")

    def choose(self):
        path=filedialog.askdirectory(parent=self.win,title="Choose the destination root",mustexist=True)
        if path:
            self.destination.set(path)

    def set_busy(self,yes):
        for c in (self.entry,self.find,self.dest,self.browse,self.vault_check,self.recheck_button):
            c.configure(state="disabled" if yes or (self.pinned is not None and c in (self.entry,self.find)) else "normal")
        self.stop.configure(state="normal" if yes else "disabled")
        if yes:
            self.go.configure(state="disabled")
            self.select_all.configure(state="disabled")
        else:
            self.refresh_buttons()

    def lookup(self):
        if self.worker is not None or self.pinned is not None:
            return
        try:
            repo=parse_repo(self.url.get())
        except InspectionError as e:
            self.status.set(str(e))
            return
        self.release=None
        self.tree.delete(*self.tree.get_children())
        self.summary.set("Looking up public GitHub release…")
        self.status.set("Contacting api.github.com…")
        self.start_worker(lambda cancel: ("release",find_release(repo,GitHubTransport(),cancel)))

    def transfer(self):
        if self.worker is not None or not self.release:
            return
        selected=self.selected()
        if not selected or len(selected)>MAX_SELECTED:
            self.status.set("Select 1–25 payload files.")
            return
        dest=self.destination.get()
        if not dest:
            self.status.set("Choose a destination folder.")
            return
        release=self.release
        vault=self.get_vault() if self.use_vault.get() else None
        if self.use_vault.get() and vault is None:
            self.status.set("Choose an existing Vault first.")
            return
        folder=Path(dest)/release.repo.name/release.tag
        if not messagebox.askyesno("Fetch & verify",
            f"Download {len(selected)} selected payload(s) plus applicable checksums from GitHub?\n\n"
            f"Destination (must not exist):\n{folder}\n\n"
            "Only matching files are copied. Source checksums are not a malware verdict."
            + ("\nVerified payload fingerprints will be retained in this unencrypted Vault:\n"+safe_display(str(vault.path),240) if vault else "")
            + ("\nChecked release metadata will be revalidated and the completed version/destination recorded in this Watchlist:\n"+safe_display(str(self.watch_path),240) if self.watch_path else ""),
            parent=self.win):
            return
        self.status.set("Downloading checksum references and verifying files…")
        ids=[a.id for a in selected]
        def action(cancel):
            transport=GitHubTransport()
            if self.pinned is not None:
                from .watch import confirm_snapshot
                confirm_snapshot(release,transport,cancel)
            return "transfer",transfer_release(release,ids,dest,transport,cancel,self.report_progress,vault=vault)
        self.start_worker(action)
        self.use_vault.set(False) # opt in explicitly for each transfer

    def start_worker(self,action):
        self.cancel=threading.Event()
        self.last=0.0
        self.progress.set(0)
        self.worker=threading.Thread(target=self.work,args=(action,self.cancel),daemon=False)
        self.set_busy(True)
        self.worker.start()

    def report_progress(self,phase,name,done,total):
        now=time.monotonic()
        if now-self.last>=.15 or done==total:
            self.last=now
            self.events.put(("progress",(phase,safe_display(name,90),done,total)))

    def work(self,action,cancel):
        try:
            self.events.put(action(cancel))
        except Cancelled:
            self.events.put(("error","Cancelled. No completed transfer was published."))
        except InspectionError as e:
            self.events.put(("error",str(e)))
        except (OSError,ValueError):
            self.events.put(("error","Could not access a file, destination, or network response. No completed transfer was published."))
        except Exception:
            self.events.put(("error","Fetch failed. No completed transfer was published."))

    def show_release(self,release):
        self.release=release
        self.summary.set(f"{release.repo.owner}/{release.repo.name} · {release.tag} · {release.published[:10]} · {len(release.assets)} assets")
        names={a.name for a in release.assets}
        manifests=any(a.reference and a.name.lower() in MANIFESTS for a in release.assets)
        for a in release.assets:
            label="GitHub SHA-256" if a.digest else "No API digest"
            if a.reference:
                label="Checksum reference · "+label
            elif manifests or any(n.startswith(a.name+".") and n[len(a.name):].lower() in SUFFIXES for n in names):
                label += " + checksum file(s)"
            tags=("ref",) if a.reference else ("limit",) if a.size>MAX_ASSET else ()
            self.tree.insert("", "end",iid=str(a.id),values=(a.name,self.human_size(a.size),label),tags=tags)
        self.status.set("Select files, choose a destination. No file has been downloaded.")
        self.refresh_buttons()

    def cancel_job(self):
        if self.cancel:
            self.cancel.set()
            self.stop.configure(state="disabled")
            self.status.set("Cancelling and cleaning staging…")

    def poll(self):
        self.poll_timer=None
        while True:
            try:
                kind,value=self.events.get_nowait()
            except queue.Empty:
                break
            if kind=="progress":
                phase,name,done,total=value
                self.progress.set(100*done/total if total else 100)
                self.status.set(f"{phase}: {name} · {self.human_size(done)} / {self.human_size(total)}")
                continue
            self.worker=None
            self.cancel=None
            self.set_busy(False)
            if kind=="release":
                self.show_release(value)
            elif kind=="transfer":
                self.progress.set(100)
                self.status.set(f"Complete: {value.files} verified payload(s), {value.references} checksum file(s).")
                self.summary.set("Saved and rechecked: "+safe_display(str(value.folder),350))
                if self.on_complete is not None:
                    try:
                        self.on_complete(self.release,value)
                    except InspectionError as e:
                        self.status.set("Files verified and saved. Watchlist was not updated: "+str(e))
                    except Exception:
                        self.status.set("Files verified and saved. Watchlist was not updated.")
            else:
                self.progress.set(0)
                self.status.set(value)
            if self.closing:
                self.win.destroy()
                return
        self.poll_timer=self.win.after(70,self.poll)

    def close(self):
        if self.worker is not None:
            self.closing=True
            self.cancel_job()
            return False
        if self.poll_timer is not None:
            self.win.after_cancel(self.poll_timer)
            self.poll_timer=None
        self.win.destroy()
        return True
