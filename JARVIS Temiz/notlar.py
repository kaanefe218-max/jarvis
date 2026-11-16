"""Notlar, zamanlayicilar, hatirlaticilar ve yerel takvim.

Required Notice: Copyright Alp Ünlü (https://github.com/alpunlu12-commits/jarvis)
Required Notice: İlk mimari FatihMakes'in projesine dayanır, izniyle (https://github.com/FatihMakes)

Bu dosya JARVIS V3'un actions/timers_notes.py, reminders.py ve calendar.py dosyalarindaki fikirleri
bu surume uyarlar (PolyForm Noncommercial 1.0.0). Veriler yalnizca bu bilgisayarda, %APPDATA%\\JARVIS Temiz\\
altindaki notlar.json dosyasinda tutulur.

Zamanlayicilar ve hatirlaticilar vakti gelince bir `notifier` fonksiyonunu cagirir; Core bunu sesli
konusma olarak JARVIS'e ilettirir.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger("jarvis.notlar")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
DATA_FILE = APP_DIR / "notlar.json"
_lock = threading.RLock()
_notifier = None          # fn(metin: str) -> None; Core kurar
_thread_started = False


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


def _load() -> dict:
    try:
        d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {}
    d.setdefault("notes", [])
    d.setdefault("reminders", [])   # {id, text, due(epoch)}
    d.setdefault("timers", [])      # {id, label, due(epoch)}
    d.setdefault("events", [])      # {id, title, start(epoch)}
    return d


def _save(d: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA_FILE)


def _ensure_thread() -> None:
    """Vakti gelen zamanlayici/hatirlaticilari kontrol eden arka plan dongusu."""
    global _thread_started
    if _thread_started:
        return
    _thread_started = True
    threading.Thread(target=_loop, daemon=True).start()


def _loop() -> None:
    while True:
        try:
            now = time.time()
            with _lock:
                d = _load()
                due_items = [x for x in d["timers"] + d["reminders"] if x.get("due", 0) <= now]
                if due_items:
                    d["timers"] = [x for x in d["timers"] if x not in due_items]
                    d["reminders"] = [x for x in d["reminders"] if x not in due_items]
                    _save(d)
            for x in due_items:
                msg = (f"Zamanlayıcı bitti: {x.get('label') or 'süre doldu'}." if "label" in x
                       else f"Hatırlatıcı: {x.get('text')}.")
                log.info("bildirim: %s", msg)
                if _notifier:
                    _notifier(msg)
        except Exception:  # noqa: BLE001
            log.exception("zamanlayici dongusu")
        time.sleep(5)


# ---------------------------------------------------------------- notlar

def add_note(text: str = "", **_) -> str:
    text = (text or "").strip()
    if not text:
        return "Not metni boş. İşlem yapılmadı."
    with _lock:
        d = _load()
        d["notes"].append({"id": uuid.uuid4().hex[:8], "text": text,
                           "created": dt.datetime.now().isoformat(timespec="minutes")})
        _save(d)
    return "Notu kaydettim."


def list_notes(**_) -> str:
    d = _load()
    if not d["notes"]:
        return "Kayıtlı notun yok."
    items = [f"{i + 1}. {n['text']}" for i, n in enumerate(d["notes"][-10:])]
    return "Son notların: " + " ".join(items)


def delete_note(index: int = 0, confirmed: bool = False, **_) -> str:
    """Silme: onay gerektirir. Onaysiz cagrilirsa once onay ister (onay.py)."""
    from onay import request
    d = _load()
    try:
        i = int(index) - 1
        note = d["notes"][i]
    except (ValueError, IndexError, TypeError):
        return "Böyle bir not yok. İşlem yapılmadı."
    if not confirmed:
        return request("delete_note", {"index": index},
                       f"'{note['text'][:40]}' notunu silmek istiyor musun?")
    with _lock:
        d = _load()
        d["notes"].pop(i)
        _save(d)
    return "Notu sildim."


# ---------------------------------------------------------------- zamanlayici / hatirlatici

def set_timer(minutes: float = 0, seconds: float = 0, label: str = "", **_) -> str:
    try:
        total = float(minutes or 0) * 60 + float(seconds or 0)
    except (TypeError, ValueError):
        return "Süreyi anlayamadım."
    if total <= 0:
        return "Geçerli bir süre söylemedin."
    with _lock:
        d = _load()
        d["timers"].append({"id": uuid.uuid4().hex[:8], "label": label or "", "due": time.time() + total})
        _save(d)
    _ensure_thread()
    mins = int(total // 60)
    secs = int(total % 60)
    return f"Zamanlayıcı kuruldu: {mins} dakika {secs} saniye."


def list_timers(**_) -> str:
    d = _load()
    if not d["timers"]:
        return "Aktif zamanlayıcın yok."
    now = time.time()
    return "Aktif zamanlayıcılar: " + "; ".join(
        f"{int(max(0, t['due'] - now) // 60)} dakika kaldı" for t in d["timers"])


def set_reminder(text: str = "", at: str = "", **_) -> str:
    """at: 'HH:MM' (bugun, gectiyse yarin)."""
    text = (text or "").strip()
    try:
        hh, mm = (int(x) for x in at.strip().split(":"))
    except (ValueError, AttributeError):
        return "Saati anlayamadım; 'SS:DD' biçiminde söyle."
    now = dt.datetime.now()
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if due <= now:
        due += dt.timedelta(days=1)
    with _lock:
        d = _load()
        d["reminders"].append({"id": uuid.uuid4().hex[:8], "text": text, "due": due.timestamp()})
        _save(d)
    _ensure_thread()
    return f"Hatırlatıcı kuruldu: {due.strftime('%d.%m %H:%M')} için."


def list_reminders(**_) -> str:
    d = _load()
    if not d["reminders"]:
        return "Kayıtlı hatırlatıcın yok."
    return "Hatırlatıcıların: " + "; ".join(
        f"{dt.datetime.fromtimestamp(r['due']).strftime('%d.%m %H:%M')} {r['text']}" for r in d["reminders"])


# ---------------------------------------------------------------- takvim (yerel)

def add_event(title: str = "", start: str = "", **_) -> str:
    """start: 'GG.AA SS:DD' ya da 'SS:DD' (bugun)."""
    title = (title or "").strip()
    try:
        s = start.strip()
        if " " in s and "." in s:
            when = dt.datetime.strptime(s, "%d.%m %H:%M").replace(year=dt.datetime.now().year)
        else:
            hh, mm = (int(x) for x in s.split(":"))
            when = dt.datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
    except (ValueError, AttributeError):
        return "Tarihi anlayamadım; 'GG.AA SS:DD' ya da 'SS:DD' biçiminde söyle."
    with _lock:
        d = _load()
        d["events"].append({"id": uuid.uuid4().hex[:8], "title": title, "start": when.timestamp()})
        _save(d)
    return f"Takvime ekledim: {when.strftime('%d.%m %H:%M')} {title}."


def list_events(**_) -> str:
    d = _load()
    now = time.time()
    upcoming = sorted((e for e in d["events"] if e["start"] >= now - 3600), key=lambda e: e["start"])[:8]
    if not upcoming:
        return "Yaklaşan etkinliğin yok."
    return "Yaklaşan etkinliklerin: " + "; ".join(
        f"{dt.datetime.fromtimestamp(e['start']).strftime('%d.%m %H:%M')} {e['title']}" for e in upcoming)


DECLARATIONS = [
    {"name": "add_note", "description": "Kısa bir not kaydeder. 'şunu not al' gibi isteklerde kullan.",
     "parameters": {"type": "OBJECT", "properties": {"text": {"type": "STRING", "description": "Not metni"}},
                    "required": ["text"]}},
    {"name": "list_notes", "description": "Son notları sesli okur.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "delete_note", "description": ("Bir notu siler. Önce kullanıcıdan onay istenir; kullanıcı onaylarsa "
                                            "confirm_action aracı çağrılır."),
     "parameters": {"type": "OBJECT", "properties": {"index": {"type": "INTEGER", "description": "Not sırası (1'den)"}},
                    "required": ["index"]}},
    {"name": "set_timer", "description": "Zamanlayıcı kurar. 'on dakika sonra haber ver' gibi isteklerde kullan.",
     "parameters": {"type": "OBJECT", "properties": {
         "minutes": {"type": "NUMBER"}, "seconds": {"type": "NUMBER"},
         "label": {"type": "STRING", "description": "Ne için (istege bagli)"}}}},
    {"name": "list_timers", "description": "Aktif zamanlayıcıları sesli söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "set_reminder", "description": "Belirli bir saatte hatırlatır. 'saat 15:30'da beni uyar' gibi isteklerde kullan.",
     "parameters": {"type": "OBJECT", "properties": {
         "text": {"type": "STRING", "description": "Hatırlatılacak şey"},
         "at": {"type": "STRING", "description": "Saat, SS:DD biçiminde"}},
         "required": ["text", "at"]}},
    {"name": "list_reminders", "description": "Hatırlatıcıları sesli söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "add_event", "description": "Takvime etkinlik ekler (yalnızca bu bilgisayarda).",
     "parameters": {"type": "OBJECT", "properties": {
         "title": {"type": "STRING"}, "start": {"type": "STRING", "description": "GG.AA SS:DD ya da SS:DD"}},
         "required": ["title", "start"]}},
    {"name": "list_events", "description": "Yaklaşan takvim etkinliklerini sesli söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]

HANDLERS = {
    "add_note": add_note, "list_notes": list_notes, "delete_note": delete_note,
    "set_timer": set_timer, "list_timers": list_timers,
    "set_reminder": set_reminder, "list_reminders": list_reminders,
    "add_event": add_event, "list_events": list_events,
}
