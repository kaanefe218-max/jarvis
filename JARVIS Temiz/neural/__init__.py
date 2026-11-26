"""JARVIS NEURAL SYSTEM V9 — Advanced Intelligence Engine.

Arka planda çalışan çok ajanlı görev altyapısı (gerçek görev dağıtımı, olaylar, bütçe, güvenlik, hafıza) + ayrı
"Sistem" penceresi (Three.js 3D ağ; WebGL yoksa aynı sayfada 2D). Ana ekran, çekirdek ve Gemini Live ses kodu DEĞİŞMEZ.

Katmanlar (hepsi yalnız standart kütüphane; tek yeni dosya bağımlılığı tarayıcı tarafında vendored three.js, MIT):
* olay.py      — olay veriyolu (OpenTelemetry uyumlu trace/span kimlikleri), SQLite kalıcı geçmiş, canlı aboneler
* kayit.py     — JARVIS Core + 6 departman + 22 uzman ajan, gerçek iletişim kanalları (damarlar)
* butce.py     — 0 TL ücretli bütçe, Gemini çağrı sayaçları (ölçülen), görev/ajan/günlük sınırlar, kota bekletme
* guvenlik.py  — araç izin politikası (BACKEND seviyesinde), onay kuyruğu, korunan dosyalar, hassas bilgi süzgeci
* ortak.py     — kolektif hafıza (kaynak, doğrulama, güncellik, kapsam), araştırma önbelleği
* plan.py      — karmaşıklık değerlendirmesi, muhakeme modu, deterministik şablonlar + (gerekirse) tek Gemini planı
* ajanlar.py   — ajan eylemleri: mevcut JARVIS araçlarına (araştırma, haber, kripto, Reels/Studio, test...) bağlı
* motor.py     — kalıcı görev kuyruğu, DAG, paralellik, duraklat/iptal/acil durdurma, checkpoint, yeniden deneme
* onarim.py    — kendini onarma: hata → kök neden → izole git çalışma kopyası → test → denetim → ONAYLA aktarım
* simulasyon.py— ayrı simülasyon kanalı (gerçek sayaçlara dokunmaz)
* sunucu.py    — 127.0.0.1 yerel HTTP + SSE (otomatik yeniden bağlanma, Last-Event-ID ile eksik olay telafisi)
* pencere.py   — Sistem penceresini Edge/Chrome uygulama penceresi olarak açar (kapanınca çizim durur, ajanlar sürer)
* ses.py       — Gemini Live için doğal niyetli sesli yönetim araçları
"""
from __future__ import annotations

import threading
from typing import Optional

_lock = threading.Lock()
_engine = None


def engine():
    """Tek motor örneği (ilk çağrıda kurulur; JARVIS açılışını yavaşlatmaz)."""
    global _engine
    with _lock:
        if _engine is None:
            from . import motor
            _engine = motor.Engine()
        return _engine


def started() -> Optional[object]:
    return _engine


def reset_for_tests() -> None:
    """Testler: motoru durdurup sıfırlar (gerçek veriye dokunmaz; JARVIS_NEURAL_DIR geçici klasör olmalı)."""
    global _engine
    with _lock:
        if _engine is not None:
            try:
                _engine.shutdown()
            except Exception:  # noqa: BLE001
                pass
        _engine = None
