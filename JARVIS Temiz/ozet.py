"""Gunluk ozet ("sabah brifingi"): tarih/saat, hava, hatirlaticilar, etkinlikler, gorevler, kurlar, manset haberleri.

Yalnizca MEVCUT salt-okunur araclari toplar (ek Gemini cagrisi YOK, bu yuzden hizli ve ucretsiz); aga cikan parcalar paralel ve
zaman sinirli. Bir parca patlarsa digerleri yine gelir. Sonuc duz metin: canli model bunu kisaca sesli anlatir.
Planli otomasyonla ("her gun 08:00 gunluk ozet") ve otonom gorev motoruyla (ajan.SAFE_STEPS) kullanilabilir.
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import logging
from typing import Callable

log = logging.getLogger("jarvis.ozet")

DECLARATIONS = [
    {"name": "daily_brief",
     "description": ("Günlük özet: tarih, hava, hatırlatıcılar, etkinlikler, görevler, dolar/euro, manşetler. YALNIZ kullanıcı "
                     "açıkça 'günlük özet', 'sabah özeti', 'bugünün özetini ver' derse çağır; 'bugün ne yapsak', 'günaydın', "
                     "'napıyorsun' gibi sohbet cümlelerinde ASLA. Dönen bilgiyi kısa ve akıcı anlat."),
     "parameters": {"type": "OBJECT", "properties": {
         "location": {"type": "STRING", "description": "Hava için şehir (isteğe bağlı)"}}}},
]

DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MONTHS = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
EMPTY_HINTS = ("yok", "bulunmuyor", "boş", "kayıt yok", "henüz")


def _greeting(now: dt.datetime) -> str:
    h = now.hour
    return "Günaydın" if 5 <= h < 11 else "Tünaydın" if 11 <= h < 17 else "İyi akşamlar" if 17 <= h < 23 else "İyi geceler"


def _call(name: str, **kw) -> str:
    import araclar
    fn = araclar.HANDLERS.get(name)
    if fn is None:
        return ""
    return str(fn(**kw) or "").strip()


def _section(title: str, text: str, limit: int = 600) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    return f"## {title}\n{text[:limit]}"


def build(location: str = "", now: dt.datetime | None = None,
          caller: Callable[..., str] | None = None, timeout: float = 14.0) -> str:
    now = now or dt.datetime.now()
    call = caller or _call
    jobs = {
        "Hava": lambda: call("get_weather", location=location) if location else call("get_weather"),
        "Hatırlatıcılar": lambda: call("list_reminders"),
        "Takvim": lambda: call("list_events"),
        "Görevler": lambda: call("task_manage", action="list"),
        "Kurlar": lambda: call("get_rates"),
        "Manşetler": lambda: call("get_news", count=4),
    }
    results: dict[str, str] = {}
    ex = cf.ThreadPoolExecutor(max_workers=6, thread_name_prefix="ozet")
    try:
        futs = {ex.submit(fn): k for k, fn in jobs.items()}
        done, pending = cf.wait(futs, timeout=timeout)
        for f in done:
            try:
                results[futs[f]] = f.result()
            except Exception as exc:  # noqa: BLE001
                log.warning("ozet parcasi basarisiz (%s): %s", futs[f], exc)
        for f in pending:
            log.warning("ozet parcasi zaman asimi: %s", futs[f])
            f.cancel()
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    head = f"{_greeting(now)}! Bugün {now.day} {MONTHS[now.month]} {DAYS[now.weekday()]}, saat {now:%H:%M}."
    parts = [head]
    for k in jobs:
        txt = results.get(k, "")
        if not txt or "ulaşamadım" in txt or "alınamadı" in txt:
            continue                                            # ulasilamayan parcayi atla: sesli "hata" okutma
        parts.append(_section(k, txt))
    if len(parts) == 1:
        parts.append("Bilgileri şu anda toplayamadım; internet ya da servislerde sorun olabilir.")
    return "\n".join(p for p in parts if p)


def daily_brief(location: str = "", **_) -> str:
    return build(location)


HANDLERS = {"daily_brief": daily_brief}
