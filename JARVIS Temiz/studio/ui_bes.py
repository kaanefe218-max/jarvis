"""Studio penceresinin "Konu seç → YouTube araştır → 5 Shorts" modu (StudioWindow'a karışım).

Sol : konu önerileri (3) + serbest konu, Shorts sayısı, araştır düğmesi, kendi videolarını ekle, hakkı doğrulanmış kaynak listesi
Orta: YouTube referansları (erişim durumu dürüstçe), kaynak yoksa CC BY indirme onayı, 1–5 numaralı oynatılabilir Shorts kartları
Sağ : seçilen Shorts'un önizlemesi (sesli açmak için düğme)
Hiçbir şey otomatik yüklenmez; indirme yalnızca onay düğmesiyle başlar.
"""
from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from . import kaynak, konu


class BesMixin:
    # ------------------------------------------------------------------ sol panel
    def _build_bes_settings(self, p: tk.Frame, F: str, PANEL: str, PANEL2: str, LINE: str, TEXT: str, DIM: str, GOLD: str) -> None:
        pad = dict(padx=16)
        self._label(p, "KONU (önerilen 3 konu)", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        self.bv_topic = tk.IntVar(value=1)
        self.bv_cc: dict[int, tk.BooleanVar] = {}
        self.bv_sel = tk.IntVar(value=0)
        self.bv_text = tk.StringVar(value=konu.TOPICS[0]["subtopics"][0][0])
        self.bv_why = tk.StringVar(value="")
        for i, t in enumerate(konu.TOPICS, 1):
            tk.Radiobutton(p, text=f"{i}. {t['title']}", variable=self.bv_topic, value=i, command=lambda i=i: self._bes_pick(i),
                           bg=PANEL, fg=TEXT, selectcolor=PANEL2, activebackground=PANEL, activeforeground="#5dddef",
                           font=(F, 10), anchor="w", wraplength=300, justify="left").pack(anchor="w", **pad)
        self._label(p, "", 8, DIM, wraplength=300, justify="left", textvariable=self.bv_why).pack(anchor="w", pady=(2, 4), **pad)
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x", **pad)
        self.bv_subs = row
        e = tk.Entry(p, textvariable=self.bv_text, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10),
                     highlightthickness=1, highlightbackground=LINE, highlightcolor="#5dddef")
        e.pack(fill="x", ipady=5, pady=(4, 2), **pad)
        r2 = tk.Frame(p, bg=PANEL)
        r2.pack(fill="x", **pad)
        self._label(r2, "Shorts sayısı", 9).pack(side="left")
        self.bv_count = tk.IntVar(value=5)
        tk.Spinbox(r2, from_=1, to=5, textvariable=self.bv_count, width=4, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat",
                   buttonbackground=PANEL2, justify="center", highlightthickness=1, highlightbackground=LINE).pack(side="right")
        self._button(p, "Kendi videolarımı ekle…", self._bes_add_files).pack(fill="x", pady=(8, 0), **pad)
        self._label(p, "HAKKI DOĞRULANMIŞ KAYNAKLAR", 9, DIM, True).pack(anchor="w", pady=(10, 3), **pad)
        self.bv_src = tk.StringVar(value="")
        self._label(p, "", 8, TEXT, wraplength=300, justify="left", textvariable=self.bv_src).pack(anchor="w", **pad)
        self._label(p, "YouTube'da herkese açık olması izin sayılmaz: yalnız kendi videoların ve CC BY / Pixabay lisanslı indirilmiş "
                       "klipler kurguya girer. YouTube referansları sadece araştırma içindir.", 8, GOLD, wraplength=300,
                    justify="left").pack(anchor="w", pady=(4, 0), **pad)
        self._bes_pick(1)

    def _bes_pick(self, i: int) -> None:
        t = konu.TOPICS[i - 1]
        self.bv_why.set(f"Neden: {t['why']}  Görüntü: {t['footage']}")
        for w in self.bv_subs.winfo_children():
            w.destroy()
        for label, _q in t["subtopics"]:
            self._button(self.bv_subs, label, lambda l=label: self.bv_text.set(l)).pack(fill="x", pady=1)
        self.bv_text.set(t["subtopics"][0][0])

    def _bes_refresh_sources(self) -> None:
        us = kaynak.usable()
        self.bv_src.set("\n".join(f"• {e['title'][:34]} — {e.get('license', '')[:34]}" for e in us[:6]) or "Henüz yok. Kendi videolarını ekle ya da CC BY referansı onayla.")

    def _bes_add_files(self) -> None:
        ps = filedialog.askopenfilenames(parent=self.win, title="Kendi videoların (kullanım hakkı sende olanlar)",
                                         filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v")])
        if ps:
            self.stage.set(self.studio.bes_add_user_files(list(ps)))
            self._bes_refresh_sources()

    def _bes_go(self) -> None:
        try:
            n = int(self.bv_count.get())
        except tk.TclError:
            n = 5
        msg = self.studio.bes_run_async(self.bv_text.get().strip() or "far parlatma", n)
        if msg and "hazırlıyorum" not in msg:
            self.stage.set(msg)

    def _bes_fetch(self) -> None:
        ids = [i for i, v in self.bv_cc.items() if v.get()]
        if not ids:
            self.stage.set("İndirmek için en az bir CC BY klip işaretle.")
            return
        msg = self.studio.bes_fetch_async(ids)
        if msg and "indirip" not in msg:
            self.stage.set(msg)

    def _bes_open_sel(self) -> None:
        n = self.bv_sel.get() if hasattr(self, "bv_sel") else 0
        res = self.studio.bes_result
        sh = next((s for s in (res["shorts"] if res else []) if s["n"] == n), None)
        if sh and Path(sh["file"]).is_file():
            os.startfile(sh["file"])  # type: ignore[attr-defined]
        else:
            self.stage.set("Önce bir Shorts seç.")

    # ------------------------------------------------------------------ orta panel
    def _rebuild_bes(self) -> None:
        from .ui import CYAN, DIM, F, GOLD, GOOD, BAD, LINE, PANEL, PANEL2, TEXT
        for c in list(self.inner.winfo_children()):
            c.destroy()
        self.cards.clear()
        self.bv_cc = {}
        self._bes_refresh_sources()
        st = self.studio
        byt, res = st.byt, st.bes_result
        if not byt:
            self.info.set("")
            self._label(self.inner, "Soldan bir konu seç (ya da yaz) ve ARAŞTIR'a bas.\n\nJARVIS YouTube'da referans videoları arar, "
                        "hakkı doğrulanmış kaynaklarından en güçlü anları bulur ve 5 Shorts hazırlar.", 11, DIM).pack(pady=50)
            return
        refs = byt["refs"]
        self.info.set(f"{byt['topic']['label']} · {len(refs)} referans" + (f" · {len(res['shorts'])} Shorts" if res else ""))
        # --- Shorts kartlari (en ustte)
        if res:
            self._label(self.inner, "HAZIR SHORTS", 9, GOLD, True).pack(anchor="w", padx=12, pady=(8, 2))
            for s in res["shorts"]:
                self._bes_card(s)
            for u in res["unavailable"]:
                self._label(self.inner, f"✘ Shorts ({u['ad']}) üretilemedi: {u['neden']}", 9, BAD, wraplength=520, justify="left").pack(anchor="w", padx=12, pady=2)
        # --- kaynak yoksa CC BY onayi
        if byt.get("need_source"):
            box = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=GOLD)
            box.pack(fill="x", padx=8, pady=6)
            self._label(box, "Kurguya alınabilir görüntü yok — eksik çekim: " + konu.missing_footage(byt.get("topic")), 9, GOLD, True, bg=PANEL2,
                        wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(8, 2))
            cands = byt.get("cands") or []
            if cands:
                self._label(box, "Serbest lisanslı klipler (indirmeden önce onayın gerekir; CC BY'de atıf gerekir):", 9, TEXT, bg=PANEL2).pack(anchor="w", padx=10)
                for i, c in enumerate(cands[:6], 1):
                    v = tk.BooleanVar(value=(i == 1))
                    self.bv_cc[i] = v
                    row = tk.Frame(box, bg=PANEL2)
                    row.pack(fill="x", padx=10)
                    tk.Checkbutton(row, variable=v, bg=PANEL2, activebackground=PANEL2, selectcolor=PANEL, fg=CYAN).pack(side="left")
                    mb = f"{c['size'] / 1e6:.0f} MB" if c.get("size") else "boyut ?"
                    self._label(row, f"{i}. {c['title'][:44]} · {c['source']} · {c['duration']:.0f} sn · {mb}", 9, TEXT, bg=PANEL2).pack(side="left")
                    self._label(box, f"      lisans: {c['license'][:60]}  ·  {c['page']}", 8, "#5dddef", bg=PANEL2).pack(anchor="w", padx=10)
                self._button(box, "SEÇİLENLERİ İNDİR VE 5 SHORTS HAZIRLA  (indirme onayı)", self._bes_fetch, True).pack(fill="x", padx=10, pady=8)
            else:
                self._label(box, "Uygun serbest lisanslı klip bulunamadı. Sol taraftan kendi videolarını ekleyebilirsin.", 9, DIM, bg=PANEL2).pack(anchor="w", padx=10, pady=(0, 8))
        self._bes_research(byt.get("gunluk"))
        # --- referanslar
        self._label(self.inner, "YOUTUBE REFERANSLARI  (izlenme yaşa göre değerlendirildi; erişim durumu gerçeği yansıtır)", 9, DIM, True).pack(
            anchor="w", padx=12, pady=(10, 2))
        for r in refs[:12]:
            card = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", padx=8, pady=2)
            views = f"{r['views']:,}".replace(",", ".") + f" izlenme ({r['vpd']:.0f}/gün)" if r["views"] is not None and r["vpd"] is not None else "izlenme verisi yok"
            self._label(card, r["title"][:78], 10, TEXT, True, bg=PANEL2).pack(anchor="w", padx=10, pady=(5, 0))
            self._label(card, f"{r['channel'][:26]} · {r['date'] or 'tarih yok'} · {'Shorts' if r['is_short'] else 'uzun'} {r['duration'] / 60:.0f} dk · {views}",
                        8, DIM, bg=PANEL2).pack(anchor="w", padx=10)
            self._label(card, f"{r['tier']}  ·  erişim: {r['access']}", 8, CYAN if r["access"] != "başlık+kapak+metrikler" else GOLD, bg=PANEL2).pack(anchor="w", padx=10)
            self._label(card, r["url"], 8, "#5dddef", bg=PANEL2).pack(anchor="w", padx=10, pady=(0, 4))
        if res and res.get("moments"):
            self._label(self.inner, "EN GÜÇLÜ ADAY ANLAR (kaynak + gerçek zaman damgası)", 9, DIM, True).pack(anchor="w", padx=12, pady=(10, 2))
            for m in res["moments"][:5]:
                self._label(self.inner, f"{m['source'][:34]} {m['t0']:.1f}–{m['t1']:.1f} sn · puan {m['scores']['toplam']:.2f} · güven {m['confidence']:.2f}"
                            f" · kadraj {'tamam' if m['crop_ok'] else 'zor'}", 9, TEXT).pack(anchor="w", padx=12)
                self._label(self.inner, "   " + m["opening_2s"], 8, DIM, wraplength=520, justify="left").pack(anchor="w", padx=12)

    def _bes_research(self, g) -> None:
        """Gunun arastirmasi: karsilastirilan anlar (gercek kaynak + zaman damgasi), secilen/elenen adaylar, elenen dosyalar."""
        from .ui import CYAN, DIM, GOLD, GOOD, PANEL2, TEXT
        if not g:
            return
        self._label(self.inner, f"BUGÜNÜN ARAŞTIRMASI · {g['topic']} · {g['read']} video okundu, {len(g['moments'])} an izlendi", 9, GOLD, True).pack(anchor="w", padx=12, pady=(8, 2))
        why = {(x["title"], x["stamp"]): x["why"] for x in g.get("tried") or []}
        for m in g["moments"][:8]:
            t = why.get((m["title"], m["stamp"]))
            row = tk.Frame(self.inner, bg=PANEL2)
            row.pack(fill="x", padx=8, pady=1)
            self._label(row, f"{m['score']:.0f}", 12, GOOD if t == "SEÇİLDİ" else CYAN if m["usable"] else DIM, True, bg=PANEL2).pack(side="left", padx=8)
            box = tk.Frame(row, bg=PANEL2)
            box.pack(side="left", fill="x", expand=True)
            self._label(box, f"{m['stamp']} · {m['title'][:58]}", 9, TEXT, True, bg=PANEL2).pack(anchor="w")
            self._label(box, f"{m['neden'] or m['olay']}" + (f"  —  {t}" if t else f"  —  {m['doubt']}" if m["doubt"] else ""), 8, DIM, bg=PANEL2, wraplength=470,
                        justify="left").pack(anchor="w")
            if m["link"]:
                self._link(box, m["link"], PANEL2, 470)
        gone = g.get("eliminated_files") or []
        if gone:
            self._label(self.inner, "Render'a alınmayan dosyalar: " + "; ".join(f"{x['title'][:26]} ({x['why'][:24]})" for x in gone[:6]), 8, DIM, wraplength=540,
                        justify="left").pack(anchor="w", padx=12, pady=(2, 0))
        self._label(self.inner, "Kanal geçmişi: " + g.get("history", ""), 8, DIM, wraplength=540, justify="left").pack(anchor="w", padx=12)

    def _link(self, parent, url: str, bg: str, wrap: int = 296) -> None:
        import webbrowser
        l = self._label(parent, url, 8, "#5dddef", bg=bg, cursor="hand2", wraplength=wrap, justify="left")
        l.pack(anchor="w")
        if url.startswith("https://www.youtube.com/"):
            l.bind("<Button-1>", lambda _e: webbrowser.open(url))

    def _bes_source_panel(self, s) -> None:
        """Onizlemenin yani: kaynak linki, kaynak zaman damgasi, en guclu anin ciktidaki saniyesi."""
        from .ui import DIM, GOLD, PANEL, TEXT
        for c in self.src_box.winfo_children():
            c.destroy()
        g = (s or {}).get("gunluk")
        if not g:
            return
        self._label(self.src_box, f"En güçlü an: {g['peak_out']:.1f}. saniye / {s['duration']:.1f} sn", 11, GOLD, True).pack(anchor="w")
        self._label(self.src_box, f"Kaynak zamanı: {g['stamp']}  ·  {g['channel'][:28]}", 9, TEXT).pack(anchor="w")
        if g["link"]:
            self._link(self.src_box, g["link"], PANEL)
        else:
            self._label(self.src_box, "Kaynak: kendi kaydın · " + s["sources"][0]["title"][:40], 8, DIM).pack(anchor="w")
        self._button(self.src_box, "Yayın ekranı (onay gerekir)", self._yayin_screen).pack(fill="x", pady=(8, 0))

    def _yayin_screen(self) -> None:
        import threading
        import yt_yayin
        if not yt_yayin.current():
            self.stage.set("Bu video için yayın paketi yok.")
            return
        threading.Thread(target=lambda: yt_yayin.tool("like"), daemon=True).start()
        from . import ui_yayin
        ui_yayin.open_window(self.win)

    def _bes_card(self, s: dict) -> None:
        from .ui import CYAN, DIM, F, GOLD, GOOD, BAD, LINE, PANEL, PANEL2, TEXT
        n = s["n"]
        card = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", padx=8, pady=5)
        top = tk.Frame(card, bg=PANEL2)
        top.pack(fill="x", padx=10, pady=(8, 2))
        self._label(top, f"{n}", 20, GOLD, True, bg=PANEL2).pack(side="left", padx=(0, 10))
        self._button(top, "▶ Önizle", lambda n=n: self._bes_select(n)).pack(side="right")
        self._button(top, "Özel yükle", lambda n=n: self._bes_upload(n)).pack(side="right", padx=4)
        tt = tk.Frame(top, bg=PANEL2)
        tt.pack(side="left", fill="x", expand=True)
        self._label(tt, s["title"], 11, TEXT, True, bg=PANEL2, wraplength=320, justify="left").pack(anchor="w")
        self._label(tt, f"{s['ad']} · {s['duration']:.0f} sn · viral potansiyel (tahmin): {s['potential']['seviye']}", 8, CYAN, bg=PANEL2).pack(anchor="w")
        self._label(card, s["reason"], 9, TEXT, bg=PANEL2, wraplength=540, justify="left").pack(anchor="w", padx=12, pady=(2, 0))
        g = s.get("gunluk")
        if g:
            self._label(card, f"Kaynak anı {g['stamp']}  →  videoda {g['peak_out']:.1f}. saniye (orta {g['mid']:.1f})", 10, GOLD, True, bg=PANEL2).pack(anchor="w", padx=12)
            if g.get("best_ref"):
                r = g["best_ref"]
                self._label(card, f"Daha güçlü referans kullanılamadı: {r['title'][:50]} {r['stamp']} ({r['why'][:60]})", 8, DIM, bg=PANEL2, wraplength=540,
                            justify="left").pack(anchor="w", padx=12)
        self._label(card, ("Açılış: " if g else "İlk 2 sn: ") + s["opening_2s"], 8, DIM, bg=PANEL2, wraplength=540, justify="left").pack(anchor="w", padx=12)
        src = s["sources"][0]
        self._label(card, f"Kaynak: {src['title'][:40]} ({src['license'][:30]}) {src['url']}", 8, "#5dddef", bg=PANEL2, wraplength=540,
                    justify="left").pack(anchor="w", padx=12)
        self._label(card, "Zamanlar: " + ", ".join(f"{r['s']:.0f}–{r['e']:.0f}" for r in s["ranges"]) + " sn", 8, DIM, bg=PANEL2,
                    wraplength=540, justify="left").pack(anchor="w", padx=12)
        if s.get("rights_note"):
            self._label(card, "✘ Yüklenemez: " + s["rights_note"], 9, BAD, bg=PANEL2, wraplength=540, justify="left").pack(anchor="w", padx=12)
        q = s["qc"]
        msg = "✔ kontrol geçti" if q["ok"] else "✘ " + "; ".join(q["sorunlar"][:2])
        if q["uyarilar"]:
            msg += "  ⚠ " + q["uyarilar"][0][:90]
        self._label(card, msg, 8, GOOD if q["ok"] else BAD, bg=PANEL2, wraplength=540, justify="left").pack(anchor="w", padx=12, pady=(0, 6))
        self.cards[n] = {"frame": card, "status": tk.Label(card)}
        for wdg in (card, top):
            wdg.bind("<Button-1>", lambda e, n=n: self._bes_select(n))

    def _bes_upload(self, n: int) -> None:
        """Kart dugmesi: dosya + hedef kanal + baslik + gorunurluk gosterilir, onaydan sonra OZEL yuklenir."""
        import threading
        from tkinter import messagebox
        import onay
        import yt_kanal as yk
        msg = yk.upload_tool(short_no=n)
        if not msg.startswith("ONAY"):
            self.stage.set(msg)
            return
        args, onay._pending = dict(onay._pending["args"]), None
        if messagebox.askyesno("Özel yükle", msg.split("sor: ", 1)[1].split(" Kullanıcı 'evet'")[0], parent=self.win):
            self.stage.set("Yükleniyor…")
            threading.Thread(target=lambda: self.studio.notify(yk.upload_tool(**args, confirmed=True)), daemon=True).start()

    def _bes_select(self, n: int) -> None:
        from .ui import CYAN, LINE
        if not hasattr(self, "bv_sel"):
            self.bv_sel = tk.IntVar(value=0)
        self.bv_sel.set(n)
        for i, c in self.cards.items():
            c["frame"].configure(highlightbackground=CYAN if i == n else LINE, highlightthickness=2 if i == n else 1)
        res = self.studio.bes_result
        s = next((x for x in (res["shorts"] if res else []) if x["n"] == n), None)
        self._bes_source_panel(s)
        if s and Path(s["file"]).is_file():
            self.player.show(s["file"])
            self.player.toggle()                                   # önizleme hemen oynasın (sessiz); sesli açmak için "Sesli aç"
            self.q.set(f"{n}. Shorts · {s['title']} · {s['reason']}")
