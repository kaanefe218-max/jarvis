"""Niyet ayrimi: kullanicinin SON sozu ne istiyor? (yerel, LLM'siz, milisaniye; konusmayi yavaslatmaz)

Kararlari Gemini verir (araci o secer); bu modul yalniz iki sey yapar:
1) Her Live arac cagrisinda niyeti gunluge yazar (teshis: "selamda neden arac calisti?").
2) Kullanicinin son sozu yalniz selam / hal hatir / ses denemesiyse is baslatan araclari ENGELLER (2026-11-27 canli test:
   selamlasmada studio_yt / camera_on calismisti). Emin olunamayan her durumda (bos/eksik transkript) ENGELLEMEZ.
Niyet turleri: selam, sohbet, bilgi, devam, pc, arastirma, dosya, cok_adimli, arka_plan, onayli, belirsiz.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("jarvis.niyet")

_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().translate(_TR)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


GREET = set("merhaba merhabalar selam selamlar selamun aleykum naber nbr napiyorsun napiyon nasilsin nasilsiniz iyi misin "
            "gunaydin iyi aksamlar geceler gunler hayirli sabahlar hos geldin bulduk hey alo jarvis kanka dostum abi reis "
            "test deneme ediyorum yapiyorum bir iki uc ses sesimi duyuyor musun beni sen ben de iyiyim tesekkurler sagol "
            "harika guzel super".split())
# Selamda bile calisabilecek (zararsiz, is baslatmayan) araclar
GREET_OK = {"get_time", "gelistirme_raporu", "otonom_kontrol", "memory_save", "memory_search", "remember", "forget", "job_history", "confirm_action", "sys_info", "get_weather",
            "neural_durum", "reels_status", "studio_status", "shorts_status", "dizi_durum", "list_reminders", "list_timers"}

_RULES = [
    ("onayli", r"\b(sil|yayinla|paylas|yukle|gonder|satin al|ode|odeme|transfer)\w*"),
    ("devam", r"\b(devam|kaldigin|nerede kald|yarim kal|sonra ne|bitti mi|ne durumda|son durum)\w*"),
    ("dosya", r"\b(dosya|klasor|rapor\w* (ac|oku|ozet)|masaustu|belgeler|indirilenler|kaydet)\w*"),
    ("arastirma", r"\b(arastir|rapor hazirla|kaynak|internette|rakip)\w*"),
    ("cok_adimli", r"\b(once|sonra|ardindan|adim adim|ilk olarak|en son)\b.*\b(sonra|ardindan|ve)\b"),
    ("arka_plan", r"\b(arka planda|bitince haber|hazir olunca)\b"),
    ("pc", r"\b(ac|kapat|sesi|ses seviye|pencere|ekran|tikla|yaz|program|uygulama)\b"),
    ("bilgi", r"\b(nedir|kimdir|ne zaman|kac|nasil|neden|hangi|ne kadar|hava|kur|fiyat)\b"),
    ("sohbet", r"\b(ne yapsak|canim sikildi|ne dersin|fikrin|napalim|anlat|sohbet)\b"),
]


def classify(text: str) -> str:
    t = norm(text)
    if not t:
        return "belirsiz"
    toks = t.split()
    if len(toks) <= 8 and all(x in GREET for x in toks):
        return "selam"
    for name, rx in _RULES:
        if re.search(rx, t):
            return name
    return "belirsiz"


_typed = {"t": 0.0, "text": ""}


def note_typed(text: str) -> None:
    """Yazili mesaj (sohbet kutusu / yerel API). Yalniz niyet ayrimi icin: onay kaydina (duyulan soz) GIRMEZ."""
    import time
    _typed["t"], _typed["text"] = time.monotonic(), str(text or "")


def last_user_text(seconds: float = 12.0) -> str:
    import time
    if _typed["text"] and time.monotonic() - _typed["t"] <= seconds:
        return _typed["text"]                  # son soz yaziliysa (sesli konusma onu izlemedi) onu esas al
    try:
        import onay
        return onay.recent(wait=0, seconds=seconds)
    except Exception:  # noqa: BLE001
        return ""


def gate(tool: str, args: dict) -> str | None:
    """None: calistir. Metin: arac CALISTIRILMADI, modele donecek aciklama."""
    text = last_user_text()
    kind = classify(text)
    log.info("niyet: %s -> arac %s", kind, tool)
    if kind == "selam" and tool not in GREET_OK:
        return ("ARAÇ ÇALIŞTIRILMADI: kullanıcının son sözü yalnız selam/hal hatır ('" + text.strip()[:60] + "'). "
                "Bir iş istenmedi; sıcak ve kısa sohbet et, araç çağırma.")
    return None
