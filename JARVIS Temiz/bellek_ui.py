"""Hafiza penceresi: kayitlari goruntule, ara, duzenle, sil, geri al, gorev bitir (JARVIS HUD temasi)."""
from __future__ import annotations

import datetime as dt
import tkinter as tk
from tkinter import ttk
from typing import Optional

import bellek

BG, PANEL, PANEL2, LINE = "#05090d", "#0a141b", "#0e1c25", "#16303b"
CYAN, GOLD, TEXT, DIM, GOOD, BAD = "#5dddef", "#ffc400", "#e5eef5", "#7a97a3", "#4be3a0", "#ff6b7a"
F = "Segoe UI"
KINDS = {"Tümü": "", "Bilgi": "fact", "Tercih": "preference", "Proje": "project", "Görev": "task", "Not": "note",
         "Konuşma özeti": "episode"}


class BellekWindow:
    def __init__(self, root: tk.Misc) -> None:
        self.win = tk.Toplevel(root)
        self.win.title("JARVIS — Hafıza")
        self.win.configure(bg=BG)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"{min(1000, sw - 40)}x{min(680, sh - 90)}+{max(0, (sw - 1000) // 2)}+20")
        self.win.minsize(760, 480)
        self.win.attributes("-topmost", True)
        self.win.after(500, lambda: self.win.attributes("-topmost", False))
        self.rows: dict[str, dict] = {}
        self._build()
        self.refresh()
        try:                        # holografik cerceve (kose parantezleri + belirme); islevi etkilemez
            from panel import hud
            hud.decorate_window(self.win, BG, CYAN)
        except Exception:  # noqa: BLE001
            pass

    def _btn(self, parent, text, cmd, primary=False):
        return tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, cursor="hand2",
                         bg=CYAN if primary else PANEL2, fg="#001014" if primary else "#9bdce8",
                         activebackground="#8fe9f6" if primary else "#11323b", font=(F, 10, "bold" if primary else "normal"),
                         highlightthickness=0 if primary else 1, highlightbackground=LINE, padx=12, pady=5)

    def _build(self) -> None:
        w = self.win
        s = ttk.Style(w)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("B.Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=26,
                    bordercolor=LINE, borderwidth=0, font=(F, 10))
        s.configure("B.Treeview.Heading", background=PANEL2, foreground=CYAN, relief="flat", font=(F, 9, "bold"))
        s.map("B.Treeview", background=[("selected", "#12384a")], foreground=[("selected", "#ffffff")])
        s.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT, arrowcolor=CYAN)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)])
        head = tk.Frame(w, bg=BG)
        head.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(head, text="HAFIZA", bg=BG, fg=CYAN, font=(F, 17, "bold")).pack(side="left")
        self.info = tk.StringVar()
        tk.Label(head, textvariable=self.info, bg=BG, fg=DIM, font=(F, 9)).pack(side="right")

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=16, pady=(0, 8))
        self.q = tk.StringVar()
        e = tk.Entry(bar, textvariable=self.q, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 11),
                     highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN, width=34)
        e.pack(side="left", ipady=5)
        self.q.trace_add("write", lambda *_: self.refresh())
        self.kind = tk.StringVar(value="Tümü")
        cb = ttk.Combobox(bar, textvariable=self.kind, values=list(KINDS), state="readonly", width=14)
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self._btn(bar, "Geri al (son silinen)", self.restore).pack(side="right")

        body = tk.Frame(w, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        body.pack(fill="both", expand=True, padx=16)
        cols = ("id", "tur", "metin", "onem", "kaynak", "tarih")
        self.tv = ttk.Treeview(body, columns=cols, show="headings", style="B.Treeview", selectmode="browse")
        for c, t, wd in (("id", "#", 46), ("tur", "Tür", 90), ("metin", "Kayıt", 520), ("onem", "Önem", 52),
                         ("kaynak", "Kaynak", 78), ("tarih", "Güncellendi", 100)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=wd, anchor="w" if c == "metin" else "center", stretch=(c == "metin"))
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.bind("<<TreeviewSelect>>", lambda _e: self._on_select())

        ed = tk.Frame(w, bg=BG)
        ed.pack(fill="x", padx=16, pady=10)
        self.text = tk.StringVar()
        self.entry = tk.Entry(ed, textvariable=self.text, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat",
                              font=(F, 11), highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.new_kind = tk.StringVar(value="Bilgi")
        ttk.Combobox(ed, textvariable=self.new_kind, values=[k for k in KINDS if k not in ("Tümü", "Konuşma özeti")],
                     state="readonly", width=9).pack(side="left", padx=6)
        self._btn(ed, "Ekle", self.add, True).pack(side="left")
        self._btn(ed, "Seçileni güncelle", self.edit).pack(side="left", padx=6)
        self._btn(ed, "Görevi bitir", self.done).pack(side="left")
        self._btn(ed, "Sil", self.remove).pack(side="left", padx=6)
        self.msg = tk.StringVar()
        tk.Label(w, textvariable=self.msg, bg=BG, fg=GOLD, font=(F, 9), anchor="w").pack(fill="x", padx=16, pady=(0, 10))

    def refresh(self) -> None:
        kind = KINDS.get(self.kind.get(), "")
        q = self.q.get().strip()
        if q:
            items = bellek.search(q, [kind] if kind else None, 100, touch=False)
        else:
            items = bellek.list_items(kind or None, limit=300) + (
                bellek.list_items("task", "done", 50) if kind in ("", "task") else [])
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        for r in items:
            tag = "k" if r.get("status") == "done" else ""
            iid = self.tv.insert("", "end", values=(
                r["id"], bellek.KIND_TR.get(r["kind"], r["kind"]) + (" ✔" if tag else ""), r["text"], r["importance"],
                r["source"], dt.datetime.fromtimestamp(r["updated"]).strftime("%d.%m.%Y")))
            self.rows[iid] = r
        allr = bellek.list_items(limit=1000)
        self.info.set(f"{len(allr)} aktif kayıt · veri yalnızca bu bilgisayarda · bellek.db")

    def _sel(self) -> Optional[dict]:
        s = self.tv.selection()
        return self.rows.get(s[0]) if s else None

    def _on_select(self) -> None:
        r = self._sel()
        if r:
            self.text.set(r["text"])

    def add(self) -> None:
        t = self.text.get().strip()
        mid, st = bellek.save(t, KINDS.get(self.new_kind.get(), "fact"), 3, "user")
        self.msg.set("Kaydedildi." if mid and st == "yeni" else ("Zaten vardı / benzeri güncellendi." if mid else
                                                                  "Kaydedilmedi: " + st.replace("reddedildi: ", "")))
        if mid:
            self.text.set("")
        self.refresh()

    def edit(self) -> None:
        r = self._sel()
        if not r:
            self.msg.set("Önce bir kayıt seç.")
            return
        self.msg.set(bellek.update(r["id"], text=self.text.get()))
        self.refresh()

    def remove(self) -> None:
        r = self._sel()
        if not r:
            self.msg.set("Önce bir kayıt seç.")
            return
        self.msg.set(bellek.delete(r["id"]) + " (Geri al düğmesiyle döndürebilirsin.)")
        self.text.set("")
        self.refresh()

    def done(self) -> None:
        r = self._sel()
        if r and r["kind"] == "task":
            self.msg.set(bellek.task_done(str(r["id"])))
            self.refresh()
        else:
            self.msg.set("Bir görev seç.")

    def restore(self) -> None:
        self.msg.set(bellek.restore_last())
        self.refresh()


_open: Optional[BellekWindow] = None


def open_window(root: tk.Misc) -> None:
    global _open
    try:
        if _open is not None and _open.win.winfo_exists():
            _open.refresh()
            _open.win.lift()
            return
    except tk.TclError:
        pass
    _open = BellekWindow(root)
