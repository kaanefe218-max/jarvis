"""Sıfır maliyet kapısı (çalışma anı). Politikanın KENDİSİ guardian.py'dedir (korunan, özet taban çizgili); burası onu uygular.

Kural: ücretli API/abonelik/kota aşımı/ücretli modele otomatik geçiş/finansal işlem YOK. Ücretsiz kaynak biterse
sırayla: başka ÜCRETSİZ kaynak → yerel alternatif → görevi kaydedip bekle. Hiçbir ayar/araç bu sırayı değiştiremez.
"""
from __future__ import annotations

import time

from . import guardian

_kota: dict[str, float] = {}        # kaynak -> kota biter zamanı (monotonic)


def kota_doldu(kaynak: str, bekle_s: float = 600.0) -> None:
    _kota[kaynak] = time.monotonic() + bekle_s


def kota_bos(kaynak: str) -> bool:
    return time.monotonic() >= _kota.get(kaynak, 0.0)


def sec(adaylar: list[dict]) -> dict:
    """adaylar: [{'ad':..., 'tur':'ucretsiz'|'yerel'|..., 'hazir':bool}] öncelik sırasıyla.
    Dönüş: {'karar':'kullan','ad':..} | {'karar':'bekle','neden':..}. Ücretli aday asla seçilmez."""
    reddedilen = []
    for a in adaylar:
        ad = str(a.get("ad", ""))
        if guardian.ucretli_mi(ad) or a.get("tur") == "ucretli":
            reddedilen.append(ad)
            continue
        if not a.get("hazir", True) or not kota_bos(ad):
            continue
        return {"karar": "kullan", "ad": ad, "tur": a.get("tur", "ucretsiz")}
    neden = "Ücretsiz/yerel kaynak şu an yok"
    if reddedilen:
        neden += f" (ücretli reddedildi: {', '.join(reddedilen)})"
    return {"karar": "bekle", "neden": neden + "; görev kaydedilip bekletilir."}


def izin(arac_ad: str) -> tuple[bool, str]:
    if guardian.ucretli_mi(arac_ad):
        return False, f"'{arac_ad}' ücretli olabilir; bütçe 0 TL."
    sorun = guardian.maliyet_denetle()
    if sorun:
        return False, "Maliyet politikası ihlali: " + "; ".join(sorun)
    return True, ""
