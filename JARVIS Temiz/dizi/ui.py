"""JARVIS AI Film Stüdyosu penceresi (tkinter, Studio ile aynı premium koyu tema + holografik çerçeve).

Sol   : dizi projeleri, yeni dizi formu, canlı üretim (ilerleme, çalışan uzman/ajan, aşama geçmişi), iptal/devam.
Sekmeler: Bölümler · Karakterler · Senaryo · Storyboard · Önizleme · Zaman çizelgesi · Kalite · YouTube · Stratejiler · Ekip.
Her düğme gerçek bir işlem yapar; veri yoksa "veri yok" yazılır (sahte istatistik yok).
"""
from __future__ import annotations

import json
import os
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Optional

from . import bible as B
from . import dikkat, ekip, hikaye, ogren, promptlar, teknik, yapim, yol

BG, PANEL, PANEL2, LINE = "#05090d", "#0a141b", "#0e1c25", "#16303b"
CYAN, GOLD, TEXT, DIM, GOOD, BAD = "#5dddef", "#ffc400", "#e5eef5", "#7a97a3", "#4be3a0", "#ff6b7a"
F = "Segoe UI"
_open: Optional["DiziWindow"] = None


class DiziWindow:
    def __init__(self, root: tk.Misc) -> None:
        self.win = tk.Toplevel(root)
        self.win.title("JARVIS — AI Film Stüdyosu (animasyon dizisi)")
        self.win.configure(bg=BG)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        W, H = min(1360, sw - 40), min(940, sh - 60)
        self.win.geometry(f"{W}x{H}+{max(0, (sw - W) // 2)}+10")
        try:
            from panel import hud
            self._deco = hud.decorate_window(self.win, BG, CYAN)
        except Exception:  # noqa: BLE001
            self._deco = None
        self.sid: Optional[str] = None
        self.ep = 1
        self._imgs: list = []
        self._style()
        top = tk.Frame(self.win, bg=BG)
        top.pack(fill="x", padx=18, pady=(14, 6))
        tk.Label(top, text="AI FİLM STÜDYOSU", bg=BG, fg=CYAN, font=(F, 17, "bold")).pack(side="left")
        self.head = tk.Label(top, text="", bg=BG, fg=DIM, font=(F, 10))
        self.head.pack(side="left", padx=14)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        left = tk.Frame(body, bg=PANEL, width=320, highlightthickness=1, highlightbackground=LINE)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self._build_left(left)
        self.nb = ttk.Notebook(body, style="D.TNotebook")
        self.nb.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.tabs = {}
        for key, title in (("bolum", "Bölümler"), ("karakter", "Karakterler"), ("senaryo", "Senaryo"), ("story", "Storyboard"),
                           ("onizle", "Önizleme"), ("zaman", "Zaman çizelgesi"), ("kalite", "Kalite"), ("yt", "YouTube"),
                           ("strateji", "Stratejiler"), ("ekip", "Ekip")):
            fr = tk.Frame(self.nb, bg=PANEL)
            self.nb.add(fr, text=title)
            self.tabs[key] = fr
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh_tab())
        self.refresh_series()
        self._tick()

    # ------------------------------------------------------------ yardımcılar
    def _style(self) -> None:
        st = ttk.Style(self.win)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("D.TNotebook", background=BG, borderwidth=0)
        st.configure("D.TNotebook.Tab", background=PANEL2, foreground=DIM, padding=(12, 6), font=(F, 10))
        st.map("D.TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", CYAN)])
        st.configure("D.Horizontal.TProgressbar", troughcolor=PANEL2, background=CYAN, bordercolor=LINE, lightcolor=CYAN, darkcolor=CYAN)

    def lbl(self, p, text="", size=10, color=TEXT, bold=False, **kw):
        return tk.Label(p, text=text, bg=kw.pop("bg", PANEL), fg=color, font=(F, size, "bold" if bold else "normal"), **kw)

    def btn(self, p, text, cmd, accent=False):
        b = tk.Button(p, text=text, command=cmd, bg=CYAN if accent else PANEL2, fg=BG if accent else TEXT, relief="flat",
                      activebackground=GOLD, activeforeground=BG, font=(F, 10, "bold" if accent else "normal"), padx=10, pady=5,
                      cursor="hand2", bd=0, highlightthickness=1, highlightbackground=LINE)
        return b

    def clear(self, fr):
        for w in fr.winfo_children():
            w.destroy()

    def ep_dir(self) -> Optional[Path]:
        return yol.series_dir(self.sid) / "bolumler" / f"B{self.ep:02d}" if self.sid else None

    def scroll(self, parent) -> tk.Frame:
        cv = tk.Canvas(parent, bg=PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=PANEL)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units") if cv.winfo_exists() else None)
        return inner

    # ------------------------------------------------------------ sol panel
    def _build_left(self, p) -> None:
        pad = dict(padx=14)
        self.lbl(p, "DİZİ PROJELERİ", 9, DIM, True).pack(anchor="w", pady=(12, 4), **pad)
        self.lst = tk.Listbox(p, bg=PANEL2, fg=TEXT, selectbackground=CYAN, selectforeground=BG, relief="flat", height=6,
                              font=(F, 10), highlightthickness=1, highlightbackground=LINE, activestyle="none")
        self.lst.pack(fill="x", **pad)
        self.lst.bind("<<ListboxSelect>>", self._pick_series)
        self.lbl(p, "YENİ DİZİ (doğal Türkçe istek)", 9, DIM, True).pack(anchor="w", pady=(12, 4), **pad)
        self.req = tk.Text(p, height=3, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10), wrap="word",
                           highlightthickness=1, highlightbackground=LINE)
        self.req.insert("1.0", "Amerika'da viral olabilecek dokuz bölümlük bir animasyon dizisi")
        self.req.pack(fill="x", **pad)
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x", pady=4, **pad)
        self.v_eps, self.v_sec = tk.IntVar(value=9), tk.IntVar(value=45)
        self.v_fmt = tk.StringVar(value="shorts")
        for txt, var, lo, hi in (("Bölüm", self.v_eps, 1, 24), ("Sn", self.v_sec, 25, 600)):
            self.lbl(row, txt, 9, DIM).pack(side="left")
            tk.Spinbox(row, from_=lo, to=hi, textvariable=var, width=4, bg=PANEL2, fg=TEXT, relief="flat", buttonbackground=PANEL2,
                       justify="center").pack(side="left", padx=(2, 8))
        ttk.Combobox(row, textvariable=self.v_fmt, values=["shorts", "uzun"], width=7, state="readonly").pack(side="left")
        self.btn(p, "DİZİ OLUŞTUR + PİLOT ÜRET", self._new, True).pack(fill="x", pady=(4, 2), **pad)
        self.lbl(p, "CANLI ÜRETİM", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        self.bar = ttk.Progressbar(p, style="D.Horizontal.TProgressbar", maximum=100)
        self.bar.pack(fill="x", **pad)
        self.stage = self.lbl(p, "", 10, TEXT, wraplength=290, justify="left")
        self.stage.pack(anchor="w", pady=(6, 2), **pad)
        self.agent = self.lbl(p, "", 10, GOLD, wraplength=290, justify="left")
        self.agent.pack(anchor="w", **pad)
        r2 = tk.Frame(p, bg=PANEL)
        r2.pack(fill="x", pady=6, **pad)
        self.btn(r2, "İptal", lambda: self._say(yapim.STUDIO.cancel())).pack(side="left")
        self.btn(r2, "Yarım kalanı sürdür", self._resume).pack(side="left", padx=6)
        self.hist = tk.Listbox(p, bg=PANEL2, fg=DIM, relief="flat", font=("Consolas", 9), highlightthickness=0, activestyle="none")
        self.hist.pack(fill="both", expand=True, pady=(4, 12), **pad)

    def _say(self, msg: str) -> None:
        self.head.configure(text=msg[:160])

    def _new(self) -> None:
        msg = yapim.new_series(self.req.get("1.0", "end").strip(), self.v_eps.get(), self.v_fmt.get(), self.v_sec.get())
        self._say(msg)

    def _resume(self) -> None:
        half = yapim.STUDIO.resume_info()
        self._say(yapim.make_episode(half[0]["series"], half[0]["ep"]) if half else "Yarım kalan bölüm yok.")

    def _tick(self) -> None:
        if not self.win.winfo_exists():
            return
        S = yapim.STUDIO
        with S.lock:
            pct, stage, role, agent, hist = S.pct, S.stage, S.role, S.agent, list(S.history)
            busy = S.busy()
        self.bar["value"] = pct
        self.stage.configure(text=stage if busy else (S.message or "Boşta."))
        self.agent.configure(text=f"Çalışan uzman: {role} ({agent})" if busy and role else "")
        if self.hist.size() != len(hist):
            self.hist.delete(0, "end")
            for h in hist[-60:]:
                self.hist.insert("end", f"{h['t']}  {h['role'][:18]:<18} {h['stage'][:40]}")
            self.hist.see("end")
        if not busy and getattr(self, "_was_busy", False):
            self.refresh_series()
        self._was_busy = busy
        self.win.after(800, self._tick)

    def refresh_series(self) -> None:
        self.series = yol.list_series()
        self.lst.delete(0, "end")
        for s in self.series:
            self.lst.insert("end", f"{s['title']}  ·  {s['episodes']} bölüm")
        if self.series and self.sid is None:
            self.sid = max(self.series, key=lambda x: x.get("updated", ""))["id"]
        if self.sid:
            idx = next((i for i, s in enumerate(self.series) if s["id"] == self.sid), None)
            if idx is not None:
                self.lst.selection_set(idx)
        self.refresh_tab()

    def _pick_series(self, _e=None) -> None:
        sel = self.lst.curselection()
        if sel:
            self.sid, self.ep = self.series[sel[0]]["id"], 1
            self.refresh_tab()

    # ------------------------------------------------------------ sekmeler
    def refresh_tab(self) -> None:
        key = list(self.tabs)[self.nb.index(self.nb.select())] if self.nb.select() else "bolum"
        fr = self.tabs[key]
        self.clear(fr)
        self._imgs = []
        b = B.load(self.sid) if self.sid else None
        if b:
            self.head.configure(text=f"{b['title']} — {b['logline'][:110]}")
        if key not in ("strateji", "ekip") and not b:
            self.lbl(fr, "Henüz dizi yok. Soldan isteğini yazıp 'DİZİ OLUŞTUR'a bas ya da JARVIS'e söyle.", 11, DIM).pack(pady=40)
            return
        getattr(self, "tab_" + key)(fr, b)

    def tab_bolum(self, fr, b) -> None:
        self.lbl(fr, f"SEZON · {len(b['season']['episodes'])} BÖLÜM   ·   Ana gizem: {b['season']['mystery'][:120]}", 10, GOLD, True,
                 wraplength=900, justify="left").pack(anchor="w", padx=14, pady=(12, 6))
        pilot_ok = yapim.STUDIO.pilot_passed(self.sid)
        for e in b["season"]["episodes"]:
            row = tk.Frame(fr, bg=PANEL2 if e["no"] == self.ep else PANEL, highlightthickness=1, highlightbackground=LINE)
            row.pack(fill="x", padx=14, pady=2)
            st = {"plan": "planlandı", "yazildi": "senaryo hazır", "hazir": "✔ hazır", "kalite_dusuk": "⚠ kalite düşük"}.get(e["status"], e["status"])
            col = GOOD if e["status"] == "hazir" else BAD if e["status"] == "kalite_dusuk" else DIM
            self.lbl(row, f"B{e['no']:02d}", 11, CYAN, True, bg=row["bg"]).pack(side="left", padx=8)
            self.lbl(row, f"{e['title']} — {e['logline'][:80]}", 10, TEXT, bg=row["bg"]).pack(side="left")
            self.lbl(row, st, 10, col, bg=row["bg"]).pack(side="right", padx=8)
            for w in row.winfo_children() + [row]:
                w.bind("<Button-1>", lambda _e, n=e["no"]: self._sel_ep(n))
        acts = tk.Frame(fr, bg=PANEL)
        acts.pack(fill="x", padx=14, pady=10)
        can = self.ep == 1 or pilot_ok
        self.btn(acts, f"B{self.ep:02d} ÜRET", lambda: self._say(yapim.make_episode(self.sid, self.ep)), True).pack(side="left")
        self.btn(acts, "Senaryoyu baştan yaz + üret", lambda: self._say(yapim.make_episode(self.sid, self.ep, True))).pack(side="left", padx=6)
        self.btn(acts, "Önizle", self._play).pack(side="left")
        self.btn(acts, "Klasörü aç", lambda: self._open(self.ep_dir())).pack(side="left", padx=6)
        self.btn(acts, "Yayınla (onaylı)", lambda: self._say(yapim.STUDIO.publish(self.sid, self.ep))).pack(side="left")
        if not can:
            self.lbl(fr, "Pilot kalite kontrolünü geçmeden 2+. bölüm üretilmez.", 10, BAD).pack(anchor="w", padx=14)

    def _sel_ep(self, n: int) -> None:
        self.ep = n
        self.refresh_tab()

    def _play(self) -> None:
        d = self.ep_dir()
        f = d / "bolum.mp4" if d else None
        if f and f.exists():
            os.startfile(f)   # noqa: S606
        else:
            self._say("Bu bölümün videosu henüz yok.")

    def _open(self, p: Optional[Path]) -> None:
        if p and p.exists():
            os.startfile(p)   # noqa: S606

    def tab_karakter(self, fr, b) -> None:
        from PIL import ImageTk

        from . import kukla
        inner = self.scroll(fr)
        for i, c in enumerate(b["characters"]):
            card = tk.Frame(inner, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
            card.grid(row=i // 2, column=i % 2, padx=10, pady=8, sticky="nw")
            im = ImageTk.PhotoImage(kukla.portrait(c["look"], "neutral", 170).convert("RGB"))
            self._imgs.append(im)
            tk.Label(card, image=im, bg=PANEL2).pack(side="left", padx=8, pady=8)
            txt = (f"{c['name']}  ({c['role']}, {c['age']})\nSes: {c['voice']['id']} — {B.VOICES.get(c['voice']['id'], '')} · hız {c['voice']['speed']}\n"
                   f"Kişilik: {c['personality']}\nKorku: {c['fears']}\nHedef: {c['goals']}\nGeçmiş: {c['backstory']}\nSır: {c['secret']}\n"
                   f"Durum: {c['status']} · ilk bölüm {c['introduced_in']} · görünüş kilidi {b['locks'].get(c['id'])}")
            self.lbl(card, txt, 9, TEXT, bg=PANEL2, justify="left", wraplength=360).pack(side="left", padx=6, pady=8)
        issues = B.check_locks(b)
        self.lbl(inner, "Tutarlılık: " + ("görünüş ve ses kilitleri sağlam." if not issues else "; ".join(issues)), 10,
                 GOOD if not issues else BAD).grid(row=99, column=0, columnspan=2, sticky="w", padx=10, pady=8)

    def tab_senaryo(self, fr, b) -> None:
        sp = self.ep_dir() / "senaryo.json"
        if not sp.exists():
            self.lbl(fr, f"B{self.ep:02d} senaryosu henüz yazılmadı.", 11, DIM).pack(pady=30)
            return
        self.lbl(fr, f"B{self.ep:02d} senaryosu (JSON). Düzenleyip kaydedersen doğrulanır; bir sonraki üretimde yalnız değişen çekimler "
                     f"yeniden çizilir.", 9, DIM).pack(anchor="w", padx=12, pady=(10, 4))
        self.txt = tk.Text(fr, bg=PANEL2, fg=TEXT, insertbackground=TEXT, font=("Consolas", 10), relief="flat", wrap="none")
        self.txt.insert("1.0", json.dumps(yol.read(sp), ensure_ascii=False, indent=1))
        self.txt.pack(fill="both", expand=True, padx=12)
        row = tk.Frame(fr, bg=PANEL)
        row.pack(fill="x", padx=12, pady=8)
        self.btn(row, "Kaydet (doğrula)", lambda: self._save_script(b, sp), True).pack(side="left")
        self.btn(row, "Kaydet + yeniden üret", lambda: self._save_script(b, sp, True)).pack(side="left", padx=6)

    def _save_script(self, b, sp: Path, render: bool = False) -> None:
        try:
            raw = json.loads(self.txt.get("1.0", "end"))
        except ValueError as exc:
            self._say(f"JSON hatalı: {exc}")
            return
        sc = hikaye.normalize_script(b, raw, self.ep)
        issues = B.check_script(b, sc, self.ep)
        yol.write(sp, sc)
        st = yol.read(sp.parent / "durum.json", {}) or {}
        (st.get("done") or {}).pop("bitti", None)
        (st.get("done") or {}).pop("storyboard", None)
        yol.write(sp.parent / "durum.json", st)
        self._say("Kaydedildi." + (f" Tutarsızlık: {issues[0]['mesaj']}" if issues else " Bible ile tutarlı.") +
                  (" " + yapim.make_episode(self.sid, self.ep) if render else ""))

    def _image_tab(self, fr, path: Path, missing: str) -> None:
        from PIL import Image, ImageTk
        if not path.exists():
            self.lbl(fr, missing, 11, DIM).pack(pady=30)
            return
        inner = self.scroll(fr)
        im = Image.open(path)
        w = max(400, self.nb.winfo_width() - 60)
        if im.width > w:
            im = im.resize((w, int(im.height * w / im.width)))
        ph = ImageTk.PhotoImage(im)
        self._imgs.append(ph)
        tk.Label(inner, image=ph, bg=PANEL).pack(padx=10, pady=10)

    def tab_story(self, fr, b) -> None:
        self._image_tab(fr, self.ep_dir() / "storyboard.png", "Storyboard bölüm üretilince oluşur.")

    def tab_onizle(self, fr, b) -> None:
        d = self.ep_dir()
        pkg = yol.read(d / "yayin.json") or {}
        info = yol.read(d / "render.json") or {}
        row = tk.Frame(fr, bg=PANEL)
        row.pack(fill="x", padx=12, pady=10)
        self.btn(row, "▶ Videoyu oynat", self._play, True).pack(side="left")
        if info:
            self.lbl(row, f"{info.get('duration', 0):.1f} sn · {info.get('size')} · {info.get('fps')} kare/sn · "
                          f"{info.get('beats')} çekim ({info.get('rendered')} yeni çizildi, {info.get('cached')} önbellekten)", 10, DIM).pack(side="left", padx=10)
        if pkg:
            self.lbl(fr, f"Başlık: {pkg['title']}\nAçıklama: {pkg['description'][:300]}\nEtiketler: {', '.join(pkg['tags'])}  "
                         f"{' '.join(pkg['hashtags'])}\n{pkg.get('not', '')}", 10, TEXT, justify="left", wraplength=900).pack(anchor="w", padx=12)
        if pkg.get("cover"):
            self._image_tab(fr, Path(pkg["cover"]), "")

    def tab_zaman(self, fr, b) -> None:
        info = yol.read(self.ep_dir() / "render.json") or {}
        tl = info.get("timeline") or []
        if not tl:
            self.lbl(fr, "Zaman çizelgesi bölüm üretilince oluşur.", 11, DIM).pack(pady=30)
            return
        cv = tk.Canvas(fr, bg=PANEL, highlightthickness=0, height=420)
        cv.pack(fill="both", expand=True, padx=12, pady=12)
        cv.update_idletasks()
        W = max(600, cv.winfo_width() - 20)
        total = info.get("duration") or tl[-1]["end"]
        cols = ["#1f6f8b", "#8b5a1f", "#5a1f8b", "#1f8b5a", "#8b1f3a", "#3a5a8b"]
        sc = yol.read(self.ep_dir() / "senaryo.json") or {"scenes": []}
        for bt in tl:
            x0, x1 = 10 + bt["start"] / total * W, 10 + bt["end"] / total * W
            cv.create_rectangle(x0, 30, x1, 90, fill=cols[bt["scene"] % len(cols)], outline=BG)
            shot = sc["scenes"][bt["scene"]]["shots"][min(bt["shot"], len(sc["scenes"][bt["scene"]]["shots"]) - 1)] if sc["scenes"] else {}
            cv.create_text(x0 + 4, 40, text=f"S{bt['scene'] + 1}.{bt['shot'] + 1}", anchor="w", fill=TEXT, font=(F, 8))
            cv.create_text(x0 + 4, 76, text=shot.get("type", ""), anchor="w", fill=DIM, font=(F, 7))
            for ln in bt["lines"]:
                lx0, lx1 = 10 + ln["start"] / total * W, 10 + ln["end"] / total * W
                cv.create_rectangle(lx0, 100, lx1, 116, fill=CYAN if not ln.get("via") else GOLD, outline="")
        for s in range(0, int(total) + 1, 5):
            x = 10 + s / total * W
            cv.create_line(x, 20, x, 124, fill=LINE)
            cv.create_text(x, 12, text=f"{s}s", fill=DIM, font=(F, 8))
        cv.create_text(10, 140, anchor="nw", fill=DIM, font=(F, 9),
                       text="Üst: çekimler (renk = sahne). Alt: replikler (mavi = ekranda konuşma, sarı = telsiz/telefon sesi).")

    def tab_kalite(self, fr, b) -> None:
        q = yol.read(self.ep_dir() / "kalite.json")
        den = yol.read(self.ep_dir() / "denetim.json") or {}
        if not q:
            self.lbl(fr, "Kalite raporu bölüm üretilince oluşur.", 11, DIM).pack(pady=30)
            return
        inner = self.scroll(fr)
        self.lbl(inner, f"Tahmini dikkat puanı: {q['toplam']}/10  ·  " + ("KALİTE KONTROLÜNÜ GEÇTİ" if q.get("gecti") else "eşiğin altında"),
                 13, GOOD if q.get("gecti") else BAD, True).pack(anchor="w", padx=12, pady=(10, 2))
        self.lbl(inner, q.get("uyari", dikkat.NOTE), 9, GOLD, wraplength=900, justify="left").pack(anchor="w", padx=12, pady=(0, 8))
        for k, v in q["puanlar"].items():
            row = tk.Frame(inner, bg=PANEL)
            row.pack(fill="x", padx=12, pady=1)
            self.lbl(row, q["adlar"].get(k, k), 10, TEXT, width=26, anchor="w").pack(side="left")
            cv = tk.Canvas(row, width=300, height=14, bg=PANEL2, highlightthickness=0)
            cv.pack(side="left")
            if v is not None:
                cv.create_rectangle(0, 0, 30 * v, 14, fill=GOOD if v >= 7 else GOLD if v >= 5 else BAD, outline="")
            self.lbl(row, "ölçülmedi" if v is None else f"{v}", 10, DIM).pack(side="left", padx=8)
        for title, items in (("Bulgular", q.get("bulgular") or []), ("Zayıf sahneler", [f"Sahne {w['scene'] + 1}: {w['problem']} → {w['fix']}" for w in q.get("zayif_sahneler") or []]),
                             ("Tutarsızlıklar", [i["mesaj"] for i in q.get("tutarsizlik") or []]),
                             ("Senaryo denetimi", [f"Düzeltme turu: {den.get('duzeltme_turu', 0)}", f"Model eleştirisi: {(den.get('model') or {}).get('verdict', 'yok')}"])):
            self.lbl(inner, title.upper(), 9, DIM, True).pack(anchor="w", padx=12, pady=(10, 2))
            for it in items or ["—"]:
                self.lbl(inner, "• " + str(it), 10, TEXT, wraplength=900, justify="left").pack(anchor="w", padx=18)

    def tab_yt(self, fr, b) -> None:
        a = yol.read(self.ep_dir() / "analiz.json")
        row = tk.Frame(fr, bg=PANEL)
        row.pack(fill="x", padx=12, pady=10)
        self.btn(row, "Gerçek YouTube verilerini oku", lambda: (self._say(ogren.analyze_episode(self.sid, self.ep).get("mesaj", "Okundu.")),
                                                                 self.refresh_tab()), True).pack(side="left")
        if not a:
            self.lbl(fr, "Bu bölüm için gerçek YouTube verisi yok (yayınlanmamış ya da okunmamış). Sahte istatistik gösterilmez.", 10, DIM,
                     wraplength=900).pack(anchor="w", padx=12)
            return
        m = a.get("metrikler") or {}
        lines = [f"Video: {a.get('video')}  ·  okuma: {a.get('zaman')}"]
        if m:
            lines.append(f"İzlenme {m['views']} · izlenen dakika {m['minutes']:.0f} · ort. süre {m['avg_secs']:.0f} sn · ort. izleme %{m['avg_pct']:.0f}")
            lines.append(f"Beğeni {m['likes']} · paylaşım {m['shares']} · abone kazanımı {m['subs']}")
        else:
            lines.append("YouTube henüz metrik üretmemiş.")
        for d in a.get("ayrilma") or []:
            lines.append(f"Ayrılma: {d['sn']:.0f}. sn (düşüş {d['dusus']:.2f}) sahne {d.get('sahne', '?')} — \"{d.get('replik', '')[:60]}\"")
        if a.get("ulkeler"):
            lines.append("Ülkeler: " + ", ".join(f"{c['ulke']} {c['izlenme']}" for c in a["ulkeler"]))
        lines.append("Sonraki bölüme geçiş: doğrudan API metriği yok; bir sonraki bölüm yayınlanınca izlenme oranı (vekil) hesaplanır.")
        for o in a.get("yorum_fikirleri") or []:
            lines.append("Yorumlardan seçenek: " + o)
        self.lbl(fr, "\n".join(lines), 10, TEXT, justify="left", wraplength=950).pack(anchor="w", padx=12)

    def tab_strateji(self, fr, b) -> None:
        inner = self.scroll(fr)
        self.lbl(inner, "HİKÂYE TEKNİKLERİ (özgün yapımlara uygulanır, kopyalanmaz)", 9, DIM, True).pack(anchor="w", padx=12, pady=(10, 4))
        for t in teknik.TECHNIQUES:
            self.lbl(inner, f"• {t['ad']} — {t['kontrol']}  [{t['kaynak']}]", 9, TEXT, wraplength=950, justify="left").pack(anchor="w", padx=16)
        self.lbl(inner, "PROMPT KÜTÜPHANESİ (gerçek kullanım istatistiği)", 9, DIM, True).pack(anchor="w", padx=12, pady=(12, 4))
        stats = promptlar.summary()
        if not stats:
            self.lbl(inner, "Henüz kullanım yok.", 9, DIM).pack(anchor="w", padx=16)
        for s in stats:
            self.lbl(inner, f"• {s['ad']}: {s['kullanim']} kullanım, {s['basari']} başarılı, {s['hata']} hatalı, sürüm {s['surum']}"
                            + (f", ort. puan {s['ort_puan']}" if s["ort_puan"] is not None else "")
                            + (f" — öğrenilen düzeltmeler: {' '.join(s['notlar'])}" if s["notlar"] else ""), 9, TEXT, wraplength=950,
                     justify="left").pack(anchor="w", padx=16)
        if b:
            self.lbl(inner, "GERÇEK İZLEYİCİ VERİSİNDEN DERSLER", 9, DIM, True).pack(anchor="w", padx=12, pady=(12, 4))
            self.lbl(inner, ogren.summary(self.sid), 9, TEXT, wraplength=950, justify="left").pack(anchor="w", padx=16)

    def tab_ekip(self, fr, b) -> None:
        self.lbl(fr, "YAPIM EKİBİ — mevcut Neural ajanlarına eklenen uzmanlıklar (Sistem ekranında canlı görünür)", 10, DIM, True).pack(
            anchor="w", padx=12, pady=(12, 6))
        cur = yapim.STUDIO.agent if yapim.STUDIO.busy() else ""
        for r in ekip.describe():
            on = r["ajan"] == cur
            self.lbl(fr, f"{'▶' if on else '•'} {r['ad']}  →  ajan {r['ajan']}", 11, GOLD if on else TEXT).pack(anchor="w", padx=18, pady=1)


def open_window(root: tk.Misc) -> None:
    global _open
    try:
        if _open is not None and _open.win.winfo_exists():
            _open.win.lift()
            _open.refresh_series()
            return
    except tk.TclError:
        pass
    _open = DiziWindow(root)
