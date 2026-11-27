"""Kalıcı stüdyo hafızası: JARVIS'in ürettiği her videonun (Reels, Studio Shorts / günün videosu, animasyon dizisi)
ÖLÇÜLMÜŞ kalite sonucu ve bundan çıkan dersler. Bir sonraki üretim bu dersleri okur ("geçen sefer ne bozuldu").

* Dizinin karakter görünüşü/kişiliği/sesi, evreni, önceki bölümleri ve sürekliliği her dizinin kendi Series Bible'ında
  (`dizi/bible.py`, kilitli; karakter gerekçesiz değişmez). Bu dosya dizi-ötesi, TÜM üretimler arası deneyimi tutar.
* Gerçek izleyici verisi (izlenme, izleme yüzdesi, ayrılma anı) yalnız yayınlanmış bölümler için `dizi_ogren` /
  `yt_analitik` ile gelir; yoksa "veri yok" denir, tahmin uydurulmaz.
* Kayıtlar küçük JSON (son 300); dosya yolu `JARVIS_STUDYO_HAFIZA` ile değiştirilebilir (testler gerçek veriye yazmaz).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

KEEP = 300
_lock = threading.Lock()

# sorun metnindeki anahtar → ders (ölçüme bağlı, kısa)
_LESSONS = [
    ("Slayt gibi", "slayt", "Görüntü çoğu saniyede hareketsizdi: her sahnede kamera hareketi/kesim olmalı."),
    ("Monoton ses", "monoton", "Seslendirme düz perdeli çıktı: daha canlı ses (Puck/Fenrir, Kokoro) ya da duygu talimatı."),
    ("Robotik ses motoru", "robotik", "Robotik motor (SAPI) kullanıldı: Kokoro/Gemini TTS/Edge ya da kendi kayıt."),
    ("LUFS", "ses_seviyesi", "Ses seviyesi önerilen aralık dışında: kodlamada loudnorm (-14…-16 LUFS) uygulanmalı."),
    ("uzun sessizlik", "sessizlik", "Ortada uzun sessizlik kaldı: sahne arası nefes ≤0,5 sn, boşluk kırpılmalı."),
    ("Konuşma neredeyse yok", "konusma_yok", "Anlatım beklenirken konuşma yoktu: seslendirme adımı kontrol edilmeli."),
    ("Teknik:", "teknik", "Teknik sorun (çözünürlük/ses kanalı/süre): kodlayıcı ayarları denetlenmeli."),
    ("Tutarlılık:", "tutarlilik", "Karakter görünüş/ses kilidi bozuldu: Bible kilidi gerekçesiz değiştirilmemeli."),
]


def path() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
    return Path(os.environ.get("JARVIS_STUDYO_HAFIZA") or (base / "studyo_hafiza.json"))


def _load() -> list:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-KEEP:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _tags(issues: list) -> list[str]:
    out = []
    for key, tag, _ in _LESSONS:
        if any(key.lower() in str(s).lower() for s in issues):
            out.append(tag)
    return out


def record(tur: str, baslik: str, dosya: str, kalite: dict, proje: str = "", kaynak: str = "", ek: Optional[dict] = None) -> dict:
    """Bir üretimin kalite sonucunu hafızaya yazar. kalite = studyo_kalite.check_video çıktısı."""
    issues = list(kalite.get("sorunlar") or [])
    rec = {"id": "u-" + uuid.uuid4().hex[:8], "ts": time.time(), "zaman": time.strftime("%Y-%m-%d %H:%M"), "tur": tur,
           "baslik": str(baslik)[:140], "proje": str(proje)[:80], "dosya": str(dosya)[:400], "kaynak": str(kaynak)[:80],
           "gecti": bool(kalite.get("gecti")), "puan": kalite.get("puan"), "sorunlar": [str(s)[:160] for s in issues[:8]],
           "etiketler": _tags(issues), "kategoriler": kalite.get("kategoriler") or {},
           "olcumler": {k: v for k, v in (kalite.get("olcumler") or {}).items()
                        if k in ("sure_s", "durgun_oran", "kesim", "perde_std_yarimton", "lufs", "sesli_s", "tts_motor")}}
    if ek:
        rec["ek"] = {k: v for k, v in ek.items() if isinstance(v, (str, int, float, bool)) or v is None}
    with _lock:
        items = _load()
        items.append(rec)
        _save(items)
    return rec


def items(tur: Optional[str] = None, n: int = 30) -> list:
    lst = [x for x in _load() if tur is None or x.get("tur") == tur]
    return lst[-n:]


def lessons(tur: Optional[str] = None, n: int = 20) -> list[str]:
    """Son üretimlerde TEKRARLAYAN (≥2) ya da en son üretimde görülen sorunlardan dersler + en iyi sonuç."""
    lst = items(tur, n)
    if not lst:
        return []
    cnt = Counter(t for x in lst for t in x.get("etiketler") or [])
    last = set(lst[-1].get("etiketler") or [])
    out = []
    for _, tag, text in _LESSONS:
        if cnt.get(tag, 0) >= 2 or tag in last:
            out.append(f"{text} ({cnt.get(tag, 0)}/{len(lst)} üretimde görüldü)")
    good = [x for x in lst if x.get("gecti") and x.get("puan") is not None]
    if good:
        best = max(good, key=lambda x: x["puan"])
        o = best.get("olcumler") or {}
        out.append(f"En iyi ölçülen üretim: \"{best['baslik'][:60]}\" ({best['puan']}/10"
                   + (f", {o['kesim']} kesim" if o.get("kesim") is not None else "") + ").")
    return out


def brief(tur: Optional[str] = None, limit: int = 600) -> str:
    """Senaryo/üretim istemine eklenecek kısa blok (yoksa boş)."""
    ls = lessons(tur)
    if not ls:
        return ""
    text = "STÜDYO DENEYİMİ (önceki üretimlerin ölçülmüş sonuçları; aynı hatayı tekrarlama):\n" + "\n".join(f"- {x}" for x in ls)
    return text[:limit]


def stats() -> dict:
    lst = _load()
    by = Counter(x.get("tur") for x in lst)
    passed = sum(1 for x in lst if x.get("gecti"))
    return {"toplam": len(lst), "gecen": passed, "kalan": len(lst) - passed, "turler": dict(by),
            "son": lst[-1] if lst else None}
