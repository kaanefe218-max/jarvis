"""Mini masaüstü çekirdeği (şartname §11): GERÇEK, çerçevesiz bir tkinter penceresi (uygulama içi sahte görünüm DEĞİL).

* JARVIS küçültüldüğünde ana pencere gizlenir, bu küçük pencere masaüstünün köşesinde kalır; konuşma/görevler/Neural arka planda sürer.
* Çerçevesiz (`overrideredirect`), Windows'ta siyahı saydam yapar (`-transparentcolor`), konumlandırılabilir (sürükle),
  isteğe bağlı üstte kalır, çift tıklayınca ana pencereye döner.
* Düşük kaynak: ~900 parçacık (numpy) + ince çember, boşta ~15 kare/sn, uykuda 5 kare/sn (yalnız çember). GPU kullanmaz.
* Görev ilerlemesi YALNIZ çemberde (buz mavisi yay); tamamlanınca çember kısa yeşil olur ve kristal çing çalar (`ses_fx`).
* `render()` saf fonksiyondur (ekransız test edilir).
"""
from __future__ import annotations

import json
import logging
import math
import time
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageDraw

from . import ses_fx, yol

log = logging.getLogger("jarvis.mavi.mini")
SIZE = 168
N = 900
ELECTRIC, NEON, ICE, GREEN, RED = (0, 140, 255), (53, 198, 255), (184, 234, 255), (48, 255, 165), (255, 64, 95)
_rng = np.random.default_rng(7)
_v = _rng.normal(size=(N, 3))
DIRS = _v / np.linalg.norm(_v, axis=1, keepdims=True)
PH = _rng.random(N) * 6.2832
COLK = _rng.random(N)
SPIN = {"idle": 0.35, "listening": 0.45, "speaking": 0.55, "thinking": 1.2, "deep": 1.6, "task": 0.9, "camera": 0.3, "screen": 0.25,
        "error": 0.1, "repair": 0.6, "success": 0.4, "waking": 0.7}


def render(size: int, t: float, state: str, voice: float = 0.0, ring: Optional[dict] = None, drawn: float = 1.0, ok: bool = False) -> Image.Image:
    """Tek kare. state: çekirdek durumu; ring: halka özeti ({doluluk, belirsiz, aktif}); drawn: çember çizilmişlik 0-1; ok: yeşil.
    Parçacıklar 1x (hızlı), yalnız ince çember 2x süper örneklemeyle çizilir (düşük CPU)."""
    S = size
    cx = cy = S / 2
    R = S * 0.30
    arr = np.zeros((S, S, 3), np.float32)
    if state != "sleep":
        a = t * SPIN.get(state, 0.35)
        ca, sa = math.cos(a), math.sin(a)
        x = DIRS[:, 0] * ca + DIRS[:, 2] * sa
        z = -DIRS[:, 0] * sa + DIRS[:, 2] * ca
        y = DIRS[:, 1]
        breathe = 1 + 0.015 * math.sin(t * 1.4)
        rad = breathe * (1 + voice * 0.14 * np.sin(PH * 6 + t * 13)) if voice > 0.01 else breathe
        if state == "error":
            rad = rad * (1 + 0.02 * np.sin(PH * 11 + t * 40))
        px = np.rint(cx + x * R * rad).astype(int)
        py = np.rint(cy + y * R * rad).astype(int)
        depth = 0.5 + 0.5 * z
        base = np.array(RED if state == "error" else GREEN if state == "success" else ELECTRIC, float)
        alt = np.array(RED if state == "error" else GREEN if state == "success" else NEON, float)
        col = np.where((COLK < 0.55)[:, None], base, alt) * (0.55 + 0.45 * depth)[:, None] * 1.6
        ok_idx = (px >= 0) & (px < S) & (py >= 0) & (py < S)
        np.add.at(arr, (py[ok_idx], px[ok_idx]), col[ok_idx])
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    ss = 2
    big = Image.new("RGB", (S * ss, S * ss), (0, 0, 0))
    d = ImageDraw.Draw(big)
    rr = S * ss * 0.44
    c2 = S * ss / 2
    box = (c2 - rr, c2 - rr, c2 + rr, c2 + rr)
    ring_col = GREEN if ok else ELECTRIC
    if drawn > 0.001:
        d.arc(box, -90, -90 + 360 * min(1.0, drawn), fill=ring_col, width=max(2, ss * 2 - 1))          # saat 12'den saat yönünde
    r = ring or {}
    if drawn > 0.99 and r.get("aktif"):
        fill = float(r.get("doluluk") or 0.0)
        ice = tuple(int(c * 0.6) for c in (GREEN if ok else ICE))
        if fill > 0.002:
            d.arc(box, -90, -90 + 360 * min(1.0, fill), fill=ice, width=ss * 3)
        if r.get("belirsiz") and fill <= 0.002:
            a0 = -90 + (t * 80) % 360
            d.arc(box, a0, a0 + 60, fill=ice, width=ss * 3)
    elif ok and drawn > 0.99:
        d.arc(box, -90, 270, fill=tuple(int(c * 0.6) for c in GREEN), width=ss * 3)
    ring_img = big.resize((S, S), Image.BILINEAR)
    return Image.fromarray(np.maximum(np.asarray(img), np.asarray(ring_img)), "RGB")


class MiniCore:
    """tkinter Toplevel. `on_restore` çift tıklayınca çağrılır."""

    def __init__(self, root, snapshot: Callable[[], dict], on_restore: Callable[[], None], settings: Callable[[], dict]) -> None:
        import tkinter as tk
        from PIL import ImageTk
        self.tk, self._ImageTk = tk, ImageTk
        self.root, self.snapshot, self.on_restore, self.settings = root, snapshot, on_restore, settings
        self.win: Optional["tk.Toplevel"] = None
        self.canvas = None
        self._img = None
        self._item = None
        self._job = None
        self.t0 = time.monotonic()
        self._seq = None
        self._ok_until = 0.0
        self._drag = None
        self.visible = False
        self.chimes = 0

    # ------------------------------------------------------------------ pencere
    def show(self) -> None:
        tk = self.tk
        if self.win is None:
            w = tk.Toplevel(self.root)
            w.overrideredirect(True)
            w.configure(bg="#000000")
            try:
                w.wm_attributes("-transparentcolor", "#000000")                      # Windows: siyah = saydam
            except tk.TclError:
                pass
            c = tk.Canvas(w, width=SIZE, height=SIZE, bg="#000000", highlightthickness=0, cursor="hand2")
            c.pack()
            c.bind("<Double-Button-1>", lambda _e: self.on_restore())
            c.bind("<ButtonPress-1>", self._press)
            c.bind("<B1-Motion>", self._move)
            c.bind("<ButtonRelease-1>", self._release)
            self.win, self.canvas = w, c
            self._item = c.create_image(0, 0, anchor="nw")
        self._place()
        try:
            self.win.attributes("-topmost", bool(self.settings().get("mavi_mini_ustte", False)))
        except tk.TclError:
            pass
        self.win.deiconify()
        self.visible = True
        self._seq = (self.snapshot().get("halka") or {}).get("tamam_seq")
        if self._job is None:
            self._tick()

    def hide(self) -> None:
        self.visible = False
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None
        if self.win is not None:
            self.win.withdraw()

    def destroy(self) -> None:
        self.hide()
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:  # noqa: BLE001
                pass
            self.win = None

    def _work_area(self) -> tuple:
        try:
            import ctypes
            from ctypes import wintypes
            rc = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rc), 0)    # SPI_GETWORKAREA (görev çubuğu hariç)
            return rc.left, rc.top, rc.right, rc.bottom
        except Exception:  # noqa: BLE001
            return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _saved(self):
        try:
            return json.loads((yol.data_dir() / "mini.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def _place(self) -> None:
        saved = self._saved()
        l, t, r, b = self._work_area()
        if saved and isinstance(saved.get("x"), int) and isinstance(saved.get("y"), int):
            x = max(l, min(r - SIZE, saved["x"]))
            y = max(t, min(b - SIZE, saved["y"]))
        else:
            pos = str(self.settings().get("mavi_mini_konum", "sag_alt"))
            x = r - SIZE - 18 if pos.startswith("sag") else l + 18
            y = b - SIZE - 18 if pos.endswith("alt") else t + 18
        self.win.geometry(f"{SIZE}x{SIZE}+{int(x)}+{int(y)}")

    def _press(self, e) -> None:
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _move(self, e) -> None:
        if self._drag:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _release(self, _e) -> None:
        if self._drag:
            self._drag = None
            try:
                (yol.data_dir() / "mini.json").write_text(json.dumps({"x": self.win.winfo_x(), "y": self.win.winfo_y()}), encoding="utf-8")
            except OSError:
                pass

    # ------------------------------------------------------------------ çizim döngüsü
    def _tick(self) -> None:
        if not self.visible or self.win is None:
            self._job = None
            return
        snap = {}
        try:
            snap = self.snapshot()
            h = snap.get("halka") or {}
            if self._seq is not None and h.get("tamam_seq") != self._seq and h.get("tamam_ok") and not h.get("aktif"):
                self._ok_until = time.monotonic() + 1.5
                if self.settings().get("ui_sound", True):
                    ses_fx.play_chime(float(self.settings().get("ui_sound_volume", 40)) / 100.0)      # görev bitti: kristal çing
                    self.chimes += 1
            self._seq = h.get("tamam_seq")
            state = snap.get("durum", "idle")
            now = time.monotonic()
            ok = now < self._ok_until
            img = render(SIZE, now - self.t0, state, float((snap.get("seviye") or {}).get("voice", 0.0)), h, 1.0, ok)
            self._img = self._ImageTk.PhotoImage(img)
            self.canvas.itemconfig(self._item, image=self._img)
            delay = 200 if state == "sleep" else 66                    # uykuda 5 kare/sn, boşta ~15 kare/sn
        except Exception:  # noqa: BLE001
            log.debug("mini çizim hatası", exc_info=True)
            delay = 250
        try:
            self._job = self.root.after(delay, self._tick)
        except Exception:  # noqa: BLE001
            self._job = None
