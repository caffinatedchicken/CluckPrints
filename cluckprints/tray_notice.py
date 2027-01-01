# SPDX-License-Identifier: GPL-3.0-or-later
"""Best-effort native Windows notification area, no new dependencies or service.

The window remains on the taskbar; the tray icon is an indicator, not a way
to hide a running process. Explorer/Focus Assist may suppress notifications.
No repository names, file paths or hashes are sent to the notification area.
"""
import os


class TrayNotice:
    def __init__(self,window):
        self.window=window
        self.active=False
        self.api=None
        self.data=None

    def _init_windows(self):
        if os.name!="nt":
            return False
        from ctypes import (Structure, c_void_p, c_ubyte, c_wchar, sizeof,
                            POINTER, WinDLL, byref)
        from ctypes import wintypes as w
        class NotifyIcon(Structure):
            _fields_=[("cbSize",w.DWORD),("hWnd",w.HWND),("uID",w.UINT),
                      ("uFlags",w.UINT),("uCallbackMessage",w.UINT),("hIcon",w.HICON),
                      ("szTip",c_wchar*128),("dwState",w.DWORD),("dwStateMask",w.DWORD),
                      ("szInfo",c_wchar*256),("uTimeout",w.UINT),
                      ("szInfoTitle",c_wchar*64),("dwInfoFlags",w.DWORD),
                      ("guidItem",c_ubyte*16),("hBalloonIcon",w.HICON)]
        user=WinDLL("user32",use_last_error=True)
        shell=WinDLL("shell32",use_last_error=True)
        ancestor=user.GetAncestor
        ancestor.argtypes=[w.HWND,w.UINT]
        ancestor.restype=w.HWND
        load=user.LoadIconW
        load.argtypes=[w.HINSTANCE,c_void_p]
        load.restype=w.HICON
        api=shell.Shell_NotifyIconW
        api.argtypes=[w.DWORD,POINTER(NotifyIcon)]
        api.restype=w.BOOL
        n=NotifyIcon()
        n.cbSize=sizeof(NotifyIcon)
        hwnd=self.window.winfo_id()
        n.hWnd=ancestor(hwnd,2) or hwnd
        n.uID=0x4350
        n.hIcon=load(None,c_void_p(32512))  # shared standard application icon
        n.szTip="The Watchin' BAWK · metadata monitoring"
        self.data=n
        self.api=lambda code:bool(api(code,byref(n)))
        return bool(n.hIcon)

    def open(self):
        if self.active:
            return True
        try:
            if self.api is None and not self._init_windows():
                return False
            self.data.uFlags=0x2|0x4  # NIF_ICON | NIF_TIP
            self.active=self.api(0)  # NIM_ADD
            return self.active
        except (OSError,ValueError,AttributeError):
            return False

    def notify(self,title,message,warning=False):
        if not self.open():
            return False
        try:
            self.data.szInfoTitle=title[:63]
            self.data.szInfo=message[:255]
            self.data.uFlags=0x10  # NIF_INFO
            self.data.uTimeout=10000
            self.data.dwInfoFlags=2 if warning else 1  # NIIF_WARNING / NIIF_INFO
            if self.api(1):  # NIM_MODIFY
                return True
            # Explorer may have restarted. Retry adding once, never a loop.
            self.active=False
            if not self.open():
                return False
            self.data.uFlags=0x10
            return self.api(1)
        except (OSError,ValueError,AttributeError):
            return False

    def close(self):
        if self.active:
            try:
                self.api(2)  # NIM_DELETE
            except (OSError,ValueError,AttributeError):
                pass
        self.active=False
