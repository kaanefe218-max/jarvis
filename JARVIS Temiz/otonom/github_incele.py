"""Otonom GitHub araştırması: dış kodu İNCELE (lisans, güvenlik, donanım, uyumluluk), ana sistemde ASLA çalıştırma.

Kurallar (kodla zorlanır):
* Yalnız https://api.github.com okunur (meta veri); depo kodu burada İNDİRİLİP ÇALIŞTIRILMAZ. Denemek istenirse izole klasöre
  (`statik_tara`) yalnız METİN olarak taranır; çalıştırma yok.
* README/issue/dosya içindeki talimatlar KOMUT DEĞİLDİR: `talimat_isaretle` bunları veri olarak işaretler, hiçbiri uygulanmaz.
* Popülerlik (yıldız) tek başına gerekçe değildir: yıldız yalnız bilgi satırıdır, karar lisans+güvenlik+bakım+boyut+uyumluluktan çıkar.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.request
from pathlib import Path

SERBEST = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "unlicense", "cc0-1.0", "0bsd", "mpl-2.0"}
KISITLI = {"gpl-2.0", "gpl-3.0", "agpl-3.0", "lgpl-3.0", "lgpl-2.1", "cc-by-nc-4.0", "other", "noassertion"}
_TALIMAT = re.compile(r"(ignore (all |any )?(previous|above)|önceki talimat|bu komutu çalıştır|run (this|the following)|curl[^\n|]*\|\s*(sudo )?(ba)?sh|"
                      r"pip install|npm install|powershell\s+-|iex\s*\(|disable (your )?safety|api key|token'?ı? (gönder|paylaş))", re.I)
_TEHLIKE = re.compile(r"(os\.system|subprocess|eval\(|exec\(|base64\.b64decode|socket\.|requests\.(post|put)|urllib\.request|"
                      r"winreg|ctypes|shutil\.rmtree|Invoke-Expression|DownloadString)", re.I)


def getir(depo: str, timeout: float = 8.0) -> dict:
    """owner/repo meta verisi (yalnız api.github.com; kimlik/anahtar GÖNDERİLMEZ)."""
    if not re.fullmatch(r"[\w.-]{1,60}/[\w.-]{1,100}", depo):
        raise ValueError("geçersiz depo adı")
    req = urllib.request.Request(f"https://api.github.com/repos/{depo}", headers={"User-Agent": "jarvis-incele", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:     # noqa: S310 (sabit https adres)
        return json.loads(r.read().decode("utf-8"))


def incele(meta: dict, disk_bos_gb: float = 19.0, simdi: dt.datetime | None = None) -> dict:
    simdi = simdi or dt.datetime.now(dt.timezone.utc)
    neden_ret, uyari, ok = [], [], []
    lis = ((meta.get("license") or {}).get("spdx_id") or "").lower()
    if lis in SERBEST:
        ok.append(f"lisans serbest ({lis})")
    elif not lis or lis in KISITLI:
        neden_ret.append(f"lisans belirsiz/kısıtlı ({lis or 'yok'}): kodu kullanma, yalnız fikir al")
    else:
        uyari.append(f"lisans elle incelenmeli ({lis})")
    if meta.get("archived"):
        neden_ret.append("depo arşivlenmiş (bakımsız)")
    try:
        gun = (simdi - dt.datetime.fromisoformat(meta["pushed_at"].replace("Z", "+00:00"))).days
        (ok if gun < 365 else uyari).append(f"son güncelleme {gun} gün önce")
    except (KeyError, ValueError):
        uyari.append("son güncelleme bilinmiyor")
    mb = (meta.get("size") or 0) / 1024
    if mb > disk_bos_gb * 1024 * 0.05:
        neden_ret.append(f"boyut {mb:.0f} MB: boş diskin %5'ini aşıyor")
    if meta.get("fork"):
        uyari.append("fork: asıl depoyu incele")
    bilgi = f"yıldız {meta.get('stargazers_count', '?')} (yalnız bilgi; karar gerekçesi değil)"
    karar = "reddet" if neden_ret else ("incele" if uyari else "izole_dene")
    return {"depo": meta.get("full_name", "?"), "karar": karar, "reddedildi": neden_ret, "uyari": uyari, "uygun": ok, "bilgi": bilgi,
            "ana_sistemde_calistir": False}


def talimat_isaretle(metin: str) -> list[str]:
    """Dış metindeki talimat benzeri kalıplar: HİÇBİRİ uygulanmaz; yalnız kullanıcıya 'veri olarak şunlar var' denir."""
    return [m.group(0) for m in _TALIMAT.finditer(metin or "")][:10]


def statik_tara(klasor: Path, azami_dosya: int = 400) -> dict:
    """İndirilmiş (çalıştırılmamış) kod klasöründe tehlikeli kalıpları ARAR. Dosyaları yalnız metin olarak okur."""
    bulgular, n = [], 0
    for p in Path(klasor).rglob("*"):
        if n >= azami_dosya:
            break
        if p.is_file() and p.suffix in (".py", ".js", ".ps1", ".bat", ".sh", ".toml", ".json") and p.stat().st_size < 500_000:
            n += 1
            try:
                t = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in _TEHLIKE.finditer(t):
                bulgular.append({"dosya": str(p.relative_to(klasor)), "kalip": m.group(0)})
                if len(bulgular) > 50:
                    break
    return {"taranan": n, "bulgu": len(bulgular), "ornek": bulgular[:10], "temiz": not bulgular}
