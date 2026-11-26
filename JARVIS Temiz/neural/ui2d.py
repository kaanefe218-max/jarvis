"""Tarayıcı bulunamazsa Neural V9'un tkinter 2D yedek görünümü (aynı gerçek durum; WebGL/tarayıcı gerektirmez).

Saniyede bir motorun anlık durumundan çizer: 23 birim, departmanlar, kanallar (aktif uçlu kanal cyan), durum renkleri,
çalışan görev ve bekleyen onaylar. Onay burada verilmez (yanlış tıklamaya karşı): onay için Sistem ekranı ya da sesli onay.
"""
from __future__ import annotations

import math
import tkinter as tk

from . import kayit

COL = {"idle": "#5D7182", "active": "#67DCFF", "retrying": "#67DCFF", "waiting": "#5D7182", "approval": "#E7BA68",
       "done": "#69C7A5", "error": "#FF6879"}
POS = {"sol_ust": (-0.62, -0.55), "ust_orta": (0, -0.78), "sag_ust": (0.62, -0.55), "sag_alt": (0.62, 0.5),
       "alt_orta": (0, 0.74), "sol_alt": (-0.62, 0.5)}
_win = None


def layout(w: int, h: int) -> dict:
    cx, cy, sx, sy = w / 2, h / 2 - 20, w * 0.42, h * 0.40
    pos = {kayit.CORE: (cx, cy)}
    for d in kayit.DEPARTMENTS:
        mx, my = cx + POS[d.konum][0] * sx * 1.1, cy + POS[d.konum][1] * sy
        pos[d.yonetici] = (mx, my)
        specs = [a for a in kayit.AGENTS_LIST if a.dept == d.id and a.rol == "uzman"]
        base = math.atan2(my - cy, mx - cx)
        for i, a in enumerate(specs):
            ang = base + (i / max(1, len(specs) - 1) - 0.5) * 1.6 if len(specs) > 1 else base
            pos[a.id] = (mx + math.cos(ang) * 62, my + math.sin(ang) * 46)
    return pos


def open_window(root, engine) -> None:
    global _win
    if _win is not None:
        try:
            _win.deiconify()
            _win.lift()
            return
        except tk.TclError:
            _win = None
    win = tk.Toplevel(root, bg="#04080E")
    win.title("NEURAL SYSTEM V9 — 2D")
    win.geometry("1100x720")
    cv = tk.Canvas(win, bg="#04080E", highlightthickness=0)
    cv.pack(fill="both", expand=True)
    _win = win

    def draw():
        if not win.winfo_exists():
            return
        try:
            snap = engine.snapshot()
        except Exception:  # noqa: BLE001
            win.after(1500, draw)
            return
        cv.delete("all")
        w, h = max(cv.winfo_width(), 600), max(cv.winfo_height(), 400)
        pos = layout(w, h)
        ag = snap["ajanlar"]
        on = lambda i: ag.get(i, {}).get("status") in ("active", "retrying", "approval")  # noqa: E731
        for a, b, kind in kayit.CHANNELS:
            (x1, y1), (x2, y2) = pos[a], pos[b]
            cv.create_line(x1, y1, (x1 + x2) / 2 + (y2 - y1) * 0.08, (y1 + y2) / 2 - (x2 - x1) * 0.08, x2, y2, smooth=True,
                           fill="#67DCFF" if on(a) and on(b) else "#1f4560", width=3 if kind == "ana" else 1.4)
        cx, cy = pos[kayit.CORE]
        cv.create_oval(cx - 46, cy - 46, cx + 46, cy + 46, outline="#67DCFF", width=2)
        cv.create_text(cx, cy, text="JARVIS\nCORE", fill="#D9EBF5", font=("Segoe UI Semibold", 10), justify="center")
        for a in kayit.AGENTS_LIST:
            if a.id == kayit.CORE:
                continue
            x, y = pos[a.id]
            r = 15 if a.rol == "yonetici" else 7
            cv.create_oval(x - r, y - r, x + r, y + r, fill=COL.get(ag.get(a.id, {}).get("status", "idle"), COL["idle"]), outline="")
            cv.create_text(x, y + r + 9, text=f"{a.no:02d}", fill="#7d93a5", font=("Consolas", 8))
        for d in kayit.DEPARTMENTS:
            x, y = pos[d.yonetici]
            cv.create_text(x, y - 30, text=d.ad.upper(), fill="#D9EBF5", font=("Segoe UI Semibold", 10))
        c = snap["sayaclar"]
        cv.create_text(16, 16, anchor="nw", fill="#D9EBF5", font=("Segoe UI Semibold", 12),
                       text=f"NEURAL SYSTEM V9  ·  {c['toplam_birim']} birim  ·  {c['aktif_ajan']} aktif  ·  "
                            f"{c['tamamlanan_bugun']} görev bugün  ·  {c['genel_durum']}")
        cur = snap["gorevler"][0] if snap["gorevler"] else None
        lines = [f"Görev: {cur['title']} — %{int(cur['progress'] * 100)}"] if cur else ["Çalışan görev yok (ağ boşta)."]
        lines += [f"Onay bekliyor: {x['summary'][:90]}" for x in snap["onaylar"][:3]]
        lines.append("Bu 2D yedek görünümdür (tarayıcı bulunamadı). Onay için Sistem ekranı ya da sesli onay kullanılır.")
        cv.create_text(16, h - 16, anchor="sw", fill="#7d93a5", font=("Segoe UI", 10), text="\n".join(lines))
        win.after(1000, draw)

    win.after(50, draw)
