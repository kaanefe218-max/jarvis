"""Sistem penceresi: Neural V9 arayüzünü Edge (yoksa Chrome) "uygulama penceresi" olarak açar.

* Ayrı süreç + ayrı profil klasörü (`neural\\tarayici`): JARVIS'in tkinter ana ekranına ve Gemini Live ses iş parçacığına
  dokunmaz; WebGL/GPU çizimi tarayıcıda olur. Pencere kapanınca çizim tamamen durur, ajanlar JARVIS'te çalışmaya devam eder.
* Pencere zaten açıksa yeni pencere açılmaz, öne getirilir (pywin32 varsa).
* Tarayıcı bulunamazsa varsayılan tarayıcı; o da olmazsa çağıran tkinter 2D yedeğini açar (ui2d.py).
* Testler `JARVIS_NEURAL_NO_BROWSER=1` ile gerçek tarayıcı açmaz.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
from pathlib import Path
from typing import Optional

from . import yol

log = logging.getLogger("jarvis.neural.pencere")
TITLE = "NEURAL SYSTEM V9"
_proc: Optional[subprocess.Popen] = None
_lock = threading.Lock()


def browser() -> Optional[str]:
    env = os.environ
    cands = [Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
             Path(env.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
             Path(env.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
             Path(env.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe"]
    for c in cands:
        if c.is_file():
            return str(c)
    return None


def is_open() -> bool:
    return _proc is not None and _proc.poll() is None


def _focus() -> bool:
    try:
        import win32con
        import win32gui
        found = []

        def cb(h, _):
            if win32gui.IsWindowVisible(h) and TITLE in (win32gui.GetWindowText(h) or ""):
                found.append(h)
        win32gui.EnumWindows(cb, None)
        if found:
            win32gui.ShowWindow(found[0], win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(found[0])
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def open_window(url: str) -> str:
    """'acik' | 'odak' | 'varsayilan' | 'yok' | 'test'"""
    global _proc
    if os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
        return "test"
    with _lock:
        if is_open():
            _focus()
            return "odak"
        exe = browser()
        if exe:
            prof = yol.data_dir() / "tarayici"
            prof.mkdir(parents=True, exist_ok=True)
            try:
                _proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--no-first-run",
                                          "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                                          "--window-size=1680,960", "--force-dark-mode"],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
                return "acik"
            except OSError:
                log.exception("Neural penceresi açılamadı")
        try:
            import webbrowser
            if webbrowser.open(url, new=1):
                return "varsayilan"
        except Exception:  # noqa: BLE001
            pass
        return "yok"


def close() -> None:
    global _proc
    with _lock:
        if is_open():
            try:
                _proc.terminate()
            except OSError:
                pass
        _proc = None
