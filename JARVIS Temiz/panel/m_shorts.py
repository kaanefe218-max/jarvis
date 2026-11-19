"""YouTube Shorts Studyosu: video sec, analiz et, onemli anlari goster, Shorts olustur, 3 alternatif, onizleme, disa aktar."""
from __future__ import annotations

import os
import shutil
import tkinter as tk
from pathlib import Path

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL2


def fmt_t(s: float) -> str:
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


class ShortsModule(Module):
    ID, TITLE, ICON = "shorts", "YouTube Shorts Stüdyosu", "🎬"
    SHORT = "Shorts Stüdyosu"
    DESC = "Uzun videodan en dikkat çekici anları bul, dikey Shorts üret, önizle ve dışa aktar. Hiçbir şey yüklenmez."
    TOOLS = ("studio_analyze", "studio_make", "studio_render", "studio_captions", "studio_settings", "studio_status",
             "studio_cancel", "studio_open", "studio_open_folder")
    PY_MODULES = ("studio.pipeline",)

    def status(self):
        try:
            from studio.pipeline import STUDIO
        except Exception:  # noqa: BLE001
            return ("na", "Studio yok")
        if STUDIO.busy:
            return ("busy", f"{STUDIO.stage} %{STUDIO.pct:.0f}")
        return ("ok", "Hazır")

    def build(self, f):
        from studio.pipeline import STUDIO
        self.st = STUDIO
        self.moments: dict[str, dict] = {}
        self._aid = None
        self._player = None
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Video")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.src = tk.StringVar(value=getattr(self.st, "video", "") or "")
        kit.entry(c, self.src, 40).pack(fill="x", padx=10, pady=(0, 6), ipady=4)
        r = tk_row(c)
        self.button(r, "pick", "Video seç…", self.pick)
        self.button(r, "paste", "Panodan", self.paste)
        self.count = tk.StringVar(value="3")
        kit.lbl(r, "Adet:", 9, DIM, bg=PANEL2).pack(side="left", padx=(10, 4))
        kit.combo(r, self.count, ["1", "2", "3", "4", "5", "6", "8"], 4).pack(side="left")
        r = tk_row(c)
        self.button(r, "analyze", "Video analiz et", self.analyze, "primary")
        self.button(r, "alt3", "3 alternatif bul", self.alt3)
        self.button(r, "cancel", "Durdur", self.cancel_job, "danger")
        self.bar = kit.progress(c)
        self.bar.pack(fill="x", padx=10, pady=(4, 2))
        self.l_stage = kit.lbl(c, "Hazır", 8, DIM, bg=PANEL2)
        self.l_stage.pack(anchor="w", padx=10, pady=(0, 8))

        c = kit.card(body, "Zaman çizelgesi")
        c.pack(fill="x", padx=12, pady=6)
        self.tl = viz.Timeline(c, on_pick=self._tl_pick)
        self.tl.pack(fill="x", padx=10, pady=(0, 8))

        c = kit.card(body, "Önemli anlar (seçerek üret)")
        c.pack(fill="x", padx=12, pady=6)
        fr, self.tv = kit.tree(c, [("id", "#", 30), ("sure", "Süre", 90), ("puan", "Puan", 44), ("baslik", "Başlık", 220)],
                               height=6, selectmode="extended")
        fr.pack(fill="x", padx=10)
        self.tv.bind("<<TreeviewSelect>>", lambda _e: self._on_pick())
        r = tk_row(c)
        self.button(r, "show", "Önemli anları göster", self.refresh_moments)
        self.button(r, "make", "Seçilenlerden Shorts oluştur", self.make, "primary")
        kit.lbl(c, "Puanlar tahmindir; izlenme garantisi değildir.", 8, DIM, bg=PANEL2).pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Önizleme ve dışa aktarma")
        c.pack(fill="x", padx=12, pady=(6, 12))
        self.cv = tk.Canvas(c, width=180, height=320, bg="#03080c", highlightthickness=1, highlightbackground="#143743")
        self.cv.pack(pady=(0, 6))
        r = tk_row(c)
        self.button(r, "play", "▶ Önizle", self.play)
        self.button(r, "export", "Dışa aktar…", self.export)
        self.button(r, "open_folder", "Klasörü aç", self.open_folder)
        self.button(r, "open_studio", "Stüdyo penceresi", lambda: self.app.open_studio())
        self.refresh_moments()

    # ---- eylemler
    def _src(self) -> str:
        return self.src.get().strip().strip('"')

    def pick(self):
        from tkinter import filedialog
        p = filedialog.askopenfilename(parent=self.root, title="Video seç",
                                       filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v")])
        if p:
            self.src.set(p)
            if self.st.load_cached(p):
                self.say("Bu video daha önce analiz edilmiş; sonuçlar yüklendi.", "ok")
                self.refresh_moments()

    def paste(self):
        try:
            self.src.set(self.root.clipboard_get().strip().splitlines()[0].strip('"'))
        except tk.TclError:
            self.say("Panoda metin yok.", "warn")

    def _count(self) -> int:
        try:
            return max(1, min(10, int(self.count.get())))
        except ValueError:
            return 3

    def analyze(self, count: int | None = None):
        src = self._src()
        if not src:
            self.say("Önce bir video seç ya da YouTube linki yapıştır.", "warn")
            return
        msg = self.st.analyze_async(src, count=count or self._count())
        self.say(msg or "Analiz başladı.", "info")

    def alt3(self):
        self.count.set("3")
        self.analyze(3)

    def make(self):
        ids = [self.moments[i]["id"] for i in self.tv.selection() if i in self.moments]
        if not ids:
            self.say("Önce bir ya da birkaç an seç.", "warn")
            return
        self.say(self.st.render_async(ids) or "Shorts hazırlanıyor.", "info")

    def cancel_job(self):
        self.say(self.st.cancel(), "warn")

    def refresh_moments(self):
        a = self.st.analysis
        self.tv.delete(*self.tv.get_children())
        self.moments.clear()
        self.tl.set_analysis(a)
        if not a:
            return
        for m in a["moments"]:
            iid = self.tv.insert("", "end", values=(m["id"], f"{fmt_t(m['s'])}–{fmt_t(m['e'])}", m["score"], m["title"][:44]))
            self.moments[iid] = m
        self._aid = id(a)
        self.say(f"{len(self.moments)} önemli an listelendi.", "ok" if self.moments else "info")

    def _tl_pick(self, mid: int) -> None:
        for iid, m in self.moments.items():
            if m["id"] == mid:
                self.tv.selection_set(iid)
                self.tv.see(iid)
                break

    def _on_pick(self):
        s = self.tv.selection()
        self.tl.set_analysis(self.st.analysis, {self.moments[i]["id"] for i in s if i in self.moments})
        m = self.moments.get(s[0]) if s else None
        if m is not None:
            self._preview(m, autoplay=False)

    def _result(self, mid: int):
        return next((r for r in self.st.results if r["id"] == mid), None)

    def _preview(self, m: dict, autoplay: bool):
        try:
            from studio.ui import Player
            if self._player is None:
                self._player = Player(self.cv)
            import studio.ui as sui
            sui.PW, sui.PH = 180, 320
            r = self._result(m["id"])
            if r and Path(r["file"]).is_file():
                self._player.show(r["file"])
            else:
                self._player.show(self.st.analysis["video"], m["s"], m["e"])
            if autoplay:
                self._player.toggle()
        except Exception as exc:  # noqa: BLE001
            self.say("Önizleme açılamadı: " + kit.friendly_error(exc), "err")

    def play(self):
        s = self.tv.selection()
        m = self.moments.get(s[0]) if s else None
        if m is None:
            self.say("Önce bir an seç.", "warn")
            return
        if self._player is not None and self._player.playing:
            self._player.toggle()
            return
        self._preview(m, autoplay=True)

    def export(self):
        if not self.st.results:
            self.say("Dışa aktarılacak Shorts yok; önce 'Shorts oluştur'.", "warn")
            return
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self.root, title="Shorts'ların kopyalanacağı klasör")
        if not d:
            return
        n = 0
        for r in self.st.results:
            try:
                shutil.copy2(r["file"], d)
                n += 1
            except OSError as exc:
                self.say(kit.friendly_error(exc), "err")
        self.say(f"{n} video kopyalandı: {d}", "ok")

    def open_folder(self):
        folder = self.st.folder
        if not folder or not Path(folder).is_dir():
            from studio.pipeline import out_root
            folder = str(out_root())
        os.startfile(folder)  # type: ignore[attr-defined]

    def tick(self):
        if not self.built:
            return
        st = self.st
        self.bar["value"] = st.pct if st.busy else (100 if st.message and not st.error else 0)
        self.l_stage.configure(text=(f"{st.stage} (%{st.pct:.0f})" if st.busy else (st.message or "Hazır"))[:90])
        for k in ("analyze", "alt3", "make"):
            kit.set_enabled(self.buttons[k], not st.busy)
        if st.analysis is not None and id(st.analysis) != self._aid:
            self.refresh_moments()
        if st.analysis is not None and st.video and not self.src.get():
            self.src.set(st.video)

    def on_hide(self):
        if self._player is not None:
            self._player.stop()
