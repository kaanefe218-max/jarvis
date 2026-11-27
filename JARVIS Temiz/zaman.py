"""Yerel tarih ve saat araci (get_time). Ag yok, aninda.

Neden (2026-11-27 gercek Gemini denemesi): saat sorulunca model kendi tahminiyle "UTC'ye gore 15:24" dedi (yerel 18:24).
Canli modelin saati bilmesinin guvenilir yolu bilgisayarin saatini aractan almasi.
"""
from __future__ import annotations

import time

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def get_time(now: float | None = None, **_) -> str:
    t = time.localtime(now)
    off = -(time.altzone if t.tm_isdst > 0 else time.timezone)
    sign = "+" if off >= 0 else "-"
    h, m = divmod(abs(off) // 60, 60)
    utc = f"UTC{sign}{h}" + (f":{m:02d}" if m else "")
    yer = "Türkiye saati, " if off == 3 * 3600 else ""
    return (f"Yerel tarih ve saat: {t.tm_mday} {AYLAR[t.tm_mon - 1]} {t.tm_year} {GUNLER[t.tm_wday]}, saat "
            f"{t.tm_hour:02d}:{t.tm_min:02d} ({yer}{utc}). Kullanıcıya yalnız yerel saati söyle, UTC çevirme.")


DECLARATIONS = [{
    "name": "get_time",
    "description": "Bilgisayarin YEREL tarih ve saati. 'Saat kac', 'bugun ayin kaci', 'hangi gun' sorulunca tahmin etme, BUNU cagir.",
    "parameters": {"type": "OBJECT", "properties": {}},
}]
HANDLERS = {"get_time": get_time}
