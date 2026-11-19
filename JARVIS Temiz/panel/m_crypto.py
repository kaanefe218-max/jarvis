"""Kripto Analizi: coin ara, piyasayi tara, teknik analiz, grafik, risk raporu. SADECE betimleyici veri; tavsiye yok."""
from __future__ import annotations

import tkinter as tk
import webbrowser

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import BAD, CYAN, DIM, GOOD, PANEL2, WARN, WHITE


class CryptoModule(Module):
    ID, TITLE, ICON = "crypto", "Kripto Analizi", "₿"
    DESC = "CoinGecko verisiyle fiyat, piyasa taraması, teknik göstergeler ve risk özeti. Yatırım tavsiyesi değildir."
    TOOLS = ("crypto_lookup",)
    PY_MODULES = ("kripto", "kripto_analiz")

    def status(self):
        try:
            import kripto, kripto_analiz  # noqa: F401
        except Exception:  # noqa: BLE001
            return ("na", "Kripto modülü yok")
        return ("ok", "Hazır")

    def build(self, f):
        import kripto, kripto_analiz
        self.kripto, self.ka = kripto, kripto_analiz
        self.rows: dict[str, dict] = {}
        self.coin: dict | None = None      # secili coin satiri
        self.report: dict | None = None
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Coin ara")
        c.pack(fill="x", padx=12, pady=(10, 6))
        r = tk_row(c)
        self.q = tk.StringVar()
        e = kit.entry(r, self.q, 22)
        e.pack(side="left", ipady=4, padx=(0, 6))
        e.bind("<Return>", lambda _e: self.search())
        self.button(r, "search", "Coin ara", self.search, "primary")
        self.button(r, "scan", "Piyasayı tara (ilk 100)", self.scan)

        fr, self.tv = kit.tree(c, [("rank", "#", 34), ("ad", "Coin", 110), ("fiyat", "Fiyat", 90), ("d24", "24s %", 60)],
                               height=8)
        fr.pack(fill="x", padx=10)
        self.tv.bind("<<TreeviewSelect>>", lambda _e: self._on_pick())
        self.l_sel = kit.lbl(c, "Seçili coin: -", 9, DIM, bg=PANEL2)
        self.l_sel.pack(anchor="w", padx=12, pady=(4, 8))

        c = kit.card(body, "Analiz")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.button(r, "analysis", "Teknik analiz başlat", self.start_analysis, "primary")
        self.button(r, "chart", "Grafik göster", self.show_chart)
        self.button(r, "risk", "Risk raporunu aç", self.show_risk)
        self.cv = tk.Canvas(c, width=380, height=214, bg="#03080c", highlightthickness=1, highlightbackground="#143743")
        self.cv.pack(padx=10, pady=(0, 6))
        self.cv.bind("<Configure>", lambda _e: self.draw_chart() if not self.report else None)
        self.draw_chart()
        box, self.t = kit.text_box(c, 9)
        box.pack(fill="x", padx=10)
        kit.lbl(c, self.ka.DISCLAIMER, 8, WARN, bg=PANEL2, wraplength=360, justify="left").pack(anchor="w", padx=12, pady=(4, 8))

        c = kit.card(body, "Kaynaklar")
        c.pack(fill="x", padx=12, pady=(6, 12))
        r = tk_row(c)
        for i, (name, url) in enumerate(kripto.TRUSTED_SITES):
            self.button(r, f"site{i}", name, lambda u=url: webbrowser.open(u))

    # ---- veri
    def _fill(self, rows):
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        for r in rows:
            d = r.get("change24")
            iid = self.tv.insert("", "end", values=(r.get("rank") or "-", f"{r['name']} ({r['symbol']})",
                                                    self.kripto.fmt_usd(r.get("price")),
                                                    f"{d:+.1f}" if d is not None else "-"))
            self.rows[iid] = r

    def search(self):
        name = self.q.get().strip()
        if len(name) < 2:
            self.say("Coin adını yaz (örn. bitcoin).", "warn")
            return
        self.run("search", f"'{name}' aranıyor", lambda t: self.kripto.lookup([name]),
                 on_ok=lambda rows: (self._fill(rows), self.say(f"{len(rows)} sonuç." if rows else "Coin bulunamadı.",
                                                                "ok" if rows else "warn")))

    def scan(self):
        self.run("scan", "Piyasa taranıyor", lambda t: self.kripto.top(100),
                 on_ok=lambda rows: (self._fill(rows), self.say(f"{len(rows)} coin listelendi.", "ok")))

    def _on_pick(self):
        s = self.tv.selection()
        self.coin = self.rows.get(s[0]) if s else None
        if self.coin:
            self.l_sel.configure(text=f"Seçili coin: {self.coin['name']} ({self.coin['symbol']})", fg=CYAN)
            self.report = None

    def _need_coin(self) -> bool:
        if not self.coin:
            self.say("Önce listeden bir coin seç (ara ya da piyasayı tara).", "warn")
            return False
        return True

    def start_analysis(self):
        if not self._need_coin():
            return
        cid, name = self.coin["id"], self.coin["name"]
        self.run("analysis", f"{name} analiz ediliyor", lambda t: self.ka.full_report(cid, 90), on_ok=self._analysis_done)

    def _analysis_done(self, rep):
        self.report = rep
        a = rep["analysis"]
        lines = [f"Son fiyat: {self.kripto.fmt_usd(a['last'])}"]
        for k, lab in (("chg7", "7 günlük değişim"), ("chg30", "30 günlük değişim")):
            if a.get(k) is not None:
                lines.append(f"{lab}: %{a[k]:+.1f}")
        lines += a["notes"] + ["", a["disclaimer"]]
        kit.set_text(self.t, "\n".join(lines))
        self.draw_chart()
        self.say("Teknik analiz hazır.", "ok")

    def show_chart(self):
        if not self.report:
            self.start_analysis()
            return
        self.draw_chart()

    def show_risk(self):
        if not self.report:
            if self._need_coin():
                cid = self.coin["id"]
                self.run("risk", "Risk raporu hazırlanıyor", lambda t: self.ka.full_report(cid, 90),
                         on_ok=lambda rep: (setattr(self, "report", rep), self._risk_text()))
            return
        self._risk_text()

    def _risk_text(self):
        r = self.report["risk"]
        kit.set_text(self.t, f"RİSK DÜZEYİ (son dalgalanmaya göre): {r['level']}\n\n" + "\n".join(r["notes"]) + "\n\n" + r["disclaimer"])
        self.say("Risk raporu gösteriliyor.", "ok")

    def draw_chart(self):
        c = self.cv
        c.delete("all")
        if not self.report:
            viz.empty_state(c, "Grafik için bir coin seç", "Teknik analiz başlatınca fiyat, SMA ve RSI burada çizilir.")
            return
        s = [p for _, p in self.report["series"]]
        if len(s) < 3:
            return
        W, H, pad = 380, 214, 12
        PH = 160                                              # fiyat alani yuksekligi; altinda RSI seridi
        lo, hi = min(s), max(s)
        span = (hi - lo) or 1.0

        def xy(i, v):
            return pad + (W - 2 * pad) * i / (len(s) - 1), 22 + (PH - 30) * (1 - (v - lo) / span)

        for k in range(5):                                    # ince izgara
            y = 22 + (PH - 30) * k / 4
            c.create_line(pad, y, W - pad, y, fill="#0b2029", tags="grid")
        for k in range(7):
            x = pad + (W - 2 * pad) * k / 6
            c.create_line(x, 22, x, PH - 8, fill="#0b2029", tags="grid")
        pts = [xy(i, v) for i, v in enumerate(s)]
        c.create_polygon([(pts[0][0], PH - 8)] + pts + [(pts[-1][0], PH - 8)], fill="#0b2e3a", outline="", tags="area")
        c.create_line(*[co for p in pts for co in p], fill=CYAN, width=2, tags="price")
        for n, col in ((20, GOOD), (50, WARN)):                      # SMA katmanlari
            if len(s) >= n:
                ma = [sum(s[i - n + 1:i + 1]) / n for i in range(n - 1, len(s))]
                c.create_line(*[co for j, v in enumerate(ma) for co in xy(j + n - 1, v)], fill=col, width=1, tags="sma")
        lx, ly = pts[-1]
        c.create_oval(lx - 3, ly - 3, lx + 3, ly + 3, fill="#ffffff", outline=CYAN, tags="last")
        c.create_text(W - pad, 4, anchor="ne", fill=DIM, font=("Consolas", 7), text=f"MAKS {self.kripto.fmt_usd(hi)}")
        c.create_text(W - pad, PH - 2, anchor="se", fill=DIM, font=("Consolas", 7), text=f"MİN {self.kripto.fmt_usd(lo)}")
        c.create_text(pad, 4, anchor="nw", fill=CYAN, font=("Consolas", 7, "bold"),
                      text=f"FİYAT  {self.kripto.fmt_usd(s[-1])}   ■SMA20 ■SMA50")
        # RSI(14): yalniz gercek fiyat serisinden hesaplanir
        if len(s) > 15:
            g = [max(0.0, s[i] - s[i - 1]) for i in range(1, len(s))]
            l_ = [max(0.0, s[i - 1] - s[i]) for i in range(1, len(s))]
            rsi = []
            for i in range(13, len(g)):
                ag, al = sum(g[i - 13:i + 1]) / 14, sum(l_[i - 13:i + 1]) / 14
                rsi.append(100.0 if al == 0 else 100 - 100 / (1 + ag / al))
            top, bot = PH + 6, H - 6
            for lvl, col in ((70, "#3a1c1c"), (30, "#12301f")):
                y = bot - (bot - top) * lvl / 100
                c.create_line(pad, y, W - pad, y, fill=col, dash=(2, 3), tags="rsi_grid")
            rp = [(pad + (W - 2 * pad) * (i + 14) / (len(s) - 1), bot - (bot - top) * v / 100) for i, v in enumerate(rsi)]
            if len(rp) > 1:
                c.create_line(*[co for p in rp for co in p], fill="#7aa7ff", width=1, tags="rsi")
            c.create_text(pad, PH, anchor="nw", fill="#7aa7ff", font=("Consolas", 7), text=f"RSI {rsi[-1]:.0f}" if rsi else "RSI")
