"""Renkler, yazi tipleri ve ttk stilleri (JARVIS HUD temasi: koyu zemin, ince neon mavi ve beyaz)."""
from __future__ import annotations

BG = "#020608"
SIDE = "#040d12"
PANEL = "#071218"
PANEL2 = "#0b1c24"
LINE = "#143743"
INPUT = "#040d12"
BTN = "#10303c"
BTN_LINE = "#1f5a6b"
CYAN = "#5dddef"
CYAN_D = "#2a8fa0"
WHITE = "#e9f6f9"
DIM = "#6f8d99"
GOOD = "#4be3a0"
ORANGE = "#ff9a3c"
WARN = "#ffc400"
BAD = "#ff6b7a"

STATUS_COLORS = {"ok": GOOD, "busy": CYAN, "off": DIM, "na": "#34484f", "err": BAD, "warn": WARN}
STATUS_LABELS = {"ok": "Hazır", "busy": "Çalışıyor", "off": "Kapalı", "na": "Henüz kullanılamıyor",
                 "err": "Hata", "warn": "Dikkat"}

F = "Segoe UI"
FM = "Consolas"


def fnt(size: int = 10, bold: bool = False, mono: bool = False) -> tuple:
    return (FM if mono else F, size, "bold" if bold else "normal")


_applied: set = set()


def apply_ttk(root) -> None:
    """Treeview / Progressbar / Combobox / Scrollbar stilleri (bir kez)."""
    from tkinter import ttk

    if id(root) in _applied:
        return
    _applied.add(id(root))
    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except Exception:  # noqa: BLE001
        pass
    s.configure("P.Treeview", background=PANEL2, fieldbackground=PANEL2, foreground=WHITE, rowheight=24,
                bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2, borderwidth=0, font=(F, 9))
    s.configure("P.Treeview.Heading", background="#0a2029", foreground=CYAN, relief="flat", borderwidth=0,
                lightcolor="#0a2029", darkcolor="#0a2029", bordercolor="#0a2029", font=(F, 9, "bold"))
    s.map("P.Treeview.Heading", background=[("active", "#0f3140")])
    s.map("P.Treeview", background=[("selected", "#12384a")], foreground=[("selected", "#ffffff")])
    s.configure("P.Horizontal.TProgressbar", troughcolor=PANEL2, background=CYAN, bordercolor=LINE,
                lightcolor=CYAN, darkcolor=CYAN, thickness=8)
    s.configure("P.TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=WHITE, arrowcolor=CYAN,
                bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
    s.map("P.TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", WHITE)])
    s.configure("P.Vertical.TScrollbar", background="#123644", troughcolor=PANEL, bordercolor=PANEL, arrowcolor=CYAN_D,
                lightcolor="#123644", darkcolor="#123644", relief="flat", gripcount=0, borderwidth=0)
    s.map("P.Vertical.TScrollbar", background=[("active", CYAN_D), ("pressed", CYAN)],
          lightcolor=[("active", CYAN_D), ("pressed", CYAN)], darkcolor=[("active", CYAN_D), ("pressed", CYAN)])
    root.option_add("*TCombobox*Listbox.background", PANEL2)
    root.option_add("*TCombobox*Listbox.foreground", WHITE)
