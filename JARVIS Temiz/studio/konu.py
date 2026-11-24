"""Shorts konu onerileri (ABD / Ingilizce izleyici varsayimi) ve konu -> YouTube arama ifadesi eslemesi. LLM'siz, yerel.

"JARVIS, Shorts hazirlayalim" -> `suggest()` uc konu verir (ilki otomotiv ASMR + once-sonra restorasyon).
Kullanici "far parlatma konusunda bes Shorts hazirla" derse `resolve()` Turkce/Ingilizce ifadeyi arama ifadesine cevirir.
"""
from __future__ import annotations

import re

TOPICS = [
    {"id": "auto", "title": "Otomotiv ASMR ve önce–sonra restorasyon",
     "why": "Tek karede 'önce' ile 'sonra' farkı görünür, işlem sesi (fırça, su, parlatma) izleyiciyi sona kadar tutar; ABD'de detailing ve restorasyon içerikleri güçlü bir niş.",
     "footage": "Aynı kadrajda sabit çekim: hasarlı yüzey, işlem yakın planı (el + alet + yüzey) ve temiz sonuç; ses temiz kaydedilmeli.",
     "subtopics": [("Far parlatma", "headlight restoration"), ("Kirli jant temizliği", "dirty wheel cleaning"),
                   ("Paslı parça yenileme", "rusty car part restoration")]},
    {"id": "tools", "title": "Paslı alet ve bıçak yenileme",
     "why": "Pas giderme ve bileme 'tatmin edici dönüşüm' kalıbının en çok izlenen biçimi; sonuç tek bakışta anlaşılır, anlatım gerekmez.",
     "footage": "Alet/bıçağın yakın planı: paslı hâl, fırça-zımpara-parlatma aşamaları ve parlayan son hâl; ışık yansıması hareket ederken çekilmeli.",
     "subtopics": [("Paslı anahtar temizliği", "rusty wrench restoration"), ("Bıçak bileme ve parlatma", "knife sharpening restoration"),
                   ("Eski keski/rende yenileme", "old hand plane restoration")]},
    {"id": "wash", "title": "Güç yıkama ve derin temizlik dönüşümleri",
     "why": "Kirli yüzeyde açılan temiz şerit anında merak uyandırır; kısa döngülerle izlenme süresi ve tekrar izleme yüksek olur.",
     "footage": "Geniş + orta plan: kirli teras/halı/araç yüzeyinde temizlik şeridinin ilerleyişi, sabit kamera, su sesi net.",
     "subtopics": [("Teras / zemin güç yıkama", "pressure washing satisfying"), ("Halı derin temizliği", "carpet deep cleaning satisfying"),
                   ("Kirli araç iç temizliği", "car interior deep cleaning")]},
]

# Turkce ifade -> Ingilizce arama ifadesi (ilk eslesen kazanir)
TR_EN = [
    ("far parlat", "headlight restoration"), ("far temiz", "headlight restoration"), ("jant", "dirty wheel cleaning"),
    ("paslı parça", "rusty car part restoration"), ("pas", "rust removal restoration"), ("anahtar", "rusty wrench restoration"),
    ("bıçak", "knife sharpening restoration"), ("keski", "old chisel restoration"), ("rende", "old hand plane restoration"),
    ("halı", "carpet deep cleaning satisfying"), ("güç yıkama", "pressure washing satisfying"), ("teras", "pressure washing satisfying"),
    ("detay", "car detailing asmr"), ("detailing", "car detailing asmr"), ("otomotiv", "car restoration asmr"),
    ("araç", "car restoration asmr"), ("araba", "car restoration asmr"), ("restorasyon", "restoration before and after asmr"),
    ("asmr", "satisfying restoration asmr"),
]
_COUNT_WORDS = {"bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4, "beş": 5, "bes": 5, "altı": 6, "alti": 6}


def suggest() -> list[dict]:
    return TOPICS


def suggest_text() -> str:
    """Sesli okunacak ozet (uc konu + her biri icin tek cumle neden + gereken goruntu)."""
    parts = []
    for i, t in enumerate(TOPICS, 1):
        subs = ", ".join(s for s, _ in t["subtopics"])
        parts.append(f"{i}. {t['title']} (örneğin {subs}). Neden: {t['why']} Gereken görüntü: {t['footage']}")
    return ("İlk varsayım İngilizce içerik ve ABD izleyicisi. Üç konu öneriyorum: " + " ".join(parts)
            + " Hangisini seçelim? Alt konuyu da söyleyebilirsin, örneğin 'far parlatma'.")


def missing_footage(topic: dict) -> str:
    """Konu icin gereken goruntu tarifi: onerilen konularda kendi tarifi, serbest konuda (ornegin 'GTA 6') konuya uygun genel tarif."""
    for tp in TOPICS:
        if tp["id"] == (topic or {}).get("topic_id"):
            return tp["footage"]
    return (f"'{(topic or {}).get('label') or 'konu'}' ile ilgili, hakkı sende olan görüntü: kendi çektiğin video ya da kendi ekran kaydın "
            "(oyun/ürün ise kendi oynayışın ve kendi anlatımın), ya da izin verilmiş (serbest lisanslı) klip.")


def resolve(text: str) -> dict:
    """Serbest metin / numara -> {'label': goruntu adi, 'query': Ingilizce arama ifadesi, 'topic_id'}."""
    t = (text or "").strip()
    low = t.lower()
    m = re.fullmatch(r"\s*([1-3])\s*", low)
    if m:
        tp = TOPICS[int(m[1]) - 1]
        return {"label": tp["title"], "query": tp["subtopics"][0][1], "topic_id": tp["id"]}
    for tp in TOPICS:
        for label, q in tp["subtopics"]:
            if label.lower() in low:
                return {"label": label, "query": q, "topic_id": tp["id"]}
    for tr, en in TR_EN:
        if tr in low:
            return {"label": t, "query": en, "topic_id": ""}
    for tp in TOPICS:
        if tp["title"].lower() in low:
            return {"label": tp["title"], "query": tp["subtopics"][0][1], "topic_id": tp["id"]}
    ascii_ok = re.sub(r"[^\x00-\x7f]", "", t).strip()
    return {"label": t, "query": (ascii_ok or "restoration before and after asmr"), "topic_id": ""}


def parse_count(text: str, default: int = 5) -> int:
    for w, n in _COUNT_WORDS.items():
        if re.search(rf"\b{w}\b", (text or "").lower()):
            return n
    m = re.search(r"\b(\d{1,2})\b", text or "")
    return max(1, min(5, int(m[1]))) if m else default


def english_phrase(query: str) -> str:
    """Basliklarda kullanilacak Ingilizce ifade: 'headlight restoration' -> 'Headlight Restoration'."""
    return " ".join(w.capitalize() for w in re.sub(r"\b(satisfying|asmr)\b", "", query).split()) or "Restoration"
