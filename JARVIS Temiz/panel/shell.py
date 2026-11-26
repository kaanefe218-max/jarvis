"""Kontrol paneli kabugu: sol modul menusu + sag kontrol paneli, JARVIS HUD'unun (canvas cekirdegi) uzerine yerlestirilir.

* Cekirdek canvas'a DOKUNULMAZ. Tum moduller alt cubuktaki tek AYARLAR dugmesinin acilir menusunde toplanir
  (ekranda surekli yer kaplamaz); bir modul secilince menu kapanir, modul sagdaki panelde acilir.
* F2: ayarlar menusunu ac/kapa, F11: tam ekran <-> pencere. Gereksiz CPU yok: kapaliyken zamanlayici calismaz.
"""
from __future__ import annotations

import json
import logging
import os
import tkinter as tk
from pathlib import Path
from typing import Optional

from . import hud, kit, registry
from .base import Module
from .tasks import TASKS
from .theme import BAD, CYAN, DIM, GOOD, LINE, PANEL, PANEL2, SIDE, STATUS_COLORS, STATUS_LABELS, WARN, WHITE, apply_ttk, fnt

log = logging.getLogger("jarvis.panel")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
TOP = 96        # ust durum seridinin altindan basla
BOTTOM = 92     # alt dugme cubugunun ustunde bit
MENU_W = 252
LEFT_HUD = 335  # ana ekrandaki sol sistem paneli (canvas) genisligi
ATLAS_LEFT = 470  # atlas arayuzu: panel acikken sol dar sutunun genisligi (atlas_ui.COMPACT_W ile ayni)
MSG_COLORS = {"info": WHITE, "ok": GOOD, "warn": WARN, "err": BAD}


class ControlPanel:
    def __init__(self, app, module_classes: Optional[list] = None, state_file: Optional[Path] = None,
                 autostart: bool = True) -> None:
        self.app = app
        self.root = app.root
        self.state_file = Path(state_file or os.environ.get("JARVIS_PANEL_STATE") or (APP_DIR / "panel_durumu.json"))
        self.state = {"visible": False, "sidebar": False, "module": "home", "mode": "fullscreen"}
        self._load_state()
        apply_ttk(self.root)

        self.side = tk.Frame(self.root, bg=SIDE, highlightthickness=1, highlightbackground=LINE)
        self.host = hud.HoloWindow(self.root, on_close=self.hide_host, on_minimize=self.toggle_minimize,
                                   on_restore=self.toggle_minimize)
        self._closing = False
        self.modules: list[Module] = [c(self) for c in (module_classes or registry.load_classes())]
        self.by_id = {m.ID: m for m in self.modules}
        self.current: Optional[Module] = None
        self.last_msg: dict[str, tuple[str, str]] = {}
        self.rows: dict[str, dict] = {}
        self.statuses: dict[str, tuple[str, str]] = {}
        self._sidebar_visible = False                # ayarlar menusu her acilista kapali
        self.settings_btn = None                     # alt cubuktaki AYARLAR dugmesi (disina tiklayinca menu kapanir)
        self._snd_msg: tuple = ("", "")
        self._host_visible = False
        self._windowed = False
        self._after: dict[str, str] = {}
        self._dis_at = 0.0
        self._dis: set = set()
        self.host.minimized = bool(self.state.get("minimized", False))

        self._build_sidebar()
        self._build_host()
        self.root.bind("<F2>", lambda _e: self.toggle())
        self.root.bind("<F11>", lambda _e: self.toggle_window_mode())
        self._cfg_bind = self.root.bind("<Configure>", self._on_configure, add="+")
        self._click_bind = self.root.bind("<Button-1>", self._outside_click, add="+")
        self._last_size = (0, 0)
        if autostart:
            self.root.after(300, self._start)

    # ------------------------------------------------------------------ durum dosyasi
    def _load_state(self) -> None:
        import saglamlik
        data = saglamlik.oku_json(self.state_file, {}, yedekten=False)
        if isinstance(data, dict):
            self.state.update(data)

    def _save_state(self) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.state_file)
        except Exception:  # noqa: BLE001
            log.exception("panel durumu yazilamadi")

    # ------------------------------------------------------------------ yapi
    def _build_sidebar(self) -> None:
        head = tk.Frame(self.side, bg=SIDE)
        head.pack(fill="x", padx=10, pady=(10, 4))
        self.side_title = kit.lbl(head, "⚙  AYARLAR", 10, CYAN, True, bg=SIDE)
        self.side_title.pack(side="left")
        self.running_lbl = kit.lbl(head, "", 8, CYAN, True, bg=SIDE)
        self.running_lbl.pack(side="right")
        self.list_frame = tk.Frame(self.side, bg=SIDE)
        self.list_frame.pack(fill="both", expand=True, padx=6)
        for m in self.modules:
            self._make_row(m)
        # pencereli araclar (eskiden alt cubukta ayri dugmelerdi)
        tk.Frame(self.list_frame, bg=LINE, height=1).pack(fill="x", padx=6, pady=(6, 4))
        self.extra_rows: dict[str, dict] = {}
        for key, icon, text, attr in (("studio", "🎬", "Shorts Stüdyosu (pencere)", "open_studio"),
                                      ("dizi_win", "🎞", "Dizi Stüdyosu (pencere)", "open_dizi"),
                                      ("memory_win", "🧠", "Hafıza penceresi", "open_memory"),
                                      ("api_key", "🔑", "API anahtarı", "change_key")):
            self._make_action_row(key, icon, text, attr)
        self.foot = tk.Frame(self.side, bg=SIDE)
        self.foot.pack(fill="x", padx=6, pady=6, side="bottom")
        self.btn_mode = kit.btn(self.foot, "⛶ Pencere", self.toggle_window_mode, "ghost")
        self.btn_close = kit.btn(self.foot, "✕ Kapat", self.hide_all, "ghost")
        for i, b in enumerate((self.btn_mode, self.btn_close)):
            b.configure(font=fnt(8), padx=4, pady=3)
            b.grid(row=0, column=i, sticky="ew", padx=1)
            self.foot.grid_columnconfigure(i, weight=1)

    def _make_action_row(self, key: str, icon: str, text: str, attr: str) -> None:
        row = tk.Frame(self.list_frame, bg=SIDE, cursor="hand2")
        row.pack(fill="x", pady=1)
        ic = kit.lbl(row, icon, 11, WHITE, bg=SIDE, width=2)
        ic.pack(side="left", padx=(6, 2), pady=2)
        tt = kit.lbl(row, text, 9, WHITE, bg=SIDE, anchor="w")
        tt.pack(side="left", fill="x", expand=True)
        self.extra_rows[key] = {"row": row, "icon": ic, "title": tt, "attr": attr}
        for w in (row, ic, tt):
            w.bind("<Button-1>", lambda _e, a=attr: self._run_action(a))

    def _run_action(self, attr: str) -> None:
        self.set_sidebar_visible(False)
        fn = getattr(self.app, attr, None)
        if callable(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("ayarlar menusu eylemi: %s", attr)

    def _pick(self, module_id: str) -> None:
        """Menuden modul sec: menu kapanir, modul sagdaki panelde acilir."""
        self.set_sidebar_visible(False)
        self.show(module_id)

    def _outside_click(self, e) -> None:
        if not self._sidebar_visible:
            return
        w = e.widget
        if w is self.settings_btn or str(w).startswith(str(self.side)):
            return
        self.set_sidebar_visible(False)

    def _make_row(self, m: Module) -> None:
        row = tk.Frame(self.list_frame, bg=SIDE, cursor="hand2")
        row.pack(fill="x", pady=1)
        bar = tk.Frame(row, bg=SIDE, width=3)
        bar.pack(side="left", fill="y")
        dot = tk.Canvas(row, width=12, height=12, bg=SIDE, highlightthickness=0)
        dot.pack(side="right", padx=(0, 8))
        oval = dot.create_oval(2, 2, 10, 10, fill=STATUS_COLORS["off"], outline="")
        icon = kit.lbl(row, m.ICON, 11, WHITE, bg=SIDE, width=2)
        icon.pack(side="left", padx=(6, 2), pady=3)
        title = kit.lbl(row, m.SHORT or m.TITLE, 9, WHITE, bg=SIDE, anchor="w")
        title.pack(side="left", fill="x", expand=True)
        for w in (row, bar, dot, icon, title):
            w.bind("<Button-1>", lambda _e, mid=m.ID: self._pick(mid))
        self.rows[m.ID] = {"row": row, "bar": bar, "dot": dot, "oval": oval, "icon": icon, "title": title}

    def _build_host(self) -> None:
        # baslik (baslik + durum) holografik kromun uzerinde; icerik `inner` icinde
        self.h_title = self.host.title
        self.h_status = self.host.status
        inner = self.host.inner
        self.h_desc = kit.lbl(inner, "", 9, DIM, wraplength=420, justify="left", anchor="w")
        self.h_desc.pack(fill="x", padx=8, pady=(4, 0))
        tk.Frame(inner, bg=LINE, height=1).pack(fill="x", padx=8, pady=(6, 0))
        self.body = tk.Frame(inner, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=2, pady=2)
        self.msg_lbl = kit.lbl(inner, "", 9, WHITE, anchor="w", justify="left", wraplength=420)
        self.msg_lbl.pack(fill="x", padx=8, pady=(2, 4), side="bottom")

    # ------------------------------------------------------------------ yerlesim
    def _on_configure(self, e) -> None:
        if e.widget is not self.root:
            return
        size = (e.width, e.height)
        if size != self._last_size:
            self._last_size = size
            try:
                self.relayout()
            except tk.TclError:            # panel yok edilmisse (pencere kapanirken) sessizce birak
                pass

    def metrics(self) -> dict:
        """Ekran boyutuna gore panel olculeri (testlerde de kullanilir)."""
        W = max(self.root.winfo_width(), 400)
        H = max(self.root.winfo_height(), 300)
        side_w = min(MENU_W, W - 28)
        avail_h = max(220, H - TOP - BOTTOM)
        host_w = int(min(560, max(380, W * 0.30)))
        free = W - LEFT_HUD - host_w - 40
        if free < 360:                                   # cekirdege en az 360 px birak
            host_w = max(320, W - LEFT_HUD - 40 - 360)
        if W < 900:
            host_w = max(300, W - 40)
        elif getattr(self.app, "_atlas", None) is not None:
            host_w = max(380, W - ATLAS_LEFT - 14)          # atlas tasarimi: solda dar sutun, gerisi modul sayfasi
        return {"W": W, "H": H, "side_w": side_w, "host_w": host_w, "avail_h": avail_h}

    def relayout(self) -> None:
        m = self.metrics()
        if self._sidebar_visible:
            self.btn_mode.configure(text="⛶ Tam ekran" if self._windowed else "⛶ Pencere")
            self.side.update_idletasks()
            h = min(self.side.winfo_reqheight(), m["H"] - 40)
            # alt cubuktaki AYARLAR dugmesinin hemen ustunde, sag kenara yaslanir
            self.side.place(x=m["W"] - m["side_w"] - 14, y=max(20, m["H"] - BOTTOM + 6 - h),
                            width=m["side_w"], height=h)
            self.side.lift()
        else:
            self.side.place_forget()
        if self._host_visible or self._closing:
            hw = m["host_w"]
            if self.host.minimized and getattr(self.app, "_atlas", None) is not None:
                hw = min(hw, 460)                              # kucultulmus pencere atlas ana ekranini kapatmasin
            x = m["W"] - hw - 14
            hh = hud.HEADER_H + 12 if self.host.minimized else m["avail_h"]
            self.host.place(x=x, y=TOP, width=hw, height=hh)
            self.host.lift()
            wrap = max(240, m["host_w"] - 50)
            self.h_desc.configure(wraplength=wrap)
            self.msg_lbl.configure(wraplength=wrap)
            self.host.update_idletasks()
            self.host.relayout()
        else:
            self.host.place_forget()

    def disabled_ids(self) -> set:
        """Modul Yoneticisi'nden kapatilan panel modulleri (ayarlar.json 'disabled_modules': 'panel.<id>'). 2 sn onbellek."""
        import time as _t
        if _t.time() - self._dis_at > 2:
            self._dis_at = _t.time()
            try:
                import router
                self._dis = {x[6:] for x in (router.setting_get("disabled_modules", []) or []) if str(x).startswith("panel.")}
            except Exception:  # noqa: BLE001
                self._dis = set()
        return self._dis

    def invalidate_disabled(self) -> None:
        self._dis_at = 0.0

    # ------------------------------------------------------------------ gorunurluk
    def _start(self) -> None:
        self.relayout()
        self.refresh_status()
        self._pump_loop()
        self._status_loop()
        if self.state.get("mode") == "window":
            self.set_window_mode("window", save=False)
        if self.state.get("visible"):
            self.show(self.state.get("module") or "home")

    def set_sidebar_visible(self, on: bool) -> None:
        self._sidebar_visible = on
        self.state["sidebar"] = on
        self.relayout()
        self._save_state()

    def show(self, module_id: str) -> None:
        m = self.by_id.get(module_id)
        if m is None:
            return
        was_visible = self._host_visible and not self._closing
        self._closing = False
        if self.current is not None and self.current is not m:
            self._hide_current()
        self.current = m
        self.invalidate_disabled()
        if m.ID in self.disabled_ids():
            self._show_off(m)
        else:
            m.ensure_built(self.body)
            if m.frame is not None:
                m.frame.pack(fill="both", expand=True)
        self._host_visible = True
        if self.host.minimized and not was_visible:
            self.host.minimized = False                       # kapali pencere yeniden acilinca kucultulmus gelmesin
            self.state["minimized"] = False
        self.h_title.configure(text=f"{m.ICON}  {m.TITLE}")
        self.h_desc.configure(text=m.DESC)
        idx = self.modules.index(m) + 1 if m in self.modules else 0
        self.host.tag = f"MOD {idx:02d}/{len(self.modules):02d}"
        self._set_msg(*self.last_msg.get(m.ID, ("", "info")))
        self.state.update(visible=True, module=m.ID)
        self.relayout()
        if not was_visible:
            hud.sfx("open")
            self.host.play_open()                              # parcalar birlesir
        elif not self.host.minimized:
            self.host.reveal()                                 # modul gecisi: icerik yukaridan yuklenir
        self.refresh_status()
        if m.ID not in self.disabled_ids():
            try:
                m.on_show()
            except Exception:  # noqa: BLE001
                log.exception("on_show: %s", m.ID)
        self._tick_loop()
        self._save_state()

    def _show_off(self, m: Module) -> None:
        """Kapatilmis modul: bos sayfa + 'Etkinlestir' dugmesi."""
        off = getattr(self, "_off_frame", None)
        if off is not None:
            off.destroy()
        off = self._off_frame = tk.Frame(self.body, bg=PANEL)
        kit.lbl(off, "Bu modül kapatılmış", 14, DIM, True).pack(anchor="w", padx=16, pady=(24, 6))
        kit.lbl(off, "Modül Yöneticisi'nden yeniden açabilirsin.", 10, DIM).pack(anchor="w", padx=16)
        kit.btn(off, "Modül Yöneticisi'ni aç", lambda: self.show("modules"), "primary").pack(anchor="w", padx=16, pady=14)
        off.pack(fill="both", expand=True)

    def _hide_current(self) -> None:
        off = getattr(self, "_off_frame", None)
        if off is not None:
            off.destroy()
            self._off_frame = None
        m = self.current
        if m is not None and m.frame is not None and m.frame.winfo_manager():
            try:
                m.on_hide()
            except Exception:  # noqa: BLE001
                log.exception("on_hide: %s", m.ID)
            m.frame.pack_forget()

    def hide_host(self) -> None:
        was = self._host_visible and self.host.winfo_ismapped()
        self._hide_current()
        self.current = None
        self._host_visible = False
        self.state["visible"] = False
        self._save_state()
        if was:
            hud.sfx("close")
        if was and hud.FX.anim:
            self._closing = True

            def fin() -> None:
                if self._closing:
                    self._closing = False
                    self.host.stop_all()
                    self.relayout()

            self.host.play_close(fin)
        else:
            self._closing = False
            self.host.stop_all()
            self.relayout()

    def toggle_minimize(self) -> None:
        """Kucult / geri al: pencere yalnizca baslik seridine iner, icerik (ve modul durumu) korunur."""
        self.host.minimized = not self.host.minimized
        self.state["minimized"] = self.host.minimized
        self.relayout()
        if not self.host.minimized and self.current is not None:
            self.host.reveal(120)
        self._save_state()

    def hide_all(self) -> None:
        self.hide_host()
        self.set_sidebar_visible(False)

    def toggle(self) -> None:
        """F2 / AYARLAR dugmesi: kapaliysa ayarlar menusunu ac; aciksa (menu ya da panel) her seyi gizle."""
        if self._sidebar_visible or self._host_visible:
            self.hide_all()
        else:
            self.set_sidebar_visible(True)
            self.refresh_status()

    @property
    def host_visible(self) -> bool:
        return self._host_visible

    @property
    def sidebar_visible(self) -> bool:
        return self._sidebar_visible

    # ------------------------------------------------------------------ pencere / tam ekran
    def set_window_mode(self, mode: str, save: bool = True) -> None:
        r = self.root
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        try:
            if mode == "window":
                w, h = int(sw * 0.84), int(sh * 0.84)
                r.overrideredirect(False)
                r.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}")
                r.minsize(900, 600)
                self._windowed = True
            else:
                r.minsize(1, 1)
                r.overrideredirect(True)
                r.geometry(f"{sw}x{sh}+0+0")
                self._windowed = False
            if not r.winfo_viewable():
                pass
            r.update_idletasks()
        except tk.TclError:
            log.exception("pencere modu degistirilemedi")
        self.state["mode"] = "window" if self._windowed else "fullscreen"
        if save:
            self._save_state()
        self.relayout()

    def toggle_window_mode(self) -> None:
        self.set_window_mode("fullscreen" if self._windowed else "window")

    @property
    def windowed(self) -> bool:
        return self._windowed

    # ------------------------------------------------------------------ durum + mesaj
    def refresh_status(self) -> None:
        running = len(TASKS.running())
        for m in self.modules:
            try:
                st, text = m.status()
                if m.is_busy() and st == "ok":
                    st, text = "busy", "Çalışıyor"
            except Exception as exc:  # noqa: BLE001
                log.exception("durum hatasi: %s", m.ID)
                st, text = "err", kit.friendly_error(exc)
            if m.error:                                  # modul hatasi her zaman onde gosterilir
                st, text = "err", m.error
            if m.ID in self.disabled_ids():
                st, text = "off", "Kapalı (Modül Yöneticisi)"
            self.statuses[m.ID] = (st, text)
            r = self.rows[m.ID]
            r["dot"].itemconfigure(r["oval"], fill=STATUS_COLORS.get(st, DIM))
            r["title"].configure(fg=DIM if st == "na" else WHITE)
            sel = self.current is m and self._host_visible
            for w in (r["row"], r["icon"], r["title"], r["dot"]):
                w.configure(bg=PANEL2 if sel else SIDE)
            r["bar"].configure(bg=CYAN if sel else SIDE)
        self.running_lbl.configure(text=f"⟳ {running}" if running else "")
        cur = self.current
        if cur is not None and self._host_visible:
            st, text = self.statuses.get(cur.ID, ("ok", ""))
            self.h_status.configure(text=f"● {text or STATUS_LABELS.get(st, '')}", fg=STATUS_COLORS.get(st, DIM))
            self.host.set_busy(cur.is_busy())
        elif not self._host_visible:
            self.host.set_busy(False)

    def touch(self) -> None:
        """Bir gorev basladi/bitti: durumlari hemen guncelle."""
        try:
            self.refresh_status()
        except tk.TclError:
            pass

    def message(self, module: Module, msg: str, kind: str = "info") -> None:
        self.last_msg[module.ID] = (msg, kind)
        if self.current is module:
            self._set_msg(msg, kind)
            if self._host_visible and kind in ("ok", "err", "warn"):
                self.host.flash(kind)                          # basari / hata / uyari isigi
                if kind in ("ok", "err") and self._snd_msg != (kind, msg):
                    self._snd_msg = (kind, msg)                # ayni mesaj art arda tekrarlanirsa tekrar calmaz
                    hud.sfx(kind)

    def _set_msg(self, msg: str, kind: str) -> None:
        self.msg_lbl.configure(text=msg, fg=MSG_COLORS.get(kind, WHITE))

    # ------------------------------------------------------------------ dongu (yalniz gerektiginde)
    def pump(self) -> int:
        return TASKS.pump()

    def _pump_loop(self) -> None:
        try:
            self.pump()
        except Exception:  # noqa: BLE001
            log.exception("pump")
        self._after["pump"] = self.root.after(100, self._pump_loop)

    def _status_loop(self) -> None:
        try:
            if self._sidebar_visible or self._host_visible:   # panel kapaliyken CPU harcama
                self.refresh_status()
        except tk.TclError:
            return
        self._after["status"] = self.root.after(1000, self._status_loop)

    def _tick_loop(self) -> None:
        if "tick" in self._after:
            try:
                self.root.after_cancel(self._after["tick"])
            except Exception:  # noqa: BLE001
                pass
            self._after.pop("tick", None)
        m = self.current
        if m is None or not self._host_visible:
            return
        try:
            if m.ID not in self.disabled_ids():
                m.tick()
        except Exception as exc:  # noqa: BLE001
            log.exception("tick: %s", m.ID)
            self.message(m, kit.friendly_error(exc), "err")
        self._after["tick"] = self.root.after(500, self._tick_loop)

    def destroy(self) -> None:
        try:
            self.root.unbind("<Configure>", self._cfg_bind)
            self.root.unbind("<Button-1>", self._click_bind)
        except Exception:  # noqa: BLE001
            pass
        for k, a in list(self._after.items()):
            try:
                self.root.after_cancel(a)
            except Exception:  # noqa: BLE001
                pass
        self._after.clear()
        try:
            self.host.stop_all()
        except Exception:  # noqa: BLE001
            pass
