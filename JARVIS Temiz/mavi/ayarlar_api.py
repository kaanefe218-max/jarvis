"""Ayarlar sayfasının arka ucu: beyaz listeli ayarlar, maskeli API anahtarları, modül yönetimi.

* Yalnız `SCHEMA`da tanımlı anahtarlar okunur/yazılır; tür ve aralık doğrulanır (rastgele ayar yazılamaz).
* API anahtarı DEĞERİ hiçbir yanıtta, kayıtta ya da olayda yer almaz; yalnız maske ("••••••••abcd") ve durum döner.
  Anahtar yazma: `anahtarlar.set_key` (DPAPI). Gemini anahtarı mevcut "Değiştir" akışıyla (App.change_key) yönetilir.
* Dosya `ayarlar.json` (atomik yazım, `saglamlik.yaz_json`); diğer ayarlar korunur.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("jarvis.mavi.ayarlar")
_lock = threading.RLock()

KALITE = ("auto", "yuksek", "orta", "dusuk")
# anahtar: (tür, varsayılan, açıklama, seçenekler/aralık)
SCHEMA: dict = {
    "voice": ("secim", "Charon", "Ses seçimi", ("Charon", "Puck", "Kore", "Aoede", "Orus", "Fenrir", "Zephyr", "Leda")),
    "model": ("metin", "", "Model yapılandırması (boş = otomatik en iyi)", 80),
    "local_barge": ("bool", False, "Araya girme (kulaklıkla önerilir)", None),
    "mavi_wake": ("bool", False, "Sesle uyanma ('JARVIS' deyince)", None),
    "mavi_kalite": ("secim", "auto", "Animasyon kalitesi", KALITE),
    "ui_sound": ("bool", True, "Arayüz sesleri", None),
    "ui_sound_volume": ("int", 40, "Arayüz ses seviyesi", (0, 100)),
    "mavi_odak": ("bool", False, "Odak modu (yan göstergeler gizli)", None),
    "screen_access": ("bool", True, "Ekran erişimi izni", None),
    "pc_control": ("bool", True, "Bilgisayar kontrolü izni", None),
    "mavi_tam_ekran": ("bool", True, "Tam ekran", None),
    "mavi_mini_ustte": ("bool", False, "Mini çekirdek: üstte kal", None),
    "mavi_mini_konum": ("secim", "sag_alt", "Mini çekirdek konumu", ("sag_alt", "sol_alt", "sag_ust", "sol_ust")),
    "ui_theme": ("secim", "mavi", "Arayüz teması", ("mavi", "sade", "atlas", "klasik")),
}


def settings_file() -> Path:
    from neural import yol
    return yol.settings_file()


def _read() -> dict:
    import saglamlik
    d = saglamlik.oku_json(settings_file(), {})
    return d if isinstance(d, dict) else {}


def _coerce(key: str, value: Any):
    """(ok, değer|hata). Tür ve aralık doğrulaması."""
    spec = SCHEMA.get(key)
    if spec is None:
        return False, "bilinmeyen ayar"
    tur, _d, _a, ext = spec
    if tur == "bool":
        if isinstance(value, bool):
            return True, value
        if isinstance(value, str) and value.lower() in ("true", "false", "açık", "kapalı"):
            return True, value.lower() in ("true", "açık")
        return False, "açık/kapalı olmalı"
    if tur == "int":
        try:
            v = int(value)
        except (TypeError, ValueError):
            return False, "sayı olmalı"
        lo, hi = ext
        return (True, v) if lo <= v <= hi else (False, f"{lo}-{hi} arası olmalı")
    if tur == "secim":
        return (True, value) if value in ext else (False, "geçersiz seçenek")
    if tur == "metin":
        v = str(value or "").strip()
        return (True, v) if len(v) <= ext else (False, "çok uzun")
    return False, "desteklenmeyen tür"


def get_all() -> dict:
    cur = _read()
    return {k: cur.get(k, spec[1]) for k, spec in SCHEMA.items()}


def describe() -> list:
    cur = get_all()
    out = []
    for k, (tur, d, aciklama, ext) in SCHEMA.items():
        row = {"anahtar": k, "tur": tur, "deger": cur[k], "varsayilan": d, "aciklama": aciklama}
        if tur == "secim":
            row["secenekler"] = list(ext)
        elif tur == "int":
            row["aralik"] = list(ext)
        out.append(row)
    return out


def set_value(key: str, value: Any) -> tuple:
    ok, v = _coerce(key, value)
    if not ok:
        return False, v
    import saglamlik
    with _lock:
        data = _read()
        data[key] = v
        saglamlik.yaz_json(settings_file(), data)
    return True, v


# ---------------------------------------------------------------------- API anahtarları (maskeli)
def keys() -> list:
    """Servis kataloğu + 'kayıtlı mı' + MASKE. Anahtar değeri asla dönmez."""
    import anahtarlar
    out = []
    for c in anahtarlar.CATALOG:
        sid = c["id"]
        try:
            kayitli = anahtarlar.has(sid)
            kaynak = anahtarlar.source(sid) if kayitli else "yok"
            mask = anahtarlar.mask(anahtarlar.get(sid)) if kayitli else ""
            durum = anahtarlar.status(sid) if kayitli else None
        except Exception:  # noqa: BLE001
            kayitli, kaynak, mask, durum = False, "yok", "", None
        out.append({"id": sid, "ad": c["name"], "zorunlu": bool(c["required"]), "kayitli": bool(kayitli), "kaynak": kaynak,
                    "maske": mask, "durum": (durum.get("state") if isinstance(durum, dict) else None), "grup": c["group"],
                    "kullanim": c["use"]})
    return out


def set_key(sid: str, value: str) -> tuple:
    """Anahtarı DPAPI deposuna yazar; yanıt yalnız maske. Değer kayda yazılmaz."""
    import anahtarlar
    try:
        anahtarlar.set_key(sid, value)
        return True, anahtarlar.mask(anahtarlar.get(sid))
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:120]


def delete_key(sid: str) -> tuple:
    import anahtarlar
    try:
        return True, "silindi" if anahtarlar.delete_key(sid) else "kayıt yoktu"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:120]


# ---------------------------------------------------------------------- modül yönetimi
MODULES = (
    ("bellek", "Kalıcı hafıza"), ("pc", "Bilgisayar kontrolü"), ("studio.voice", "Shorts Stüdyosu (sesli)"),
    ("viral", "Viral analiz"), ("haber", "Haber ve kur"), ("ozet", "Günlük özet"), ("yt_kanal", "YouTube kanalı"),
    ("yt_yayin", "Onaylı yayın"), ("yt_yonet", "Kanal yönetimi"), ("panel_arac", "Sesle panel/araştırma"),
)


def modules() -> list:
    cur = set(_read().get("disabled_modules") or [])
    out = []
    for mod, ad in MODULES:
        loaded = None
        try:
            import araclar
            attr = mod.replace(".", "_")
            if hasattr(araclar, attr):
                loaded = getattr(araclar, attr) is not None
        except Exception:  # noqa: BLE001
            pass
        out.append({"id": mod, "ad": ad, "acik": mod not in cur, "yuklu": loaded})
    return out


def set_module(mod: str, enabled: bool) -> tuple:
    if mod not in dict(MODULES):
        return False, "bilinmeyen modül"
    import saglamlik
    with _lock:
        data = _read()
        dis = [m for m in (data.get("disabled_modules") or []) if m != mod]
        if not enabled:
            dis.append(mod)
        data["disabled_modules"] = dis
        saglamlik.yaz_json(settings_file(), data)
    return True, "yeniden açılışta geçerli"


# ---------------------------------------------------------------------- bakım
def backup_now() -> str:
    try:
        import yedek
        yedek.backup()
        return "Yedek alındı."
    except Exception as exc:  # noqa: BLE001
        return f"Yedek alınamadı: {type(exc).__name__}"
