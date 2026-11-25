"""AI Shorts Studio penceresi (tkinter, JARVIS HUD temasi).

Sol  : kaynak (dosya / YouTube linki), ayarlar, ilerleme
Orta : bulunan onemli anlar (puan, sure, baslik duzenleme, kalite), secim kutulari
Sag  : onizleme oynatici (sessiz), altyazi metni duzenleme, Shorts olustur
Alt  : dikkat egrisi zaman cizelgesi + an isaretleri (tikla -> sec)
Tum is Studio yoneticisinde (thread) calisir; pencere sadece durumu okur ve komut verir.
"""
from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Optional

from . import common
from .pipeline import STUDIO, Studio, out_root
from .ui_bes import BesMixin
from .ui_restore import RestoreMixin

BG, PANEL, PANEL2, LINE = "#05090d", "#0a141b", "#0e1c25", "#16303b"
CYAN, GOLD, TEXT, DIM, GOOD, BAD = "#5dddef", "#ffc400", "#e5eef5", "#7a97a3", "#4be3a0", "#ff6b7a"
F = "Segoe UI"
PW, PH = 180, 320          # onizleme boyutu (9:16)

LAYOUTS = {"Otomatik": "auto", "Yüz takipli": "face", "Tam kare": "fit"}
STYLES = {"Vurgu (sarı kelime)": "vurgu", "Klasik": "klasik", "Kutu": "kutu"}
LANGS = {"Otomatik": "", "Türkçe": "tr", "English": "en"}
LLMS = {"Gemini (otomatik)": "auto", "Kapalı (sadece sezgisel)": "off"}
MODES = {"Restorasyon / ASMR (yerel, konuşmasız)": "restore", "Konu seç → YouTube araştır → 5 Shorts": "bes",
         "Konuşma / röportaj (Gemini destekli)": "talk"}


def fmt_t(s: float) -> str:
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


import logging
log = logging.getLogger("jarvis.studio.ui")


class Player:
    """cv2 ile sessiz onizleme. Kaynak araligi ya da hazir klip oynatir."""

    def __init__(self, canvas: tk.Canvas) -> None:
        self.canvas = canvas
        self.cap = None
        self.path = ""
        self.t0 = 0.0
        self.t1 = 1e9
        self.playing = False
        self.photo = None
        self.job = None
        self.on_loop = None       # video bir kez sonuna kadar oynadi (yayin akisi: "izledikten sonra")
        self.crop = None          # (x0, x1) kaynak genisliginin orani: Shorts'a girecek alan cercevesi

    def _frame_to_photo(self, bgr):
        import cv2
        from PIL import Image, ImageTk

        h, w = bgr.shape[:2]
        sc = min(PW / w, PH / h)
        nw, nh = max(1, int(w * sc)), max(1, int(h * sc))
        im = Image.fromarray(cv2.cvtColor(cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB))
        canvas_im = Image.new("RGB", (PW, PH), (3, 8, 12))
        canvas_im.paste(im, ((PW - nw) // 2, (PH - nh) // 2))
        if self.crop:
            from PIL import ImageDraw
            ox, oy = (PW - nw) // 2, (PH - nh) // 2
            ImageDraw.Draw(canvas_im).rectangle([ox + self.crop[0] * nw, oy, ox + self.crop[1] * nw, oy + nh - 1],
                                                outline=(255, 196, 0), width=2)
        return ImageTk.PhotoImage(canvas_im)

    def show(self, path: str, t0: float = 0.0, t1: float = 1e9, crop=None) -> None:
        import cv2

        self.stop()
        self.path, self.t0, self.t1, self.crop = path, t0, t1, crop
        try:
            if self.cap is not None:
                self.cap.release()
            self.cap = cv2.VideoCapture(path)
            self.cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000)
            ok, fr = self.cap.read()
            if ok:
                self.photo = self._frame_to_photo(fr)
                self.canvas.delete("all")
                self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        except Exception:  # noqa: BLE001
            pass

    def toggle(self) -> None:
        if self.playing:
            self.stop()
            return
        if self.cap is None:
            return
        import cv2

        self.cap.set(cv2.CAP_PROP_POS_MSEC, self.t0 * 1000)
        self.playing = True
        self._tick()

    def _tick(self) -> None:
        if not self.playing or self.cap is None:
            return
        import cv2

        ok, fr = self.cap.read()
        pos = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if not ok or pos > self.t1:
            if self.on_loop:
                self.on_loop(self.path)
            self.cap.set(cv2.CAP_PROP_POS_MSEC, self.t0 * 1000)
            ok, fr = self.cap.read()
            if not ok:
                self.playing = False
                return
        self.photo = self._frame_to_photo(fr)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.job = self.canvas.after(33, self._tick)

    def stop(self) -> None:
        self.playing = False
        if self.job:
            try:
                self.canvas.after_cancel(self.job)
            except Exception:  # noqa: BLE001
                pass
            self.job = None

    def close(self) -> None:
        self.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class StudioWindow(BesMixin, RestoreMixin):
    def __init__(self, root: tk.Misc, studio: Studio = STUDIO) -> None:
        self.root, self.studio = root, studio
        self.win = tk.Toplevel(root)
        self.win.title("JARVIS — AI Shorts Studio")
        self.win.configure(bg=BG)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"{min(1320, sw - 40)}x{min(960, sh - 60)}+{max(0, (sw - 1320) // 2)}+10")
        self.win.minsize(1100, 640)
        self.win.attributes("-topmost", True)
        self.win.after(600, lambda: self.win.attributes("-topmost", False))
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        try:                        # holografik cerceve (kose parantezleri + belirme); islevi etkilemez
            from panel import hud
            self._deco = hud.decorate_window(self.win, BG, CYAN)
        except Exception:  # noqa: BLE001
            self._deco = []
        self.ver = -1
        self.aid = None            # gosterilen analiz kimligi
        self.cards: dict[int, dict] = {}
        self.sel = tk.IntVar(value=0)
        self.checks: dict[int, tk.BooleanVar] = {}
        self.rvars: dict[int, dict] = {}
        self.found_vars: dict[int, tk.BooleanVar] = {}
        self.player: Optional[Player] = None
        self._yayin_seen = 0 if self._yayin_open() else self._yayin_ver()
        self._style()
        self._build()
        self._load_settings()
        self.win.after(200, self._poll)

    @staticmethod
    def _yayin_ver() -> int:
        try:
            import yt_yayin
            return yt_yayin.VER["show"]
        except Exception:  # noqa: BLE001
            return 0

    @staticmethod
    def _yayin_open() -> bool:
        """Pencere, onay ekrani istendigi icin mi aciliyor?"""
        try:
            import yt_yayin
            return yt_yayin.VER["show"] > 0 and yt_yayin.current().get("state") == "onay"
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------ stil / yapi
    def _style(self) -> None:
        s = ttk.Style(self.win)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("Studio.Horizontal.TProgressbar", troughcolor=PANEL2, background=CYAN, bordercolor=LINE,
                    lightcolor=CYAN, darkcolor=CYAN, thickness=10)
        s.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT, arrowcolor=CYAN,
                    bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)])
        s.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG, bordercolor=BG, arrowcolor=DIM)
        self.win.option_add("*TCombobox*Listbox.background", PANEL2)
        self.win.option_add("*TCombobox*Listbox.foreground", TEXT)

    def _label(self, parent, text, size=10, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", PANEL), fg=color,
                        font=(F, size, "bold" if bold else "normal"), **kw)

    def _button(self, parent, text, cmd, primary=False, **kw):
        return tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, cursor="hand2",
                         bg=CYAN if primary else PANEL2, fg="#001014" if primary else "#9bdce8",
                         activebackground="#8fe9f6" if primary else "#11323b", activeforeground="#001014" if primary else "#e9ffff",
                         font=(F, 10, "bold" if primary else "normal"), highlightthickness=0 if primary else 1,
                         highlightbackground=LINE, padx=12, pady=5, **kw)

    def _build(self) -> None:
        w = self.win
        head = tk.Frame(w, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 8))
        self._label(head, "AI SHORTS STUDIO", 17, CYAN, True, bg=BG).pack(side="left")
        self._button(head, "▶ YouTube kanalım", self._open_kanal).pack(side="left", padx=14)
        from .ui_proje import ChannelBar
        self.channel_bar = ChannelBar(w, head, self.studio, self._label, self._button)
        gpu = "GPU: CUDA hızlandırma açık" if common.has_cuda() else "GPU yok: CPU modu"
        self._label(head, gpu, 9, GOOD if common.has_cuda() else GOLD, bg=BG).pack(side="right")
        self._label(head, "Puanlar tahmindir, izlenme garantisi değildir  ·  Hiçbir şey otomatik yüklenmez   ", 9, DIM,
                    bg=BG).pack(side="right")

        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True, padx=18)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=PANEL, width=330, highlightthickness=1, highlightbackground=LINE)
        mid = tk.Frame(body, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        right = tk.Frame(body, bg=PANEL, width=330, highlightthickness=1, highlightbackground=LINE)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        mid.grid(row=0, column=1, sticky="nsew")
        right.grid(row=0, column=2, sticky="ns", padx=(10, 0))
        left.pack_propagate(False)      # icerik pack ile dizildigi icin pack_propagate gerekir
        right.pack_propagate(False)
        self._build_left(left)
        self._build_mid(mid)
        self._build_right(right)

        self.tl = tk.Canvas(w, height=84, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        self.tl.pack(fill="x", padx=18, pady=(10, 14))
        self.tl.bind("<Button-1>", self._tl_click)
        self.tl.bind("<Configure>", lambda e: self._draw_timeline())
        self._apply_mode()

    def _build_left(self, p: tk.Frame) -> None:
        pad = dict(padx=16)
        self._label(p, "MOD", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        self.v_mode = tk.StringVar(value=next(k for k, v in MODES.items() if v == "restore"))
        mc = ttk.Combobox(p, textvariable=self.v_mode, values=list(MODES), state="readonly")
        mc.pack(fill="x", **pad)
        mc.bind("<<ComboboxSelected>>", lambda e: self._apply_mode())
        self._label(p, "KAYNAK", 9, DIM, True).pack(anchor="w", pady=(10, 4), **pad)
        self.src = tk.StringVar(value=self.studio.video or "")
        e = tk.Entry(p, textvariable=self.src, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat",
                     font=("Consolas", 10), highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN)
        e.pack(fill="x", ipady=6, **pad)
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x", pady=6, **pad)
        self._button(row, "Dosya seç…", self._pick).pack(side="left")
        self._button(row, "Panodan", self._paste).pack(side="left", padx=6)
        self.btn_analyze = self._button(p, "ANALİZ ET  (en iyi anları bul)", self._analyze, True)
        self.btn_analyze.pack(fill="x", padx=16, pady=(4, 4))
        self.btn_auto = self._button(p, "TAM OTOMATİK  (analiz + Shorts)", self._make)
        self.btn_auto.pack(fill="x", padx=16)

        self._label(p, "İLERLEME", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        self.bar = ttk.Progressbar(p, style="Studio.Horizontal.TProgressbar", maximum=100)
        self.bar.pack(fill="x", **pad)
        self.stage = tk.StringVar(value="Hazır. Bir video seç.")
        self._label(p, "", textvariable=self.stage, wraplength=290, justify="left", color=TEXT).pack(
            anchor="w", pady=(6, 4), **pad)
        self.btn_cancel = self._button(p, "İptal", self._cancel)
        self.btn_cancel.pack(anchor="w", **pad)

        self.talk_set = tk.Frame(p, bg=PANEL)
        self.rest_set = tk.Frame(p, bg=PANEL)
        self.bes_set = tk.Frame(p, bg=PANEL)
        self._build_bes_settings(self.bes_set, F, PANEL, PANEL2, LINE, TEXT, DIM, GOLD)
        self._build_restore_settings(self.rest_set, F, PANEL, PANEL2, LINE, TEXT, DIM, GOLD)
        self._label(self.talk_set, "AYARLAR", 9, DIM, True).pack(anchor="w", pady=(14, 4), **pad)
        g = tk.Frame(self.talk_set, bg=PANEL)
        g.pack(fill="x", **pad)
        g.columnconfigure(1, weight=1)

        def spin(r, text, var, lo, hi, inc=1):
            self._label(g, text).grid(row=r, column=0, sticky="w", pady=1)
            sp = tk.Spinbox(g, from_=lo, to=hi, increment=inc, textvariable=var, width=6, bg=PANEL2, fg=TEXT,
                            insertbackground=TEXT, relief="flat", buttonbackground=PANEL2, justify="center",
                            highlightthickness=1, highlightbackground=LINE)
            sp.grid(row=r, column=1, sticky="e", pady=1)

        def combo(r, text, var, values):
            self._label(g, text).grid(row=r, column=0, sticky="w", pady=1)
            cb = ttk.Combobox(g, textvariable=var, values=list(values), state="readonly", width=24)
            cb.grid(row=r, column=1, sticky="e", pady=1)

        self.v_count, self.v_min, self.v_max = tk.IntVar(value=5), tk.IntVar(value=25), tk.IntVar(value=55)
        spin(0, "Shorts sayısı", self.v_count, 1, 10)
        spin(1, "En az süre (sn)", self.v_min, 10, 50)
        spin(2, "En çok süre (sn)", self.v_max, 20, 59)
        self.v_lang, self.v_style = tk.StringVar(), tk.StringVar()
        self.v_layout, self.v_llm = tk.StringVar(), tk.StringVar()
        combo(3, "Konuşma dili", self.v_lang, LANGS)
        combo(4, "Altyazı stili", self.v_style, STYLES)
        combo(5, "Kadraj", self.v_layout, LAYOUTS)
        combo(6, "Yapay zekâ", self.v_llm, LLMS)
        self.v_caps, self.v_zoom = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.v_sil, self.v_title = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        for i, (t, v) in enumerate([("Altyazı", self.v_caps), ("Akıllı zoom", self.v_zoom),
                                    ("Sessizlik kırp", self.v_sil), ("Başlık göster", self.v_title)]):
            tk.Checkbutton(g, text=t, variable=v, bg=PANEL, fg=TEXT, selectcolor=PANEL2, activebackground=PANEL,
                           activeforeground=CYAN, font=(F, 10), anchor="w").grid(row=7 + i // 2, column=i % 2,
                                                                                  sticky="w")

    def _mode(self) -> str:
        return MODES.get(self.v_mode.get(), "restore")

    def _apply_mode(self) -> None:
        mode = self._mode()
        restore, bes = mode == "restore", mode == "bes"
        for fr in (self.talk_set, self.rest_set, self.bes_set):
            fr.pack_forget()
        {"restore": self.rest_set, "bes": self.bes_set, "talk": self.talk_set}[mode].pack(fill="x")
        self.btn_analyze.configure(text="ARAŞTIR + 5 SHORTS HAZIRLA" if bes else
                                   "ANALİZ ET  (sahneler + kurgu planı)" if restore else "ANALİZ ET  (en iyi anları bul)")
        if bes:
            self.btn_auto.pack_forget()
        else:
            self.btn_auto.pack(fill="x", padx=16, after=self.btn_analyze)
        self.btn_auto.configure(text="TAM OTOMATİK  (plan + Shorts)" if restore else "TAM OTOMATİK  (analiz + Shorts)")
        self.btn_render.configure(text="SEÇİLEN SHORTS'U SESLİ AÇ" if bes else "PLANI SHORTS YAP" if restore else "SEÇİLENLERİ SHORTS YAP")
        if hasattr(self, "edit_box"):
            if restore or bes:
                self.edit_box.pack_forget()
            else:
                self.edit_box.pack(fill="x")
        self.aid = None             # kartlar yeniden kurulsun
        if hasattr(self, "empty_title"):
            self.empty_title.set("KONU → ARAŞTIRMA → 5 SHORTS" if bes else "KURGU PLANI (kesitler)" if restore else "BULUNAN ÖNEMLİ ANLAR")

    def _build_mid(self, p: tk.Frame) -> None:
        top = tk.Frame(p, bg=PANEL)
        top.pack(fill="x", padx=16, pady=(14, 6))
        self.empty_title = tk.StringVar(value="KURGU PLANI (kesitler)")
        self._label(top, "", 9, DIM, True, textvariable=self.empty_title).pack(side="left")
        self.info = tk.StringVar(value="")
        self._label(top, "", textvariable=self.info, color=DIM, size=9).pack(side="right")
        wrap = tk.Frame(p, bg=PANEL)
        wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.cv = tk.Canvas(wrap, bg=PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.cv.yview)
        self.inner = tk.Frame(self.cv, bg=PANEL)
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self._win_id = self.cv.create_window((0, 0), window=self.inner, anchor="nw")
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self._win_id, width=e.width))
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.win.bind("<MouseWheel>", lambda e: self.cv.yview_scroll(int(-e.delta / 120), "units"))
        self.empty = self._label(self.inner, "Henüz analiz yok.\nSolda bir video seç ve ANALİZ ET'e bas.", 11, DIM)
        self.empty.pack(pady=60)

    def _build_right(self, p: tk.Frame) -> None:
        self._label(p, "ÖNİZLEME", 9, DIM, True).pack(anchor="w", padx=16, pady=(14, 6))
        self.pv = tk.Canvas(p, width=PW, height=PH, bg="#03080c", highlightthickness=1, highlightbackground=LINE)
        self.pv.pack(pady=(0, 6))
        self.player = Player(self.pv)
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x", padx=16)
        self._button(row, "▶  Oynat / Duraklat", lambda: self.player.toggle()).pack(side="left")
        self._button(row, "Sesli aç", self._open_file).pack(side="left", padx=6)
        self.btn_render = self._button(p, "SEÇİLENLERİ SHORTS YAP", self._render, True)
        self.btn_render.pack(fill="x", padx=16, pady=(10, 4))
        self._button(p, "Klasörü aç", self._open_folder).pack(fill="x", padx=16)
        self.q = tk.StringVar(value="")
        self._label(p, "", textvariable=self.q, wraplength=296, justify="left", size=9, color=DIM).pack(
            anchor="w", padx=16, pady=(8, 2))
        self.src_box = tk.Frame(p, bg=PANEL)                   # gunun videosu: kaynak linki + zaman damgasi + zirvenin ciktidaki yeri
        self.src_box.pack(fill="x", padx=16)
        self.edit_box = tk.Frame(p, bg=PANEL)
        self._label(self.edit_box, "ALTYAZI METNİ (düzenle)", 9, DIM, True).pack(anchor="w", padx=16, pady=(4, 3))
        self.txt = tk.Text(self.edit_box, height=4, wrap="word", bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat",
                           font=(F, 10), highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN)
        self.txt.pack(fill="x", padx=16)
        self._button(self.edit_box, "Altyazıyı uygula, klibi yeniden oluştur", self._rerender).pack(fill="x", padx=16, pady=6)

    # ------------------------------------------------------------------ ayarlar
    def _load_settings(self) -> None:
        s = self.studio.settings
        self.v_count.set(s.count)
        self.v_min.set(int(s.min_len))
        self.v_max.set(int(s.max_len))
        inv = lambda d, v: next((k for k, x in d.items() if x == v), list(d)[0])  # noqa: E731
        self.v_lang.set(inv(LANGS, s.language))
        self.v_style.set(inv(STYLES, s.caption_style))
        self.v_layout.set(inv(LAYOUTS, s.layout))
        self.v_llm.set(inv(LLMS, s.llm_mode))
        self.v_caps.set(s.captions)
        self.v_zoom.set(s.zoom)
        self.v_sil.set(s.remove_silence)
        self.v_title.set(s.show_title)

    def _opts(self) -> dict:
        def num(v, d):
            try:
                return v.get()
            except tk.TclError:
                return d
        mn, mx = float(num(self.v_min, 25)), float(num(self.v_max, 55))
        return dict(count=int(num(self.v_count, 5)), min_len=mn, max_len=max(mx, mn + 5),
                    language=LANGS.get(self.v_lang.get(), ""), caption_style=STYLES.get(self.v_style.get(), "vurgu"),
                    layout=LAYOUTS.get(self.v_layout.get(), "auto"), llm_mode=LLMS.get(self.v_llm.get(), "auto"),
                    captions=self.v_caps.get(), zoom=self.v_zoom.get(), remove_silence=self.v_sil.get(),
                    show_title=self.v_title.get())

    # ------------------------------------------------------------------ komutlar
    def _pick(self) -> None:
        p = filedialog.askopenfilename(parent=self.win, title="Video seç",
                                       filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v")])
        if p:
            self.src.set(p)
            if self.studio.load_cached(p):
                self.stage.set("Bu video daha önce analiz edilmiş; sonuçlar yüklendi.")

    def _paste(self) -> None:
        try:
            self.src.set(self.win.clipboard_get().strip().splitlines()[0].strip('"'))
        except tk.TclError:
            self.stage.set("Panoda metin yok.")

    def _analyze(self) -> None:
        src = self.src.get().strip()
        if not src:
            self.stage.set("Önce bir video seç ya da YouTube linki yapıştır.")
            return
        if self._mode() == "bes":
            return self._bes_go()
        if self._mode() == "restore":
            msg = self.studio.restore_analyze_async(src, **self._ropts())
            if msg and not msg.startswith("Videoyu"):
                self.stage.set(msg)
            return
        msg = self.studio.analyze_async(src, **self._opts())
        if msg and not msg.startswith("Videoyu"):
            self.stage.set(msg)

    def _make(self) -> None:
        src = self.src.get().strip()
        if not src:
            self.stage.set("Önce bir video seç ya da YouTube linki yapıştır.")
            return
        if self._mode() == "bes":
            return self._bes_go()
        if self._mode() == "restore":
            msg = self.studio.restore_make_async(src, **self._ropts())
            if msg and "hazırlıyorum" not in msg:
                self.stage.set(msg)
            return
        msg = self.studio.make_async(src, **self._opts())
        if msg and "başladım" not in msg and "hazırlıyorum" not in msg:
            self.stage.set(msg)

    def _open_kanal(self) -> None:
        from . import ui_kanal
        ui_kanal.open_window(self.win, self.studio)

    def _selected_ids(self) -> list[int]:
        return [i for i, v in self.checks.items() if v.get()]

    def _render(self) -> None:
        if self._mode() == "bes":
            return self._bes_open_sel()
        if self._mode() == "restore":
            if not self.studio.ranalysis:
                self.stage.set("Önce ANALİZ ET'e bas.")
                return
            for cid in list(self.rvars):                  # kart ayarlarını (kutu, kadraj, yazı) plana yaz
                self._r_apply(cid)
            msg = self.studio.restore_render_async(**self._ropts())
            if msg:
                self.stage.set(msg)
            return
        ids = self._selected_ids()
        if not ids:
            self.stage.set("Önce en az bir an seç (kartların solundaki kutu).")
            return
        self.studio.render_async(ids, **self._opts())

    def _rerender(self) -> None:
        mid = self.sel.get()
        if not mid:
            return
        text = self.txt.get("1.0", "end").strip()
        self.studio.rerender_async(mid, text, **self._opts())

    def _cancel(self) -> None:
        self.stage.set(self.studio.cancel())

    def _open_folder(self) -> None:
        fol = (self.studio.bes_result or {}).get("folder") if self._mode() == "bes" else \
            self.studio.rfolder if self._mode() == "restore" else self.studio.folder
        f = Path(fol) if fol and Path(fol).is_dir() else out_root()
        os.startfile(str(f))  # type: ignore[attr-defined]

    def _result(self, mid: int) -> Optional[dict]:
        return next((r for r in self.studio.results if r["id"] == mid), None)

    def _open_file(self) -> None:
        if self._mode() == "bes":
            return self._bes_open_sel()
        if self._mode() == "restore":
            r = next((x for x in self.studio.rresults if Path(x["file"]).is_file()), None)
            if r:
                os.startfile(r["file"])  # type: ignore[attr-defined]
            else:
                self.stage.set("Henüz Shorts üretilmedi.")
            return
        r = self._result(self.sel.get())
        if r and Path(r["file"]).is_file():
            os.startfile(r["file"])  # type: ignore[attr-defined]
        else:
            self.stage.set("Bu bölüm henüz Shorts'a çevrilmedi.")

    # ------------------------------------------------------------------ kartlar
    def _rebuild(self) -> None:
        if self._mode() == "bes":
            return self._rebuild_bes()
        if self._mode() == "restore":
            return self._rebuild_restore()
        for c in list(self.inner.winfo_children()):
            c.destroy()
        self.cards.clear()
        self.checks.clear()
        a = self.studio.analysis
        if not a:
            self.empty = self._label(self.inner, "Henüz analiz yok.\nSolda bir video seç ve ANALİZ ET'e bas.", 11, DIM)
            self.empty.pack(pady=60)
            self.info.set("")
            return
        self.info.set(f"{len(a['moments'])} an · {a['n_candidates']} aday · {a['llm_used']}+sezgisel · {a['language']}")
        for m in a["moments"]:
            self._card(m)
        if a["moments"]:
            self._select(a["moments"][0]["id"])
        self._draw_timeline()

    def _card(self, m: dict) -> None:
        mid = m["id"]
        card = tk.Frame(self.inner, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", padx=8, pady=5)
        top = tk.Frame(card, bg=PANEL2)
        top.pack(fill="x", padx=10, pady=(8, 2))
        var = tk.BooleanVar(value=True)
        self.checks[mid] = var
        tk.Checkbutton(top, variable=var, bg=PANEL2, activebackground=PANEL2, selectcolor=PANEL,
                       fg=CYAN).pack(side="left")
        self._label(top, f"#{mid}", 12, GOLD, True, bg=PANEL2).pack(side="left", padx=(0, 8))
        self._label(top, f"{fmt_t(m['s'])} – {fmt_t(m['e'])}  ·  {m['e'] - m['s']:.0f} sn", 10, TEXT,
                    bg=PANEL2).pack(side="left")
        if m.get("kind"):
            self._label(top, m["kind"].upper(), 8, CYAN, True, bg=PANEL2).pack(side="left", padx=10)
        sc = tk.Canvas(top, width=120, height=10, bg=PANEL, highlightthickness=0)
        sc.pack(side="right", padx=(8, 0))
        sc.create_rectangle(0, 0, 120 * m["score"] / 100, 10, fill=CYAN if m["score"] >= 60 else GOLD, width=0)
        self._label(top, str(m["score"]), 15, CYAN if m["score"] >= 60 else GOLD, True, bg=PANEL2).pack(side="right")
        tv = tk.StringVar(value=m["title"])
        ent = tk.Entry(card, textvariable=tv, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                       font=(F, 11, "bold"), highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN)
        ent.pack(fill="x", padx=10, pady=(2, 3), ipady=4)
        tv.trace_add("write", lambda *_a, m=m, tv=tv: m.__setitem__("title", tv.get()))
        self._label(card, m["desc"], 9, DIM, bg=PANEL2, wraplength=500, justify="left").pack(anchor="w", padx=12)
        note = "  ·  ".join(m.get("issues", [])[:2])
        if note:
            self._label(card, "⚠ " + note, 9, GOLD, bg=PANEL2, wraplength=500, justify="left").pack(anchor="w", padx=12)
        st = self._label(card, "", 9, GOOD, True, bg=PANEL2)
        st.pack(anchor="w", padx=12, pady=(2, 8))
        self.cards[mid] = {"frame": card, "status": st}
        for wdg in (card, top, st):
            wdg.bind("<Button-1>", lambda e, mid=mid: self._select(mid))
        ent.bind("<FocusIn>", lambda e, mid=mid: self._select(mid))

    def _select(self, mid: int) -> None:
        self.sel.set(mid)
        for i, c in self.cards.items():
            c["frame"].configure(highlightbackground=CYAN if i == mid else LINE, highlightthickness=2 if i == mid else 1)
        a = self.studio.analysis
        m = next((x for x in (a["moments"] if a else []) if x["id"] == mid), None)
        if not m:
            return
        r = self._result(mid)
        if r and Path(r["file"]).is_file():
            self.player.show(r["file"])
            q = r["quality"]
            self.q.set(f"Başlangıç kalitesi {q['baslangic_kalitesi']}/100  ·  kadraj {r['report']['layout']}  ·  "
                       f"{r['report']['duration']} sn" + ("\n" + " ".join(q["oneriler"][:2]) if q["oneriler"] else ""))
        else:
            self.player.show(a["video"], m["s"], m["e"])
            self.q.set(f"Kaynak önizleme (sessiz) · {m.get('hook_note') or m.get('reason', '')}")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", " ".join(w["w"] for w in m["words"]))
        self._draw_timeline()

    # ------------------------------------------------------------------ zaman cizelgesi
    def _draw_timeline(self) -> None:
        c = self.tl
        c.delete("all")
        if self._mode() == "bes":
            c.create_text(max(c.winfo_width(), 200) // 2, 42, text="Kartlardaki ▶ Önizle ile Shorts'u oynat; JARVIS'e 'üçüncüyü aç' diyebilirsin.", fill=DIM, font=(F, 10))
            return
        if self._mode() == "restore":
            return self._draw_timeline_restore()
        a = self.studio.analysis
        W, H = max(c.winfo_width(), 200), 84
        if not a:
            c.create_text(W // 2, H // 2, text="Dikkat haritası: analizden sonra burada görünür", fill=DIM, font=(F, 10))
            return
        dur = a["info"]["duration"]
        curve = a["curve"]
        if curve:
            mx = max(curve) or 1
            pts = []
            for i, v in enumerate(curve):
                x = 12 + (W - 24) * (i * 10) / dur
                pts += [x, H - 22 - (H - 44) * v / mx]
            if len(pts) >= 4:
                c.create_line(*pts, fill=CYAN, width=2, smooth=True)
        for m in a["moments"]:
            x0 = 12 + (W - 24) * m["s"] / dur
            x1 = max(x0 + 4, 12 + (W - 24) * m["e"] / dur)
            sel = m["id"] == self.sel.get()
            c.create_rectangle(x0, H - 20, x1, H - 8, fill=GOLD if sel else "#8a6c00", outline="")
            c.create_text((x0 + x1) / 2, H - 14, text=str(m["id"]), fill="#001014", font=(F, 8, "bold"))
        c.create_text(12, 8, text="0:00", fill=DIM, anchor="nw", font=(F, 8))
        c.create_text(W - 12, 8, text=fmt_t(dur), fill=DIM, anchor="ne", font=(F, 8))
        c.create_text(W // 2, 8, text="DİKKAT HARİTASI (konuşma enerjisi · ton · tepki) — sarı: seçilen anlar", fill=DIM,
                      anchor="n", font=(F, 8))

    def _tl_click(self, e) -> None:
        if self._mode() == "bes":
            return
        if self._mode() == "restore":
            ra = self.studio.ranalysis
            if ra and not ra.get("photo_only") and ra["plan"]["clips"]:
                W = max(self.tl.winfo_width(), 200)
                t = (e.x - 12) / max(1, W - 24) * ra["info"]["duration"]
                best = min((c for c in ra["plan"]["clips"] if not c.get("photo")),
                           key=lambda c: abs((c["s"] + c["e"]) / 2 - t), default=None)
                if best:
                    self._rselect(best["id"])
            return
        a = self.studio.analysis
        if not a:
            return
        W = max(self.tl.winfo_width(), 200)
        t = (e.x - 12) / max(1, W - 24) * a["info"]["duration"]
        best = min(a["moments"], key=lambda m: abs((m["s"] + m["e"]) / 2 - t), default=None)
        if best:
            self._select(best["id"])

    # ------------------------------------------------------------------ durum dongusu
    def _poll(self) -> None:
        """Pencere dongusu: tek bir hata (bozuk kayit vb.) donguyu DURDURMAZ; yoksa yayin onay ekrani hic acilmazdi."""
        try:
            self._poll_body()
        except tk.TclError:
            return
        except Exception:  # noqa: BLE001
            if not getattr(self, "_poll_err", False):
                self._poll_err = True
                log.exception("studio penceresi dongusu")
        self.win.after(250, self._poll)

    def _poll_body(self) -> None:
        try:                                            # sesli "YouTube panelini ac"
            import yt_kanal
            n = yt_kanal.PANEL_REQUEST["n"]
            if n != getattr(self, "_kanal_req", 0):
                self._kanal_req = n
                self._open_kanal()
        except Exception:  # noqa: BLE001
            log.exception("kanal paneli acilamadi")
        self.channel_bar.refresh()
        self._poll_yayin()
        if self.studio.ui_mode:                               # sesli komut: ilgili mod bir kez acilir
            m, self.studio.ui_mode = self.studio.ui_mode, ""
            if self._mode() != m:
                self.v_mode.set(next(k for k, v in MODES.items() if v == m))
                self._apply_mode()
        try:
            st = self.studio
            busy = st.busy
            self.bar["value"] = st.pct
            if busy:
                self.stage.set(f"{st.stage}  (%{st.pct:.0f})")
            elif st.message and st.version != self.ver:
                self.stage.set(st.message)
            for b in (self.btn_analyze, self.btn_auto, self.btn_render):
                b.configure(state="disabled" if busy else "normal")
            self.btn_cancel.configure(state="normal" if busy else "disabled")
            cur = st.ranalysis if self._mode() == "restore" else st.analysis
            aid = (id(cur) if cur else None, id(st.rfound) if self._mode() == "restore" else None)
            if self._mode() == "bes":
                from . import kaynak as _kay
                aid = (id(st.bes_result), id(st.byt), len(_kay.usable()))
            if aid != self.aid:
                self.aid = aid
                self._rebuild()
            if self._mode() == "bes":
                want = (id(st.bes_result), st.bes_sel)
                if st.bes_sel and want != getattr(self, "_bes_seen", None) and st.bes_sel in self.cards:
                    self._bes_seen = want
                    self._bes_select(st.bes_sel)
            if st.version != self.ver and self._mode() == "restore":
                self.ver = st.version
                if self.cards and not busy and self.studio.rresults:
                    q = self.studio.rresults[0]["qc"]
                    self.q.set(f"{len(self.studio.rresults)} sürüm hazır · "
                               + ("kontrol geçti" if q["ok"] else "SORUN: " + "; ".join(q["sorunlar"][:2]))
                               + (" · " + q["uyarilar"][0] if q["uyarilar"] else ""))
                if st.video and not self.src.get():
                    self.src.set(st.video)
            elif st.version != self.ver:
                self.ver = st.version
                for mid, c in self.cards.items():
                    r = self._result(mid)
                    c["status"].configure(text=f"✔ Hazır: {Path(r['file']).name}" if r else "")
                if self.sel.get() and self.cards and not busy:
                    cur = self.sel.get()
                    r = self._result(cur)
                    if r and Path(r["file"]).is_file() and self.player.path != r["file"]:
                        self._select(cur)
                if st.video and not self.src.get():
                    self.src.set(st.video)
        except tk.TclError:
            raise

    def _poll_yayin(self) -> None:
        """Yayin onay ekrani istendiyse acilir; onizleme bir kez bitince 'izlendi' bildirilir (soru is parcaciginda)."""
        try:
            import yt_yayin
            if self.player is not None and self.player.on_loop is None:
                self.player.on_loop = self._watched
            if yt_yayin.VER["show"] != self._yayin_seen:
                self._yayin_seen = yt_yayin.VER["show"]
                from . import ui_yayin
                ui_yayin.open_window(self.win)
        except tk.TclError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("yayin ekrani")

    def _watched(self, path: str) -> None:
        import threading
        import proje
        import yt_yayin
        p = yt_yayin.current()
        if p.get("state") == "onizleme" and p.get("file") == path:
            threading.Thread(target=yt_yayin.watched, args=(proje.active(), path), daemon=True).start()

    def close(self) -> None:
        try:
            self.player.close()
        except Exception:  # noqa: BLE001
            pass
        self.win.destroy()


_open: Optional[StudioWindow] = None


def open_window(root: tk.Misc) -> None:
    """Pencere zaten aciksa one getirir."""
    global _open
    try:
        if _open is not None and _open.win.winfo_exists():
            _open.win.lift()
            _open.win.attributes("-topmost", True)
            _open.win.after(400, lambda: _open.win.attributes("-topmost", False))  # type: ignore[union-attr]
            return
    except tk.TclError:
        pass
    _open = StudioWindow(root)
