"""Planli otomasyonlar: "her gun / hafta ici / hafta sonu SS:DD'de su hedefi yap" (otonom gorev motoru ajan.py ile).

Guvenlik: calistirilan sey yalnizca ajan.SAFE_STEPS beyaz listesindeki araclardir (arama, hafiza okuma, hava, sistem bilgisi, listeler, not ekleme).
Mesaj/e-posta gonderme, dosya silme, uygulama kontrolu, odeme planlanamaz. En fazla MAX_ITEMS otomasyon; her biri gunde en fazla bir kez
(Gemini kotasini korur). Kaçan zaman (uygulama kapaliydi) en fazla LATE_S saniye gecikmeyle telafi edilir, daha eskisi atlanir.
Sonuc, JARVIS arayuzune bildirim olarak gelir (konusmayi bolmez). Veri: %APPDATA%\\JARVIS Temiz\\zamanli.json (atomik yazim).
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.zamanli")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
FILE = Path(os.environ.get("JARVIS_ZAMANLI_FILE") or (APP_DIR / "zamanli.json"))
MAX_ITEMS = 6
LATE_S = 3 * 3600
TICK_S = 30
DAYS = {"her gün": (0, 1, 2, 3, 4, 5, 6), "hafta içi": (0, 1, 2, 3, 4), "hafta sonu": (5, 6)}

_lock = threading.RLock()


def _load() -> list[dict]:
    import saglamlik
    data = saglamlik.oku_json(FILE, [])
    return [x for x in data if isinstance(x, dict) and x.get("id")] if isinstance(data, list) else []


def _save(items: list[dict]) -> None:
    import saglamlik
    saglamlik.yaz_json(FILE, items)


def parse_time(s: str) -> Optional[tuple[int, int]]:
    try:
        hh, mm = (int(x) for x in (s or "").strip().split(":"))
    except ValueError:
        return None
    return (hh, mm) if 0 <= hh <= 23 and 0 <= mm <= 59 else None


def list_items() -> list[dict]:
    with _lock:
        return sorted(_load(), key=lambda x: (x.get("hhmm", ""), x.get("goal", "")))


def add(goal: str, hhmm: str, days: str = "her gün") -> tuple[Optional[dict], str]:
    goal = (goal or "").strip()
    if len(goal) < 6:
        return None, "Hedefi biraz daha açık yaz (en az 6 karakter)."
    if len(goal) > 300:
        return None, "Hedef çok uzun (en fazla 300 karakter)."
    t = parse_time(hhmm)
    if t is None:
        return None, "Saati 'SS:DD' biçiminde yaz (örn. 08:30)."
    if days not in DAYS:
        return None, "Gün seçimi geçersiz."
    with _lock:
        items = _load()
        if len(items) >= MAX_ITEMS:
            return None, f"En fazla {MAX_ITEMS} planlı otomasyon olabilir; birini sil."
        if any(i["goal"].lower() == goal.lower() and i["hhmm"] == f"{t[0]:02d}:{t[1]:02d}" for i in items):
            return None, "Aynı saatte aynı otomasyon zaten var."
        item = {"id": uuid.uuid4().hex[:8], "goal": goal, "hhmm": f"{t[0]:02d}:{t[1]:02d}", "days": days, "enabled": True,
                "last_run": "", "last_state": "", "created": time.time()}
        items.append(item)
        _save(items)
    return item, f"Eklendi: {days} {item['hhmm']} — {goal[:50]}"


def remove(item_id: str) -> str:
    with _lock:
        items = _load()
        left = [i for i in items if i["id"] != item_id]
        if len(left) == len(items):
            return "Kayıt bulunamadı."
        _save(left)
    return "Silindi."


def set_enabled(item_id: str, on: bool) -> str:
    with _lock:
        items = _load()
        for i in items:
            if i["id"] == item_id:
                i["enabled"] = bool(on)
                _save(items)
                return "Açıldı." if on else "Kapatıldı."
    return "Kayıt bulunamadı."


def due_items(now: Optional[dt.datetime] = None) -> list[dict]:
    """Su an calisma zamani gelmis (bugun henuz calismamis, gecikme <= LATE_S) otomasyonlar."""
    now = now or dt.datetime.now()
    today = now.strftime("%Y-%m-%d")
    out = []
    for i in _load():
        if not i.get("enabled", True) or i.get("last_run") == today:
            continue
        t = parse_time(i.get("hhmm", ""))
        if t is None or now.weekday() not in DAYS.get(i.get("days", "her gün"), ()):
            continue
        at = now.replace(hour=t[0], minute=t[1], second=0, microsecond=0)
        if 0 <= (now - at).total_seconds() <= LATE_S:
            out.append(i)
    return out


def _mark(item_id: str, day: str, state: str) -> None:
    with _lock:
        items = _load()
        for i in items:
            if i["id"] == item_id:
                i["last_run"], i["last_state"] = day, state
        _save(items)


class Scheduler:
    """Arka plan zamanlayicisi. `tick()` tek adimdir (testler dogrudan cagirir); `start()` 30 sn'de bir tick yapan thread kurar."""

    def __init__(self) -> None:
        self.notifier: Optional[Callable[[str], None]] = None
        self.runner: Optional[Callable[[str], object]] = None       # varsayilan: ajan.AJAN.run
        self._thread: Optional[threading.Thread] = None
        self._busy = False
        self.stop_flag = threading.Event()

    def start(self, notifier: Callable[[str], None]) -> None:
        self.notifier = notifier
        if self._thread is None or not self._thread.is_alive():
            self.stop_flag.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="zamanli")
            self._thread.start()

    def stop(self) -> None:
        self.stop_flag.set()

    def _loop(self) -> None:
        time.sleep(20)                                              # acilis yogunlugunda bekle
        while not self.stop_flag.wait(TICK_S):
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("zamanlayici hatasi")

    def tick(self, now: Optional[dt.datetime] = None) -> int:
        """Zamani gelen otomasyonlari (en fazla birini) calistirir. Calistirilan sayisini dondurur."""
        if self._busy:
            return 0
        now = now or dt.datetime.now()
        for item in due_items(now):
            runner = self.runner
            if runner is None:
                import ajan
                if ajan.AJAN.current is not None and ajan.AJAN.current.state in ("planning", "running", "paused"):
                    return 0                                        # otonom gorev mesgul: sonraki turda dene
                runner = ajan.AJAN.run
            day = now.strftime("%Y-%m-%d")
            _mark(item["id"], day, "running")                       # once isaretle: ayni gun ikinci kez calismasin
            self._busy = True
            threading.Thread(target=self._run_one, args=(item, day, runner), daemon=True, name="zamanli-is").start()
            return 1
        return 0

    def _run_one(self, item: dict, day: str, runner: Callable) -> None:
        state, text = "error", ""
        try:
            run = runner(item["goal"])
            state = getattr(run, "state", "done")
            report = (getattr(run, "report", "") or getattr(run, "error", "") or "").strip()
            text = f"⏰ Planlı görev ({item['hhmm']}): {item['goal'][:60]}\n{report[:700]}"
        except Exception as exc:  # noqa: BLE001
            log.warning("planli gorev basarisiz: %s", exc)
            text = f"⏰ Planlı görev çalışmadı ({item['goal'][:60]}): {str(exc)[:120]}"
        finally:
            _mark(item["id"], day, state)
            self._busy = False
        if self.notifier:
            try:
                self.notifier(text)
            except Exception:  # noqa: BLE001
                log.debug("zamanli bildirimi hatasi", exc_info=True)


SCHEDULER = Scheduler()
