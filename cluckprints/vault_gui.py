# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit local Vault selection; no database created on startup."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
from .core import safe_display
from .vault import Vault, VaultError


class VaultWindow:
    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("CluckPrints — The Vault")
        self.win.geometry("1000x540")
        self.win.minsize(700,400)
        box = ttk.Frame(self.win,padding=18)
        box.pack(fill="both",expand=True)
        ttk.Label(box,text="THE VAULT",font=("Segoe UI",22,"bold"),foreground="#e7b66c").pack(anchor="w")
        self.status = tk.StringVar()
        ttk.Label(box,textvariable=self.status,wraplength=730).pack(anchor="w",pady=8)
        row = ttk.Frame(box)
        row.pack(fill="x",pady=(0,10))
        for label,action in (("New Vault…",self.create),("Open Vault…",self.open),("Disconnect",self.disconnect),
                             ("Remember inspected file",self.remember),("Refresh",self.refresh)):
            ttk.Button(row,text=label,command=action).pack(side="left",padx=(0,5))
        table = ttk.Frame(box)
        table.pack(fill="both",expand=True)
        self.tree = ttk.Treeview(table,columns=("name","source","version","sha256","evidence","date"),show="headings")
        for c,title,w in (("name","Name",150),("source","Source / location",220),("version","Version",90),
                          ("sha256","SHA-256",360),("evidence","Evidence",170),("date","First recorded",150)):
            self.tree.heading(c,text=title)
            self.tree.column(c,width=w,minwidth=60)
        sy = ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        sx = ttk.Scrollbar(table,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        sy.grid(row=0,column=1,sticky="ns")
        sx.grid(row=1,column=0,sticky="ew")
        table.rowconfigure(0,weight=1)
        table.columnconfigure(0,weight=1)
        ttk.Label(box,text="Local, unencrypted database. Fingerprints are observations, not proof of trust.").pack(anchor="w",pady=(10,0))
        self.refresh()

    def create(self):
        path = filedialog.asksaveasfilename(parent=self.win,title="Create an unencrypted local Vault",
            defaultextension=".sqlite3",filetypes=[("CluckPrints Vault","*.sqlite3")],initialfile="CluckPrints-vault.sqlite3")
        if path:
            self.select(path,True)

    def open(self):
        path = filedialog.askopenfilename(parent=self.win,title="Open an existing CluckPrints Vault",
            filetypes=[("CluckPrints Vault","*.sqlite3"),("All files","*.*")])
        if path:
            self.select(path,False)

    def select(self,path,create):
        try:
            self.app.vault = Vault.create(path) if create else Vault(path)
        except VaultError as e:
            self.status.set(str(e))
            return
        self.app.refresh_vault()
        self.refresh()

    def disconnect(self):
        self.app.vault = None
        self.app.refresh_vault()
        self.refresh()

    def remember(self):
        if self.app.remember_vault():
            self.refresh()
        else:
            self.status.set(self.app.vault_status.get())

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        v = self.app.vault
        if not v:
            self.status.set("No Vault selected. No fingerprints are stored automatically.")
            return
        try:
            count, rows = v.listing()
            self.status.set(f"{safe_display(str(v.path),180)} · {count} baseline(s) · showing up to 500")
            for kind,source,version,name,size,digest,evidence,date in rows:
                self.tree.insert("","end",values=tuple(safe_display(s,360) for s in (name,source,version,digest,evidence,date)))
        except VaultError as e:
            self.status.set(str(e))
