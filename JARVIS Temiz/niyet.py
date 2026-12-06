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


# Uzun/ağır üretim başlatan araçlar (dakikalar sürer, kota harcar). Canlı ölçüm (2026-12-06, tests/canli_vad_olcum.py):
# "YouTube kanalım için" + 0,9 sn düşünme duraklaması → model cümlenin devamını beklemeden kanal_uret başlattı (#35/#36).
URETIM = {"make_reels", "kanal_uret", "dizi_olustur", "dizi_bolum", "studio_make", "studio_restore", "make_shorts", "make_shorts_auto"}
_URET_RX = re.compile(r"\b(uret|yap|hazirla|olustur|cek|kurgula|baslat|basla|render|montaj|cikar|devam)\w*")
_EVET_RX = re.compile(r"\b(evet|olur|tamam|tamamdir|aynen|tabii|tabi|hadi|onayliyorum|kabul|sec|sen sec|fark etmez|farketmez|istiyorum|isterim)\b")
_FIKIR_RX = re.compile(r"\b(fikir|fikri|fikirleri|oneri|oner|ne cekeyim|ne yapayim|ne dersin|sence)\w*")
# yarım kalmış cümle: düşünme duraklamasında sunucu VAD'ı cümleyi bölünce son söz bu kelimelerle biter
_YARIM = {"icin", "bir", "sey", "ve", "ama", "yani", "hmm", "ile", "gibi", "ya", "veya", "da", "de", "ki", "su", "bu", "o", "mesela", "hani"}


def _uretim_gate(tool: str, text: str) -> str | None:
    t = norm(text)
    if not t:
        return None                                  # döküm yok/gecikti: emin olunamıyor → engelleme
    toks = t.split()
    if toks[-1] in _YARIM:
        return ("ARAÇ ÇALIŞTIRILMADI: kullanıcının cümlesi yarım ('" + text.strip()[-60:] + "'). Cümlenin devamını bekle; "
                "araç çağırma, en fazla 'dinliyorum' de.")
    if _EVET_RX.search(t) or _URET_RX.search(t):
        if _FIKIR_RX.search(t) and not re.search(r"\b(uret|hazirla|olustur|kurgula|render)\w*", t):
            return ("ARAÇ ÇALIŞTIRILMADI: kullanıcı fikir/öneri istiyor, üretim değil ('" + text.strip()[:60] + "'). "
                    "Fikirleri sohbetle say; üretmemi ister misin diye en sonda kısaca sor.")
        return None
    return ("ARAÇ ÇALIŞTIRILMADI: kullanıcı açıkça üretim istemedi ('" + text.strip()[:60] + "'). Bu uzun bir üretim işi; "
            "ne istediğini netleştir ya da 'hazırlayayım mı?' diye kısaca sor, onay gelince çağır.")


def gate(tool: str, args: dict) -> str | None:
    """None: calistir. Metin: arac CALISTIRILMADI, modele donecek aciklama."""
    text = last_user_text()
    kind = classify(text)
    log.info("niyet: %s -> arac %s", kind, tool)
    if kind == "selam" and tool not in GREET_OK:
        return ("ARAÇ ÇALIŞTIRILMADI: kullanıcının son sözü yalnız selam/hal hatır ('" + text.strip()[:60] + "'). "
                "Bir iş istenmedi; sıcak ve kısa sohbet et, araç çağırma.")
    if tool in URETIM:
        why = _uretim_gate(tool, text)
        if why:
            log.info("uretim kapisi: %s calistirilmadi (%s)", tool, why[:60])
            return why
    return None
