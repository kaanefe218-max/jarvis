"""Mavi arayüz sayfasını JARVIS'in kendi penceresine gömer (Edge/Chrome --app + Win32 SetParent).

`neural/pencere.py` ile aynı, kanıtlanmış yöntem (ayrı profil klasörü, ayrı süreç: Gemini ses iş parçacığına dokunmaz;
WebGL/GPU çizimi tarayıcıda olur). Farklar: bu sayfa ANA arayüzdür (gizlenmez, kapanınca JARVIS kapanmaz), ses otomatik oynasın
diye `--autoplay-policy=no-user-gesture-required`, kendi başlık metni. Gömme başarısız olursa çağıran eski arayüze döner.
Testler `JARVIS_NEURAL_NO_BROWSER=1` ile gerçek tarayıcı açmaz.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from typing import Optional

from . import yol

log = logging.getLogger("jarvis.mavi.pencere")
TITLE = "J.A.R.V.I.S."
_proc: Optional[subprocess.Popen] = None
_hwnd: Optional[int] = None
_size = (0, 0)
_frame = (0, 0)
_lock = threading.Lock()


def browser() -> Optional[str]:
    try:
        from neural import pencere as np_
        return np_.browser()
    except Exception:  # noqa: BLE001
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
        _proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check",
                                  "--disable-extensions", "--disable-sync", "--force-dark-mode", "--autoplay-policy=no-user-gesture-required",
                                  "--hide-scrollbars", "--disable-features=Translate,CalculateNativeWinOcclusion", *extra],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        return True
    except OSError:
        log.exception("mavi arayüz penceresi açılamadı")
        return False


def _top_windows() -> list:
    import win32gui
    found = []

    def cb(h, _):
        if TITLE in (win32gui.GetWindowText(h) or "") and win32gui.GetParent(h) == 0:
            found.append(h)
    win32gui.EnumWindows(cb, None)
    return found


def embed(parent_hwnd: int, url: str, w: int, h: int, timeout: float = 14.0) -> Optional[int]:
    """Sayfayı JARVIS penceresindeki çerçeveye çocuk pencere olarak gömer; başarılıysa HWND, değilse None."""
    global _hwnd, _size
    if os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
        return None
    with _lock:
        if is_embedded():
            place(w, h)
            show(True)
            return _hwnd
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
    t0, hwnd = time.time(), None
    while time.time() - t0 < timeout and is_open():
        wins = _top_windows()
        mine = [x for x in wins if win32process.GetWindowThreadProcessId(x)[1] == pid]
        if mine or wins:
            hwnd = (mine or wins)[0]
            break
        time.sleep(0.1)
    if hwnd is None:
        log.warning("mavi arayüz penceresi %.0f sn içinde bulunamadı; gömülemedi", timeout)
        return None
    try:
        try:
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
        log.exception("mavi arayüz penceresi JARVIS'e gömülemedi")
        close()
        return None
    with _lock:
        _hwnd = hwnd
        _size = (int(w), int(h))
    log.info("mavi arayüz JARVIS penceresine gömüldü (%dx%d)", w, h)
    return hwnd


def place(w: int, h: int) -> None:
    global _size
    _size = (int(w), int(h))
    if _hwnd is None:
        return
    top, side = _frame
    try:
        import win32con
        import win32gui
        win32gui.SetWindowPos(_hwnd, 0, -side, -top, max(1, w) + 2 * side, max(1, h) + top + side, win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
    except Exception:  # noqa: BLE001
        pass


def set_frame(top: int, side: int) -> None:
    global _frame
    top, side = int(top), int(side)
    if 0 <= top <= 120 and 0 <= side <= 20 and (top, side) != _frame:
        _frame = (top, side)
        if _size != (0, 0):
            place(*_size)


def show(visible: bool) -> None:
    """Mini moda geçerken gizlenir (gizli sayfa çizim yapmaz: GPU/CPU harcamaz), geri dönünce gösterilir."""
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
