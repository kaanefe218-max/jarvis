"""Internet Arastirmasi: arama kutusu, baslat/durdur, kaynaklari goster, rapor olustur (arastirma.py)."""
from __future__ import annotations

import os
import tkinter as tk
import webbrowser

from . import kit
from .base import Module
from .m_home import tk_row
from .tasks import Cancelled
from .theme import DIM, PANEL2


class ResearchModule(Module):
    ID, TITLE, ICON = "research", "İnternet Araştırması", "🔎"
    SHORT = "İnternet Araştırma"
    DESC = "Web'de ara, kaynak sayfaları oku, kaynaklara dayalı özet ya da rapor üret (ücretsiz; atıflı)."
    PY_MODULES = ("arastirma",)

    def status(self):
        try:
            import arastirma  # noqa: F401
        except Exception:  # noqa: BLE001
            return ("na", "Modül yok")
        return ("ok", "Hazır")

    def build(self, f):
        import arastirma
        self.ar = arastirma
        self.sources: list[dict] = []
        self.report_path = ""
        c = kit.card(f, "Araştırma")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.q = tk.StringVar()
        e = kit.entry(c, self.q, 40)
        e.pack(fill="x", padx=10, pady=(0, 6), ipady=5)
        e.bind("<Return>", lambda _e: self.start())
        r = tk_row(c)
        self.button(r, "start", "Araştırmayı başlat", self.start, "primary")
        self.button(r, "stop", "Durdur", self.stop)
        self.button(r, "report", "Rapor oluştur", self.make_report)
        self.bar = kit.progress(c)
        self.bar.pack(fill="x", padx=10, pady=(4, 2))
        self.l_stage = kit.lbl(c, "", 8, DIM, bg=PANEL2)
        self.l_stage.pack(anchor="w", padx=10, pady=(0, 8))

        c = kit.card(f, "Sonuç")
        c.pack(fill="both", expand=True, padx=12, pady=6)
        box, self.t_res = kit.text_box(c, 9)
        box.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self.src_card = kit.card(f, "Kaynaklar")
        fr, self.tv = kit.tree(self.src_card, [("n", "#", 30), ("title", "Kaynak", 250), ("uri", "Adres", 120)], height=5)
        fr.pack(fill="x", padx=10)
        r = tk_row(self.src_card)
        self.button(r, "open_source", "Kaynağı aç", self.open_source)
        self.button(r, "open_report", "Raporu aç", self.open_report)
        r = tk_row(f)
        r.configure(bg=f.cget("bg"))
        self.button(r, "sources", "Kaynakları göster/gizle", self.toggle_sources)
        self.src_card.pack(fill="x", padx=12, pady=(0, 10))

    # ---- eylemler
    def _job(self, kind: str):
        q = self.q.get().strip()
        if len(q) < 3:
            self.say("Ne araştıracağımı yaz (en az 3 harf).", "warn")
            return None

        def work(task):
            def prog(stage, pct):
                task.update(pct, stage)
            try:
                if kind == "search":
                    return self.ar.search(q, task.cancel_event, prog)
                return self.ar.report(q, task.cancel_event, prog)
            except self.ar.Cancelled:
                raise Cancelled()
        return work

    def start(self):
        work = self._job("search")
        if work:
            self.run("start", "Araştırılıyor", work, cancelable=True, on_ok=self._done_search)

    def make_report(self):
        work = self._job("report")
        if work:
            self.run("report", "Rapor hazırlanıyor", work, cancelable=True, on_ok=self._done_report)

    def stop(self):
        stopped = self.cancel("start") or self.cancel("report")
        self.say("Araştırma durduruldu." if stopped else "Durdurulacak işlem yok.", "warn")

    def _fill_sources(self, srcs):
        self.sources = list(srcs)
        self.tv.delete(*self.tv.get_children())
        for i, s in enumerate(self.sources, 1):
            self.tv.insert("", "end", values=(i, s["title"][:70], s["uri"][:50]))

    def _done_search(self, res):
        kit.set_text(self.t_res, res["answer"])
        self._fill_sources(res["sources"])
        self.say(f"Tamam: {len(res['sources'])} kaynak okundu.", "ok")

    def _done_report(self, res):
        self.report_path = res["path"]
        kit.set_text(self.t_res, res["markdown"])
        self._fill_sources(res["sources"])
        self.say(f"Rapor kaydedildi: {res['path']}", "ok")

    def toggle_sources(self):
        if self.src_card.winfo_ismapped():
            self.src_card.pack_forget()
            self.say("Kaynaklar gizlendi.", "info")
        else:
            self.src_card.pack(fill="x", padx=12, pady=(0, 10))
            self.say(f"{len(self.sources)} kaynak gösteriliyor." if self.sources else "Henüz kaynak yok; önce araştır.", "info")

    def open_source(self):
        s = self.tv.selection()
        if not s:
            self.say("Önce bir kaynak seç.", "warn")
            return
        idx = self.tv.index(s[0])
        webbrowser.open(self.sources[idx]["uri"])

    def open_report(self):
        if not self.report_path or not os.path.isfile(self.report_path):
            self.say("Henüz rapor yok; 'Rapor oluştur'a bas.", "warn")
            return
        os.startfile(self.report_path)  # type: ignore[attr-defined]

    def tick(self):
        if not self.built:
            return
        t = self.tasks.get("start") if self.tasks.get("start") and self.tasks["start"].state == "running" else self.tasks.get("report")
        if t is not None and t.state == "running":
            self.bar["value"] = t.progress
            self.l_stage.configure(text=t.message)
        elif t is not None:
            self.bar["value"] = 100 if t.state == "done" else 0
            self.l_stage.configure(text={"done": "tamamlandı", "cancelled": "iptal edildi", "error": "hata"}.get(t.state, ""))
