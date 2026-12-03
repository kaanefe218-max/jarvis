"""Genesis Ayarlar sayfasının arka ucu: yalnız beyaz listedeki ayarlar okunur/yazılır (ayarlar.json, router.setting_set =
atomik yazım, BOM'suz). API anahtarlarının DEĞERİ asla sayfaya gitmez: yalnız durum + projenin kendi maskesi (son 4 karakter).
"""
from __future__ import annotations

import logging

log = logging.getLogger("jarvis.genesis.ayarlar")

VOICES = ["Charon", "Puck", "Kore", "Aoede", "Fenrir", "Orus", "Leda", "Zephyr"]
MODELS = [("", "Otomatik (gemini-3.8-live)"), ("gemini-3.8-live", "gemini-3.8-live"),
          ("gemini-2.5-flash-native-audio-latest", "gemini-2.5 native audio")]

# anahtar: (tür, seçenekler/sınır, varsayılan, yeniden başlatma gerekir mi, etiket, grup)
SPEC = {
    "voice": ("secim", VOICES, "Charon", True, "Ses", "Ses ve konuşma"),
    "model": ("secim", [m for m, _ in MODELS], "", True, "Model", "Ses ve konuşma"),
    "local_barge": ("bool", None, False, True, "Araya girme (söz kesme)", "Ses ve konuşma"),
    "genesis_wake": ("bool", None, True, False, "Uykuda “JARVIS” ile uyan", "Ses ve konuşma"),
    "fx_quality": ("secim", ["yuksek", "orta", "dusuk"], "yuksek", False, "Animasyon kalitesi", "Görünüm"),
    "ui_sound": ("bool", None, True, False, "Arayüz sesleri", "Görünüm"),
    "genesis_volume": ("sayi", (0, 100), 40, False, "Açılış sesi düzeyi", "Görünüm"),
    "genesis_mini_auto": ("bool", None, True, False, "Simge durumunda mini çekirdek", "Görünüm"),
    "genesis_mini_topmost": ("bool", None, True, False, "Mini çekirdek hep üstte", "Görünüm"),
    "screen_access": ("bool", None, True, False, "Ekran erişimi", "Gizlilik"),
    "pc_control": ("bool", None, True, True, "Bilgisayar kontrolü", "Gizlilik"),
}
LABELS = {"yuksek": "Yüksek", "orta": "Orta", "dusuk": "Düşük", **dict(MODELS)}


def snapshot(settings: dict) -> dict:
    items = []
    for k, (typ, opts, default, restart, label, group) in SPEC.items():
        val = settings.get(k, default)
        it = {"anahtar": k, "tur": typ, "deger": val, "etiket": label, "grup": group, "yeniden": restart}
        if typ == "secim":
            it["secenekler"] = [{"deger": o, "ad": LABELS.get(o, o)} for o in opts]
        elif typ == "sayi":
            it["min"], it["max"] = opts
        items.append(it)
    return {"ayarlar": items, "api": api_status()}


def validate(key: str, value):
    """Geçerli değer ya da ValueError. Beyaz liste dışı anahtar reddedilir."""
    if key not in SPEC:
        raise ValueError("bilinmeyen ayar")
    typ, opts, _d, _r, _l, _g = SPEC[key]
    if typ == "bool":
        if isinstance(value, bool):
            return value
        if str(value).lower() in ("true", "1", "acik"):
            return True
        if str(value).lower() in ("false", "0", "kapali"):
            return False
        raise ValueError("geçersiz değer")
    if typ == "secim":
        if value in opts:
            return value
        raise ValueError("geçersiz seçenek")
    try:
        v = int(float(value))
    except (TypeError, ValueError):
        raise ValueError("sayı değil") from None
    lo, hi = opts
    return max(lo, min(hi, v))


def apply(app, key: str, value) -> tuple[bool, str]:
    """Ayarı doğrular, dosyaya ve çalışan ayarlara yazar. (yeniden başlatma gerekir mi, mesaj)."""
    v = validate(key, value)
    import router
    router.setting_set(key, v)
    try:
        app.settings[key] = v
    except Exception:  # noqa: BLE001
        pass
    restart = SPEC[key][3]
    log.info("genesis ayar degisti: %s", key)          # değer yazılmaz (gizlilik)
    return restart, ("Kaydedildi. Yeniden açılışta geçerli." if restart else "Kaydedildi.")


def api_status() -> list[dict]:
    """Servis başına: ad, kayıtlı mı, maskeli özet (son 4), doğrulama durumu. Anahtar değeri dönmez."""
    out = []
    try:
        import anahtarlar as A
    except Exception:  # noqa: BLE001
        return out
    for c in A.services():
        sid = c["id"]
        try:
            src = A.source(sid)
            masked = A.mask(A.get(sid)) if src != "yok" else ""
            st = A.status(sid) or {}
        except Exception:  # noqa: BLE001
            src, masked, st = "yok", "", {}
        out.append({"id": sid, "ad": c["name"], "grup": c["group"], "kayitli": src != "yok", "maske": masked,
                    "durum": A.STATE_TEXT.get(st.get("state"), "Doğrulanmadı" if src != "yok" else ""),
                    "zorunlu": bool(c.get("required"))})
    return out
