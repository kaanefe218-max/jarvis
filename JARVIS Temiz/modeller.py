"""Gemini model secimi (tek yer): metin/gorsel gorevler icin "en iyi ucretsiz" siralama + akilli yedekleme.

Karar: JARVIS'in beyni yalniz Gemini; ucretsiz anahtarla ERISILEBILEN en iyi model kullanilir.
- BEST: en guclu Flash modelleri (yeniden eskiye). Ucretsiz katmanda zaman zaman 503 (yogun) / 504 (zaman asimi) verirler.
- LITE: hizli ve guvenilir yedekler.
Bir model hata verirse bir sure (COOLDOWN) denenmeden atlanir; boylece her cagrida 504 bekleyip zaman kaybedilmez, model toparlaninca
kendiliginden yeniden en basa gelir. 404 (bu anahtara kapali) uzun sure atlanir.
Canli (sesli) model secimi jarvis.PREFERRED_MODELS'te; burasi generate_content gorevleri icin.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

BEST = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"]
LITE = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]

COOLDOWN_S = 1200           # 503/504/429: 20 dk atla
COOLDOWN_404_S = 6 * 3600   # bu anahtarda yok: 6 saat atla
BEST_TIMEOUT_MS = 12_000    # en iyi modeller yavas olabilir; takilirsa en fazla bu kadar bekle
MAX_BEST_TRIES = 2          # bir cagrida en fazla bu kadar 'en iyi' model denenir (sonra hizli yedeklere gecilir)

GOOD_TTL_S = 2700           # son 45 dk icinde basarili cevap veren model yeniden yoklanmaz (gereksiz Gemini cagrisi olmasin)

_bad: dict[str, float] = {}
_good: dict[str, float] = {}
_lock = threading.Lock()
# Gozlemciler (ör. Neural System V9 butce sayaci): her sonuclanan Gemini metin/gorsel cagrisinda fn(model, ok, exc) cagrilir.
# Gozlemci hatasi cagriyi ASLA bozmaz.
OBSERVERS: list = []


def _tell(model: str, ok: bool, exc: object = None) -> None:
    for fn in list(OBSERVERS):
        try:
            fn(model, ok, exc)
        except Exception:  # noqa: BLE001
            pass


def _override() -> str:
    """ayarlar.json -> "text_model": belirli bir modeli en basa koyar (bos = otomatik)."""
    try:
        import router
        return str(router.setting_get("text_model", "") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def text_models(extra_first: Optional[str] = None, limit: Optional[int] = None) -> list[str]:
    """Denenecek modeller, en iyiden en hizliya. Sogumadaki (yakin zamanda hata veren) modeller atlanir; liste asla bos kalmaz."""
    now = time.monotonic()
    wanted = [m for m in (extra_first, _override()) if m] + BEST + LITE
    seen, order = set(), []
    for m in wanted:
        if m not in seen:
            seen.add(m)
            order.append(m)
    with _lock:
        ok = [m for m in order if _bad.get(m, 0) <= now]
    best_seen = 0                    # ilk MAX_BEST_TRIES saglam 'en iyi' modelden fazlasi kuyruktan cikar (ilk cagrida dakikalar kaybolmasin)
    trimmed = []
    for m in ok:
        if m in BEST:
            best_seen += 1
            if best_seen > MAX_BEST_TRIES and not (extra_first and m == extra_first):
                continue
        trimmed.append(m)
    ok = trimmed
    if not ok:
        ok = [m for m in LITE if m] or order
    return ok[:limit] if limit else ok


def attempt_timeout(model: str, timeout_ms: int) -> int:
    """En iyi (yavas olabilen) modellere kisa sinir; yedeklere cagrinin kendi siniri."""
    return min(timeout_ms, BEST_TIMEOUT_MS) if model in BEST else timeout_ms


def _probe(key: str, model: str) -> None:
    try:
        from google import genai
        from google.genai import types
        opts = types.HttpOptions(timeout=10_000, retry_options=types.HttpRetryOptions(attempts=1))
        client = genai.Client(api_key=key, http_options=opts)          # degiskende tut: gecici istemci hemen kapanir
        r = client.models.generate_content(model=model, contents="Sadece OK yaz.")
        if (getattr(r, "text", "") or "").strip():
            mark_ok(model)
    except Exception as exc:  # noqa: BLE001
        mark_failed(model, exc)


def probe_all(key: str, join_s: float = 15, force: bool = False) -> int:
    """En iyi modelleri paralel yoklar: calismayanlar soguma listesine girer, toparlananlar listeden cikar.
    Yakinda basarili olmus (gercek cagri ya da yoklama) modeller ATLANIR: bos yere API kotasi harcanmaz. Yoklanan model sayisini dondurur."""
    now = time.monotonic()
    with _lock:
        todo = [m for m in BEST if force or _good.get(m, 0) <= now]
    ths = [threading.Thread(target=_probe, args=(key, m), daemon=True, name="model-yokla") for m in todo]
    for t in ths:
        t.start()
    for t in ths:
        t.join(join_s)
    return len(todo)


_warm_started = False


def warm(key: str) -> None:
    """Acilista ve sonra her ~15 dk arka planda yoklar; boylece ilk gercek cagri bekleme yasamaz, toparlanan model one gecer.
    Birden cok kez cagrilsa (cekirdek yeniden baslayinca) tek dongu calisir."""
    global _warm_started
    if _warm_started:
        return
    _warm_started = True

    def loop() -> None:
        while True:
            try:
                probe_all(key)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(900)

    threading.Thread(target=loop, daemon=True, name="model-yokla-ana").start()


def mark_failed(model: str, exc: object) -> None:
    _tell(model, False, exc)
    msg = (type(exc).__name__ + " " + str(exc)).lower()          # bazi zaman asimi istisnalarinin metni bos olur
    if "404" in msg or "not_found" in msg or "not found" in msg:
        secs = COOLDOWN_404_S
    elif any(s in msg for s in ("429", "resource_exhausted", "quota", "503", "unavailable", "504", "deadline",
                                "timed out", "timeout", "overloaded")):
        secs = COOLDOWN_S
    else:
        return                      # guvenlik filtresi, bos cevap vb.: modeli cezalandirma
    with _lock:
        _bad[model] = time.monotonic() + secs
        _good.pop(model, None)


def mark_ok(model: str) -> None:
    _tell(model, True)
    with _lock:
        _bad.pop(model, None)
        _good[model] = time.monotonic() + GOOD_TTL_S


def reset() -> None:
    with _lock:
        _bad.clear()
        _good.clear()


def status() -> dict[str, float]:
    """Sogumadaki modeller ve kalan saniye (panel/tani icin)."""
    now = time.monotonic()
    with _lock:
        return {m: round(t - now) for m, t in _bad.items() if t > now}
