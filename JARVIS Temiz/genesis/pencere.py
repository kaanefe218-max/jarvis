"""Gömülü tarayıcı penceresi: Edge (yoksa Chrome) `--app` olarak ekran dışında başlar, penceresi JARVIS'in tkinter
çerçevesine Win32 `SetParent` ile ÇOCUK pencere olarak yerleşir (neural/pencere.py ile aynı, kanıtlanmış yöntem; o modül
tek örnekli olduğu için burada sınıf olarak yeniden yazıldı, Sistem ekranına dokunulmadı).

* Ayrı süreç + ayrı profil: WebGL çizimi GPU'da, JARVIS'in Python süreci (Gemini Live ses iş parçacığı) çizim yapmaz.
* `--autoplay-policy=no-user-gesture-required`: açılış sesi (WebAudio) tıklama beklemeden çalabilsin.
* Testler `JARVIS_GENESIS_NO_BROWSER=1` ile tarayıcı açmaz.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.genesis.pencere")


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


class Gomulu:
    def __init__(self, title: str, profile: Path, extra_flags: Optional[list] = None) -> None:
        self.title = title
        self.profile = Path(profile)
        self.extra = list(extra_flags or [])
        self.proc: Optional[subprocess.Popen] = None
        self.hwnd: Optional[int] = None
        self.size = (0, 0)
        self.frame = (0, 0)          # tarayıcının kendi çizdiği başlık (üst) ve kenar (yan) kalınlığı; sayfa ölçer
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ durum
    def is_open(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def is_embedded(self) -> bool:
        if self.hwnd is None:          # süreç devredilmiş olabilir (aynı profilde eski Edge): pencereye bak
            return False
        try:
            import win32gui
            return bool(win32gui.IsWindow(self.hwnd))
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------ açma
    def _launch(self, url: str, extra: list) -> bool:
        exe = browser()
        if not exe:
            return False
        self.profile.mkdir(parents=True, exist_ok=True)
        try:
            self.proc = subprocess.Popen(
                [exe, f"--app={url}", f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check",
                 "--disable-extensions", "--disable-sync", "--force-dark-mode", "--autoplay-policy=no-user-gesture-required",
                 "--disable-background-networking", "--disable-component-update", "--disable-default-apps", "--no-pings",
                 "--renderer-process-limit=1", "--force-gpu-rasterization", "--ignore-gpu-blocklist",
                 "--disable-features=Translate,msEdgeTranslate,msEdgeShopping,EdgeCollections,msEdgeSidebarV2,"
                 "msUndersideButton,msWebAssist,msEdgeEnhanceImages", *self.extra, *extra],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            return True
        except OSError:
            log.exception("gömülü tarayıcı başlatılamadı")
            return False

    def _find(self, pid: int) -> list:
        import win32gui
        import win32process
        found = []

        def cb(h, _):
            if self.title in (win32gui.GetWindowText(h) or "") and win32gui.GetParent(h) == 0:
                found.append(h)
        win32gui.EnumWindows(cb, None)
        mine = [h for h in found if win32process.GetWindowThreadProcessId(h)[1] == pid]
        return mine or found

    def embed(self, parent_hwnd: int, url: str, w: int, h: int, timeout: float = 12.0) -> Optional[int]:
        """Sayfayı `parent_hwnd` içine gömer. Başarılıysa HWND, değilse None (pencere kapatılır)."""
        if os.environ.get("JARVIS_GENESIS_NO_BROWSER"):
            return None
        with self._lock:
            if self.is_embedded():
                self.place(w, h)
                self.show(True)
                return self.hwnd
            if self.is_open():
                self.close()
            self.hwnd = None
            if not self._launch(url, ["--window-position=-32000,-32000", f"--window-size={max(400, w)},{max(300, h)}"]):
                return None
            pid = self.proc.pid
        try:
            import win32con
            import win32gui
        except Exception:  # noqa: BLE001
            self.close()
            return None
        t0, hwnd = time.time(), None
        while time.time() - t0 < timeout:        # Edge açık bir profil sürecine devredip çıkabilir: süreye bak
            wins = self._find(pid)
            if wins:
                hwnd = wins[0]
                break
            time.sleep(0.05)
        if hwnd is None:
            log.warning("gömülü pencere %.0f sn içinde bulunamadı", timeout)
            self.close()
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
            ex &= ~(win32con.WS_EX_APPWINDOW | win32con.WS_EX_WINDOWEDGE | win32con.WS_EX_CLIENTEDGE
                    | win32con.WS_EX_DLGMODALFRAME)
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex)
            win32gui.SetParent(hwnd, parent_hwnd)
            if win32gui.GetParent(hwnd) != parent_hwnd:
                raise OSError("SetParent reddedildi")
            top, side = self.frame
            win32gui.SetWindowPos(hwnd, 0, -side, -top, max(1, w) + 2 * side, max(1, h) + top + side,
                                  win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)
        except Exception:  # noqa: BLE001
            log.exception("sayfa JARVIS penceresine gömülemedi")
            self.close()
            return None
        with self._lock:
            self.hwnd = hwnd
            self.size = (int(w), int(h))
        log.info("genesis ana ekrani gomuldu (%dx%d)", w, h)
        return hwnd

    # ------------------------------------------------------------------ yerleşim
    def place(self, w: int, h: int) -> None:
        self.size = (int(w), int(h))
        if self.hwnd is None:
            return
        top, side = self.frame
        try:
            import win32con
            import win32gui
            win32gui.SetWindowPos(self.hwnd, 0, -side, -top, max(1, w) + 2 * side, max(1, h) + top + side,
                                  win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
        except Exception:  # noqa: BLE001
            pass

    def set_frame(self, top: int, side: int) -> None:
        top, side = int(top), int(side)
        if 0 <= top <= 120 and 0 <= side <= 20 and (top, side) != self.frame:
            self.frame = (top, side)
            if self.size != (0, 0):
                self.place(*self.size)

    def show(self, visible: bool, focus: bool = True) -> None:
        if self.hwnd is None:
            return
        try:
            import win32con
            import win32gui
            win32gui.ShowWindow(self.hwnd, win32con.SW_SHOW if visible else win32con.SW_HIDE)
            if visible and focus:
                win32gui.SetFocus(self.hwnd)
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        p, h = self.proc, self.hwnd
        self.proc, self.hwnd = None, None
        if h is not None:
            try:
                import win32con
                import win32gui
                if win32gui.IsWindow(h):
                    win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
            except Exception:  # noqa: BLE001
                pass
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass
