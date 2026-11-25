"""Kurguya alinabilecek (hakki dogrulanmis) kaynak videolar defteri.

Kural: bir videonun herkese acik olmasi tek basina izin sayilmaz. Deftere yalniz sunlar girer:
  - kullanicinin KENDI yukledigi/sectigi dosyalar (kind="user")
  - ticari yeniden kullanima izin veren lisansla indirilmis klipler: Pixabay Lisansi (kind="pixabay") ve platformun CC BY
    olarak bildirdigi YouTube videolari (kind="cc-by", atif gerekir)
YouTube'da sadece arastirma icin bulunan (lisanssiz) videolar BURAYA GIRMEZ; yalniz referans olarak gosterilir.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.kaynak")


def _file() -> Path:
    return Path(os.environ.get("JARVIS_STUDIO_KAYNAK_FILE") or (common.APP_DIR / "studio_kaynaklar.json"))


def load() -> list[dict]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:  # noqa: BLE001
        return []


def _save(items: list[dict]) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _upsert(e: dict) -> dict:
    items = [x for x in load() if x.get("path") != e["path"]]
    items.append(e)
    _save(items)
    return e


def add_user(paths: list[str], project: str = "") -> list[dict]:
    """Kullanicinin kendi videolari: 'benim yukledigim' = hak kullaniciya ait varsayilir (kullanici beyani)."""
    out = []
    for p in paths:
        pp = Path(str(p).strip().strip('"'))
        if not pp.is_file() or pp.suffix.lower() not in common.VIDEO_EXT:
            raise RuntimeError("Video dosyası bulunamadı: " + str(pp))
        out.append(_upsert({"path": str(pp), "title": pp.stem, "kind": "user", "license": "Kullanıcının kendi videosu",
                            "verified": True, "page": "", "author": "", "attribution": "", "added_by": "kullanici", **({"project": project} if project else {})}))
    return out


def add_download(c: dict, path: Path) -> dict:
    """bul.download sonrasi: serbest lisansli indirilen klip."""
    cc = bool(c.get("attribution_needed"))
    from . import bul
    import proje
    return _upsert({**({"project": proje.job_pid()} if proje.job_pid() else {}), "path": str(path), "title": c.get("title", path.stem), "kind": "cc-by" if cc else "pixabay",
                    "license": c.get("license", ""), "verified": True, "page": c.get("page", ""), "author": c.get("author", ""),
                    "attribution": bul.attribution(c) if cc else "", "added_by": "bul"})


def register_youtube_cc(path: Path, url: str) -> dict:
    """Daha once indirilmis bir YouTube dosyasini, lisansini platform metadatasindan DOGRULAYARAK deftere ekler (CC degilse reddeder)."""
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as y:
        info = y.extract_info(url, download=False)
    lic = str(info.get("license") or "")
    if "creative commons" not in lic.lower():
        raise RuntimeError("Bu video CC lisanslı görünmüyor; kurguya alınamaz.")
    page = info.get("webpage_url") or url
    c = {"title": info.get("title", ""), "author": info.get("uploader", ""), "source": "YouTube (CC BY)", "license": lic[:80],
         "page": page, "attribution_needed": True}
    return add_download(c, Path(path))


def usable(project: str = "") -> list[dict]:
    """Kurguya alinabilir kaynaklar. Kanal projesi verilirse: baska projeye ait olanlar ve yuklenemez isaretliler disarida."""
    out = [e for e in load() if e.get("verified") and Path(e["path"]).is_file()]
    if project:
        out = [e for e in out if e.get("project", project) == project and not e.get("upload_block")]
    return out


def find(path: str) -> Optional[dict]:
    return next((e for e in load() if e.get("path") == str(path)), None)


def set_block(path: str, reason: str) -> None:
    """Kaynakta ucuncu taraf goruntu/muzik gorulduyse: cikti uretilebilir ama YUKLENEMEZ."""
    items = load()
    for e in items:
        if e.get("path") == str(path):
            e["upload_block"] = reason
    _save(items)


def remove(path: str) -> None:
    _save([e for e in load() if e.get("path") != str(path)])
