# SPDX-License-Identifier: GPL-3.0-or-later
"""Native local desktop front end. All file reads run on a worker."""
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .core import Cancelled, InspectionError, compare_hash, fingerprint, safe_display
from .vault import VaultError, local_record
from .reputation import open_report
from .layout import keep_dialog_minimum

BG = "#15151a"
PANEL = "#202129"
FIELD = "#292b34"
INK = "#f4ede0"
MUTED = "#a9a7ae"
GOLD = "#e7b66c"
GREEN = "#9cdaa8"
RED = "#ff9292"
MAX_ROWS = 500


def human_size(n):
    value = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB"):
        if value < 1024 or unit == "EiB":
            return f"{n:,} B" if unit == "B" else f"{value:,.1f} {unit}"
        value /= 1024
    return str(n)


class App:
    def __init__(self, root):
        self.root = root
        root.title("CluckPrints — Every file leaves a print")
        root.geometry("1000x760")
        root.minsize(800, 640)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.path = tk.StringVar()
        self.expected = tk.StringVar()
        self.sha256 = tk.StringVar()
        self.sha512 = tk.StringVar()
        self.file_info = tk.StringVar(value="Choose a file to begin.")
        self.comparison = tk.StringVar(value="No reference checksum supplied.")
        self.archive_status = tk.StringVar(value="ZIP directory preview will appear here.")
        self.status = tk.StringVar(value="Ready")
        self.progress = tk.DoubleVar()
        self.result = None
        self.discovery_window = None
        self.fetch_window = None
        self.transfer_window = None
        self.watch_window = None
        self.recheck_window = None
        self.vault_window = None
        self.vault = None
        self.vault_status = tk.StringVar(value="Vault off · no history retained")
        self.worker = None
        self.cancel = None
        self.events = queue.Queue()
        self.last_progress = 0.0

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Panel.TLabel", background=PANEL, foreground=INK)
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
        style.configure("TButton", background=FIELD, foreground=INK, padding=(12, 8), borderwidth=0)
        style.map("TButton", background=[("active", "#3c3e48"), ("disabled", PANEL)],
                  foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background=GOLD, foreground="#171319")
        style.map("Accent.TButton", background=[("active", "#f7cb8d"), ("disabled", FIELD)],
                  foreground=[("disabled", MUTED)])
        style.configure("TEntry", fieldbackground=FIELD, foreground=INK, insertcolor=INK, borderwidth=0, padding=7)
        style.map("TEntry", fieldbackground=[("readonly", FIELD), ("disabled", PANEL)],
                  foreground=[("disabled", MUTED), ("readonly", INK)])
        # clam uses a light readonly combobox field by default; set every
        # state and the separate (classic Tk) popup list explicitly.
        style.configure("TCombobox",fieldbackground=FIELD,background=FIELD,foreground=INK,
                        arrowcolor=GOLD,bordercolor="#50525c",lightcolor=FIELD,darkcolor=FIELD,
                        selectbackground="#5f4755",selectforeground=INK,padding=(7,5))
        style.map("TCombobox",
                  fieldbackground=[("disabled",PANEL),("readonly",FIELD)],
                  foreground=[("disabled",MUTED),("readonly",INK)],
                  background=[("disabled",PANEL),("pressed","#3c3e48"),("active","#3c3e48")],
                  arrowcolor=[("disabled",MUTED),("readonly",GOLD)],
                  bordercolor=[("focus",GOLD),("!focus","#50525c")],
                  selectbackground=[("readonly","#5f4755")],
                  selectforeground=[("readonly",INK)])
        for option,value in (("background",FIELD),("foreground",INK),
                             ("selectBackground","#5f4755"),("selectForeground",INK),
                             ("font",("Segoe UI",10)),("selectBorderWidth",0)):
            root.option_add("*ComboboxPopdown*Listbox."+option,value,80)
        style.configure("TProgressbar", troughcolor=FIELD, background=GOLD, borderwidth=0)
        style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=INK, rowheight=25)
        style.configure("Treeview.Heading", background=PANEL, foreground=GOLD, font=("Segoe UI", 10, "bold"))
        style.map("Treeview", background=[("selected", "#5f4755")], foreground=[("selected", INK)])

        outer = ttk.Frame(root, padding=20)
        outer.pack(fill="both", expand=True)
        # Only the scrollable archive expands; fixed controls and the footer
        # must keep their requested size even when the window is shortened.
        outer.columnconfigure(0,weight=1)
        outer.rowconfigure(3,weight=1)
        header = ttk.Frame(outer)
        header.grid(row=0,column=0,sticky="ew",pady=(0,15))
        tk.Label(header, text="CLUCKPRINTS", font=("Segoe UI", 23, "bold"),
                 fg=GOLD, bg=BG).pack(side="left")
        ttk.Button(header,text="Fetch & Verify…",command=self.open_fetch).pack(side="right",padx=(12,0))
        ttk.Button(header,text="Watch…",command=self.open_watch).pack(side="right",padx=(6,0))
        ttk.Button(header,text="Copy & Verify…",command=self.open_transfer).pack(side="right",padx=(6,0))
        ttk.Button(header,text="Vault…",command=self.open_vault).pack(side="right",padx=(6,0))
        self.discovery_button=ttk.Button(header,text="Discover…",command=self.open_discovery)
        self.discovery_button.pack(side="right",padx=(12,0))

        self.input_panel = ttk.Frame(outer, style="Panel.TFrame", padding=14)
        self.input_panel.grid(row=1,column=0,sticky="ew",pady=(0,12))
        self.input_panel.columnconfigure(0, weight=1)
        ttk.Label(self.input_panel, text="File to inspect", style="Panel.TLabel").grid(row=0,column=0,sticky="w")
        self.entry = ttk.Entry(self.input_panel, textvariable=self.path)
        self.entry.grid(row=1,column=0,sticky="ew",pady=(5,8))
        self.browse = ttk.Button(self.input_panel,text="Browse…",command=self.choose)
        self.browse.grid(row=1,column=1,padx=(8,0),sticky="ew",pady=(5,8))
        self.start_button = ttk.Button(self.input_panel,text="Inspect file",style="Accent.TButton",command=self.start)
        self.start_button.grid(row=1,column=2,padx=(8,0),sticky="ew",pady=(5,8))
        self.stop_button = ttk.Button(self.input_panel,text="Cancel",command=self.stop,state="disabled")
        self.stop_button.grid(row=1,column=3,padx=(8,0),sticky="ew",pady=(5,8))
        self.entry.bind("<Return>", lambda _: self.start())
        self.file_info_label=ttk.Label(self.input_panel,textvariable=self.file_info,style="Muted.TLabel",wraplength=680)
        self.file_info_label.grid(row=2,column=0,columnspan=4,sticky="w")
        ttk.Label(self.input_panel,text="Expected SHA-256 or SHA-512 (optional)",style="Panel.TLabel").grid(row=3,column=0,columnspan=4,sticky="w",pady=(12,0))
        self.reference = ttk.Entry(self.input_panel,textvariable=self.expected)
        self.reference.grid(row=4,column=0,columnspan=4,sticky="ew",pady=(5,0))
        self.expected.trace_add("write", self.refresh_comparison)
        self.path.trace_add("write", self.path_changed)

        hashes = ttk.Frame(outer, style="Panel.TFrame", padding=14)
        hashes.grid(row=2,column=0,sticky="ew",pady=(0,12))
        hashes.columnconfigure(1,weight=1)
        self.copy_buttons = []
        for i,(name,var) in enumerate((("SHA-256",self.sha256),("SHA-512",self.sha512))):
            ttk.Label(hashes,text=name,style="Panel.TLabel").grid(row=i,column=0,sticky="w",padx=(0,12),pady=4)
            digest=ttk.Entry(hashes,textvariable=var,state="readonly",font=("Consolas",10))
            digest.grid(row=i,column=1,sticky="ew",pady=4)
            button=ttk.Button(hashes,text="Copy",command=lambda v=var:self.copy(v),state="disabled")
            button.grid(row=i,column=2,padx=(8,0),pady=4)
            self.copy_buttons.append(button)
        self.compare_label = tk.Label(hashes,textvariable=self.comparison,bg=PANEL,fg=MUTED,anchor="w",justify="left",wraplength=680)
        self.compare_label.grid(row=2,column=0,columnspan=3,sticky="ew",pady=(8,0))

        self.vault_label = tk.Label(hashes,textvariable=self.vault_status,bg=PANEL,fg=MUTED,anchor="w",justify="left",wraplength=680)
        self.vault_label.grid(row=3,column=0,columnspan=3,sticky="ew",pady=(4,0))

        self.reputation_label = ttk.Label(hashes,text="Reputation · not checked locally",style="Muted.TLabel")
        self.reputation_label.grid(row=4,column=0,columnspan=2,sticky="w",pady=(4,0))
        self.reputation_button = ttk.Button(hashes,text="Check on VirusTotal…",command=self.reputation,state="disabled")
        self.reputation_button.grid(row=4,column=2,sticky="e",pady=(4,0))

        archive = ttk.Frame(outer,style="Panel.TFrame",padding=14)
        archive.grid(row=3,column=0,sticky="nsew")
        archive.columnconfigure(0,weight=1)
        archive.rowconfigure(2,weight=1)
        ttk.Label(archive,text="ZIP contents · metadata only",style="Panel.TLabel",font=("Segoe UI",12,"bold")).grid(row=0,column=0,sticky="w")
        self.archive_label=ttk.Label(archive,textvariable=self.archive_status,style="Muted.TLabel",wraplength=680)
        self.archive_label.grid(row=1,column=0,sticky="w",pady=(5,10))
        table = ttk.Frame(archive,style="Panel.TFrame")
        table.grid(row=2,column=0,sticky="nsew")
        self.tree=ttk.Treeview(table,columns=("name","size","flags"),show="headings",selectmode="browse",height=3)
        self.tree.heading("name",text="Member")
        self.tree.heading("size",text="Declared size")
        self.tree.heading("flags",text="Observations")
        self.tree.column("name",width=350,minwidth=170)
        self.tree.column("size",width=110,anchor="e",stretch=False)
        self.tree.column("flags",width=300,minwidth=160)
        scroll=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        xscroll=ttk.Scrollbar(table,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set,xscrollcommand=xscroll.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        scroll.grid(row=0,column=1,sticky="ns")
        xscroll.grid(row=1,column=0,sticky="ew")
        table.columnconfigure(0,weight=1)
        table.rowconfigure(0,weight=1)
        self.tree.tag_configure("flag",foreground=GOLD)

        footer = ttk.Frame(outer)
        footer.grid(row=4,column=0,sticky="ew",pady=(12,0))
        self.progressbar=ttk.Progressbar(footer,maximum=100,variable=self.progress)
        self.progressbar.pack(fill="x")
        self.status_label=ttk.Label(footer,textvariable=self.status,wraplength=680)
        self.status_label.pack(anchor="w",pady=(5,0))
        self.disclaimer=tk.Label(footer,bg=BG,fg=MUTED,anchor="w",justify="left",wraplength=680,
            text="A matching checksum confirms the reference bytes, not that a file is safe.  ·  "+__version__)
        self.disclaimer.pack(fill="x")
        keep_dialog_minimum(root,outer,800,640,self.file_info,self.comparison,self.vault_status,
                            self.archive_status,self.status,fit_width=True)
        self.timer=self.root.after(70,self.poll)
        self.entry.focus_set()

    def choose(self):
        path=filedialog.askopenfilename(parent=self.root,title="Choose a file to inspect",filetypes=[("All files","*.*"),("ZIP archives","*.zip")])
        if path:
            self.path.set(path)
            self.start()

    def clear(self):
        self.result=None
        self.sha256.set("")
        self.sha512.set("")
        for button in self.copy_buttons:
            button.configure(state="disabled")
        self.reputation_button.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.archive_status.set("ZIP directory preview will appear here.")
        self.progress.set(0)
        self.refresh_comparison()
        self.refresh_vault()

    def path_changed(self,*_):
        if self.worker is None:
            self.clear()
            self.file_info.set("Ready to inspect the selected file." if self.path.get() else "Choose a file to begin.")
            self.status.set("Ready")

    def refresh_comparison(self,*_):
        if not hasattr(self,"compare_label"):
            return
        if self.result is None:
            msg="Inspect a file first." if self.expected.get().strip() else "No reference checksum supplied."
            color=MUTED
        else:
            code,msg=compare_hash(self.result,self.expected.get())
            color={"match":GREEN,"mismatch":RED,"invalid":GOLD,"missing":MUTED}[code]
        self.comparison.set(msg)
        self.compare_label.configure(fg=color)

    def start(self):
        if self.worker is not None:
            return
        path=self.path.get()
        if not path:
            self.status.set("Choose a file first.")
            return
        self.clear()
        self.file_info.set(safe_display(Path(path).name,120))
        self.status.set("Reading selected file…")
        self.cancel=threading.Event()
        self.last_progress=0.0
        for control in (self.entry,self.browse,self.start_button):
            control.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.worker=threading.Thread(target=self.work,args=(path,self.cancel),daemon=True)
        self.worker.start()

    def work(self,path,cancel):
        def progress(done,total):
            now=time.monotonic()
            if now-self.last_progress>=0.15 or done==total:
                self.last_progress=now
                self.events.put(("progress",(done,total)))
        try:
            self.events.put(("result",fingerprint(path,cancel,progress)))
        except Cancelled:
            self.events.put(("error","Cancelled. No complete result retained."))
        except InspectionError as e:
            self.events.put(("error",str(e)))
        except (OSError,ValueError):
            self.events.put(("error","Could not read the file. Check its location and permissions."))
        except Exception:
            self.events.put(("error","Inspection failed. No complete result retained."))

    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.status.set("Cancelling…")
            self.stop_button.configure(state="disabled")

    def poll(self):
        while True:
            try:
                kind,value=self.events.get_nowait()
            except queue.Empty:
                break
            if kind=="progress":
                done,total=value
                self.progress.set(100*done/total if total else 100)
                self.status.set("Reading "+human_size(done)+" / "+human_size(total))
                continue
            cancelled=self.cancel is not None and self.cancel.is_set()
            self.worker=None
            self.cancel=None
            for control in (self.entry,self.browse,self.start_button):
                control.configure(state="normal")
            self.stop_button.configure(state="disabled")
            if cancelled or kind=="error":
                self.clear()
                self.status.set("Cancelled. No complete result retained." if cancelled else value)
                continue
            self.show(value)
        self.timer=self.root.after(70,self.poll)

    def show(self,r):
        self.result=r
        self.sha256.set(r.sha256)
        self.sha512.set(r.sha512)
        for button in self.copy_buttons:
            button.configure(state="normal")
        self.reputation_button.configure(state="normal")
        self.file_info.set(safe_display(Path(self.path.get()).name,120)+"  ·  "+human_size(r.size))
        self.refresh_comparison()
        self.progress.set(100)
        self.status.set("Fingerprint complete. No safety verdict.")
        self.refresh_vault()
        if r.archive_error:
            self.archive_status.set("ZIP preview unavailable: "+r.archive_error+" Hashes are still complete.")
        elif r.archive is not None:
            a=r.archive
            self.archive_status.set(f"{len(a.entries):,} members · {human_size(a.expanded_bytes)} declared expanded · {a.flagged:,} flagged. Showing up to {MAX_ROWS} members, flagged first; not an antivirus scan.")
            for entry in sorted(a.entries, key=lambda e: not bool(e.flags))[:MAX_ROWS]:
                self.tree.insert("", "end", values=(entry.name,human_size(entry.size),", ".join(entry.flags)),
                                 tags=("flag",) if entry.flags else ())
        else:
            self.archive_status.set("Not a .zip file. No archive inspection performed.")

    def copy(self,var):
        if var.get():
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(var.get())
                self.status.set("Checksum copied.")
            except tk.TclError:
                self.status.set("Could not access the clipboard.")

    def reputation(self):
        if self.worker is not None or self.result is None:
            return
        # Use the computed digest only (never reference field, path or filename).
        self.status.set(open_report(self.result.sha256, lambda prompt:
            messagebox.askyesno("External reputation lookup",prompt,parent=self.root,default="no")))

    def refresh_vault(self):
        color=MUTED
        msg="Vault off · no history retained"
        if self.vault:
            msg="Vault connected · no automatic local history"
            if self.result is not None:
                try:
                    code=self.vault.compare(local_record(self.path.get(),self.result))
                    msg,color={
                        "new":("Vault · no prior baseline",MUTED),
                        "match":("Vault · matches prior observation",GREEN),
                        "changed":("Vault · file differs from prior baseline",RED),
                    }[code]
                except VaultError as e:
                    msg,color=str(e),GOLD
        self.vault_status.set(msg)
        self.vault_label.configure(fg=color)
        if self.fetch_window is not None and self.fetch_window.win.winfo_exists():
            self.fetch_window.refresh_buttons()
        if self.transfer_window is not None and self.transfer_window.win.winfo_exists():
            self.transfer_window.refresh_vault()

    def remember_vault(self):
        if self.vault is None or self.result is None or self.worker is not None:
            self.vault_status.set("Choose a Vault and complete an inspection first.")
            return False
        # A known mismatch against a supplied checksum cannot be saved as a baseline.
        if self.expected.get().strip() and compare_hash(self.result,self.expected.get())[0]!="match":
            self.vault_status.set("Supplied checksum is invalid or does not match. Baseline not saved.")
            return False
        try:
            self.vault.remember(local_record(self.path.get(),self.result))
        except VaultError as e:
            self.vault_status.set(str(e))
            self.vault_label.configure(fg=RED)
            return False
        self.refresh_vault()
        return True

    def open_vault(self):
        from .vault_gui import VaultWindow
        if self.vault_window is not None and self.vault_window.win.winfo_exists():
            self.vault_window.refresh()
            self.vault_window.win.lift()
        else:
            self.vault_window=VaultWindow(self)

    def open_fetch(self):
        from .fetch_gui import FetchWindow
        if self.fetch_window is not None and self.fetch_window.win.winfo_exists():
            self.fetch_window.win.lift()
            self.fetch_window.win.focus_set()
        else:
            self.fetch_window=FetchWindow(self.root,human_size,lambda:self.vault,open_recheck=self.open_recheck)

    def open_watch(self):
        from .watch_gui import WatchWindow
        if self.watch_window is not None and self.watch_window.win.winfo_exists():
            self.watch_window.win.lift()
        else:
            self.watch_window=WatchWindow(self)

    def open_discovery(self):
        from .discovery_gui import DiscoveryWindow
        if self.discovery_window is not None and self.discovery_window.win.winfo_exists():
            self.discovery_window.win.lift()
        else:
            self.discovery_window=DiscoveryWindow(self)

    def prepare_discovery(self,url,watch):
        # Prefill only. Preserve an existing in-flight or prepared workflow.
        if watch:
            self.open_watch()
            w=self.watch_window
            if w.worker is not None or w.url.get().strip() not in ("",url):
                return "Finish the existing Watch action before preparing another."
            w.url.set(url)
            return "Watch URL filled · choose a Watchlist and click Subscribe yourself."
        self.open_fetch()
        f=self.fetch_window
        if f.worker is not None or f.pinned is not None or f.url.get().strip() not in ("",url):
            return "Finish or close the existing Fetch workflow first."
        if f.url.get()!=url:
            f.url.set(url)
        return "Fetch URL filled · click Find release to inspect available files."

    def open_watched_fetch(self,store,entry,release,watch_window):
        from .fetch_gui import FetchWindow
        if self.fetch_window is not None and self.fetch_window.win.winfo_exists():
            return False
        def completed(verified_release,result):
            store.mark_fetched(verified_release,result.folder.parent.parent)
            watch_window.fetched(store,verified_release)
        self.fetch_window=FetchWindow(self.root,human_size,lambda:self.vault,
                                      pinned=release,on_complete=completed,watch_path=store.path,
                                      open_recheck=self.open_recheck,watch=store)
        if entry.destination:
            self.fetch_window.destination.set(entry.destination)
        return True

    def open_recheck(self,folder="",expected=None,watch=None):
        from .recheck_gui import RecheckWindow
        if self.recheck_window is not None and self.recheck_window.win.winfo_exists():
            if self.recheck_window.worker is not None:
                self.recheck_window.win.lift()
                return False
            self.recheck_window.close()
        self.recheck_window=RecheckWindow(self.root,lambda:self.vault,folder,expected,watch)
        return True

    def open_transfer(self):
        from .transfer_gui import TransferWindow
        if self.transfer_window is not None and self.transfer_window.win.winfo_exists():
            self.transfer_window.win.lift()
            self.transfer_window.win.focus_set()
        else:
            self.transfer_window=TransferWindow(self.root,human_size,lambda:self.vault)

    def close(self):
        if self.discovery_window is not None and self.discovery_window.win.winfo_exists():
            if not self.discovery_window.close():
                return
        if self.recheck_window is not None and self.recheck_window.win.winfo_exists():
            if not self.recheck_window.close():
                return
        if self.watch_window is not None and self.watch_window.win.winfo_exists():
            if not self.watch_window.close():
                return
        if self.transfer_window is not None and self.transfer_window.win.winfo_exists():
            if not self.transfer_window.close():
                return
        if self.fetch_window is not None and self.fetch_window.win.winfo_exists():
            if not self.fetch_window.close():
                return
        if self.cancel:
            self.cancel.set()
        self.root.after_cancel(self.timer)
        self.root.destroy()


def main():
    root=tk.Tk()
    App(root)
    root.mainloop()
