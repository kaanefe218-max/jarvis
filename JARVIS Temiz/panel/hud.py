"""Holografik tasarim sistemi (tkinter canvas ile, ek kutuphane yok).

* FX: efekt kalitesi (yuksek / orta / dusuk). Dusuk: animasyon yok, bos durumda hicbir sey hareket etmez.
* anim(): kisa, iptal edilebilir animasyon yardimcisi (kalite dusukse ya da test modunda tek adimda biter).
* HoloWindow: sagdaki modul penceresinin "krom"u: pahli cok katmanli kenar, parlayan kose parantezleri, cetvel cizgili
  baslik seridi, kucult / geri al / kapat denetimleri, parcalarin birlesmesi seklinde acilis-kapanis, ara sira gecen tarama
  cizgisi, basari/hata isigi, mesgul gostergesi.
* Hicbir efekt sahte veri gostermez: yalnizca cerceve ve gercek durum (modul sirasi, mesgul olma, mesaj turu) cizilir.
"""
from __future__ import annotations

import math
import os
import time
import tkinter as tk
from typing import Callable, Optional

from .theme import BAD, CYAN, CYAN_D, DIM, GOOD, PANEL, WHITE

ORANGE = "#ff9a3c"          # kontrollu sicak vurgu (uyari / dikkat)
DEEP = "#040b10"            # pencere zemini (en derin katman)
BAND = "#08202a"            # baslik seridi
EDGE = "#1d5564"            # ince kenar
EDGE_D = "#0f2f3a"          # alt katman kenari
HEADER_H = 44


def mix(a: str, b: str, f: float) -> str:
    f = max(0.0, min(1.0, f))
    ra, rb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(ra[i] + (rb[i] - ra[i]) * f) for i in range(3))


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def sfx(name: str) -> None:
    """Arayuz sesi cal (sesler.py). Kapali / korumali / hata durumunda sessizce hicbir sey yapmaz; asla bloke etmez."""
    try:
        import sesler
        sesler.play(name)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- efekt kalitesi
class _Fx:
    """Kalite: 2 yuksek (tum efektler), 1 orta (animasyon var, bos durum hareketi yok), 0 dusuk (animasyon yok)."""
    NAMES = {"yüksek": 2, "orta": 1, "düşük": 0}
    LABELS = {2: "yüksek", 1: "orta", 0: "düşük"}

    def __init__(self) -> None:
        self.level = 2
        self._at = 0.0
        self.forced: Optional[int] = None          # testler / elle

    def refresh(self) -> int:
        if self.forced is not None:
            self.level = self.forced
            return self.level
        if time.monotonic() - self._at < 3:
            return self.level
        self._at = time.monotonic()
        try:
            import router
            v = router.setting_get("fx_quality", "yüksek")
            self.level = self.NAMES.get(str(v), 2)
        except Exception:  # noqa: BLE001
            self.level = 2
        return self.level

    @property
    def anim(self) -> bool:
        if os.environ.get("JARVIS_NO_ANIM") and self.forced is None:
            return False
        return self.refresh() >= 1

    @property
    def idle_fx(self) -> bool:
        if os.environ.get("JARVIS_NO_ANIM") and self.forced is None:
            return False
        return self.refresh() >= 2

    @property
    def fps(self) -> int:
        return 50 if self.refresh() >= 2 else 30


FX = _Fx()


class Anim:
    def __init__(self) -> None:
        self.job: Optional[str] = None
        self.widget: Optional[tk.Misc] = None
        self.finish: Optional[Callable] = None
        self.step: Optional[Callable] = None

    def cancel(self, complete: bool = False) -> None:
        if self.job and self.widget is not None:
            try:
                self.widget.after_cancel(self.job)
            except Exception:  # noqa: BLE001
                pass
        self.job = None
        if complete and self.step:
            self.step(1.0)
        fin, self.finish = self.finish, None
        if complete and fin:
            fin()


def anim(widget: tk.Misc, ms: int, step: Callable[[float], None], done: Optional[Callable] = None,
         handle: Optional[Anim] = None, ease_fn: Callable[[float], float] = ease) -> Anim:
    """step(p) p: 0..1 (yumusatilmis). Animasyon kapaliysa step(1) ve done hemen cagrilir."""
    h = handle or Anim()
    h.cancel()
    h.widget, h.step, h.finish = widget, step, done
    if not FX.anim or ms <= 0:
        step(1.0)
        h.finish = None
        if done:
            done()
        return h
    t0 = time.monotonic()
    gap = max(8, int(1000 / FX.fps))

    def tick() -> None:
        h.job = None
        p = (time.monotonic() - t0) * 1000 / ms
        try:
            if p >= 1:
                step(1.0)
                fin, h.finish = h.finish, None
                if fin:
                    fin()
                return
            step(ease_fn(p))
            h.job = widget.after(gap, tick)
        except tk.TclError:
            h.job = None

    h.job = widget.after(0, tick)
    return h


# ---------------------------------------------------------------- cizim yardimcilari
def chamfer_poly(w: float, h: float, inset: float, ch: float) -> list[tuple[float, float]]:
    i = inset
    return [(i + ch, i), (w - i, i), (w - i, h - i - ch), (w - i - ch, h - i), (i, h - i), (i, i + ch), (i + ch, i)]


def _trim(points: list[tuple[float, float]], frac: float) -> list[tuple[float, float]]:
    """Kapali cokgenin ilk `frac` kadarini cizecek nokta listesi (kenar boyunca buyuyen cizgi)."""
    if frac >= 0.999:
        return points
    seg = [math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)]
    need = sum(seg) * max(0.0, frac)
    out = [points[0]]
    for i, s in enumerate(seg):
        if need >= s:
            out.append(points[i + 1])
            need -= s
        else:
            f = need / s if s else 0
            a, b = points[i], points[i + 1]
            out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
            break
    return out


def bracket(c: tk.Canvas, x: float, y: float, dx: int, dy: int, ln: float, col: str, width: int = 2) -> None:
    """(x,y) kosesinde L seklinde parantez; dx,dy: ic yone yon (+1/-1)."""
    c.create_line(x, y + dy * ln, x, y, x + dx * ln, y, fill=col, width=width)


def tick_row(c: tk.Canvas, x0: float, x1: float, y: float, col: str, step: int = 8, long_every: int = 5,
             up: int = 4) -> None:
    n = int((x1 - x0) // step)
    for i in range(n + 1):
        x = x0 + i * step
        ln = up + 3 if i % long_every == 0 else up
        c.create_line(x, y, x, y - ln, fill=col)


def decorate_window(win: tk.Misc, bg: str, accent: str = CYAN, fade: bool = True) -> list:
    """Ayri (Windows baslik cubuklu) pencerelere holografik cerceve: dort kose parantezi + ince ust/alt isik cizgisi + yumusak belirme (alpha).
    Icerigi/islevi degistirmez (kose canvas'lari yalniz kosede 24x24 px yer kaplar; icerik >=14 px kenar boslugu birakir).
    Efekt kalitesi dusukse belirme animasyonu yok. Doner: olusturulan canvas listesi."""
    out: list = []
    for rx, ry, dx, dy in ((0, 0, 1, 1), (1, 0, -1, 1), (0, 1, 1, -1), (1, 1, -1, -1)):
        c = tk.Canvas(win, width=24, height=24, bg=bg, highlightthickness=0, bd=0)
        x0 = 1 if dx > 0 else 22
        y0 = 1 if dy > 0 else 22
        c.create_line(x0, y0 + dy * 18, x0, y0, x0 + dx * 18, y0, fill=accent, width=2)
        c.place(relx=rx, rely=ry, anchor={(1, 1): "nw", (-1, 1): "ne", (1, -1): "sw", (-1, -1): "se"}[(dx, dy)])
        tk.Misc.lift(c)       # Canvas.lift oge yukseltir; pencere (widget) yukseltmesi icin Misc.lift
        out.append(c)
    for ry, anchor in ((0, "n"), (1, "s")):
        ln = tk.Frame(win, bg=mix(bg, accent, 0.35), height=1)
        ln.place(relx=0.5, rely=ry, anchor=anchor, relwidth=0.9)
        out.append(ln)
    if fade and FX.anim:
        try:
            win.attributes("-alpha", 0.0)

            def step(t: float) -> None:
                try:
                    win.attributes("-alpha", max(0.0, min(1.0, t)))
                except tk.TclError:
                    pass
            anim(win, 220, step, lambda: step(1.0))
        except tk.TclError:
            pass
    return out


# ---------------------------------------------------------------- holografik pencere
class HoloWindow(tk.Frame):
    """Cerceve + baslik + `inner` icerik alani. Icerik widget'lari `inner` icine konur."""

    def __init__(self, root, on_close: Callable, on_minimize: Callable, on_restore: Callable) -> None:
        super().__init__(root, bg=DEEP, highlightthickness=0)
        self.on_close, self.on_minimize, self.on_restore = on_close, on_minimize, on_restore
        self.minimized = False
        self.tag = ""
        self.p = 1.0                  # kurulum ilerlemesi (0: yok, 1: tam)
        self.accent = CYAN
        self.flash_col: Optional[str] = None
        self.busy_phase: Optional[int] = None
        self.scan_x: Optional[float] = None
        self.hover: Optional[str] = None
        self._ctl: dict[str, tuple[float, float, float, float]] = {}
        self._a_open = Anim()
        self._a_flash = Anim()
        self._a_scan = Anim()
        self._a_reveal = Anim()
        self._busy_job: Optional[str] = None
        self._idle_job: Optional[str] = None
        self._busy_on = False
        self.chrome = tk.Canvas(self, bg=DEEP, highlightthickness=0, bd=0)
        self.chrome.place(x=0, y=0, relwidth=1.0, relheight=1.0)
        self.title = tk.Label(self, text="", bg=BAND, fg=WHITE, font=("Segoe UI Semibold", 11), anchor="w")
        self.status = tk.Label(self, text="", bg=BAND, fg=DIM, font=("Consolas", 8), anchor="w")
        self.inner = tk.Frame(self, bg=PANEL)
        self.chrome.bind("<Configure>", lambda _e: self.redraw())
        self.chrome.bind("<Motion>", self._motion)
        self.chrome.bind("<Leave>", lambda _e: self._set_hover(None))
        self.chrome.bind("<Button-1>", self._click)
        self._layout_children(1.0)

    # ---- yerlesim
    def _layout_children(self, q: float) -> None:
        w = max(self.winfo_width(), 200)
        self.title.place(x=18, y=4, width=max(60, w - 132), height=24)
        self.status.place(x=18, y=27, width=max(60, w - 250), height=14)
        self.title.lift()
        self.status.lift()
        self._place_inner(q)

    def _place_inner(self, q: float) -> None:
        h = max(self.winfo_height(), 120)
        top, bot = HEADER_H + 6, 12
        if self.minimized or q <= 0.01:
            self.inner.place_forget()
            return
        if q >= 0.999:
            self.inner.place(x=10, y=top, relwidth=1.0, width=-20, relheight=1.0, height=-(top + bot))
        else:
            self.inner.place(x=10, y=top, relwidth=1.0, width=-20, relheight=0.0, height=max(2, int((h - top - bot) * q)))
        self.inner.lift()

    def relayout(self) -> None:
        """Pencere boyutu degisince (panel yerlestirmesinden sonra) cagrilir."""
        self._layout_children(1.0 if self._a_reveal.job is None else getattr(self, "_q", 1.0))
        self.redraw()

    # ---- cizim
    def redraw(self) -> None:
        c = self.chrome
        try:
            w, h = c.winfo_width(), c.winfo_height()
        except tk.TclError:
            return
        if w < 60 or h < 30:
            return
        p, col = self.p, self.flash_col or self.accent
        c.delete("all")
        if p <= 0.001:
            return
        full = (EDGE if not self.flash_col else col)
        # katmanli pahli kenarlar (dis -> ic)
        for inset, ch, color, wd in ((1, 16, EDGE_D, 1), (4, 12, mix(EDGE_D, full, 0.35), 1), (7, 8, mix(EDGE_D, full, 0.75), 1)):
            pts = _trim(chamfer_poly(w, h, inset, ch), p)
            if len(pts) > 1:
                c.create_line(*[v for pt in pts for v in pt], fill=color, width=wd)
        # baslik seridi (soldan saga acilir)
        bx1 = 9 + (w - 18) * ease(min(1.0, p * 1.4))
        c.create_rectangle(9, 9, bx1, HEADER_H, fill=BAND, outline="")
        if bx1 > 40:
            c.create_line(9, HEADER_H, bx1, HEADER_H, fill=mix(BAND, CYAN, 0.45))
            tick_row(c, 12, bx1 - 3, HEADER_H, mix(BAND, CYAN_D, 0.8), 9, 5, 3)
        # kose parantezleri: disaridan yerine kayar
        off = (1 - ease(p)) * 28
        bc = mix(DEEP, self.flash_col or CYAN, min(1.0, 0.25 + p))
        bracket(c, 2 - off, 2 - off, 1, 1, 26, bc, 2)
        bracket(c, w - 3 + off, 2 - off, -1, 1, 26, bc, 2)
        bracket(c, 2 - off, h - 3 + off, 1, -1, 26, bc, 2)
        bracket(c, w - 3 + off, h - 3 + off, -1, -1, 26, bc, 2)
        # alt serit: ince cetvel
        if p > 0.5:
            tick_row(c, 24, w - 24, h - 6, mix(DEEP, EDGE, 0.8), 10, 5, 3)
        if p < 0.999:
            return
        # kontroller: kucult / geri al / kapat
        self._ctl.clear()
        x = w - 18
        for name, glyph in (("close", "✕"), ("restore", "❐" if self.minimized else "▢"), ("min", "—")):
            x0, y0, x1, y1 = x - 24, 14, x, 34
            self._ctl[name] = (x0, y0, x1, y1)
            hot = self.hover == name
            fill = ("#3a1218" if name == "close" else "#0f3a47") if hot else "#07202a"
            line = (BAD if name == "close" else CYAN) if hot else EDGE
            c.create_rectangle(x0, y0, x1, y1, fill=fill, outline=line)
            c.create_text((x0 + x1) / 2, (y0 + y1) / 2 - (1 if glyph == "—" else 0), text=glyph, fill=WHITE if hot else CYAN,
                          font=("Segoe UI Symbol", 9))
            x -= 30
        if self.tag:
            c.create_text(w - 112, HEADER_H - 8, text=self.tag, anchor="e", fill=CYAN_D, font=("Consolas", 7))
        # mesgul gostergesi: kosan 6 kutucuk
        if self.busy_phase is not None:
            for i in range(6):
                on = (self.busy_phase % 6) == i
                x0 = w - 214 + i * 11
                c.create_rectangle(x0, HEADER_H - 7, x0 + 7, HEADER_H - 3, fill=ORANGE if on else mix(BAND, ORANGE, 0.18), outline="")
        # tarama cizgisi
        if self.scan_x is not None:
            sx = self.scan_x * (w - 20) + 10
            c.create_line(sx - 40, 3, sx, 3, fill=mix(DEEP, CYAN, 0.35), width=1)
            c.create_line(sx - 14, 3, sx, 3, fill=CYAN, width=2)
            c.create_oval(sx - 2, 1, sx + 2, 5, fill="#ffffff", outline="")

    # ---- etkilesim
    def _hit(self, x: float, y: float) -> Optional[str]:
        for name, (x0, y0, x1, y1) in self._ctl.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        return None

    def _motion(self, e) -> None:
        self._set_hover(self._hit(e.x, e.y))

    def _set_hover(self, name: Optional[str]) -> None:
        if name != self.hover:
            self.hover = name
            self.chrome.configure(cursor="hand2" if name else "")
            self.redraw()

    def _click(self, e) -> None:
        name = self._hit(e.x, e.y)
        if name == "close":
            self.on_close()
        elif name == "min":
            self.on_minimize()
        elif name == "restore":
            self.on_restore() if self.minimized else self.on_minimize()

    # ---- animasyonlar
    def play_open(self, done: Optional[Callable] = None) -> None:
        """Parcalar birlesir: kenarlar cizilir, parantezler yerine oturur, sonra icerik yukaridan acilir."""
        self.p, self._q = 0.0, 0.0
        self._place_inner(0.0)

        def step(t: float) -> None:
            self.p = min(1.0, t / 0.62)
            q = max(0.0, (t - 0.55) / 0.45)
            self._q = q
            self._place_inner(q)
            self.redraw()

        def fin() -> None:
            self.p, self._q = 1.0, 1.0
            self._place_inner(1.0)
            self.redraw()
            self._start_idle()
            if done:
                done()

        anim(self, 360, step, fin, self._a_open)

    def play_close(self, done: Callable) -> None:
        self._stop_idle()
        self._place_inner(0.0)

        def step(t: float) -> None:
            self.p = 1.0 - t
            self.redraw()

        def fin() -> None:
            self.p = 1.0
            done()

        anim(self, 170, step, fin, self._a_open)

    def reveal(self, ms: int = 140) -> None:
        """Modul degisimi: icerik yukaridan asagi 'yuklenir' (veri tarama hissi)."""
        def step(t: float) -> None:
            self._q = t
            self._place_inner(t)
            if t >= 0.999:
                self._layout_children(1.0)

        anim(self, ms, step, None, self._a_reveal)

    def flash(self, kind: str) -> None:
        col = {"ok": GOOD, "err": BAD, "warn": ORANGE}.get(kind)
        if not col or not FX.anim or self.minimized:
            return
        self.flash_col = col

        def step(t: float) -> None:
            self.flash_col = col if t < 0.999 else None
            self.redraw()

        anim(self, 520, step, None, self._a_flash, ease_fn=lambda t: t)

    def set_busy(self, on: bool) -> None:
        if on == self._busy_on:
            return
        self._busy_on = on
        if not on:
            self.busy_phase = None
            if self._busy_job:
                try:
                    self.after_cancel(self._busy_job)
                except Exception:  # noqa: BLE001
                    pass
                self._busy_job = None
            self.redraw()
            return
        self.busy_phase = 0
        if FX.anim:
            self._busy_step()
        else:
            self.redraw()

    def _busy_step(self) -> None:
        self._busy_job = None
        if not self._busy_on or not self.winfo_ismapped():
            return
        self.busy_phase = (self.busy_phase or 0) + 1
        self.redraw()
        self._busy_job = self.after(110, self._busy_step)

    # ---- bos durum: arada bir tarama cizgisi (yalniz yuksek kalitede)
    def _start_idle(self) -> None:
        self._stop_idle()
        if FX.idle_fx:
            self._idle_job = self.after(6500, self._idle_scan)

    def _stop_idle(self) -> None:
        if self._idle_job:
            try:
                self.after_cancel(self._idle_job)
            except Exception:  # noqa: BLE001
                pass
            self._idle_job = None
        self._a_scan.cancel()
        self.scan_x = None

    def _idle_scan(self) -> None:
        self._idle_job = None
        if not self.winfo_ismapped() or self.minimized or not FX.idle_fx:
            return

        def step(t: float) -> None:
            self.scan_x = t if t < 0.999 else None
            self.redraw()

        def fin() -> None:
            self._idle_job = self.after(7000, self._idle_scan)

        anim(self, 1100, step, fin, self._a_scan, ease_fn=lambda t: t)

    def stop_all(self) -> None:
        for a in (self._a_open, self._a_flash, self._a_scan, self._a_reveal):
            a.cancel()
        self._stop_idle()
        self.set_busy(False)
