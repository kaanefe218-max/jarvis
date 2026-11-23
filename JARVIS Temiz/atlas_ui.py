"""Atlas arayuzu (2026-11-23): ana ekran duzeni. `ayarlar.json` -> "ui_theme": "atlas" (varsayilan) | "klasik".

Klasik arayuz jarvis.py icinde AYNEN durur; bu modul yalniz `App.draw` icinde, tema atlas iken cagrilir. Gercek veri disinda hicbir
sey uydurulmaz: sistem yuzdeleri, mikrofon/ses seviyesi, model adi, oturum suresi, konusma satirlari App'ten gelir.

* Tam ekran: solda saat + Sistem + Ses baglantisi, ortada halkali cekirdek (14 modul kutucugu tiklanir), sagda Baglanti + Mikrofon + Kamera.
* Panel acikken: solda dar sutun (kucuk cekirdek + durum + sistem + baglanti), sagda modul sayfasi (panel/shell.py yerlestirir).
"""
from __future__ import annotations

import logging
import math
import os
import threading
import time

import atlas_cekirdek as ac

log = logging.getLogger("jarvis.atlas")

BG = "#020608"
CARD = "#081318"
CARD_LINE = "#1a323b"
CARD_TOP = "#2c5160"
TRACK = "#16262f"
CYAN = "#5dddef"
WHITE = "#e9f6f9"
DIM = "#9aafb8"
MUTED = "#6f8d99"
GOOD = "#4be3a0"
WARN = "#ffc400"
BAD = "#ff6b7a"

COMPACT_W = 470          # panel acikken sol sutunun genisligi (panel/shell.py ile ayni sayi)
MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")

SF = "Segoe UI"
SFS = "Segoe UI Semibold"
MONO = "Consolas"


def enabled(settings: dict) -> bool:
    """atlas ve sade yeni arayuzdur; yalniz 'klasik' eski arayuzu acar."""
    return str((settings or {}).get("ui_theme", "sade")).lower() != "klasik"


def minimal(settings: dict) -> bool:
    """'sade': kullanicinin JARVIS-Ana-Ekran tasarimi (yalniz cekirdek + CPU/RAM + hava). 'atlas': kartli ekran."""
    return str((settings or {}).get("ui_theme", "sade")).lower() == "sade"


def date_text(now=None) -> str:
    n = now or time.localtime()
    return f"{n.tm_mday} {MONTHS[n.tm_mon - 1]} {n.tm_year} · {DAYS[n.tm_wday]}"


def short_model(name: str) -> str:
    s = (name or "").strip()
    for a in ("models/", "gemini-"):
        if s.startswith(a):
            s = s[len(a):]
    for z in ("-latest", "-preview"):
        if s.endswith(z):
            s = s[: -len(z)]
    return s or "—"


class Atlas:
    def __init__(self, app, minimal: bool = False) -> None:
        self.app = app
        self.minimal = bool(minimal)
        self._weather = None                      # (derece, tur, sehir) ya da None
        self._wx_next = 0.0
        self._wx_busy = False
        self._wx_icons: dict = {}
        self._sig = None
        self._hov: dict = {}                      # kutucuk -> buyume animasyonu (0-1)
        self._tone_kind = None                    # 'red' (hata) | 'amber' (uyari) | None; gecis miktari _tone_amt (0-1)
        self._tone_amt = 0.0
        self._tone_t = time.monotonic()
        self._bkey = None
        self._base_photo = None
        self._sph_photo = None
        self._skey = None
        self._hov_t = time.monotonic()
        self._text_at = 0.0
        self.renderer = self._pick_renderer()
        self.hover: int | None = None
        self._geo: tuple | None = None            # (cx, cy, R, n) tiklama icin
        self._ids: list[str] = []
        self._photo = None
        self._key = None
        self._wave_phase = 0.0
        self._listen_until = 0.0
        self._cam_box_photo = None
        self._cam_shown = -1

    def _pick_renderer(self):
        """Varsayilan: kullanicinin fotograf tasarimi (yalniz kure canli). Dosya yoksa ya da ayarlarda core_photo=false ise kodla cizilen cekirdek."""
        try:
            if (getattr(self.app, "settings", None) or {}).get("core_photo", True):
                import atlas_foto
                pc = atlas_foto.PhotoCore()
                if pc.available():
                    return pc
        except Exception:  # noqa: BLE001
            log.exception("fotograf cekirdegi yuklenemedi; kodla cizilen cekirdek kullaniliyor")
        return ac.CoreRenderer()

    # ------------------------------------------------------------------ durum
    def compact(self) -> bool:
        p = getattr(self.app, "panel", None)
        try:
            return bool(p is not None and p.host_visible and not p.host.minimized and self.app.root.winfo_width() >= 900)
        except Exception:  # noqa: BLE001
            return False

    def state(self) -> tuple[str, str]:
        """(buyuk durum yazisi, renk). Ekrandaki ve ust cubuktaki yazi buradan gelir."""
        a = self.app
        st = a.status
        if st == "ANAHTAR GEÇERSİZ":
            return "Anahtar geçersiz", BAD
        if st == "HATA":
            return "Hata", BAD
        if st in ("BAĞLANIYOR", "BAĞLANTI KOPTU"):
            return "Yeniden bağlanıyor", WARN
        if st == "MİKROFON YOK":
            return "Mikrofon yok", WARN
        if a.core.muted:
            return "Mikrofon sessiz", WARN
        if st == "KONUŞUYOR":
            return "Konuşuyor", WHITE
        if st == "DÜŞÜNÜYOR":
            return "Düşünüyor", WHITE
        if st == "BAŞLIYOR":
            return "Başlıyor", WHITE
        now = time.monotonic()
        if a.smooth > 0.10:
            self._listen_until = now + 1.0
        return ("Dinliyor" if now < self._listen_until else "Hazır"), WHITE

    def top_status(self) -> tuple[str, str]:
        """Ust cubuktaki nokta + durum yazisi ve rengi."""
        text, col = self.state()
        if col == WHITE:
            col = GOOD if text == "Hazır" else CYAN
        return f"● {text}", col

    def mode(self) -> str:
        st = self.app.status
        if st == "KONUŞUYOR":
            return "speaking"
        if st == "DÜŞÜNÜYOR":
            return "thinking"
        return "listening" if self.state()[0] == "Dinliyor" else "idle"

    def module_ids(self) -> list[str]:
        p = getattr(self.app, "panel", None)
        ids = [m.ID for m in p.modules] if p is not None else []
        return ids or list(ac.ICON_OF)

    # ------------------------------------------------------------------ etkilesim
    def hit(self, x: float, y: float) -> int | None:
        if self._geo is None:
            return None
        cx, cy, R, n = self._geo
        if math.hypot(x - cx, y - cy) > R * 0.95:
            return None
        best, bd = None, R * 0.115
        for k in range(n):
            a = ac.tile_angle(k, n)
            d = math.hypot(x - (cx + R * ac.TILE_R * math.cos(a)), y - (cy + R * ac.TILE_R * math.sin(a)))
            if d < bd:
                best, bd = k, d
        return best

    def motion(self, e) -> None:
        idx = self.hit(e.x, e.y)
        if idx != self.hover:
            self.hover = idx
            try:
                self.app.canvas.configure(cursor="hand2" if idx is not None else "")
            except Exception:  # noqa: BLE001
                pass

    def click(self, e) -> bool:
        idx = self.hit(e.x, e.y)
        p = getattr(self.app, "panel", None)
        if idx is None or p is None or idx >= len(self._ids):
            return False
        mid = self._ids[idx]
        if p.host_visible and p.current is not None and p.current.ID == mid:
            p.hide_host()
        else:
            p.set_sidebar_visible(False)
            p.show(mid)
        return True

    # ------------------------------------------------------------------ cizim yardimcilari
    def _card(self, c, x, y, w, h, title: str = "") -> None:
        c.create_rectangle(x, y, x + w, y + h, fill=CARD, outline=CARD_LINE)
        c.create_line(x, y, x + w, y, fill=CARD_TOP)
        c.create_line(x, y, x + 14, y, fill=CYAN, width=2)
        c.create_line(x, y, x, y + 14, fill=CYAN, width=2)
        if title:
            c.create_text(x + 22, y + 30, text=title, anchor="w", fill=WHITE, font=(SFS, 13))

    def _bar(self, c, x, y, w, pct, col) -> None:
        c.create_rectangle(x, y, x + w, y + 3, fill=TRACK, outline="")
        if pct:
            c.create_rectangle(x, y, x + max(2, w * min(100.0, pct) / 100.0), y + 3, fill=col, outline="")

    def _wave(self, c, x1, x2, y, level: float, col, phase: float, n: int = 64) -> None:
        amp = 1.0 + level * 14
        pts = []
        for i in range(n + 1):
            u = i / n
            env = math.sin(u * math.pi) ** 0.6
            v = 0.55 * math.sin(u * 24 + phase) + 0.45 * math.sin(u * 9 - phase * 1.7)
            pts += [x1 + (x2 - x1) * u, y + v * amp * env]
        c.create_line(*pts, fill=col, width=1)

    def _sys_color(self, i: int, v: float) -> str:
        a = self.app
        if i == 3:
            return BAD if (v < 20 and not a._sys_plugged) else (GOOD if a._sys_plugged else CYAN)
        return BAD if v >= 90 else (WARN if v >= 75 else CYAN)

    def _sys_rows(self):
        a = self.app
        out = []
        for i, name in enumerate(("CPU", "RAM", "Disk", "Pil")):
            target = a._sys_pct[i]
            shown = a._ring_vals[i]
            if target is not None:
                shown += (target - shown) * 0.18
                a._ring_vals[i] = shown
            out.append((name, target, shown, i))
        return out

    # ------------------------------------------------------------------ ana cizim
    def draw(self, c, w: int, h: int, t: float) -> None:
        a = self.app
        a._read_system()
        a.smooth += ((min(1.0, a.core.mic_level / 3000) if not a.core.muted else 0) - a.smooth) * 0.12
        fx = a._fx_level()
        want = a.cam_text()
        if a.cam_btn.cget("text") != want:
            a.cam_btn.config(text=want)
        self._wave_phase += 0.18 if fx else 0.0
        compact = self.compact()
        self._ids = self.module_ids()
        n = len(self._ids)
        self.renderer.set_icons([ac.ICON_OF.get(i, "") for i in self._ids])
        state_text, state_col = self.state()
        mode = self.mode()
        speaker = getattr(a.core, "speaker", None)       # ses seviyesi: konusurken hoparlorun gercek seviyesi, yumusatilarak
        level = min(1.0, speaker.level / 2600) if (speaker is not None and mode == "speaking") else 0.0
        a._voice_level += (level - a._voice_level) * (0.32 if level > a._voice_level else 0.13)
        lvl = a._voice_level
        # --- cekirdek
        cw = max(210, min(302, int(w * 0.157)))
        if compact:
            R = max(60.0, min(150.0, (h - 400) / 2.0))
            cx, cy = COMPACT_W / 2, 70 + R + 6
        elif self.minimal:
            R = max(130.0, min(330.0, h * 0.335, w * 0.24))
            cx, cy = w / 2, h / 2
        else:
            R = max(110.0, min(300.0, h * 0.30, (w - 2 * (cw + 60) - 24) / 2))
            cx, cy = w / 2, max(R + 18, h * 0.385)
        size = int(2 * R * self.renderer.k)
        self._geo = (cx, cy, R, n)
        hov = self._animate_hover()
        hkey = tuple(sorted((k_, int(v_ * 12)) for k_, v_ in hov.items()))
        tone = self._animate_tone(state_col)
        tq = (self._tone_kind, int(round(self._tone_amt * 10))) if self._tone_kind and self._tone_amt > 0.02 else None
        tone_arg = (tq[0], tq[1] / 10.0) if tq else None
        from PIL import Image, ImageTk
        if self.renderer.native:
            # iki katman: sabit taban (yalniz hover/ton/boyut degisince yenilenir) + her karede yalniz kucuk kure katmani
            bkey = (size, n, hkey, tq)
            if bkey != self._bkey:
                self._base_photo = ImageTk.PhotoImage(self.renderer.base_image(size, n, hov, tone_arg))
                self._bkey = bkey
            # bostayken kure cok yavas doner: saniyede 20 yenileme yeter (CPU); konusurken/dusunurken her karede
            calm = mode in ("idle", "listening") and lvl < 0.02
            skey = (size, mode, int(lvl * 20), tq, (int(t * 20) if calm else None) if fx else 0)
            if (fx and not calm) or skey != self._skey:
                rgba, _p = self.renderer.sphere_rgba(size, mode, t if fx else 0.0, lvl, tone_arg)
                self._sph_photo = ImageTk.PhotoImage(rgba)
                self._skey = skey
            self._photo = None
        else:
            fps = {"idle": 20, "listening": 30, "speaking": 44, "thinking": 40}[mode] if fx else 1
            key = (size, n, mode, int(t * fps), int(lvl * 10), int(a.smooth * 10))
            if key != self._key:
                rs = min(size, 640)                  # kodla cizilen cekirdek cok buyukse 640 px cizilip buyutulur
                img = self.renderer.render(rs, n, mode, t if fx else 0.0, lvl, a.smooth if mode == "listening" else 0.0)
                if rs != size:
                    img = img.resize((size, size), Image.Resampling.BICUBIC)
                self._photo = ImageTk.PhotoImage(img)
                self._key = key
        if not self.minimal:
            self._corners(c, w, h)
        if fx and not compact and not self.minimal:
            r0 = R * 1.1
            c.create_oval(cx - r0, cy - r0, cx + r0, cy + r0, outline="#0a1a21")
            ang = t * 0.3
            c.create_oval(cx + r0 * math.cos(ang) - 3, cy + r0 * math.sin(ang) - 3, cx + r0 * math.cos(ang) + 3,
                          cy + r0 * math.sin(ang) + 3, fill=CYAN, outline="")
        if self.renderer.native:
            c.create_image(cx, cy, image=self._base_photo)
            c.create_image(cx, cy, image=self._sph_photo)
        else:
            c.create_image(cx, cy, image=self._photo)
        self._highlight(c, cx, cy, R, n)
        if compact:
            self._draw_compact(c, w, h, t, cx, cy, R, state_text, state_col)
        elif self.minimal:
            self._draw_minimal(c, w, h, t, cx, cy, R)
        else:
            self._draw_full(c, w, h, t, cx, cy, R, cw, state_text, state_col)

    # ------------------------------------------------------------------ sade ekran (JARVIS-Ana-Ekran.pdf)
    def _ring(self, c, x, y, r, name, target, shown, idx) -> None:
        c.create_oval(x - r, y - r, x + r, y + r, outline="#13303a", width=2)
        if target is not None and shown >= 0.8:
            c.create_arc(x - r, y - r, x + r, y + r, start=90, extent=-min(359.9, 3.6 * shown), style="arc",
                         outline=self._sys_color(idx, shown), width=2)
        c.create_text(x, y, text="—" if target is None else f"{shown:.0f}%", fill=WHITE, font=(SF, 11))
        c.create_text(x, y + r + 18, text=name, fill=DIM, font=(SF, 11))

    def _weather_tick(self) -> None:
        if os.environ.get("JARVIS_NO_WEATHER"):
            return
        now = time.monotonic()
        if self._wx_busy or now < self._wx_next:
            return
        self._wx_busy = True
        threading.Thread(target=self._wx_fetch, daemon=True).start()

    def _wx_fetch(self) -> None:
        wait = 120.0
        try:
            import hava
            import konum
            loc = getattr(self.app, "_loc", None) or konum.get_location()
            res = hava.current(loc[0], loc[1]) if loc else None
            if res:
                self._weather = (res[0], res[1], (loc[2] or "").strip())
                wait = 900.0
        except Exception:  # noqa: BLE001
            log.exception("ana ekran hava durumu")
        finally:
            self._wx_next = time.monotonic() + wait
            self._wx_busy = False

    def _wx_icon(self, kind: str):
        ph = self._wx_icons.get(kind)
        if ph is None:
            from PIL import ImageTk
            ph = self._wx_icons[kind] = ImageTk.PhotoImage(ac.weather_icon(kind, 38))
        return ph

    def _draw_minimal(self, c, w, h, t, cx, cy, R) -> None:
        a = self.app
        rows = self._sys_rows()
        for k, (name, target, shown, idx) in enumerate(rows[:2]):        # yalniz CPU ve RAM (tasarimdaki gibi)
            self._ring(c, 78 + k * 98, 72, 30, name, target, shown, idx)
        self._weather_tick()
        if self._weather is not None:
            temp, kind, city = self._weather
            item = c.create_text(w - 52, 72, anchor="e", text=(f"{city}   " if city else "") + f"{temp}°", fill=WHITE,
                                 font=(SF, 13))
            box = c.bbox(item)
            if box:
                c.create_image(box[0] - 28, 72, image=self._wx_icon(kind))
        # konusma yazisi: yalniz konusma suruyorken kisa sure (tasarimda yok; sesli asistanin ne duydugunu gostermek icin)
        sig = (len(a.lines), a.cur["user"], a.cur["jarvis"])
        if sig != self._sig:
            self._sig = sig
            self._text_at = time.monotonic()
        if time.monotonic() - self._text_at < 9.0:
            live_user = a.cur["user"] if len(a.cur["user"].strip()) >= 2 else ""
            shown = list(a.lines) + [(k, v) for k, v in (("user", live_user), ("jarvis", a.cur["jarvis"])) if v]
            yy = h - 12
            for who, txt in reversed(shown[-2:]):
                item = c.create_text(w / 2, yy, text=txt[:200], anchor="s", width=min(900, w - 200), justify="center",
                                     fill=WHITE if who == "jarvis" else DIM, font=(SF, 12))
                box = c.bbox(item)
                yy -= (box[3] - box[1] + 6) if box else 24
        if self.hover is not None and self.hover < len(self._ids):
            p = getattr(a, "panel", None)
            m = p.by_id.get(self._ids[self.hover]) if p is not None else None
            if m is not None:
                c.create_text(w / 2, 26, text=f"MODÜL {self.hover + 1:02d} / {len(self._ids):02d}   ·   {m.TITLE}",
                              fill=CYAN, font=(MONO, 10, "bold"))

    def _corners(self, c, w, h) -> None:
        col = "#1d4d59"
        for x, y, dx, dy in ((10, 8, 1, 1), (w - 10, 8, -1, 1), (10, h - 8, 1, -1), (w - 10, h - 8, -1, -1)):
            c.create_line(x, y + dy * 22, x, y, x + dx * 22, y, fill=col, width=2)

    def tone_target(self, state_col=None):
        """Hata -> 'red', uyari (yeniden baglaniyor, mikrofon sessiz/yok) -> 'amber', normal -> None."""
        col = state_col if state_col is not None else self.state()[1]
        return "red" if col == BAD else ("amber" if col == WARN else None)

    def _animate_tone(self, state_col=None):
        """Cekirdek rengi hata/uyarida yumusakca kirmizi/kehribara doner, durum duzelince eski mavisine geri doner (~0,5 sn)."""
        now = time.monotonic()
        f = 1.0 - math.exp(-min(0.1, now - self._tone_t) * 5.0)
        self._tone_t = now
        want = self.tone_target(state_col)
        if want is not None:
            if self._tone_kind not in (None, want) and self._tone_amt > 0.05:
                self._tone_amt = max(0.0, self._tone_amt - f * 1.6)          # once eski tondan cik, sonra yeniye gec
                return self._tone_kind, self._tone_amt
            self._tone_kind = want
            self._tone_amt += (1.0 - self._tone_amt) * f
        else:
            self._tone_amt += (0.0 - self._tone_amt) * f
            if self._tone_amt < 0.02:
                self._tone_amt, self._tone_kind = 0.0, None
        return self._tone_kind, self._tone_amt

    def animating(self) -> bool:
        """Gecis animasyonu suruyor mu (kare hizi yukseltilir)."""
        if self._hov:
            return True
        want = self.tone_target()
        return (want is not None and self._tone_amt < 0.98) or (want is None and self._tone_amt > 0.02)

    def _animate_hover(self) -> dict:
        """Fare ustundeki kutucuk yumusakca buyur, cikinca eski haline doner; acik modulun kutucugu hafif buyuk kalir (yalniz fotograf cekirdegi)."""
        now = time.monotonic()
        f = 1.0 - math.exp(-min(0.1, now - self._hov_t) * 14.0)
        self._hov_t = now
        targets = {}
        p = getattr(self.app, "panel", None)
        if p is not None and p.host_visible and p.current is not None and p.current.ID in self._ids:
            targets[self._ids.index(p.current.ID)] = 0.5
        if self.hover is not None:
            targets[self.hover] = 1.0
        for k_ in set(self._hov) | set(targets):
            cur = self._hov.get(k_, 0.0)
            tgt = targets.get(k_, 0.0)
            cur += (tgt - cur) * f
            if tgt == 0.0 and cur < 0.02:
                self._hov.pop(k_, None)
            else:
                self._hov[k_] = cur
        return dict(self._hov)

    def _highlight(self, c, cx, cy, R, n) -> None:
        if self.renderer.native:                 # fotograf cekirdeginde vurgu kutucugun kendi buyume animasyonu (kare/cerceve cizilmez)
            return
        p = getattr(self.app, "panel", None)
        active = p.current.ID if (p is not None and p.host_visible and p.current is not None) else None
        hw, hh = ac.tile_geometry(n)
        for k, mid in enumerate(self._ids):
            on = mid == active
            if not (on or k == self.hover):
                continue
            a = ac.tile_angle(k, n)
            ca, sa = math.cos(a), math.sin(a)
            tx, ty = -sa, ca
            ccx, ccy = cx + R * ac.TILE_R * ca, cy + R * ac.TILE_R * sa
            pts = []
            for u, v in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
                pts += [ccx + R * (u * tx + v * ca), ccy + R * (u * ty + v * sa)]
            c.create_polygon(*pts, fill="", outline=CYAN if on else "#bff7ff", width=2)
            if on:
                dx, dy = ccx + R * 0.15 * ca, ccy + R * 0.15 * sa
                c.create_oval(dx - 2, dy - 2, dx + 2, dy + 2, fill=CYAN, outline="")

    # ------------------------------------------------------------------ tam ekran duzeni
    def _draw_full(self, c, w, h, t, cx, cy, R, cw, state_text, state_col) -> None:
        a = self.app
        X0 = 42
        y0 = max(14, min(cy - 150, h - 560))
        now = time.localtime()
        c.create_text(X0, y0 + 26, text=time.strftime("%H:%M", now), anchor="w", fill=WHITE, font=(SFS, 34))
        c.create_text(X0 + 2, y0 + 66, text=date_text(now), anchor="w", fill=DIM, font=(SF, 10))
        # Sistem
        sy = y0 + 92
        self._card(c, X0, sy, cw, 296, "Sistem")
        for i, (name, target, shown, idx) in enumerate(self._sys_rows()):
            ry = sy + 76 + i * 54
            c.create_text(X0 + 22, ry, text=name, anchor="w", fill=DIM, font=(SF, 11))
            val = "—" if target is None else f"{shown:.0f}%"
            if idx == 3 and target is None:
                val = "Masaüstü"
            c.create_text(X0 + cw - 22, ry, text=val, anchor="e", fill=WHITE, font=(MONO, 11, "bold"))
            self._bar(c, X0 + 22, ry + 16, cw - 44, 0 if target is None else shown, self._sys_color(idx, shown))
        # Ses baglantisi
        vy = sy + 296 + 18
        self._card(c, X0, vy, cw, 150, "Ses bağlantısı")
        live = a.status not in ("BAĞLANTI KOPTU", "BAĞLANIYOR", "HATA", "ANAHTAR GEÇERSİZ", "BAŞLIYOR")
        c.create_text(X0 + 22, vy + 76, text="● Gemini Live", anchor="w", fill=GOOD if live else WARN, font=(MONO, 10, "bold"))
        self._wave(c, X0 + 22, X0 + cw - 22, vy + 116, a._voice_level, CYAN, self._wave_phase)
        # sag sutun
        RX = w - 42 - cw
        ry0 = y0 - 22
        self._card(c, RX, ry0, cw, 196, "Bağlantı")
        txt, col = self.top_status()
        online = a.status not in ("BAĞLANTI KOPTU", "BAĞLANIYOR", "HATA", "ANAHTAR GEÇERSİZ")
        c.create_text(RX + 22, ry0 + 72, text="● Çevrimiçi" if online else "● Bağlantı yok", anchor="w",
                      fill=GOOD if online else WARN, font=(MONO, 10, "bold"))
        c.create_text(RX + 22, ry0 + 108, text="Model", anchor="w", fill=DIM, font=(SF, 11))
        c.create_text(RX + cw - 22, ry0 + 108, text=short_model(getattr(a, "_model_name", "")), anchor="e", fill=WHITE,
                      font=(SFS, 10 if cw < 280 else 11))
        c.create_line(RX + 22, ry0 + 128, RX + cw - 22, ry0 + 128, fill=CARD_LINE)
        up = int(time.monotonic() - a.t0)
        c.create_text(RX + 22, ry0 + 156, text="Oturum", anchor="w", fill=DIM, font=(SF, 11))
        c.create_text(RX + cw - 22, ry0 + 156, text=f"{up // 3600:02d}:{up % 3600 // 60:02d}:{up % 60:02d}", anchor="e",
                      fill=WHITE, font=(MONO, 11, "bold"))
        my = ry0 + 196 + 24
        self._card(c, RX, my, cw, 136, "Mikrofon")
        muted = a.core.muted
        c.create_text(RX + 22, my + 68, text="● Sessiz" if muted else "● Açık", anchor="w",
                      fill=WARN if muted else CYAN, font=(MONO, 10, "bold"))
        self._wave(c, RX + 22, RX + cw - 22, my + 104, 0 if muted else a.smooth, CYAN, self._wave_phase * 0.9)
        ky = my + 136 + 24
        kh = max(150, min(206, h - ky - 14))
        self._camera_card(c, RX, ky, cw, kh)
        # durum + konusma
        self._state_block(c, cx, cy + R + 26, state_text, state_col, center=True)
        self._transcript(c, cx - 380, cy + R + 138, 760, h)

    def _camera_card(self, c, x, y, w, h) -> None:
        a = self.app
        self._card(c, x, y, w, h, "Kamera")
        bx1, by1, bx2, by2 = x + 22, y + 56, x + w - 22, y + h - 20
        cam = a.core.camera
        a.cam_btn.config(text=a.cam_text())
        if cam.on and cam.preview is not None:
            if cam.frame_id != self._cam_shown or self._cam_box_photo is None:
                from PIL import ImageTk
                img = cam.preview
                bw, bh = bx2 - bx1, by2 - by1
                sc = min(bw / img.width, bh / img.height)
                self._cam_box_photo = ImageTk.PhotoImage(img.resize((max(1, int(img.width * sc)), max(1, int(img.height * sc)))))
                self._cam_shown = cam.frame_id
            c.create_image((bx1 + bx2) / 2, (by1 + by2) / 2, image=self._cam_box_photo)
            return
        self._cam_box_photo, self._cam_shown = None, -1
        c.create_rectangle(bx1, by1, bx2, by2, outline="#29404a", dash=(3, 3))
        ex, ey = (bx1 + bx2) / 2, (by1 + by2) / 2 - 12
        c.create_oval(ex - 13, ey - 8, ex + 13, ey + 8, outline=CYAN, width=2)
        c.create_oval(ex - 4, ey - 4, ex + 4, ey + 4, outline=CYAN, width=2)
        c.create_text(ex, ey + 30, text="Önizleme kapalı", fill=DIM, font=(SF, 10))

    def _state_block(self, c, x, y, text, col, center: bool) -> None:
        a = self.app
        anchor = "center" if center else "w"
        hover = self.hover
        tag, big = "ÇEKİRDEK DURUMU", text
        if hover is not None and hover < len(self._ids):
            p = getattr(a, "panel", None)
            m = p.by_id.get(self._ids[hover]) if p is not None else None
            if m is not None:
                tag, big, col = f"MODÜL {hover + 1:02d} / {len(self._ids):02d}", m.TITLE, WHITE
        c.create_text(x, y, text=tag, anchor=anchor, fill=CYAN, font=(MONO, 9, "bold"))
        c.create_text(x, y + 36, text=big, anchor=anchor, fill=col, font=(SFS, 30 if center else 22))

    def _transcript(self, c, x, y, width, h) -> None:
        a = self.app
        c.create_line(x, y - 6, x + width, y - 6, fill="#10222b")
        live_user = a.cur["user"] if len(a.cur["user"].strip()) >= 2 else ""
        shown = list(a.lines) + [(k, v) for k, v in (("user", live_user), ("jarvis", a.cur["jarvis"])) if v]
        yy = y + 8
        for who, txt in shown[-3:]:
            tag = "JARVIS" if who == "jarvis" else ("SEN" if who == "user" else "SİSTEM")
            c.create_text(x, yy + 1, text=tag, anchor="nw", fill=CYAN, font=(MONO, 9, "bold"))
            item = c.create_text(x + 100, yy - 2, text=txt[:220], anchor="nw", width=width - 100, fill=WHITE, font=(SF, 12))
            box = c.bbox(item)
            yy += (box[3] - box[1] + 10) if box else 28
            if yy > h - 10:
                break

    # ------------------------------------------------------------------ dar sutun (panel acik)
    def _draw_compact(self, c, w, h, t, cx, cy, R, state_text, state_col) -> None:
        a = self.app
        P = 28
        now = time.localtime()
        c.create_text(P, 22, text="ANA EKRAN", anchor="w", fill=CYAN, font=(MONO, 9, "bold"))
        c.create_text(P, 44, text=date_text(now), anchor="w", fill=DIM, font=(SF, 10))
        c.create_text(COMPACT_W - P, 30, text=time.strftime("%H:%M", now), anchor="e", fill=WHITE, font=(SFS, 20))
        y = cy + R + 24
        self._state_block(c, P, y, state_text, state_col, center=False)
        y += 78
        c.create_line(P, y, COMPACT_W - P, y, fill="#10222b")
        shown = list(a.lines)[-1:]
        if shown:
            who, txt = shown[-1]
            tag = "JARVIS" if who == "jarvis" else ("SEN" if who == "user" else "SİSTEM")
            c.create_text(P, y + 14, text=tag, anchor="nw", fill=CYAN, font=(MONO, 9, "bold"))
            c.create_text(P + 78, y + 12, text=txt[:80], anchor="nw", width=COMPACT_W - 2 * P - 78, fill=WHITE, font=(SF, 10))
        y += 74
        if y + 120 < h:
            c.create_text(P, y, text="SİSTEM", anchor="w", fill=CYAN, font=(MONO, 9, "bold"))
            colw = (COMPACT_W - 2 * P - 24) / 2
            for i, (name, target, shown_v, idx) in enumerate(self._sys_rows()):
                gx = P + (i % 2) * (colw + 24)
                gy = y + 26 + (i // 2) * 44
                c.create_text(gx, gy, text=name, anchor="w", fill=DIM, font=(SF, 10))
                val = "—" if target is None else f"{shown_v:.0f}%"
                if idx == 3 and target is None:
                    val = "Masaüstü"
                c.create_text(gx + colw, gy, text=val, anchor="e", fill=WHITE, font=(MONO, 10, "bold"))
                self._bar(c, gx, gy + 13, colw, 0 if target is None else shown_v, self._sys_color(idx, shown_v))
            y += 26 + 2 * 44 + 8
        if y + 100 < h:
            c.create_text(P, y, text="BAĞLANTI", anchor="w", fill=CYAN, font=(MONO, 9, "bold"))
            live = a.status not in ("BAĞLANTI KOPTU", "BAĞLANIYOR", "HATA", "ANAHTAR GEÇERSİZ", "BAŞLIYOR")
            rows = (("Ses bağlantısı", "Gemini Live" if live else "Bağlanıyor", GOOD if live else WARN, MONO),
                    ("Mikrofon", "Sessiz" if a.core.muted else "Açık", WARN if a.core.muted else WHITE, SFS),
                    ("Kamera", "Açık" if a.core.camera.on else "Önizleme kapalı", WHITE, SFS))
            for i, (lab, val, col, fnt) in enumerate(rows):
                ry = y + 28 + i * 28
                c.create_text(P, ry, text=lab, anchor="w", fill=DIM, font=(SF, 10))
                c.create_text(COMPACT_W - P, ry, text=val, anchor="e", fill=col, font=(fnt, 10, "bold") if fnt == MONO else (fnt, 10))
            a.cam_btn.config(text=a.cam_text())
