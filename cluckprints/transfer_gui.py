# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot Copy & Verify window; all file/network work runs on a worker."""
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .core import Cancelled, InspectionError, safe_display
from .transfer import DirectHTTPS, copy_file, parse_remote, _expected, basic_header
from .fetch import safe_component

LOCAL="Local file / NAS"
HTTPS="HTTPS / WebDAV file"


class TransferWindow:
    def __init__(self,parent,human_size,get_vault=lambda:None):
        self.parent=parent
        self.human_size=human_size
        self.get_vault=get_vault
        self.win=tk.Toplevel(parent)
        self.win.title("CluckPrints — Copy & Verify")
        self.win.geometry("900x650")
        self.win.minsize(720,550)
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        self.mode=tk.StringVar(value=LOCAL)
        self.source=tk.StringVar()
        self.destination=tk.StringVar()
        self.expected=tk.StringVar()
        self.username=tk.StringVar()
        self.password=tk.StringVar()
        self.use_vault=tk.BooleanVar(value=False)
        self.status=tk.StringVar(value="Ready. Nothing is accessed until you choose Copy & verify.")
        self.progress=tk.DoubleVar(value=0)
        self.events=queue.Queue()
        self.worker=None
        self.cancel=None
        self.closing=False
        self.last=0

        box=ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        ttk.Label(box,text="COPY & VERIFY",font=("Segoe UI",22,"bold"),foreground="#e7b66c").pack(anchor="w",pady=(0,12))
        panel=ttk.Frame(box,style="Panel.TFrame",padding=12)
        panel.pack(fill="x")
        panel.columnconfigure(0,weight=1)
        self.modebox=ttk.Combobox(panel,textvariable=self.mode,values=(LOCAL,HTTPS),state="readonly")
        self.modebox.grid(row=0,column=0,columnspan=2,sticky="ew",pady=(0,8))
        self.modebox.bind("<<ComboboxSelected>>",self.mode_changed)
        self.source_label=ttk.Label(panel,text="Source file",style="Panel.TLabel")
        self.source_label.grid(row=1,column=0,sticky="w")
        self.source_entry=ttk.Entry(panel,textvariable=self.source)
        self.source_entry.grid(row=2,column=0,sticky="ew",pady=(4,8))
        self.browse=ttk.Button(panel,text="Browse…",command=self.choose_source)
        self.browse.grid(row=2,column=1,padx=(8,0),pady=(4,8))
        self.auth=ttk.Frame(panel,style="Panel.TFrame")
        self.auth.grid(row=3,column=0,columnspan=2,sticky="ew")
        self.auth.columnconfigure(1,weight=1)
        self.auth.columnconfigure(3,weight=1)
        ttk.Label(self.auth,text="Username (optional)",style="Panel.TLabel").grid(row=0,column=0,sticky="w")
        self.user_entry=ttk.Entry(self.auth,textvariable=self.username)
        self.user_entry.grid(row=0,column=1,sticky="ew",padx=(8,12))
        ttk.Label(self.auth,text="Password",style="Panel.TLabel").grid(row=0,column=2,sticky="w")
        self.password_entry=ttk.Entry(self.auth,textvariable=self.password,show="•")
        self.password_entry.grid(row=0,column=3,sticky="ew",padx=(8,0))
        self.mode_note=ttk.Label(panel,style="Muted.TLabel",wraplength=730)
        self.mode_note.grid(row=4,column=0,columnspan=2,sticky="w",pady=(8,0))

        verify=ttk.Frame(box,style="Panel.TFrame",padding=12)
        verify.pack(fill="x",pady=12)
        verify.columnconfigure(0,weight=1)
        ttk.Label(verify,text="Expected SHA-256 or SHA-512 (optional)",style="Panel.TLabel").grid(row=0,column=0,columnspan=2,sticky="w")
        self.hash_entry=ttk.Entry(verify,textvariable=self.expected)
        self.hash_entry.grid(row=1,column=0,columnspan=2,sticky="ew",pady=(4,12))
        ttk.Label(verify,text="Destination root (new file.verified folder)",style="Panel.TLabel").grid(row=2,column=0,columnspan=2,sticky="w")
        self.dest_entry=ttk.Entry(verify,textvariable=self.destination)
        self.dest_entry.grid(row=3,column=0,sticky="ew",pady=(4,0))
        self.dest_browse=ttk.Button(verify,text="Choose folder…",command=self.choose_destination)
        self.dest_browse.grid(row=3,column=1,padx=(8,0),pady=(4,0))
        self.vault_check=ttk.Checkbutton(verify,text="Compare and remember in selected Vault (local history)",variable=self.use_vault)
        self.vault_check.grid(row=4,column=0,columnspan=2,sticky="w",pady=(10,0))

        row=ttk.Frame(box)
        row.pack(fill="x",pady=(0,10))
        self.leds=[]
        for title in ("Source","Staging","Destination"):
            led=tk.Label(row,text="●  "+title,fg="#777780",bg="#15151a",font=("Segoe UI",11,"bold"))
            led.pack(side="left",padx=(0,22))
            self.leds.append(led)
        self.start_button=ttk.Button(row,text="Copy & verify",style="Accent.TButton",command=self.start)
        self.start_button.pack(side="right")
        self.stop_button=ttk.Button(row,text="Cancel",command=self.stop,state="disabled")
        self.stop_button.pack(side="right",padx=(0,8))
        ttk.Progressbar(box,maximum=100,variable=self.progress).pack(fill="x")
        ttk.Label(box,textvariable=self.status,wraplength=760).pack(anchor="w",pady=(8,4))
        ttk.Label(box,text="Checksums verify observed bytes, not file safety or publisher identity.",foreground="#a9a7ae").pack(anchor="w")
        self.controls=(self.source_entry,self.browse,self.user_entry,self.password_entry,
                       self.hash_entry,self.dest_entry,self.dest_browse,self.vault_check,self.start_button)
        self.update_mode()
        self.refresh_vault()
        self.timer=self.win.after(70,self.poll)

    def mode_changed(self,*_):
        self.source.set("")
        self.username.set("")
        self.password.set("")
        self.update_mode()

    def update_mode(self):
        if self.mode.get()==HTTPS:
            self.source_label.configure(text="Exact HTTPS file URL")
            self.browse.configure(state="disabled")
            self.auth.grid()
            self.mode_note.configure(text="HTTPS GET only, same-origin redirects. Direct route, not a VPN lock. Without a checksum, the source is read twice.")
        else:
            self.source_label.configure(text="Local or NAS source file")
            self.browse.configure(state="normal")
            self.auth.grid_remove()
            self.mode_note.configure(text="Read-only source; network-mounted files are accessed through the operating system. Original bytes are re-read before publishing.")

    def refresh_vault(self):
        if self.worker is None:
            available=self.get_vault() is not None
            self.vault_check.configure(state="normal" if available else "disabled")
            if not available:
                self.use_vault.set(False)

    def choose_source(self):
        path=filedialog.askopenfilename(parent=self.win,title="Choose a local or NAS source file")
        if path:
            self.source.set(path)

    def choose_destination(self):
        path=filedialog.askdirectory(parent=self.win,title="Choose the destination root",mustexist=True)
        if path:
            self.destination.set(path)

    def start(self):
        if self.worker is not None:
            return
        src=self.source.get()
        dst=self.destination.get()
        if not src or not dst:
            self.status.set("Choose a source file and destination folder.")
            return
        expected=self.expected.get()
        remote=None
        user,password=self.username.get(),self.password.get()
        vault=self.get_vault() if self.use_vault.get() else None
        try:
            _expected(expected)
            if self.mode.get()==HTTPS:
                remote=parse_remote(src)
                basic_header(user,password)  # validate before starting the job
                if remote.has_query and vault:
                    raise InspectionError("Query-string URLs cannot be retained in Vault.")
                name=remote.name
            else:
                name=safe_component(Path(src).name,140)
        except (InspectionError,ValueError) as e:
            self.status.set(str(e))
            return
        final=Path(dst)/(name+".verified")
        if not messagebox.askyesno("Copy & verify",
            ("Read the selected file from "+remote.origin+"?"+("\nWithout a supplied checksum, two GET requests are needed." if not expected.strip() else "") if remote else "Read the selected source file twice?")
            +"\n\nSave verified copy to:\n"+safe_display(str(final),300)
            +("\n\nRemember fingerprint in this unencrypted Vault:\n"+safe_display(str(vault.path),240) if vault else "")
            +"\n\nNo file is executed. No existing destination is overwritten.",parent=self.win):
            return
        self.use_vault.set(False)
        self.password.set("")
        self.progress.set(0)
        self.status.set("Checking source…")
        for led in self.leds:
            led.configure(fg="#777780")
        self.cancel=threading.Event()
        self.last=0
        for control in self.controls:
            control.configure(state="disabled")
        self.modebox.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.worker=threading.Thread(target=self.work,args=(src,dst,expected,remote,user,password,vault,self.cancel),daemon=False)
        self.worker.start()

    def work(self,src,dst,expected,remote,user,password,vault,cancel):
        def progress(phase,name,done,total):
            now=time.monotonic()
            if now-self.last>=.12 or done==total:
                self.last=now
                self.events.put(("progress",(phase,done,total)))
        try:
            transport=DirectHTTPS(remote,user,password) if remote else None
            result=copy_file(src,dst,expected,remote=remote,transport=transport,cancel=cancel,progress=progress,vault=vault)
            self.events.put(("result",result))
        except Cancelled:
            self.events.put(("error","Cancelled. No completed transfer was published."))
        except InspectionError as e:
            self.events.put(("error",str(e)))
        except Exception:
            # Never include raw URL, password, filesystem error or traceback.
            self.events.put(("error","Copy failed. Check source, connection and destination permissions."))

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
            if kind=="progress":
                phase,done,total=value
                self.progress.set(100*done/total if total else 0)
                self.status.set(f"{phase} · {self.human_size(done)}"+(" / "+self.human_size(total) if total else ""))
                continue
            self.worker=None
            self.cancel=None
            for control in self.controls:
                control.configure(state="normal")
            self.modebox.configure(state="readonly")
            self.stop_button.configure(state="disabled")
            self.update_mode()
            self.refresh_vault()
            if kind=="result":
                for led in self.leds:
                    led.configure(fg="#9cdaa8")
                self.progress.set(100)
                self.status.set("Complete · "+value.evidence+" · destination identical\n"+safe_display(str(value.folder),300))
            else:
                self.progress.set(0)
                self.status.set(value)
            if self.closing:
                self.win.destroy()
                return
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
