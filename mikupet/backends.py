"""Lectura de ventanas del sistema (Windows y Linux/X11). Sin dependencias externas.

- Windows: ctypes (user32/kernel32/dwmapi).
- Linux X11: la herramienta `xprop` (y opcionalmente `xprintidle`).
- Otros / Wayland puro: backend nulo (la mascota sigue funcionando, sin reacciones a ventanas).
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class WindowInfo:
    wid: object
    title: str = ""
    process: str = ""
    pid: int = 0
    fullscreen: bool = False


class Backend:
    name = "null"

    def foreground(self) -> Optional[WindowInfo]:
        return None

    def windows(self) -> dict:
        return {}

    def idle_seconds(self) -> Optional[float]:
        return None


def compute_events(known, last_fg, wins: dict, fg, own_pid: int):
    """Compara dos "fotos" del escritorio y devuelve (eventos, ids_actuales, nuevo_fg).

    Eventos: ("open", info) ventana nueva · ("focus", info) cambio de ventana activa ·
    ("title", info) cambia el título de la activa (p. ej. otra pestaña del navegador).
    La primera foto (known is None) no genera eventos.
    """
    wins = {k: v for k, v in wins.items() if v.pid != own_pid}
    events, opened_ids = [], set()
    if known is not None:
        opened = [wins[k] for k in wins if k not in known]
        for info in opened[:2]:
            events.append(("open", info))
        opened_ids = {i.wid for i in opened}
    new_fg = last_fg
    if fg is not None and fg.pid != own_pid:
        if last_fg is not None:
            if fg.wid != last_fg.wid:
                if fg.wid not in opened_ids:
                    events.append(("focus", fg))
            elif fg.title != last_fg.title:
                events.append(("title", fg))
        new_fg = fg
    return events, set(wins), new_fg


# ------------------------------------------------------------------ Windows
class WindowsBackend(Backend):
    name = "windows"

    def __init__(self):
        from ctypes import wintypes as w
        self.w = w
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi")
        self._proc_cache: dict[int, str] = {}

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT),
                        ("rcWork", w.RECT), ("dwFlags", w.DWORD)]

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]

        self.MONITORINFO, self.LASTINPUTINFO = MONITORINFO, LASTINPUTINFO
        self.ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        u, k = self.u, self.k
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowTextLengthW.argtypes = [w.HWND]
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.IsWindowVisible.argtypes = [w.HWND]
        u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.GetWindow.restype = w.HWND
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
        u.MonitorFromWindow.restype = w.HANDLE
        u.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.c_void_p]
        u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.EnumWindows.argtypes = [self.ENUMPROC, w.LPARAM]
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.GetTickCount.restype = w.DWORD

    def _title(self, hwnd) -> str:
        n = self.u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.u.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def _class(self, hwnd) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def _pid(self, hwnd) -> int:
        pid = self.w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _process(self, pid: int) -> str:
        if pid in self._proc_cache:
            return self._proc_cache[pid]
        name = ""
        h = self.k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            size = self.w.DWORD(520)
            buf = ctypes.create_unicode_buffer(520)
            if self.k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value)
            self.k.CloseHandle(h)
        self._proc_cache[pid] = name
        return name

    def _is_app_window(self, hwnd) -> bool:
        if not self.u.IsWindowVisible(hwnd):
            return False
        ex = self.u.GetWindowLongW(hwnd, -20)             # GWL_EXSTYLE
        if ex & 0x80 and not ex & 0x40000:                # TOOLWINDOW sin APPWINDOW
            return False
        if self.u.GetWindow(hwnd, 4):                     # GW_OWNER: diálogos hijos
            return False
        cloaked = self.w.DWORD()
        self.dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return not cloaked.value and bool(self._title(hwnd))

    def _is_fullscreen(self, hwnd) -> bool:
        if self._class(hwnd) in ("Progman", "WorkerW"):
            return False
        r = self.w.RECT()
        self.u.GetWindowRect(hwnd, ctypes.byref(r))
        mi = self.MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        mon = self.u.MonitorFromWindow(hwnd, 2)           # MONITOR_DEFAULTTONEAREST
        if not mon or not self.u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom

    def _info(self, hwnd, fullscreen=False) -> WindowInfo:
        pid = self._pid(hwnd)
        return WindowInfo(int(hwnd), self._title(hwnd), self._process(pid), pid, fullscreen)

    def foreground(self):
        hwnd = self.u.GetForegroundWindow()
        if not hwnd:
            return None
        info = self._info(hwnd, self._is_fullscreen(hwnd))
        return info if info.process.lower() != "explorer.exe" or info.title else None

    def windows(self) -> dict:
        found: dict = {}

        def cb(hwnd, _):
            if self._is_app_window(hwnd):
                found[int(hwnd)] = self._info(hwnd)
            return True

        self.u.EnumWindows(self.ENUMPROC(cb), 0)
        return found

    def idle_seconds(self):
        lii = self.LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(lii)
        if not self.u.GetLastInputInfo(ctypes.byref(lii)):
            return None
        return ((self.k.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


# -------------------------------------------------------------------- X11
def parse_xprop(out: str) -> dict:
    d = {"title": "", "wm_class": [], "pid": 0, "fullscreen": False, "normal": True}
    m = re.search(r'_NET_WM_NAME\(UTF8_STRING\) = "(.*)"', out) or \
        re.search(r'WM_NAME\(\w+\) = "(.*)"', out)
    if m:
        d["title"] = m.group(1).replace('\\"', '"')
    m = re.search(r"WM_CLASS\(STRING\) = (.*)", out)
    if m:
        d["wm_class"] = re.findall(r'"([^"]*)"', m.group(1))
    m = re.search(r"_NET_WM_PID\(CARDINAL\) = (\d+)", out)
    if m:
        d["pid"] = int(m.group(1))
    d["fullscreen"] = "_NET_WM_STATE_FULLSCREEN" in out
    m = re.search(r"_NET_WM_WINDOW_TYPE\(ATOM\) = (.*)", out)
    if m:
        d["normal"] = "_NET_WM_WINDOW_TYPE_NORMAL" in m.group(1)
    return d


class X11Backend(Backend):
    name = "x11"
    PROPS = ["_NET_WM_NAME", "WM_NAME", "WM_CLASS", "_NET_WM_PID",
             "_NET_WM_STATE", "_NET_WM_WINDOW_TYPE"]

    def __init__(self):
        if not shutil.which("xprop") or not os.environ.get("DISPLAY"):
            raise RuntimeError("xprop/DISPLAY no disponibles")
        self._idle_bin = shutil.which("xprintidle")
        self._cache: dict[str, WindowInfo] = {}

    @staticmethod
    def _run(args, timeout=1.5) -> str:
        try:
            return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    def _read(self, wid: str) -> tuple[WindowInfo, bool]:
        p = parse_xprop(self._run(["xprop", "-id", wid, *self.PROPS]))
        proc = ""
        if p["pid"]:
            try:
                with open(f"/proc/{p['pid']}/comm") as f:
                    proc = f.read().strip()
            except OSError:
                pass
        if not proc and p["wm_class"]:
            proc = p["wm_class"][0]
        return WindowInfo(wid, p["title"], proc, p["pid"], p["fullscreen"]), p["normal"]

    def foreground(self):
        m = re.search(r"0x[0-9a-fA-F]+", self._run(["xprop", "-root", "_NET_ACTIVE_WINDOW"]))
        if not m or int(m.group(0), 16) == 0:
            return None
        return self._read(m.group(0))[0]

    def windows(self) -> dict:
        ids = re.findall(r"0x[0-9a-fA-F]+", self._run(["xprop", "-root", "_NET_CLIENT_LIST"]))
        for wid in ids:
            if wid not in self._cache:
                info, normal = self._read(wid)
                self._cache[wid] = info if normal else WindowInfo(wid, "", "", -1)
        self._cache = {k: v for k, v in self._cache.items() if k in ids}
        return {k: v for k, v in self._cache.items() if v.pid != -1}

    def idle_seconds(self):
        if not self._idle_bin:
            return None
        try:
            return int(self._run([self._idle_bin]).strip()) / 1000.0
        except ValueError:
            return None


def make_backend() -> Backend:
    try:
        if sys.platform.startswith("win"):
            return WindowsBackend()
        if sys.platform.startswith("linux"):
            return X11Backend()
    except Exception:
        pass
    return Backend()
