"""Studio penceresinin Restorasyon / ASMR modu (yerel, konusmasiz kaynaklar). StudioWindow'a karisim (mixin) olarak eklenir.

Orta panel: kurgu plani kartlari (rol, kaynak zamani, kadraj, yazi, "emin degilim" uyarilari); her kart tek basina duzenlenir.
Sag panel: kaynak onizleme (kadraj penceresi cizilir) ve hazir Shorts. Hicbir sey otomatik yuklenmez.
"""
from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from . import anlatim, montaj
from .kurgu import window_frac

LAYOUT_NAMES = {"9:16 kırpma": "fill", "4:5 + bulanık zemin": "wide", "Tam kare": "fit"}
ENGINE_NAMES = {"Kendi kaydım (önerilen)": "dosya", "Yerel doğal ses (Kokoro)": "kokoro", "Windows sesi (yerel)": "sapi", "Edge sesi (çevrimiçi, yerel değil)": "edge"}
ROLE_NAMES = {"acilis": "AÇILIŞ", "surec": "SÜREÇ", "sonuc": "SONUÇ"}


class RestoreMixin:
    # ------------------------------------------------------------------ ayarlar paneli
    def _build_restore_settings(self, p: tk.Frame, F: str, PANEL: str, PANEL2: str, LINE: str, TEXT: str, DIM: str,
                                GOLD: str) -> None:
        pad = dict(padx=16)
        self._button(p, "🔎  ÜCRETSİZ KLİP BUL  (örnek video gerekmez)", self._r_find).pack(fill="x", pady=(14, 0), **pad)
        self._label(p, "Serbest lisanslı klipleri (Pixabay / YouTube CC BY) arar. Hiçbir şey indirmez; indirmeden önce "
                       "kaynak, lisans ve boyutu gösterip onayını ister.", 8, DIM, wraplength=290, justify="left").pack(
            anchor="w", pady=(2, 0), **pad)
        self._label(p, "RESTORASYON AYARLARI", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        g = tk.Frame(p, bg=PANEL)
        g.pack(fill="x", **pad)
        g.columnconfigure(1, weight=1)
        rs = self.studio.rsettings
        self.rv = {"target": tk.IntVar(value=int(rs.target)), "layout": tk.StringVar(value="Otomatik"),
                   "topic": tk.StringVar(value=rs.topic), "narr": tk.BooleanVar(value=rs.make_narrated),
                   "text": tk.StringVar(value=rs.narration_text), "engine": tk.StringVar(value="Kendi kaydım (önerilen)"),
                   "file": tk.StringVar(value=rs.narration_file), "hook": tk.StringVar(value=rs.hook_text),
                   "gem": tk.BooleanVar(value=rs.gemini_vision), "skip": tk.BooleanVar(value=rs.skip_faces),
                   "caps": tk.BooleanVar(value=rs.narration_captions)}

        def entry(r, text, var, width=None):
            self._label(g, text).grid(row=r, column=0, sticky="w", pady=1)
            e = tk.Entry(g, textvariable=var, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10),
                         highlightthickness=1, highlightbackground=LINE, highlightcolor="#5dddef")
            e.grid(row=r, column=1, sticky="ew", pady=1, padx=(6, 0))
            return e

        self._label(g, "Hedef süre (sn)").grid(row=0, column=0, sticky="w", pady=1)
        tk.Spinbox(g, from_=15, to=40, textvariable=self.rv["target"], width=6, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                   relief="flat", buttonbackground=PANEL2, justify="center", highlightthickness=1,
                   highlightbackground=LINE).grid(row=0, column=1, sticky="e", pady=1)
        self._label(g, "Kadraj").grid(row=1, column=0, sticky="w", pady=1)
        ttk.Combobox(g, textvariable=self.rv["layout"], values=["Otomatik"] + list(LAYOUT_NAMES), state="readonly",
                     width=22).grid(row=1, column=1, sticky="e", pady=1)
        entry(2, "Konu (eksik çekim önerisi)", self.rv["topic"])
        entry(3, "Açılış yazısı (isteğe bağlı)", self.rv["hook"])
        tk.Checkbutton(g, text="Anlatımlı sürüm de yap (tek kısa İngilizce cümle)", variable=self.rv["narr"], bg=PANEL, fg=TEXT,
                       selectcolor=PANEL2, activebackground=PANEL, activeforeground="#5dddef", font=(F, 9), anchor="w",
                       command=self._r_toggle_narr).grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        nb = tk.Frame(g, bg=PANEL)             # anlatim ayrintilari: yalniz kutu isaretliyken gorunur (panel kisa kalsin)
        nb.grid(row=5, column=0, columnspan=2, sticky="ew")
        nb.columnconfigure(1, weight=1)
        self._narr_box = nb
        g2, g = g, nb
        entry(0, "Cümle", self.rv["text"])
        self._label(g, "Ses").grid(row=1, column=0, sticky="w", pady=1)
        ttk.Combobox(g, textvariable=self.rv["engine"], values=list(ENGINE_NAMES), state="readonly",
                     width=26).grid(row=1, column=1, sticky="e", pady=1)
        entry(2, "Kayıt dosyası", self.rv["file"])
        row = tk.Frame(g, bg=PANEL)
        row.grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
        self._button(row, "Dosya seç…", self._r_pick_voice).pack(side="left")
        self._button(row, "Örneği dinle", self._r_preview_voice).pack(side="left", padx=6)
        tk.Checkbutton(g, text="Cümleyi altyazı yaz (renk/boyut videoya uyar)", variable=self.rv["caps"], bg=PANEL, fg=TEXT,
                       selectcolor=PANEL2, activebackground=PANEL, activeforeground="#5dddef", font=(F, 9),
                       anchor="w").grid(row=4, column=0, columnspan=2, sticky="w")
        self._label(g, "Doğal ses için kendi kaydını kullan; Windows sesi robotik kalabilir (örneği dinle).", 8, DIM,
                    wraplength=290, justify="left").grid(row=5, column=0, columnspan=2, sticky="w")
        g = g2
        tk.Checkbutton(g, text="Konuşan yüz / başlık kartlarını atla", variable=self.rv["skip"], bg=PANEL, fg=TEXT,
                       selectcolor=PANEL2, activebackground=PANEL, activeforeground="#5dddef", font=(F, 9),
                       anchor="w").grid(row=9, column=0, columnspan=2, sticky="w", pady=(6, 0))
        tk.Checkbutton(g, text="Gemini görüntü denetimi (isteğe bağlı)", variable=self.rv["gem"], bg=PANEL, fg=TEXT,
                       selectcolor=PANEL2, activebackground=PANEL, activeforeground="#5dddef", font=(F, 9),
                       anchor="w").grid(row=10, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._label(g, "Kapalıyken her şey yerelde çalışır. Açarsan kareler Google'a gider; ücretsiz olduğu "
                       "doğrulanamaz (kota/ücret riski sende).", 8, GOLD,
                    wraplength=290, justify="left").grid(row=11, column=0, columnspan=2, sticky="w")
        self._r_toggle_narr()

    def _r_toggle_narr(self) -> None:
        if self.rv["narr"].get():
            self._narr_box.grid()
        else:
            self._narr_box.grid_remove()

    def _ropts(self) -> dict:
        def num(v, d):
            try:
                return v.get()
            except tk.TclError:
                return d
        t = float(num(self.rv["target"], 28))
        lay = self.rv["layout"].get()
        return dict(target=t, min_len=max(12.0, t - 8), max_len=min(40.0, t + 7), layout=LAYOUT_NAMES.get(lay, "auto"),
                    topic=self.rv["topic"].get().strip(), make_narrated=bool(self.rv["narr"].get()),
                    narration_text=self.rv["text"].get().strip(),
                    narration_engine=ENGINE_NAMES.get(self.rv["engine"].get(), "dosya"),
                    narration_file=self.rv["file"].get().strip(), narration_captions=bool(self.rv["caps"].get()), hook_text=self.rv["hook"].get().strip(),
                    gemini_vision=bool(self.rv["gem"].get()), skip_faces=bool(self.rv["skip"].get()), make_asmr=True)

    def _r_pick_voice(self) -> None:
        p = filedialog.askopenfilename(parent=self.win, title="İngilizce anlatım kaydı",
                                       filetypes=[("Ses", "*.wav *.mp3 *.m4a *.aac *.flac *.ogg")])
        if p:
            self.rv["file"].set(p)
            self.rv["engine"].set("Kendi kaydım (önerilen)")

    def _r_preview_voice(self) -> None:
        o = self._ropts()
        warn = anlatim.check_line(o["narration_text"]) if o["narration_engine"] != "dosya" else []
        try:
            import tempfile
            d = Path(tempfile.gettempdir()) / "jarvis_anlatim"
            if o["narration_engine"] != "dosya" and not o["narration_text"]:
                self.stage.set("Önce anlatım cümlesini yaz.")
                return
            f = anlatim.preview(o["narration_text"], o["narration_engine"], d, o["narration_file"])
            self.stage.set("Örnek hazır, çalıyor. " + " ".join(warn))
            os.startfile(str(f))  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            self.stage.set(f"Örnek üretilemedi: {exc}. Anlatımsız ASMR sürümü yine çalışır.")

    def _r_find(self) -> None:
        msg = self.studio.restore_find_async(self.rv["topic"].get().strip() or None)
        if msg and "arıyorum" not in msg:
            self.stage.set(msg)

    def _r_fetch(self) -> None:
        ids = [i for i, v in self.found_vars.items() if v.get()]
        if not ids:
            self.stage.set("İndirmek için en az bir klip işaretle.")
            return
        self._r_apply_opts_only()
        msg = self.studio.restore_fetch_async(ids)
        if msg and "indirip" not in msg:
            self.stage.set(msg)

    def _r_apply_opts_only(self) -> None:
        self.studio._rs(**self._ropts())

    def _found_section(self) -> None:
        """Bulunan serbest lisansli klipler: kaynak, lisans, boyut gorunur; INDIRME yalniz bu duguyle baslar."""
        from .ui import CYAN, DIM, F, GOLD, LINE, PANEL2, TEXT
        fnd = self.studio.rfound
        self.found_vars = {}
        if not fnd:
            return
        box = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=GOLD)
        box.pack(fill="x", padx=8, pady=(6, 8))
        self._label(box, "BULUNAN ÜCRETSİZ KLİPLER — indirmeden önce onayın gerekir", 9, GOLD, True, bg=PANEL2).pack(
            anchor="w", padx=10, pady=(8, 2))
        for n in self.studio.rfound_notes:
            self._label(box, "ℹ " + n, 8, DIM, bg=PANEL2, wraplength=520, justify="left").pack(anchor="w", padx=12)
        total = 0.0
        for i, c in enumerate(fnd, 1):
            v = tk.BooleanVar(value=(i <= 1))
            self.found_vars[i] = v
            row = tk.Frame(box, bg=PANEL2)
            row.pack(fill="x", padx=10, pady=2)
            tk.Checkbutton(row, variable=v, bg=PANEL2, activebackground=PANEL2, selectcolor="#0a141b", fg=CYAN).pack(side="left")
            mb = f"{c['size'] / 1e6:.0f} MB" if c.get("size") else "boyut ?"
            self._label(row, f"{i}. {c['title'][:36]}", 10, TEXT, True, bg=PANEL2).pack(side="left")
            self._label(row, f"  {c['source']} · {c['duration']:.0f} sn · {c['width']} px · {mb}", 9, DIM, bg=PANEL2).pack(side="left")
            self._label(box, f"      lisans: {c['license']}" + ("  ·  atıf gerekli" if c.get("attribution_needed") else ""), 8,
                        DIM, bg=PANEL2).pack(anchor="w", padx=10)
            self._label(box, f"      {c['page']}", 8, "#5dddef", bg=PANEL2).pack(anchor="w", padx=10)
            total += c.get("size") or 0
        self._button(box, "SEÇİLENLERİ İNDİR VE SHORTS YAP  (indirme onayı)", self._r_fetch, True).pack(
            fill="x", padx=10, pady=(8, 4))
        self._label(box, "Bu düğmeye basman, yukarıda gösterilen kaynaktan seçili dosyaların indirilmesini onaylar. "
                         "Lisansı kaynak sayfasından doğrulamak sana aittir; atıf gereken klipler kaynaklar.txt'ye yazılır.", 8, DIM,
                    bg=PANEL2, wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(0, 8))

    # ------------------------------------------------------------------ kartlar
    def _rebuild_restore(self) -> None:
        for c in list(self.inner.winfo_children()):
            c.destroy()
        self.cards.clear()
        self.rvars = {}
        self._found_section()
        a = self.studio.ranalysis
        if not a:
            if not self.studio.rfound:
                self._label(self.inner, "Henüz kurgu planı yok.\nSolda bir video (ya da önce–sonra fotoğrafları; ';' ile ayır) "
                            "seç ve ANALİZ ET'e bas — ya da örnek vermeden ÜCRETSİZ KLİP BUL.", 11, "#7a97a3").pack(pady=60)
            self.info.set("")
            return
        p = a["plan"]
        self.info.set(f"{len(p['clips'])} kesit · {p['total']} sn · yerel analiz · Gemini: {a.get('gemini', 'kapalı')}")
        for n in p.get("notes", []):
            self._label(self.inner, "ℹ " + n, 9, "#ffc400", wraplength=520, justify="left").pack(anchor="w", padx=12, pady=(4, 0))
        if p.get("missing"):
            self._label(self.inner, "EKSİK / ÖNERİLEN ÇEKİMLER", 9, "#ffc400", True).pack(anchor="w", padx=12, pady=(8, 0))
            for m in p["missing"]:
                self._label(self.inner, "• " + m, 9, "#e5eef5", wraplength=520, justify="left").pack(anchor="w", padx=18)
        for c in p["clips"]:
            self._rcard(c, a)
        if p["clips"]:
            self._rselect(p["clips"][0]["id"])
        self._draw_timeline()

    def _rcard(self, c: dict, a: dict) -> None:
        from .ui import BG, CYAN, DIM, F, GOLD, LINE, PANEL, PANEL2, TEXT, fmt_t  # noqa: F401
        cid = c["id"]
        card = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", padx=8, pady=5)
        V = {"en": tk.BooleanVar(value=c.get("enabled", True)), "s": tk.StringVar(value=f"{c['s']:.1f}"),
             "e": tk.StringVar(value=f"{c['e']:.1f}"),
             "layout": tk.StringVar(value=next((k for k, v in LAYOUT_NAMES.items() if v == c["layout"]), "4:5 + bulanık zemin")),
             "cx": tk.DoubleVar(value=round(c["cx0"] * 100)), "text": tk.StringVar(value=c.get("text", ""))}
        self.rvars[cid] = V
        top = tk.Frame(card, bg=PANEL2)
        top.pack(fill="x", padx=10, pady=(8, 2))
        tk.Checkbutton(top, variable=V["en"], bg=PANEL2, activebackground=PANEL2, selectcolor=PANEL, fg=CYAN).pack(side="left")
        self._label(top, f"#{cid}", 12, GOLD, True, bg=PANEL2).pack(side="left", padx=(0, 8))
        self._label(top, ROLE_NAMES.get(c["role"], c["role"].upper()), 9, CYAN, True, bg=PANEL2).pack(side="left")
        src = "fotoğraf" if c.get("photo") else f"kaynak {fmt_t(c['s'])}–{fmt_t(c['e'])}"
        self._label(top, f"  {src}  ·  {c['dur']:.1f} sn" + (f" (+{c['tail_hold']:.1f} tutma)" if c.get("tail_hold") else ""),
                    10, TEXT, bg=PANEL2).pack(side="left")
        self._label(top, f"puan {c['score']:.2f}", 9, DIM, bg=PANEL2).pack(side="right")
        if not c.get("photo"):
            row = tk.Frame(card, bg=PANEL2)
            row.pack(fill="x", padx=10, pady=2)
            for lab, key in (("Başlangıç", "s"), ("Bitiş", "e")):
                self._label(row, lab, 9, DIM, bg=PANEL2).pack(side="left")
                tk.Entry(row, textvariable=V[key], width=7, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                         highlightthickness=1, highlightbackground=LINE, justify="center").pack(side="left", padx=(3, 10))
            ttk.Combobox(row, textvariable=V["layout"], values=list(LAYOUT_NAMES), state="readonly", width=19).pack(side="left")
            self._label(row, "  kadraj merkezi", 9, DIM, bg=PANEL2).pack(side="left")
            tk.Scale(row, from_=0, to=100, orient="horizontal", variable=V["cx"], length=110, showvalue=False, bg=PANEL2,
                     troughcolor=PANEL, highlightthickness=0, sliderrelief="flat", activebackground=CYAN).pack(side="left")
        row2 = tk.Frame(card, bg=PANEL2)
        row2.pack(fill="x", padx=10, pady=2)
        self._label(row2, "Ekran yazısı", 9, DIM, bg=PANEL2).pack(side="left")
        tk.Entry(row2, textvariable=V["text"], bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10),
                 highlightthickness=1, highlightbackground=LINE).pack(side="left", fill="x", expand=True, padx=6)
        self._button(row2, "Uygula", lambda cid=cid: self._r_apply(cid)).pack(side="right")
        self._button(row2, "Çıktıyı göster", lambda cid=cid: self._r_show_out(cid)).pack(side="right", padx=(0, 6))
        if c.get("uncertain"):
            self._label(card, "⚠ " + "  ·  ".join(c["uncertain"][:3]), 9, GOLD, bg=PANEL2, wraplength=520,
                        justify="left").pack(anchor="w", padx=12, pady=(2, 0))
        g = c.get("gemini")
        if g:
            self._label(card, f"Gemini: {g.get('eylem', '')} ({g.get('asama', '')})", 9, DIM, bg=PANEL2).pack(anchor="w", padx=12)
        self._label(card, "  ·  ".join(c.get("why", [])[:2]), 8, DIM, bg=PANEL2, wraplength=520, justify="left").pack(
            anchor="w", padx=12, pady=(0, 6))
        self.cards[cid] = {"frame": card, "status": tk.Label(card)}
        for wdg in (card, top):
            wdg.bind("<Button-1>", lambda e, cid=cid: self._rselect(cid))

    def _r_show_out(self, cid: int) -> None:
        """Hazir Shorts videosunda yalniz bu kesitin araligini onizler (kaynak degil, gercek cikti: kadraj/gecis/yazi dahil; sessiz onizleme)."""
        a = self.studio.ranalysis
        res = next((r for r in self.studio.rresults if r.get("version") == "asmr" and Path(r["file"]).is_file()), None)
        if not a or res is None:
            self.stage.set("Önce videoyu hazırla; sonra her kesitin çıktısı burada görünür (düzenleme çıktıyı eskitir).")
            return
        span = montaj.clip_span(a["plan"], cid)
        if span is None:
            self.stage.set("Bu kesit çıktıda yok (kapalı olabilir).")
            return
        self.sel.set(cid)
        self.player.show(res["file"], span[0], span[1], None)
        self.q.set(f"Kesit {cid}: Shorts çıktısı {span[0]:.1f}–{span[1]:.1f} sn (sessiz önizleme; ▶ ile oynat).")

    def _r_apply(self, cid: int) -> None:
        V = self.rvars.get(cid)
        if not V:
            return
        a = self.studio.ranalysis
        c = next((x for x in a["plan"]["clips"] if x["id"] == cid), None) if a else None
        if c is None:
            return
        try:
            ch = dict(enabled=V["en"].get(), text=V["text"].get())
            if not c.get("photo"):
                ch.update(s=float(V["s"].get().replace(",", ".")), e=float(V["e"].get().replace(",", ".")),
                          layout=LAYOUT_NAMES.get(V["layout"].get(), c["layout"]))
                win = window_frac(a["plan"]["source"]["w"], a["plan"]["source"]["h"], ch["layout"])
                ch["cx0"] = ch["cx1"] = V["cx"].get() / 100.0 if V["cx"].get() != round(c["cx0"] * 100) else c["cx0"]
                if ch["layout"] != c["layout"]:
                    ch["cx0"] = ch["cx1"] = min(max(c["cx0"], win / 2), 1 - win / 2)
        except (ValueError, tk.TclError):
            self.stage.set("Başlangıç/bitiş sayı olmalı (örn. 12.5).")
            return
        self.stage.set(self.studio.restore_edit_clip(cid, **ch))
        self._rselect(cid)
        self._draw_timeline()

    def _rselect(self, cid: int) -> None:
        from .ui import CYAN, LINE
        self.sel.set(cid)
        for i, c in self.cards.items():
            c["frame"].configure(highlightbackground=CYAN if i == cid else LINE, highlightthickness=2 if i == cid else 1)
        a = self.studio.ranalysis
        c = next((x for x in (a["plan"]["clips"] if a else []) if x["id"] == cid), None)
        if not c:
            return
        res = next((r for r in self.studio.rresults), None)
        if c.get("photo"):
            self.player.show(c["photo"])
        else:
            win = c["win"]
            crop = None if c["layout"] == "fit" else (c["cx0"] - win / 2, c["cx0"] + win / 2)
            self.player.show(a["video"], c["s"], c["e"], crop)
        txt = f"Kesit {cid}: kaynak önizleme (sessiz); çerçeve = Shorts'a girecek alan."
        if res:
            q = res["qc"]
            txt = (("✔ kontrol geçti" if q["ok"] else "✘ " + "; ".join(q["sorunlar"][:2])) + "  ·  " + txt)
        self.q.set(txt)
        self._draw_timeline()

    # ------------------------------------------------------------------ zaman cizelgesi
    def _draw_timeline_restore(self) -> None:
        from .ui import DIM, F, GOLD, PANEL, fmt_t
        c = self.tl
        a = self.studio.ranalysis
        W, H = max(c.winfo_width(), 200), 84
        if not a or a.get("photo_only"):
            c.create_text(W // 2, H // 2, text="Zaman çizelgesi: analizden sonra kesitler burada görünür", fill=DIM, font=(F, 10))
            return
        dur = a["info"]["duration"]
        for t in a["scene"].get("cuts", []):
            x = 12 + (W - 24) * t / dur
            c.create_line(x, 24, x, H - 24, fill="#26485a")
        for s in a["scene"].get("candidates", []):
            x0, x1 = 12 + (W - 24) * s["s"] / dur, 12 + (W - 24) * s["e"] / dur
            col = {"eylem": "#1d6f7e", "bekleme": "#30434c", "bozuk": "#6b2f38"}.get(s["kind"], "#30434c")
            c.create_rectangle(x0, 26, max(x0 + 1, x1), 40, fill=col, outline="")
        for cl in a["plan"]["clips"]:
            if cl.get("photo"):
                continue
            x0, x1 = 12 + (W - 24) * cl["s"] / dur, max(12 + (W - 24) * cl["e"] / dur, 12 + (W - 24) * cl["s"] / dur + 4)
            sel = cl["id"] == self.sel.get()
            c.create_rectangle(x0, H - 22, x1, H - 8, fill=GOLD if sel else "#8a6c00", outline="")
            c.create_text((x0 + x1) / 2, H - 15, text=str(cl["id"]), fill="#001014", font=(F, 8, "bold"))
        c.create_text(12, 8, text="0:00", fill=DIM, anchor="nw", font=(F, 8))
        c.create_text(W - 12, 8, text=fmt_t(dur), fill=DIM, anchor="ne", font=(F, 8))
        c.create_text(W // 2, 8, text="SAHNE HARİTASI — mavi: eylem · gri: bekleme · kırmızı: sarsıntı/bulanık · sarı: seçilen kesitler",
                      fill=DIM, anchor="n", font=(F, 8))
