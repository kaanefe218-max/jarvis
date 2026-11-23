"""Hava durumu araci (wttr.in).

Required Notice: Copyright Alp Ünlü (https://github.com/alpunlu12-commits/jarvis)
Required Notice: İlk mimari FatihMakes'in projesine dayanır, izniyle (https://github.com/FatihMakes)

Bu dosya, JARVIS V3'un actions/weather.py dosyasindaki fikri (wttr.in ile ozet) bu surume uyarlar.
Lisans: PolyForm Noncommercial 1.0.0 (V3 ile ayni).

Konum: once kullanicinin soyledigi yer, yoksa bilgisayarin konumu (konum.py), o da yoksa wttr.in'in IP tahmini.
"""
from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

log = logging.getLogger("jarvis.hava")

UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"

DECLARATIONS = [
    {
        "name": "get_weather",
        "description": ("Hava durumunu sesli ozetler. 'hava nasıl', 'yarın hava', 'Ankara'da hava' gibi isteklerde "
                        "kullan. Yer soylenmezse bulunulan konum kullanilir."),
        "parameters": {"type": "OBJECT", "properties": {
            "location": {"type": "STRING", "description": "Sehir ya da ilce adi (istege bagli)"}}},
    },
]


def _fetch(target: str) -> dict:
    url = "https://wttr.in/" + urllib.parse.quote(target) + "?format=j1" if target else "https://wttr.in/?format=j1"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def get_weather(location: str = "", **_) -> str:
    target = (location or "").strip()
    label = target
    if not target:
        try:
            import konum
            loc = konum.get_location()
            if loc:
                target = f"{loc[0]:.4f},{loc[1]:.4f}"
                label = loc[2] or "Bulunduğun konum"
        except Exception:  # noqa: BLE001
            log.exception("konum alinamadi (hava)")
    try:
        payload = _fetch(target)
    except Exception as exc:  # noqa: BLE001
        log.warning("hava durumu alinamadi: %s", exc)
        return "Hava durumu bilgisi şu anda alınamadı."

    cur = (payload.get("current_condition") or [{}])[0]
    temp = cur.get("temp_C")
    feels = cur.get("FeelsLikeC")
    desc = ((cur.get("weatherDesc") or [{}])[0]).get("value", "")
    humidity = cur.get("humidity")
    parts = []
    if temp:
        parts.append(f"{temp} derece")
    if desc:
        parts.append(desc.lower())
    if feels and feels != temp:
        parts.append(f"hissedilen {feels} derece")
    if humidity:
        parts.append(f"nem yüzde {humidity}")
    if not parts:
        return "Hava durumu bilgisi şu anda alınamadı."
    return f"{label or 'Bulunduğun konum'} için hava durumu: " + ", ".join(parts) + "."


def kind_of(code) -> str:
    """wttr.in hava kodu -> ekran simgesi turu: clear | partly | cloud | fog | rain | snow | storm."""
    try:
        c = int(code)
    except (TypeError, ValueError):
        return "cloud"
    if c == 113:
        return "clear"
    if c == 116:
        return "partly"
    if c in (119, 122):
        return "cloud"
    if c in (143, 248, 260):
        return "fog"
    if c in (200, 386, 389, 392, 395):
        return "storm"
    if c in (179, 182, 185, 227, 230, 323, 326, 329, 332, 335, 338, 350, 368, 371, 374, 377):
        return "snow"
    if c in (176, 263, 266, 281, 284, 293, 296, 299, 302, 305, 308, 311, 314, 317, 320, 353, 356, 359, 362, 365):
        return "rain"
    return "cloud"


def current(lat: float, lon: float):
    """Ana ekran icin kisa hava ozeti: (derece, tur) ya da None (alinamazsa). Salt okunur, ses uretmez."""
    try:
        cur = (_fetch(f"{lat:.4f},{lon:.4f}").get("current_condition") or [{}])[0]
        return int(round(float(cur["temp_C"]))), kind_of(cur.get("weatherCode"))
    except Exception as exc:  # noqa: BLE001
        log.warning("ana ekran hava bilgisi alinamadi: %s", exc)
        return None


HANDLERS = {"get_weather": get_weather}
