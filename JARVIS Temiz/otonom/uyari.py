"""Otonom çekirdeğin kullanıcıya sesli haber verme kanalı (yalnız standart kütüphane).

Sürücü/bekçi bir sorun yakalayınca `yaz()` uyarı dosyasına (JSONL) bir kayıt ekler; açık JARVIS `izle()` ile bu dosyayı yoklar,
söylenmemiş uyarıları TEK bir cümlede toplayıp sesli ve ekranda duyurur, sonra "söylendi" diye işaretler.
Kurallar: aynı uyarı 6 saat içinde tekrar yazılmaz (spam yok); en çok 15 dk'da bir konuşulur; gizli bilgi (anahtar/jeton benzeri uzun
diziler) kaydedilmez; uyarı yalnız BİLGİ verir, hiçbir şeyi değiştirmez. Uyarı kuyruğu 200 kayıtla sınırlıdır.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time

from . import yol

TEKRAR_S = 6 * 3600          # aynı uyarıyı bu süre içinde tekrar yazma
KONUSMA_ARALIK_S = 15 * 60   # iki sesli duyuru arası en az
MAX_KAYIT = 200
_kilit = threading.Lock()
_GIZLI = re.compile(r"[A-Za-z0-9_\-]{32,}")


def dosya():
    return yol.data_dir() / "uyarilar.jsonl"


def _oku() -> list[dict]:
    out = []
    try:
        for s in dosya().read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(s))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _yaz(kayitlar: list[dict]) -> None:
    kayitlar = kayitlar[-MAX_KAYIT:]
    tmp = dosya().with_suffix(".tmp")
    tmp.write_text("\n".join(json.dumps(k, ensure_ascii=False) for k in kayitlar) + ("\n" if kayitlar else ""), encoding="utf-8")
    tmp.replace(dosya())


def yaz(tur: str, mesaj: str, simdi: float | None = None) -> dict | None:
    """Yeni uyarı ekler. Aynı (tür+mesaj) son TEKRAR_S içinde varsa eklemez (None döner)."""
    simdi = time.time() if simdi is None else simdi
    mesaj = _GIZLI.sub("[gizli]", (mesaj or "").strip())[:220]
    if not mesaj:
        return None
    kimlik = hashlib.sha256(f"{tur}|{mesaj}".encode()).hexdigest()[:10]
    with _kilit:
        k = _oku()
        if any(x.get("kimlik") == kimlik and simdi - x.get("zaman", 0) < TEKRAR_S for x in k):
            return None
        yeni = {"kimlik": kimlik, "tur": tur, "mesaj": mesaj, "zaman": simdi, "soylendi": False}
        k.append(yeni)
        _yaz(k)
    return yeni


def bekleyenler() -> list[dict]:
    return [x for x in _oku() if not x.get("soylendi")]


def isaretle(kimlikler: list[str], simdi: float | None = None) -> None:
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        k = _oku()
        for x in k:
            if x.get("kimlik") in kimlikler and not x.get("soylendi"):
                x["soylendi"] = True
                x["soylenme"] = simdi
        _yaz(k)


def duyuru_metni(liste: list[dict]) -> str:
    if len(liste) == 1:
        return f"Otonom sistemde dikkat gerektiren bir durum var: {liste[0]['mesaj']}"
    return f"Otonom sistemde {len(liste)} dikkat gerektiren durum var: " + "; ".join(x["mesaj"] for x in liste[:4])


class Duyurucu:
    """Tek yoklama adımı (test edilebilir): söylenecek varsa `soyle(metin)` çağırır. hazir_fn False ise (örn. JARVIS uykuda) bekler."""

    def __init__(self, soyle, hazir_fn=lambda: True, simdi=time.time) -> None:
        self.soyle, self.hazir, self.simdi = soyle, hazir_fn, simdi
        self.son = 0.0

    def adim(self) -> int:
        liste = bekleyenler()
        if not liste or not self.hazir() or self.simdi() - self.son < KONUSMA_ARALIK_S:
            return 0
        self.soyle(duyuru_metni(liste))
        isaretle([x["kimlik"] for x in liste], self.simdi())
        self.son = self.simdi()
        return len(liste)


def izle(soyle, hazir_fn=lambda: True, durdur: threading.Event | None = None, aralik_s: float = 60.0) -> None:
    """Sonsuz yoklama döngüsü (daemon iş parçacığında çalıştırılır). Hata yutulur: JARVIS'i asla düşürmez."""
    d = Duyurucu(soyle, hazir_fn)
    olay = durdur or threading.Event()
    while not olay.wait(aralik_s):
        try:
            d.adim()
        except Exception:  # noqa: BLE001
            pass
