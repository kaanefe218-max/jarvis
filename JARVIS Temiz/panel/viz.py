"""Holografik gorsellestirme bilesenleri (canvas). Hepsi GERCEK veriyle beslenir; veri yoksa uygun bos durum yazisi gosterir.

GlowBar   ilerleme cubugu (bolmeli, parlayan uc)            -> kit.progress
LiveBar   gecmisli canli olcum cubugu (alan grafigi + cubuk) -> Sistem Performansi
NodeGraph baglantili bilgi dugumleri                         -> Hafiza
FlowChain birbirine bagli gorev akisi                        -> Otonom Gorevler
Timeline  video zaman cizelgesi (dikkat egrisi + anlar)     -> Shorts Studyosu
"""
from __future__ import annotations

import math
import re
import tkinter as tk
from typing import Callable, Optional

from . import hud
from .theme import BAD, CYAN, CYAN_D, DIM, GOOD, PANEL2, WARN, WHITE

TRACK = "#0c2530"
ORANGE = hud.ORANGE


def level_color(pct: float) -> str:
    return BAD if pct >= 90 else (ORANGE if pct >= 75 else CYAN)


def empty_state(c: tk.Canvas, text: str, sub: str = "") -> None:
    w, h = max(c.winfo_width(), 200), max(c.winfo_height(), 60)
    c.create_text(w / 2, h / 2 - (8 if sub else 0), text=text, fill=DIM, font=("Segoe UI", 10))
    if sub:
        c.create_text(w / 2, h / 2 + 12, text=sub, fill="#456572", font=("Segoe UI", 8))


# ---------------------------------------------------------------- ilerleme cubuklari
class GlowBar(tk.Canvas):
    """Bolmeli ilerleme cubugu. `bar["value"] = 0..100` (ttk.Progressbar ile ayni kullanim)."""
    SEG, GAP = 8, 2

    def __init__(self, parent, height: int = 12, bg: str = PANEL2) -> None:
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0)
        self._v = 0.0
        self.bind("<Configure>", lambda _e: self.redraw())

    def __setitem__(self, key, value) -> None:
        if key == "value":
            v = max(0.0, min(100.0, float(value)))
            if abs(v - self._v) > 0.05:
                self._v = v
                self.redraw()
        elif key == "maximum":
            pass
        else:
            super().__setitem__(key, value)

    def __getitem__(self, key):
        if key == "value":
            return self._v
        if key == "maximum":
            return 100
        return super().__getitem__(key)

    def redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), int(self.cget("height"))
        if w < 20:
            return
        n = max(1, (w - 2) // (self.SEG + self.GAP))
        on = int(round(n * self._v / 100))
        for i in range(n):
            x = 1 + i * (self.SEG + self.GAP)
            lit = i < on
            col = (hud.mix(CYAN_D, CYAN, i / max(1, on - 1)) if lit else TRACK)
            if lit and i == on - 1 and self._v < 100:
                col = "#ffffff"                                  # parlayan uc
            self.create_rectangle(x, 2, x + self.SEG, h - 2, fill=col, outline="")


class LiveBar(GlowBar):
    """Gecmis grafigi (alan) + bolmeli cubuk. Her `bar["value"] = x` bir olcum ekler."""

    def __init__(self, parent, keep: int = 60) -> None:
        super().__init__(parent, height=34)
        self.hist: list[float] = []
        self.keep = keep

    def __setitem__(self, key, value) -> None:
        if key == "value":
            v = max(0.0, min(100.0, float(value)))
            self.hist.append(v)
            del self.hist[:-self.keep]
            self._v = v
            self.redraw()
        else:
            super().__setitem__(key, value)

    def redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), int(self.cget("height"))
        if w < 20:
            return
        col = level_color(self._v)
        gh = h - 12
        n = len(self.hist)
        for y in (gh * 0.5,):
            self.create_line(0, y, w, y, fill="#0d2a35", dash=(2, 4))
        if n >= 2:
            step = (w - 2) / (self.keep - 1)
            x0 = w - 1 - (n - 1) * step
            pts = [(x0 + i * step, gh - (gh - 2) * v / 100) for i, v in enumerate(self.hist)]
            self.create_polygon([(pts[0][0], gh)] + pts + [(pts[-1][0], gh)], fill=hud.mix(PANEL2, col, 0.28), outline="")
            self.create_line(*[c for p in pts for c in p], fill=col, width=1)
            self.create_oval(pts[-1][0] - 2, pts[-1][1] - 2, pts[-1][0] + 2, pts[-1][1] + 2, fill="#ffffff", outline="")
        nseg = max(1, (w - 2) // (self.SEG + self.GAP))
        on = int(round(nseg * self._v / 100))
        for i in range(nseg):
            x = 1 + i * (self.SEG + self.GAP)
            self.create_rectangle(x, h - 7, x + self.SEG, h - 2, fill=(hud.mix(CYAN_D, col, i / max(1, on)) if i < on else TRACK),
                                  outline="")


# ---------------------------------------------------------------- hafiza dugum agi
KIND_COLORS = {"fact": CYAN, "preference": "#7aa7ff", "project": "#4be3a0", "task": ORANGE, "note": "#c9f1f8",
               "episode": "#8e7dff"}
_STOP = {"için", "ama", "gibi", "daha", "çok", "bir", "ile", "olan", "that", "this", "with", "have", "kaan", "jarvis",
         "olarak", "bunu", "şunu", "kadar", "sonra", "önce"}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[\wçğıöşüÇĞİÖŞÜ]{5,}", text.lower()) if w not in _STOP}


class NodeGraph(tk.Canvas):
    """Hafiza kayitlari: merkezde JARVIS, turler dugum merkezleri, kayitlar dugumler; ortak kelimeli kayitlar birbirine bagli.
    Fare ustune gelince dugum ve baglantilari vurgulanir, metni altta gorunur; tiklayinca `on_pick(kayit)` cagrilir."""

    def __init__(self, parent, height: int = 230, kind_tr: Optional[dict] = None,
                 on_pick: Optional[Callable[[dict], None]] = None) -> None:
        super().__init__(parent, height=height, bg="#030a0f", highlightthickness=1, highlightbackground="#12323d", bd=0)
        self.items: list[dict] = []
        self.kind_tr = kind_tr or {}
        self.on_pick = on_pick
        self.nodes: list[tuple[float, float, dict]] = []
        self.hubs: dict[str, tuple[float, float]] = {}
        self.links: list[tuple[int, int]] = []
        self.hover: Optional[int] = None
        self.selected: Optional[int] = None
        self.bind("<Configure>", lambda _e: self.layout())
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<Button-1>", self._click)

    def set_items(self, items: list[dict]) -> None:
        self.items = list(items)[:70]
        self.layout()

    def layout(self) -> None:
        w, h = max(self.winfo_width(), 300), int(self.cget("height"))
        cx, cy = w / 2, h / 2
        self.nodes, self.hubs, self.links = [], {}, []
        kinds = [k for k in KIND_COLORS if any(i["kind"] == k for i in self.items)]
        R1 = h * 0.17
        for ki, k in enumerate(kinds):
            a = -math.pi / 2 + 2 * math.pi * ki / max(1, len(kinds))
            self.hubs[k] = (cx + math.cos(a) * R1 * 3.2, cy + math.sin(a) * R1)
            group = [i for i in self.items if i["kind"] == k]
            sector = 2 * math.pi / max(1, len(kinds)) * 0.86
            cols = max(1, math.ceil(len(group) / 3))
            for gi, it in enumerate(group):
                ring, col = gi % 3, gi // 3
                ang = a - sector / 2 + sector * ((col + 0.5) / cols)
                r = R1 + 26 + ring * 15 + (col % 2) * 6
                self.nodes.append((cx + math.cos(ang) * r * 3.1, cy + math.sin(ang) * r * 0.95, it))
        # ortak kelimeli kayitlar arasi baglantilar
        ws = [_words(n[2]["text"]) for n in self.nodes]
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                if len(self.links) < 40 and ws[i] & ws[j]:
                    self.links.append((i, j))
        self.redraw()

    def _nearest(self, x, y) -> Optional[int]:
        best, bd = None, 14.0
        for i, (nx, ny, _it) in enumerate(self.nodes):
            d = math.hypot(nx - x, ny - y)
            if d < bd:
                best, bd = i, d
        return best

    def _motion(self, e) -> None:
        self._set_hover(self._nearest(e.x, e.y))

    def _set_hover(self, i: Optional[int]) -> None:
        if i != self.hover:
            self.hover = i
            self.configure(cursor="hand2" if i is not None else "")
            self.redraw()

    def _click(self, e) -> None:
        i = self._nearest(e.x, e.y)
        if i is not None:
            self.selected = i
            self.redraw()
            if self.on_pick:
                self.on_pick(self.nodes[i][2])

    def select_id(self, rid) -> None:
        self.selected = next((i for i, n in enumerate(self.nodes) if n[2].get("id") == rid), None)
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w, h = max(self.winfo_width(), 300), int(self.cget("height"))
        cx, cy = w / 2, h / 2
        for r in (0.18, 0.34, 0.5):                                       # ince derinlik halkalari
            self.create_oval(cx - w * r, cy - h * r * 1.55, cx + w * r, cy + h * r * 1.55, outline="#0a1c25")
        if not self.items:
            empty_state(self, "Henüz hafıza kaydı yok", "JARVIS seni tanıdıkça bilgi düğümleri burada belirir.")
            return
        act = self.hover if self.hover is not None else self.selected
        linked = {act} if act is not None else set()
        for i, j in self.links:
            hot = act in (i, j)
            if hot:
                linked.update((i, j))
            a, b = self.nodes[i], self.nodes[j]
            self.create_line(a[0], a[1], b[0], b[1], fill=ORANGE if hot else "#3a2a1c", width=1)
        for k, (hx, hy) in self.hubs.items():
            self.create_line(cx, cy, hx, hy, fill="#18495a")
        for i, (nx, ny, it) in enumerate(self.nodes):
            hx, hy = self.hubs[it["kind"]]
            self.create_line(hx, hy, nx, ny, fill="#123340" if i not in linked else CYAN_D)
        for k, (hx, hy) in self.hubs.items():
            col = KIND_COLORS.get(k, CYAN)
            self.create_oval(hx - 9, hy - 9, hx + 9, hy + 9, outline=col, width=1)
            self.create_oval(hx - 4, hy - 4, hx + 4, hy + 4, fill=col, outline="")
            self.create_text(hx, hy + 17, text=self.kind_tr.get(k, k).upper(), fill=col, font=("Consolas", 7, "bold"))
        self.create_oval(cx - 14, cy - 14, cx + 14, cy + 14, outline=CYAN, width=2)
        self.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill="#ffffff", outline="")
        self.create_text(cx, cy + 25, text="JARVIS", fill=CYAN, font=("Consolas", 7, "bold"))
        for i, (nx, ny, it) in enumerate(self.nodes):
            col = KIND_COLORS.get(it["kind"], CYAN)
            r = 2.5 + min(4, max(0, int(it.get("importance", 3)) - 1)) * 0.8
            if it.get("status") == "done":
                col = "#456572"
            if i == act:
                self.create_oval(nx - r - 6, ny - r - 6, nx + r + 6, ny + r + 6, outline="#ffffff")
            elif i in linked:
                self.create_oval(nx - r - 4, ny - r - 4, nx + r + 4, ny + r + 4, outline=ORANGE)
            self.create_oval(nx - r, ny - r, nx + r, ny + r, fill=col, outline="")
        if act is not None and act < len(self.nodes):
            it = self.nodes[act][2]
            txt = f"{self.kind_tr.get(it['kind'], it['kind']).upper()}  ·  {it['text'][:90]}"
            self.create_rectangle(6, h - 24, w - 6, h - 6, fill="#05141b", outline="#12323d")
            self.create_text(12, h - 15, text=txt, anchor="w", fill=WHITE, font=("Segoe UI", 8))
        self.create_text(8, 8, text=f"{len(self.nodes)} DÜĞÜM  ·  {len(self.links)} BAĞLANTI", anchor="nw", fill=CYAN_D,
                         font=("Consolas", 7))


# ---------------------------------------------------------------- gorev akisi
STATE_COL = {"running": CYAN, "done": GOOD, "error": BAD, "cancelled": WARN, "bitti": GOOD}


class FlowChain(tk.Canvas):
    """Gorevleri dikey bir akis zinciri olarak cizer: dugum (ilerleme yayi) -> baglanti -> sonraki dugum.
    Calisan gorevin baglantisinda hareketli noktalar akar (yalniz kalite yeterliyse, kendi zamanlayicisiyla)."""
    ROW = 46

    def __init__(self, parent) -> None:
        super().__init__(parent, height=130, bg="#030a0f", highlightthickness=1, highlightbackground="#12323d", bd=0)
        self.rows: list[dict] = []
        self.phase = 0
        self._job: Optional[str] = None
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Destroy>", lambda _e: self.stop())

    def set_rows(self, rows: list[dict]) -> None:
        """rows: {label, module, state(running|done|error|cancelled), pct, elapsed}"""
        self.rows = rows[:12]
        self.configure(height=max(110, self.ROW * len(self.rows) + 18))
        self.redraw()
        any_run = any(r["state"] == "running" for r in self.rows)
        if any_run and hud.FX.anim and self._job is None and self.winfo_ismapped():
            self._job = self.after(90, self._step)

    def stop(self) -> None:
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None

    def _step(self) -> None:
        self._job = None
        if not self.winfo_ismapped() or not any(r["state"] == "running" for r in self.rows):
            return
        self.phase = (self.phase + 1) % 1000
        self.redraw()
        self._job = self.after(90, self._step)

    def redraw(self) -> None:
        self.delete("all")
        w = max(self.winfo_width(), 300)
        if not self.rows:
            empty_state(self, "Çalışan ya da biten iş yok", "Araştırma, ekran analizi veya Shorts başlatınca akış burada görünür.")
            return
        x = 34
        for i, r in enumerate(self.rows):
            y = 26 + i * self.ROW
            col = STATE_COL.get(r["state"], DIM)
            if i + 1 < len(self.rows):
                nxt = self.rows[i + 1]
                run = r["state"] == "running"
                self.create_line(x, y + 16, x, y + self.ROW - 16, fill=hud.mix("#0c2530", col, 0.6 if run else 0.35), width=2)
                if run:
                    for k in range(3):
                        t = ((self.phase * 0.045) + k / 3) % 1.0
                        yy = y + 16 + (self.ROW - 32) * t
                        self.create_oval(x - 2, yy - 2, x + 2, yy + 2, fill="#ffffff", outline="")
            self.create_oval(x - 14, y - 14, x + 14, y + 14, outline="#0f3140", width=3)
            pct = float(r.get("pct") or (100 if r["state"] == "done" else 0))
            if pct > 0.5:
                self.create_arc(x - 14, y - 14, x + 14, y + 14, start=90, extent=-min(359.9, 3.6 * pct), style="arc", outline=col,
                                width=3)
            glyph = {"done": "✓", "error": "✕", "cancelled": "–"}.get(r["state"], f"{pct:.0f}")
            self.create_text(x, y, text=glyph, fill=col if r["state"] != "running" else WHITE,
                             font=("Consolas", 8 if glyph.isdigit() else 10, "bold"))
            self.create_text(x + 28, y - 7, text=str(r["label"])[:44], anchor="w", fill=WHITE, font=("Segoe UI", 9))
            tag = {"running": "ÇALIŞIYOR", "done": "TAMAMLANDI", "error": "HATA", "cancelled": "İPTAL / ATLANDI",
                   "pending": "BEKLİYOR"}.get(r["state"], r["state"])
            self.create_text(x + 28, y + 9, text=f"{str(r.get('module', '')).upper()}  ·  {tag}  ·  {r.get('elapsed', 0):.0f} sn",
                             anchor="w", fill=col if r["state"] != "done" else DIM, font=("Consolas", 7))


# ---------------------------------------------------------------- video zaman cizelgesi
class Timeline(tk.Canvas):
    """Shorts Studyosu: dikkat egrisi (gercek analiz), onemli anlar, secili ogeler, cetvel. Veri yoksa bos durum."""

    def __init__(self, parent, height: int = 118, on_pick: Optional[Callable[[int], None]] = None) -> None:
        super().__init__(parent, height=height, bg="#030a0f", highlightthickness=1, highlightbackground="#12323d", bd=0)
        self.analysis: Optional[dict] = None
        self.selected: set = set()
        self.on_pick = on_pick
        self.hot: Optional[int] = None
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _e: self._hot(None))
        self.bind("<Button-1>", self._click)

    def set_analysis(self, a: Optional[dict], selected: Optional[set] = None) -> None:
        self.analysis = a
        self.selected = set(selected or ())
        self.redraw()

    def _dur(self) -> float:
        a = self.analysis or {}
        d = float((a.get("info") or {}).get("duration") or 0)
        if d <= 0 and a.get("moments"):
            d = max(m["e"] for m in a["moments"])
        return d or 1.0

    def _x(self, t: float, w: float) -> float:
        return 10 + (w - 20) * t / self._dur()

    def _at(self, x: float) -> Optional[int]:
        if not self.analysis:
            return None
        w = max(self.winfo_width(), 300)
        for m in self.analysis["moments"]:
            if self._x(m["s"], w) - 2 <= x <= self._x(m["e"], w) + 2:
                return m["id"]
        return None

    def _motion(self, e) -> None:
        self._hot(self._at(e.x))

    def _hot(self, mid: Optional[int]) -> None:
        if mid != self.hot:
            self.hot = mid
            self.configure(cursor="hand2" if mid is not None else "")
            self.redraw()

    def _click(self, e) -> None:
        mid = self._at(e.x)
        if mid is not None and self.on_pick:
            self.on_pick(mid)

    def redraw(self) -> None:
        self.delete("all")
        w, h = max(self.winfo_width(), 300), int(self.cget("height"))
        a = self.analysis
        if not a or not a.get("moments"):
            empty_state(self, "Henüz analiz yok", "Bir video seçip 'Video analiz et' de; dikkat eğrisi ve anlar burada çıkar.")
            return
        d, base = self._dur(), h - 30
        top = 16
        curve = a.get("curve") or []
        if curve:
            mx = max(curve) or 1.0
            pts = []
            for i, v in enumerate(curve):
                t = min(d, i * 10)
                pts.append((self._x(t, w), base - (base - top - 6) * v / mx))
            self.create_polygon([(pts[0][0], base)] + pts + [(pts[-1][0], base)], fill="#0d3340", outline="")
            self.create_line(*[c for p in pts for c in p], fill=CYAN_D, width=1)
        for m in a["moments"]:
            x0, x1 = self._x(m["s"], w), self._x(m["e"], w)
            sel = m["id"] in self.selected
            hot = m["id"] == self.hot
            col = ORANGE if sel else (CYAN if hot else "#2aa3b8")
            self.create_rectangle(x0, top, max(x1, x0 + 3), base, fill=hud.mix("#030a0f", col, 0.22 if not (sel or hot) else 0.38),
                                  outline=col)
            self.create_text((x0 + max(x1, x0 + 3)) / 2, top - 6, text=str(m["id"]), fill=col, font=("Consolas", 7, "bold"))
        # cetvel
        step = next((s for s in (15, 30, 60, 120, 300, 600, 900, 1800, 3600) if (w - 20) * s / d >= 56), 3600)
        t = 0.0
        while t <= d:
            x = self._x(t, w)
            self.create_line(x, base, x, base + 5, fill=DIM)
            self.create_text(x, base + 14, text=f"{int(t // 60):02d}:{int(t % 60):02d}", fill="#456572", font=("Consolas", 7))
            t += step
        self.create_line(10, base, w - 10, base, fill="#1d5564")
        if self.hot is not None:
            mm = next((m for m in a["moments"] if m["id"] == self.hot), None)
            if mm:
                self.create_text(w - 10, 4, anchor="ne", fill=WHITE, font=("Segoe UI", 8),
                                 text=f"#{mm['id']}  puan {mm['score']}  ·  {mm['title'][:40]}")
