"""Ortak arayuz bilesenleri ve yardimcilar (butonlar, kartlar, tablolar, onay penceresi, hata cevirisi)."""
from __future__ import annotations

import tkinter as tk
import urllib.error
from tkinter import ttk
from typing import Callable, Optional

from .theme import (BAD, BG, BTN, BTN_LINE, CYAN, CYAN_D, DIM, F, GOOD, INPUT, LINE, PANEL, PANEL2, WARN, WHITE, fnt)

_KINDS = {
    "normal": dict(bg=BTN, fg="#c9f1f8", abg="#174355", afg="#ffffff", hl=BTN_LINE),
    "primary": dict(bg=CYAN, fg="#001014", abg="#8fe9f6", afg="#001014", hl=CYAN),
    "danger": dict(bg="#2a1217", fg="#ff9aa6", abg="#4a1a22", afg="#ffd0d6", hl="#5a2a33"),
    "ghost": dict(bg=PANEL, fg=DIM, abg=PANEL2, afg=WHITE, hl=PANEL),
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
    return b


def set_enabled(b: tk.Button, on: bool) -> None:
    b.configure(state="normal" if on else "disabled", cursor="hand2" if on else "arrow")


def entry(parent, var: Optional[tk.StringVar] = None, width: int = 20) -> tk.Entry:
    return tk.Entry(parent, textvariable=var, width=width, bg=INPUT, fg=WHITE, insertbackground=WHITE, relief="flat",
                    font=fnt(10), highlightthickness=1, highlightbackground=BTN_LINE, highlightcolor=CYAN)


def card(parent, title: str = "", pad: int = 10) -> tk.Frame:
    f = tk.Frame(parent, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
    if title:
        lbl(f, title.upper(), 8, CYAN_D, True, bg=PANEL2).pack(anchor="w", padx=pad, pady=(pad - 2, 2))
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


def progress(parent) -> ttk.Progressbar:
    return ttk.Progressbar(parent, style="P.Horizontal.TProgressbar", maximum=100)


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
    win.configure(bg=BG)
    win.transient(root)
    win.resizable(False, False)
    win.attributes("-topmost", True)
    res = {"v": False}
    fr = tk.Frame(win, bg=PANEL, highlightthickness=1, highlightbackground=BAD if danger else LINE)
    fr.pack(padx=2, pady=2)
    lbl(fr, ("⚠  " if danger else "") + title, 13, BAD if danger else CYAN, True).pack(anchor="w", padx=20, pady=(18, 6))
    lbl(fr, message, 10, WHITE, wraplength=420, justify="left").pack(anchor="w", padx=20)
    row = tk.Frame(fr, bg=PANEL)
    row.pack(fill="x", padx=20, pady=18)

    def done(v: bool) -> None:
        res["v"] = v
        win.destroy()

    btn(row, ok, lambda: done(True), "danger" if danger else "primary").pack(side="right")
    btn(row, cancel, lambda: done(False)).pack(side="right", padx=(0, 8))
    win.bind("<Escape>", lambda _e: done(False))
    win.protocol("WM_DELETE_WINDOW", lambda: done(False))
    win.update_idletasks()
    try:
        x = root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_width()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - win.winfo_height()) // 3)
        win.geometry(f"+{x}+{y}")
    except tk.TclError:
        pass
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
