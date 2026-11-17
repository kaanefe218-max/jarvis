"""JARVIS hafizasi: Kaan hakkinda ogrendiklerini kalici olarak saklar ve her acilista hatirlar.

Dosya: %APPDATA%\\JARVIS Temiz\\hafiza.json (duz metin; istersen acip duzenleyebilir ya da silebilirsin).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
from pathlib import Path

FILE = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "hafiza.json"
MAX_ITEMS = 150
_lock = threading.Lock()

DECLARATIONS = [
    {"name": "remember",
     "description": ("Kaan hakkinda kalici bir bilgiyi hafizaya kaydeder ki sonraki konusmalarda da bil. "
                     "Kaan kendisi hakkinda kalici bir sey soylediginde (adi, yasadigi yer, tuttugu takim, "
                     "sevdigi/sevmedigi seyler, isi, hobileri, hedefleri, arkadaslarinin adlari, aranizdaki "
                     "espriler/lakaplar) ya da seninle nasil konusulmasini istedigini soylediginde KENDILIGINDEN "
                     "kullan. Gecici seyleri (su an acim gibi) kaydetme. Kaydettigini uzun uzun anlatma."),
     "parameters": {"type": "OBJECT", "properties": {
         "fact": {"type": "STRING", "description": "Kisa, tek cumlelik bilgi. Ornek: 'Fenerbahceli', 'Pizzayi cok sever', 'Ona kanka diye hitap et'"}},
         "required": ["fact"]}},
    {"name": "forget",
     "description": "Kaan bir seyi unutmani istediginde hafizadan siler.",
     "parameters": {"type": "OBJECT", "properties": {
         "about": {"type": "STRING", "description": "Unutulacak bilginin konusu ya da kelimeleri"}},
         "required": ["about"]}},
]


def _load() -> list[dict]:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def _save(items: list[dict]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)


def _key(s: str) -> str:
    s = s.replace("İ", "i").replace("I", "ı").lower()
    return re.sub(r"\W+", " ", s.translate(str.maketrans("çğıöşü", "cgiosu"))).strip()


def remember(fact: str = "", **_) -> str:
    fact = (fact or "").strip(" .")
    if len(fact) < 2:
        return "Kaydedilecek bilgi bos. Islem yapilmadi."
    with _lock:
        items = _load()
        if any(_key(i["text"]) == _key(fact) for i in items):
            return "Bu zaten hafizada vardi."
        items.append({"text": fact[:300], "at": dt.date.today().isoformat()})
        _save(items[-MAX_ITEMS:])
    try:    # yeni SQLite hafizasina da yansit (hata olursa eski davranis aynen surer)
        import bellek
        bellek.save(fact, "fact", 3, "remember")
    except Exception:  # noqa: BLE001
        pass
    return "Hafizaya kaydedildi."


def forget(about: str = "", **_) -> str:
    words = [w for w in _key(about or "").split() if len(w) > 2]
    if not words:
        return "Neyi unutacagim belli degil. Islem yapilmadi."
    with _lock:
        items = _load()
        keep = [i for i in items if not all(w[:5] in _key(i["text"]) for w in words)]
        removed = len(items) - len(keep)
        if removed:
            _save(keep)
    try:
        import bellek
        removed += bellek.forget_about(about)
    except Exception:  # noqa: BLE001
        pass
    return f"{removed} bilgi silindi." if removed else "Bununla ilgili kayitli bir bilgi bulamadim."


def prompt_text() -> str:
    items = _load()
    if not items:
        return ""
    return ("\n\nKaan hakkinda daha once ogrendiklerin (bunlari bilerek konus, gerektiginde kullan, "
            "durduk yere hepsini sayma):\n" + "\n".join("- " + i["text"] for i in items))


HANDLERS = {"remember": remember, "forget": forget}
