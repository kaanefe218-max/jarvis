"""Sistem ekranı: Neural V9 arayüzü JARVIS'in KENDİ penceresinin içinde gösterilir.

* Varsayılan (KULLANICI İSTEĞİ 2026-11-26: "açılan sayfa JARVIS'in sayfası olsun"): Edge (yoksa Chrome) ekran dışında
  `--app` olarak başlatılır, penceresi çerçevesi/başlığı/görev çubuğu düğmesi kaldırılıp Win32 `SetParent` ile JARVIS'in orta
  alanındaki bir tkinter çerçevesine ÇOCUK pencere olarak gömülür (`embed`). JARVIS'in üst/alt çubukları yerinde kalır.
  Ana ekrana dönünce gömülü pencere gizlenir (sayfa görünmez olunca çizim durur, GPU harcamaz); uzun süre gizli kalırsa süreç kapatılır.
* Gömme başarısız olursa (pencere bulunamadı, Windows reddetti) eski davranış: ayrı uygulama penceresi (`open_window`).
* Ayrı süreç + ayrı profil klasörü (`neural\\tarayici`): Gemini Live ses iş parçacığına dokunmaz; WebGL/GPU çizimi tarayıcıda olur.
* Tarayıcı bulunamazsa varsayılan tarayıcı; o da olmazsa çağıran tkinter 2D yedeğini açar (ui2d.py).
* Testler `JARVIS_NEURAL_NO_BROWSER=1` ile gerçek tarayıcı açmaz.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from . import yol

log = logging.getLogger("jarvis.neural.pencere")
TITLE = "JARVIS SISTEM"          # sayfa başlığı (index.html <title>); pencere bununla bulunur
_proc: Optional[subprocess.Popen] = None
_hwnd: Optional[int] = None            # gömülü (çocuk) pencere
_size = (0, 0)                         # gömülü alanın boyutu (piksel)
_frame = (0, 0)                        # Chromium'un kendi çizdiği başlık çubuğu (üst) ve kenar (yan) kalınlığı: sayfa ölçüp bildirir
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


def is_embedded() -> bool:
    if _hwnd is None or not is_open():
        return False
    try:
        import win32gui
        return bool(win32gui.IsWindow(_hwnd))
    except Exception:  # noqa: BLE001
        return False


def _launch(url: str, extra: list) -> bool:
    global _proc
    exe = browser()
    if not exe:
        return False
    prof = yol.data_dir() / "tarayici"
    prof.mkdir(parents=True, exist_ok=True)
    try:
        _proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--no-first-run",
                                  "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                                  "--force-dark-mode", *extra],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        return True
    except OSError:
        log.exception("Neural penceresi açılamadı")
        return False


def _top_windows() -> list:
    import win32gui
    found = []

    def cb(h, _):
        if TITLE in (win32gui.GetWindowText(h) or "") and win32gui.GetParent(h) == 0:
            found.append(h)
    win32gui.EnumWindows(cb, None)
    return found


def _focus() -> bool:
    try:
        import win32con
        import win32gui
        for h in _top_windows():
            if win32gui.IsWindowVisible(h):
                win32gui.ShowWindow(h, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(h)
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def open_window(url: str) -> str:
    """Ayrı uygulama penceresi (yedek yol). 'acik' | 'odak' | 'varsayilan' | 'yok' | 'test'"""
    if os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
        return "test"
    with _lock:
        if is_open():
            _focus()
            return "odak"
        if _launch(url, ["--window-size=1680,960"]):
            return "acik"
        try:
            import webbrowser
            if webbrowser.open(url, new=1):
                return "varsayilan"
        except Exception:  # noqa: BLE001
            pass
        return "yok"


def embed(parent_hwnd: int, url: str, w: int, h: int, timeout: float = 12.0) -> Optional[int]:
    """Neural sayfasını JARVIS penceresindeki çerçeveye çocuk pencere olarak gömer. Başarılıysa HWND, değilse None
    (None'da pencere ayrı uygulama penceresi olarak kalır ya da hiç açılmamıştır)."""
    global _hwnd
    if os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
        return None
    with _lock:
        if is_embedded():
            place(w, h)
            show(True)
            return _hwnd
        if is_open():                                       # eski (gömülmemiş) pencere: kapatıp gömülü aç
            try:
                _proc.terminate()
            except OSError:
                pass
            time.sleep(0.3)
        _hwnd = None
        if not _launch(url, ["--window-position=-32000,-32000", f"--window-size={max(400, w)},{max(300, h)}"]):
            return None
        pid = _proc.pid
    try:
        import win32con
        import win32gui
        import win32process
    except Exception:  # noqa: BLE001
        return None
    t0 = time.time()
    hwnd = None
    while time.time() - t0 < timeout and is_open():
        wins = _top_windows()
        mine = [x for x in wins if win32process.GetWindowThreadProcessId(x)[1] == pid]
        if mine or wins:
            hwnd = (mine or wins)[0]
            break
        time.sleep(0.1)
    if hwnd is None:
        log.warning("Neural penceresi %.0f sn içinde bulunamadı; gömülemedi", timeout)
        return None
    try:
        try:                                                 # JARVIS (sistem DPI) ↔ Edge (monitör DPI) karışık barındırma
            import ctypes
            ctypes.windll.user32.SetThreadDpiHostingBehavior(1)
        except Exception:  # noqa: BLE001
            pass
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        style &= ~(win32con.WS_CAPTION | win32con.WS_THICKFRAME | win32con.WS_MINIMIZEBOX | win32con.WS_MAXIMIZEBOX
                   | win32con.WS_SYSMENU | win32con.WS_POPUP)
        style |= win32con.WS_CHILD | win32con.WS_CLIPSIBLINGS
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
        ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        ex &= ~(win32con.WS_EX_APPWINDOW | win32con.WS_EX_WINDOWEDGE | win32con.WS_EX_CLIENTEDGE | win32con.WS_EX_DLGMODALFRAME)
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex)
        win32gui.SetParent(hwnd, parent_hwnd)
        if win32gui.GetParent(hwnd) != parent_hwnd:
            raise OSError("SetParent reddedildi")
        top, side = _frame
        win32gui.SetWindowPos(hwnd, 0, -side, -top, max(1, w) + 2 * side, max(1, h) + top + side,
                              win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)
    except Exception:  # noqa: BLE001
        log.exception("Neural penceresi JARVIS'e gömülemedi; ayrı pencere olarak kalıyor")
        try:                                                 # yarım kalan stil değişikliğini geri al: görünür, ortada
            win32gui.SetWindowPos(hwnd, 0, 120, 80, 1680, 960, win32con.SWP_NOZORDER | win32con.SWP_SHOWWINDOW)
        except Exception:  # noqa: BLE001
            pass
        return None
    global _size
    with _lock:
        _hwnd = hwnd
        _size = (int(w), int(h))
    log.info("Neural sistem ekrani JARVIS penceresine gomuldu (%dx%d)", w, h)
    return hwnd


def place(w: int, h: int) -> None:
    """Gömülü pencereyi alana yerleştirir. Başlık çubuğu ve kenarlar alanın DIŞINA taşar (çocuk pencere kırpılır → görünmez)."""
    global _size
    _size = (int(w), int(h))
    if _hwnd is None:
        return
    top, side = _frame
    try:
        import win32con
        import win32gui
        win32gui.SetWindowPos(_hwnd, 0, -side, -top, max(1, w) + 2 * side, max(1, h) + top + side,
                              win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
    except Exception:  # noqa: BLE001
        pass


def set_frame(top: int, side: int) -> None:
    """Sayfanın ölçtüğü başlık çubuğu/kenar kalınlığı (fiziksel piksel); makul aralıkta değilse yok sayılır."""
    global _frame
    top, side = int(top), int(side)
    if 0 <= top <= 120 and 0 <= side <= 20 and (top, side) != _frame:
        _frame = (top, side)
        if _size != (0, 0):
            place(*_size)


def show(visible: bool) -> None:
    """Gömülü pencereyi göster/gizle. Gizliyken sayfa 'görünmez' olur, çizim döngüsü durur."""
    if _hwnd is None:
        return
    try:
        import win32con
        import win32gui
        win32gui.ShowWindow(_hwnd, win32con.SW_SHOW if visible else win32con.SW_HIDE)
        if visible:
            win32gui.SetFocus(_hwnd)
    except Exception:  # noqa: BLE001
        pass


def close() -> None:
    global _proc, _hwnd
    with _lock:
        if is_open():
            try:
                _proc.terminate()
            except OSError:
                pass
        _proc = None
        _hwnd = None
