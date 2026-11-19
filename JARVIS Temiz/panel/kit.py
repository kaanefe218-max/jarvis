"""Ortak arayuz bilesenleri ve yardimcilar (butonlar, kartlar, tablolar, onay penceresi, hata cevirisi)."""
from __future__ import annotations

import tkinter as tk
import urllib.error
from tkinter import ttk
from typing import Callable, Optional

from . import hud, viz
from .theme import (BAD, BG, BTN, BTN_LINE, CYAN, CYAN_D, DIM, F, GOOD, INPUT, LINE, PANEL, PANEL2, WARN, WHITE, fnt)

_KINDS = {
    "normal": dict(bg="#0b2631", fg="#c9f1f8", abg="#14465a", afg="#ffffff", hl="#1d5564", hot=CYAN),
    "primary": dict(bg=CYAN, fg="#001014", abg="#9af0fa", afg="#001014", hl=CYAN, hot="#ffffff"),
    "danger": dict(bg="#2a1217", fg="#ff9aa6", abg="#4f1a24", afg="#ffd0d6", hl="#5a2a33", hot=BAD),
    "ghost": dict(bg=PANEL, fg=DIM, abg=PANEL2, afg=WHITE, hl=PANEL, hot=CYAN_D),
}


def lbl(parent, text: str = "", size: int = 10, color: str = WHITE, bold: bool = False, mono: bool = False,
        bg: str = PANEL, **kw) -> tk.Label:
    return tk.Label(parent, text=text, bg=bg, fg=color, font=fnt(size, bold, mono), **kw)


def btn(parent, text: str, cmd: Callable, kind: str = "normal", width: Optional[int] = None,
        enabled: bool = True) -> tk.Button:
    k = _KINDS.get(kind, _KINDS["normal"])
    b = tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, cursor="hand2", bg=k["bg"], fg=k["fg"],
                  activebackground=k["abg"], activeforeground=k["afg"], disabledforeground="#3f5560",
                  font=fnt(9, kind == "primary"), highlightthickness=1, highlightbackground=k["hl"],
                  padx=10, pady=5, width=width or 0)
    b._kind = kind  # type: ignore[attr-defined]
    if not enabled:
        b.configure(state="disabled", cursor="arrow")
    _button_fx(b, k)
    return b


def _button_fx(b: tk.Button, k: dict) -> None:
    """Fare ustune gelince renk/kenar isik gecisi, tiklayinca kisa parlama (efekt kalitesi dusukse aninda)."""
    a = hud.Anim()

    def to(target: float, ms: int) -> None:
        if str(b.cget("state")) == "disabled":
            return
        cur = getattr(b, "_fx_p", 0.0)

        def step(t: float) -> None:
            p = cur + (target - cur) * t
            b._fx_p = p  # type: ignore[attr-defined]
            try:
                b.configure(bg=hud.mix(k["bg"], k["abg"], p), highlightbackground=hud.mix(k["hl"], k["hot"], p))
            except tk.TclError:
                pass

        hud.anim(b, ms, step, None, a)

    b.bind("<Enter>", lambda _e: to(1.0, 120), add="+")
    b.bind("<Leave>", lambda _e: to(0.0, 160), add="+")

    def press(_e) -> None:
        if str(b.cget("state")) != "disabled":
            try:
                b.configure(highlightbackground="#ffffff")
            except tk.TclError:
                pass

    b.bind("<ButtonPress-1>", press, add="+")
    b.bind("<ButtonRelease-1>", lambda _e: to(1.0, 90), add="+")


def set_enabled(b: tk.Button, on: bool) -> None:
    b.configure(state="normal" if on else "disabled", cursor="hand2" if on else "arrow")


def entry(parent, var: Optional[tk.StringVar] = None, width: int = 20) -> tk.Entry:
    return tk.Entry(parent, textvariable=var, width=width, bg=INPUT, fg=WHITE, insertbackground=WHITE, relief="flat",
                    font=fnt(10), highlightthickness=1, highlightbackground=BTN_LINE, highlightcolor=CYAN)


def _corner(parent, x, y, dx, dy, col):
    c = tk.Canvas(parent, width=9, height=9, bg=PANEL2, highlightthickness=0, bd=0)
    c.create_line(0 if dx > 0 else 8, 8 if dy > 0 else 0, 0 if dx > 0 else 8, 0 if dy > 0 else 8,
                  8 if dx > 0 else 0, 0 if dy > 0 else 8, fill=col)
    c.place(relx=x, rely=y, anchor={(1, 1): "nw", (-1, 1): "ne", (1, -1): "sw", (-1, -1): "se"}[(dx, dy)])
    return c


def card(parent, title: str = "", pad: int = 10) -> tk.Frame:
    """Holografik kart: ince kenar, kose parantezleri, baslikta '◢' isareti ve uzayan cizgi."""
    f = tk.Frame(parent, bg=PANEL2, highlightthickness=1, highlightbackground="#12323d")
    for x, y, dx, dy in ((0, 0, 1, 1), (1, 0, -1, 1), (0, 1, 1, -1), (1, 1, -1, -1)):
        _corner(f, x, y, dx, dy, CYAN_D)
    if title:
        row = tk.Frame(f, bg=PANEL2)
        row.pack(fill="x", padx=pad, pady=(pad - 2, 2))
        lbl(row, "▌" + title.upper(), 8, CYAN, True, bg=PANEL2).pack(side="left")
        tk.Frame(row, bg="#12323d", height=1).pack(side="left", fill="x", expand=True, padx=(8, 0), pady=(2, 0))
    return f


def combo(parent, var: tk.StringVar, values: list, width: int = 18) -> ttk.Combobox:
    return ttk.Combobox(parent, textvariable=var, values=list(values), state="readonly", width=width,
                        style="P.TCombobox")


def tree(parent, cols: list[tuple[str, str, int]], height: int = 8, selectmode: str = "browse"):
    """cols: [(anahtar, baslik, genislik)]. (cerceve, ttk.Treeview) dondurur."""
    fr = tk.Frame(parent, bg=PANEL2)
    tv = ttk.Treeview(fr, columns=[c[0] for c in cols], show="headings", height=height, style="P.Treeview",
                      selectmode=selectmode)
    for key, title, w in cols:
        tv.heading(key, text=title)
        tv.column(key, width=w, anchor="w", stretch=(key == cols[-1][0] or w >= 160))
    sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview, style="P.Vertical.TScrollbar")
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return fr, tv


def text_box(parent, height: int = 8, wrap: str = "word", mono: bool = False) -> tuple[tk.Frame, tk.Text]:
    fr = tk.Frame(parent, bg=PANEL2)
    t = tk.Text(fr, height=height, wrap=wrap, bg=INPUT, fg=WHITE, insertbackground=WHITE, relief="flat",
                font=fnt(9, mono=mono), highlightthickness=1, highlightbackground=BTN_LINE, highlightcolor=CYAN,
                padx=8, pady=6)
    sb = ttk.Scrollbar(fr, orient="vertical", command=t.yview, style="P.Vertical.TScrollbar")
    t.configure(yscrollcommand=sb.set)
    t.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return fr, t


def set_text(t: tk.Text, text: str, readonly: bool = True) -> None:
    t.configure(state="normal")
    t.delete("1.0", "end")
    t.insert("1.0", text)
    if readonly:
        t.configure(state="disabled")


def progress(parent) -> "viz.GlowBar":
    """Bolmeli, parlayan uclu ilerleme cubugu (bar["value"] = 0..100)."""
    return viz.GlowBar(parent)


class Scrolled(tk.Frame):
    """Dikey kaydirilabilir alan: icerigi `.inner` icine koy. Fare tekerlegi imlec uzerindeyken calisir."""

    def __init__(self, parent, bg: str = PANEL) -> None:
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="P.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        for w in (self.canvas, self.inner):
            w.bind("<Enter>", lambda _e: self._bind_wheel())
            w.bind("<Leave>", lambda _e: self._unbind_wheel())

    def _bind_wheel(self) -> None:
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def _unbind_wheel(self) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, e) -> None:
        if self.inner.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-e.delta / 120), "units")


# ---------------------------------------------------------------- onay penceresi

def confirm_dialog(root, title: str, message: str, danger: bool = True, ok: str = "Onayla",
                   cancel: str = "Vazgeç") -> bool:
    """Tehlikeli islemler icin modal onay. True: onaylandi. Testlerde bu fonksiyon taklit edilir."""
    win = tk.Toplevel(root)
    win.title(title)
    win.configure(bg=hud.DEEP)
    win.transient(root)
    win.resizable(False, False)
    win.attributes("-topmost", True)
    try:
        win.overrideredirect(True)                      # holografik cerceveyi kendimiz ciziyoruz
    except tk.TclError:
        pass
    res = {"v": False}
    col = BAD if danger else CYAN
    chrome = tk.Canvas(win, bg=hud.DEEP, highlightthickness=0, bd=0)
    chrome.place(x=0, y=0, relwidth=1.0, relheight=1.0)
    fr = tk.Frame(win, bg=PANEL)
    lbl(fr, ("⚠  " if danger else "◈  ") + title, 13, col, True).pack(anchor="w", padx=20, pady=(16, 6))
    lbl(fr, message, 10, WHITE, wraplength=420, justify="left").pack(anchor="w", padx=20)
    row = tk.Frame(fr, bg=PANEL)
    row.pack(fill="x", padx=20, pady=16)

    def done(v: bool) -> None:
        res["v"] = v
        win.destroy()

    btn(row, ok, lambda: done(True), "danger" if danger else "primary").pack(side="right")
    btn(row, cancel, lambda: done(False)).pack(side="right", padx=(0, 8))
    win.bind("<Escape>", lambda _e: done(False))
    win.protocol("WM_DELETE_WINDOW", lambda: done(False))
    fr.update_idletasks()
    W, H = max(480, fr.winfo_reqwidth() + 26), fr.winfo_reqheight() + 26
    try:
        x = root.winfo_rootx() + max(0, (root.winfo_width() - W) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - H) // 3)
        win.geometry(f"{W}x{H}+{x}+{y}")
    except tk.TclError:
        pass

    def draw(p: float) -> None:
        chrome.delete("all")
        for inset, ch, c_, in ((1, 16, "#0f2f3a"), (4, 11, hud.mix("#0f2f3a", col, 0.5))):
            pts = hud._trim(hud.chamfer_poly(W, H, inset, ch), p)
            if len(pts) > 1:
                chrome.create_line(*[v for pt in pts for v in pt], fill=c_)
        off = (1 - p) * 20
        bc = hud.mix(hud.DEEP, col, min(1.0, 0.3 + p))
        hud.bracket(chrome, 2 - off, 2 - off, 1, 1, 22, bc)
        hud.bracket(chrome, W - 3 + off, 2 - off, -1, 1, 22, bc)
        hud.bracket(chrome, 2 - off, H - 3 + off, 1, -1, 22, bc)
        hud.bracket(chrome, W - 3 + off, H - 3 + off, -1, -1, 22, bc)

    def place_inner(q: float) -> None:
        if q <= 0.01:
            fr.place_forget()
        else:
            fr.place(x=12, y=12, width=W - 24, height=max(2, int((H - 24) * q)))

    def step(t: float) -> None:
        draw(min(1.0, t / 0.65))
        place_inner(max(0.0, (t - 0.5) / 0.5))

    hud.anim(win, 220, step)
    win.grab_set()
    win.focus_force()
    root.wait_window(win)
    return res["v"]


def tr_cap(s: str) -> str:
    """Turkce buyuk/kucuk harfe duyarli 'Ilk harf buyuk' (str.title() 'İ' harfini bozar)."""
    s = (s or "").replace("İ", "i").replace("I", "ı").lower()
    if not s:
        return s
    first = {"i": "İ", "ı": "I"}.get(s[0], s[0].upper())
    return first + s[1:]


# ---------------------------------------------------------------- hata cevirisi

def friendly_error(exc: BaseException) -> str:
    """Teknik istisnayi anlasilir Turkce mesaja cevirir."""
    msg = str(exc) or exc.__class__.__name__
    low = msg.lower()
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 429:
            return "Servis kotası doldu (429). Biraz bekleyip tekrar dene."
        return f"Sunucu hata verdi (HTTP {exc.code})."
    if isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)) or "timed out" in low \
            or "getaddrinfo" in low or "connection" in low:
        return "İnternet bağlantısı kurulamadı ya da zaman aşımı oldu."
    if "429" in low or "quota" in low or "resource_exhausted" in low:
        return "Gemini kotası dolmuş (ücretsiz sınır). Bir dakika sonra tekrar dene."
    if "api key" in low or "anahtar" in low:
        return "Gemini API anahtarı eksik ya da geçersiz (Ayarlar > API anahtarı)."
    if isinstance(exc, FileNotFoundError):
        return "Dosya ya da klasör bulunamadı."
    if isinstance(exc, PermissionError):
        return "Bu işlem için izin yok."
    if isinstance(exc, ValueError):
        return msg
    return f"Beklenmeyen hata: {msg[:160]}"
