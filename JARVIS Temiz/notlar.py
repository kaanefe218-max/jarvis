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
from typing import Optional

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
    import saglamlik
    d = saglamlik.oku_json(DATA_FILE, {})            # bozuksa karantina + yedekten geri yukle
    if not isinstance(d, dict):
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


_DAY_WORDS = (("obur gun", 2), ("öbür gün", 2), ("ertesi gun", 2), ("yarindan sonra", 2), ("yarından sonra", 2),
              ("yarin", 1), ("yarın", 1), ("bugun", 0), ("bugün", 0))


def _parse_when(at: str) -> dt.datetime:
    """'SS:DD' (bugun, gectiyse yarin), 'yarin SS:DD' / 'bugun SS:DD' / 'obur gun SS:DD' ya da 'GG.AA[.YYYY] SS:DD'
    (bu yil; gectiyse gelecek yil). Hatada ValueError.
    Neden (2026-11-28 canli test): 'yarin dortte hatirlat' -> model yalniz '16:00' gonderebiliyordu, hatirlatici BUGUN kuruluyordu."""
    s = " ".join((at or "").strip().lower().replace("saat", " ").split())
    now = dt.datetime.now()
    for word, days in _DAY_WORDS:
        if s.startswith(word):
            hh, mm = (int(x) for x in s[len(word):].strip().replace(".", ":").split(":"))
            return (now + dt.timedelta(days=days)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if " " in s and "." in s:
        d, t = s.split(" ", 1)
        if d.count(".") == 2:
            return dt.datetime.strptime(f"{d} {t}", "%d.%m.%Y %H:%M")
        when = dt.datetime.strptime(f"{d} {t} {now.year}", "%d.%m %H:%M %Y")
        if when <= now:
            when = when.replace(year=now.year + 1)
        return when
    hh, mm = (int(x) for x in s.split(":"))
    when = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return when + dt.timedelta(days=1) if when <= now else when


def _day_label(when: dt.datetime) -> str:
    diff = (when.date() - dt.date.today()).days
    return {0: "bugün ", 1: "yarın ", 2: "öbür gün "}.get(diff, "")


def set_reminder(text: str = "", at: str = "", **_) -> str:
    """at: 'SS:DD' (bugun, gectiyse yarin) ya da 'GG.AA SS:DD'."""
    text = (text or "").strip()
    try:
        due = _parse_when(at)
    except (ValueError, AttributeError):
        return "Saati anlayamadım; 'SS:DD' ya da 'GG.AA SS:DD' biçiminde söyle."
    with _lock:
        d = _load()
        d["reminders"].append({"id": uuid.uuid4().hex[:8], "text": text, "due": due.timestamp()})
        _save(d)
    _ensure_thread()
    return f"Hatırlatıcı kuruldu: {_day_label(due)}{due.strftime('%d.%m %H:%M')} için (kullanıcıya bu günü söyle)."


def list_all() -> dict:
    """Panel icin: not, hatirlatici, zamanlayici ve etkinliklerin hepsi (kimlikleriyle)."""
    d = _load()
    return {"notes": list(d["notes"]), "reminders": sorted(d["reminders"], key=lambda x: x.get("due", 0)),
            "timers": sorted(d["timers"], key=lambda x: x.get("due", 0)),
            "events": sorted(d["events"], key=lambda x: x.get("start", 0))}


def delete_item(kind: str, item_id: str) -> str:
    """kind: reminder | timer | event | note. Panelde onaydan sonra cagrilir."""
    key = {"reminder": "reminders", "timer": "timers", "event": "events", "note": "notes"}.get(kind)
    if key is None:
        return "Bilinmeyen kayıt türü."
    with _lock:
        d = _load()
        n = len(d[key])
        d[key] = [x for x in d[key] if x.get("id") != item_id]
        if len(d[key]) == n:
            return "Kayıt bulunamadı."
        _save(d)
    return "Sildim."


def update_reminder(item_id: str, text: Optional[str] = None, at: Optional[str] = None) -> str:
    with _lock:
        d = _load()
        for r in d["reminders"]:
            if r.get("id") == item_id:
                if at:
                    try:
                        r["due"] = _parse_when(at).timestamp()
                    except (ValueError, AttributeError):
                        return "Saati anlayamadım."
                if text is not None and text.strip():
                    r["text"] = text.strip()
                _save(d)
                return "Hatırlatıcıyı güncelledim."
    return "Hatırlatıcı bulunamadı."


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
            when = dt.datetime.strptime(f"{s} {dt.datetime.now().year}", "%d.%m %H:%M %Y")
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
         "at": {"type": "STRING", "description": "'SS:DD' (bugun). Baska gun: 'yarin SS:DD' ya da 'GG.AA SS:DD'; kullanici 'yarin' dediyse MUTLAKA 'yarin SS:DD'"}},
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
