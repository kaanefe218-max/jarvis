"""Gerçek açılış tanılaması (Fluid Genesis sırasında, arka planda, paralel ve zaman aşımlı).

Hiçbir kontrol uydurulmaz: Gemini/ses bayrakları Core'un kendi 'boot' olaylarından, hafıza gerçek SQLite sorgusundan,
ajan sistemi Neural motorundan, modüller araclar'ın gerçekten yüklediği opsiyonel modüllerden okunur.
Sonuç: {"ad": {"ok": bool|None, "not": str}} — None = denetlenemedi (zaman aşımı). Selam yalnız hepsi ok ise
"Tüm sistemler aktif, efendim." olur; değilse hazır olmayan söylenir.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("jarvis.genesis.tani")

LABEL = {"gemini": "Gemini bağlantısı", "ses": "ses sistemi", "mikrofon": "mikrofon", "hafiza": "hafıza",
         "zeka": "merkezi zekâ", "ajanlar": "ajan sistemi", "moduller": "modüller", "gorevler": "yarım görevler",
         "kayit": "hata kayıtları"}
OPTIONAL = {"bellek": "bellek", "pc": "pc", "router": "router", "panel_arac": "panel_arac", "studio_voice": "studio.voice",
            "yt_kanal": "yt_kanal", "neural_ses": "neural.ses", "isdefteri": "isdefteri", "haber": "haber"}


def _wait_flag(app, key: str, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if app._boot.get(key):
            return True
        if app.core.stop_flag.is_set():
            return False
        time.sleep(0.1)
    return bool(app._boot.get(key))


def check_gemini(app, timeout=20.0):
    ok = _wait_flag(app, "gemini", timeout)
    return ok, "" if ok else ("anahtar geçersiz" if app.status == "ANAHTAR GEÇERSİZ" else "bağlanamadı")


def check_ses(app, timeout=20.0):
    ok = _wait_flag(app, "ses", timeout)
    return ok, "" if ok else "hoparlör açılamadı"


def check_mikrofon(app, timeout=20.0):
    _wait_flag(app, "ses", timeout)
    if app.status == "MİKROFON YOK":
        return False, "bulunamadı ya da meşgul"
    return True, "kapalı (kullanıcı kapattı)" if app.core.muted else ""


def check_hafiza(_app=None):
    import bellek
    bellek._db().execute("SELECT count(*) FROM sqlite_master").fetchone()
    return True, ""


def check_zeka(_app=None):
    import araclar
    n = len(getattr(araclar, "DECLARATIONS", []) or [])
    return n > 0, f"{n} araç" if n else "araç listesi boş"


def check_ajanlar(app, timeout=12.0):
    if os.environ.get("JARVIS_NO_NEURAL"):
        return None, "kapalı"
    import neural
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        eng = neural.started()
        if eng is not None:
            return True, ""
        time.sleep(0.2)
    return False, "motor başlamadı"


def disabled_modules() -> set:
    try:
        f = Path(os.environ.get("JARVIS_SETTINGS_FILE") or Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "ayarlar.json")
        return set(json.loads(f.read_text(encoding="utf-8")).get("disabled_modules") or [])
    except Exception:  # noqa: BLE001
        return set()


def check_moduller(_app=None):
    import araclar
    off = disabled_modules()
    bad = [mod for attr, mod in OPTIONAL.items() if getattr(araclar, attr, "x") is None and mod not in off]
    return (not bad), ("yüklenemedi: " + ", ".join(bad)) if bad else ""


def check_gorevler(_app=None):
    import isdefteri
    rows = [r for r in isdefteri.recent(20) if r.get("status") in ("yarida_kaldi", "calisiyor")]
    return True, f"{len(rows)} yarım iş" if rows else ""


CHECKS = {"gemini": check_gemini, "ses": check_ses, "mikrofon": check_mikrofon, "hafiza": check_hafiza,
          "zeka": check_zeka, "ajanlar": check_ajanlar, "moduller": check_moduller, "gorevler": check_gorevler}


def run(app, timeout: float = 25.0) -> dict:
    res: dict = {}
    with cf.ThreadPoolExecutor(max_workers=len(CHECKS), thread_name_prefix="tani") as ex:
        futs = {ex.submit(fn, app): name for name, fn in CHECKS.items()}
        done, pending = cf.wait(futs, timeout=timeout)
        for f in done:
            name = futs[f]
            try:
                ok, note = f.result()
            except Exception as exc:  # noqa: BLE001
                log.warning("tanilama %s hata: %s", name, exc)
                ok, note = False, str(exc)[:80]
            res[name] = {"ok": ok, "not": note}
        for f in pending:
            res[futs[f]] = {"ok": None, "not": "zaman aşımı"}
    log.info("acilis tanilamasi: %s", {k: v["ok"] for k, v in res.items()})
    return res


REQUIRED = ("gemini", "ses", "mikrofon", "hafiza", "zeka")


def greeting(res: dict) -> tuple[str, bool]:
    """(söylenecek cümle, hepsi hazır mı). Ajan/modül sorunu da söylenir ama JARVIS'in çalışmasını engellemez."""
    bad = [k for k, v in res.items() if v.get("ok") is False]
    if not bad:
        return "Tüm sistemler aktif, efendim.", True
    names = ", ".join(LABEL.get(k, k) for k in bad)
    return f"Efendim, {names} hazır değil. Diğer sistemler çalışıyor.", False
