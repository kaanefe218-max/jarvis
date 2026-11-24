"""Ucretsiz / serbest lisansli restorasyon klibi bulma (kullanici ornek video vermeden Studio'nun kendisi arar).

Kaynaklar (yalnizca ticari kullanima izin veren lisanslar):
  - Pixabay Videolari (anahtar API sekmesinde; "Pixabay Lisansi": ticari kullanim serbest, atif gerekmez)
  - YouTube'da "Creative Commons Attribution" (CC BY) lisansli videolar (yt-dlp ile; ATIF GEREKIR -> kaynaklar.txt'ye yazilir)
Kurallar:
  - ARAMA salt okunurdur ve indirme yapmaz. INDIRME yalnizca kullanici adaylari gorup onaylayinca (arayuzde "indir" tiklamasi ya da sesli onay)
    baslar; her adayin kaynagi, lisansi ve boyutu o ekranda gosterilir.
  - Yalniz https ve bilinen sunucular (cdn.pixabay.com, youtube); boyut ustten sinirli; dosya ffmpeg ile acilabildigi dogrulanir.
  - Lisans bilgisi adaya yazilir; CC BY icin atif metni uretilir. Lisansin gecerliligini nihai olarak kaynak sayfasindan kontrol etmek
    kullaniciya aittir (burada yalnizca platformun bildirdigi lisans alani kullanilir).
Gercekci beklenti: stok sitelerinde surec ASMR'i (firca, pas, temizlik) nadirdir; adaylar kisa olabilir, kurgu motoru kisa malzemeyi
doldurmaz (kisa video + eksik cekim notu verir).
"""
from __future__ import annotations

import logging
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from . import common

log = logging.getLogger("jarvis.studio.bul")

DEFAULT_QUERIES = ["rust removal restoration", "restoring old tool", "polishing rusty metal", "satisfying cleaning restoration",
                   "refurbishing old knife"]
GOOD = ("restor", "rust", "clean", "polish", "refurb", "repair", "scrub", "derust", "wash", "sanding", "grind", "renew",
        "revive", "antique", "vintage", "tool", "wrench", "knife", "metal", "workshop", "craft", "sharpen", "paint", "brush")
BAD = ("sunset", "beach", "forest", "meadow", "snow", "mountain", "moon", "sky", "landscape", "concert", "city", "ocean", "flower",
       "animal", "bird", "cloud", "wedding", "party", "baby", "dance")
MAX_BYTES = 220_000_000
ALLOWED = ("cdn.pixabay.com",)
UA = {"User-Agent": "Mozilla/5.0 (JARVIS Studio)"}


def _queries(topic: str) -> list[str]:
    t = (topic or "").strip()
    if t and not restoration_topic(t):
        return [t]                                       # restorasyon disi konu: ilgisiz restorasyon sorgulari eklenmez
    return [t] + DEFAULT_QUERIES[:2] if t else DEFAULT_QUERIES[:3]


RISK_NOTE = ("Not: CC BY etiketi yalnız yükleyenin KENDİ katkısı (anlatım/kurgu) için geçerlidir. Videodaki oyun/film görüntüsü başka bir şirkete "
             "(ör. Rockstar) ait olabilir ve YouTube'da telif/ContentID ile işaretlenebilir; yayınlamadan önce bu riski sen değerlendir. "
             "Atıf (yükleyen + bağlantı) zorunludur.")


def restoration_topic(query: str) -> bool:
    """Konu restorasyon/ASMR (eylem odakli, konusmasiz) mu? Degilse (oyun, haber, yayin...) konusma temelli 'en iyi anlar' hatti kullanilir."""
    low = (query or "").lower()
    return any(w in low for w in GOOD)


def topic_words(query: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]{3,}", (query or "").lower()) if w not in ("the", "and", "for", "with", "video", "videos")]


def relevance(text: str) -> int:
    low = text.lower()
    return sum(2 for w in GOOD if w in low) - sum(3 for w in BAD if w in low)


def _pixabay(q: str, key: str) -> list[dict]:
    import reels_foto

    d = reels_foto.http_json("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
        {"key": key, "q": q, "per_page": 20, "safesearch": "true"}))
    out = []
    for h in d.get("hits") or []:
        vids = h.get("videos") or {}
        pick = None
        for name in ("large", "medium", "small", "tiny"):      # 1920 genisligi gecmeyen en buyuk
            v = vids.get(name) or {}
            if v.get("url") and 0 < v.get("width", 0) <= 1920 and v.get("size", 0) <= MAX_BYTES:
                pick = v
                break
        if not pick or not any(urllib.parse.urlparse(pick["url"]).hostname == a for a in ALLOWED):
            continue
        out.append({"id": f"pixabay-{h.get('id')}", "source": "Pixabay", "title": str(h.get("tags") or "")[:90],
                    "url": pick["url"], "page": h.get("pageURL") or "", "duration": float(h.get("duration") or 0),
                    "width": int(pick["width"]), "size": int(pick.get("size") or 0),
                    "license": "Pixabay Lisansı (ticari kullanım serbest, atıf gerekmez)", "author": str(h.get("user") or "")[:60],
                    "attribution_needed": False, "score": relevance(str(h.get("tags") or ""))})
    return out


def _youtube_cc(q: str, budget_s: float = 35.0, limit: int = 12, max_dur: float = 1500.0) -> list[dict]:
    import yt_dlp

    t0 = time.time()
    out: list[dict] = []
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 15}
    # YouTube'un kendi 'Creative Commons' arama filtresi (sp=EgIwAQ%253D%253D): sonuclarin cogu CC BY; lisans yine de her videonun metadatasindan dogrulanir
    cc_url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q) + "&sp=EgIwAQ%253D%253D"
    entries: list[dict] = []
    for url, kw in ((cc_url, {"playlistend": limit}), (f"ytsearch{limit}:{q} creative commons", {})):
        try:
            with yt_dlp.YoutubeDL({**opts, "extract_flat": True, **kw}) as ydl:
                res = ydl.extract_info(url, download=False) or {}
            entries += [e for e in (res.get("entries") or []) if e and e.get("id")]
        except Exception as exc:  # noqa: BLE001
            log.info("youtube cc aramasi olmadi: %s", str(exc)[:100])
        if len(entries) >= limit:
            break
    words = topic_words(q)
    seen: set = set()
    with yt_dlp.YoutubeDL(opts) as ydl:
        for e in entries:
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            if len(seen) > limit + 4 or time.time() - t0 > budget_s:
                break
            try:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={e['id']}", download=False)
            except Exception:  # noqa: BLE001
                continue
            lic = str(info.get("license") or "")
            dur = float(info.get("duration") or 0)
            if str(info.get("live_status") or "") in ("is_live", "is_upcoming", "post_live"):
                continue                                            # canli yayin kaydi henuz yok / indirilemez
            if "creative commons" not in lic.lower() or not (15 <= dur <= max_dur):
                continue
            title = str(info.get("title") or "")
            out.append({"id": f"youtube-{info['id']}", "source": "YouTube (CC BY)", "title": title[:90],
                        "url": f"https://www.youtube.com/watch?v={info['id']}", "page": f"https://www.youtube.com/watch?v={info['id']}",
                        "duration": dur, "width": int(info.get("width") or 0),
                        "size": int(info.get("filesize_approx") or 0), "license": lic[:80],
                        "author": str(info.get("uploader") or "")[:60], "attribution_needed": True,
                        "views": int(info.get("view_count") or 0),
                        "score": relevance(title + " " + " ".join(info.get("tags") or [])[:200])
                                 + (6 if words and all(w in (title + " " + " ".join(info.get("tags") or [])).lower() for w in words[:2]) else 0)})
    return out


def search(topic: str = "", limit: int = 8, youtube: bool = True,
           progress: Optional[common.Progress] = None) -> tuple[list[dict], list[str]]:
    """(adaylar, notlar). Hicbir sey indirmez. Kaynak hatasi digerlerini durdurmaz."""
    notes: list[str] = []
    found: dict[str, dict] = {}
    try:
        import anahtarlar
        key = anahtarlar.get("pixabay")
    except Exception:  # noqa: BLE001
        key = ""
    qs = _queries(topic)
    for i, q in enumerate(qs):
        if progress:
            progress.set(f"ücretsiz klip aranıyor ({i + 1}/{len(qs)}): {q}", 10 + 40 * i / len(qs))
        if key:
            try:
                for c in _pixabay(q, key):
                    found.setdefault(c["id"], c)
            except Exception as exc:  # noqa: BLE001
                log.info("pixabay aramasi olmadi: %s", exc)
                notes.append("Pixabay aranamadı (anahtar/ağ).")
                key = ""
        else:
            if "Pixabay anahtarı yok" not in " ".join(notes):
                notes.append("Pixabay anahtarı yok/geçersiz (API sekmesi): yalnız YouTube CC BY aranıyor.")
    if youtube:
        ok = False
        for attempt in (1, 2):                          # YouTube arama zaman zaman bos/hatali donuyor: bir kez daha dene
            try:
                if progress:
                    progress.set("YouTube'da CC BY lisanslı klipler aranıyor" + (" (tekrar)" if attempt == 2 else ""), 55)
                got = _youtube_cc(qs[0], max_dur=2400.0 if not restoration_topic(qs[0]) else 1500.0)
                for c in got:
                    found.setdefault(c["id"], c)
                ok = bool(got)
                if ok:
                    break
            except Exception as exc:  # noqa: BLE001
                log.info("youtube aramasi olmadi (%d): %s", attempt, exc)
        if not ok:
            notes.append("YouTube CC BY araması sonuç vermedi.")
    def rank(c: dict) -> float:          # surec ASMR'i icin uzun + "restoration" gecen klipler one gecer
        return c["score"] + min(c["duration"], 120) / 30 + (3 if "restor" in c["title"].lower() and c["duration"] >= 30 else 0)
    ranked = sorted((c for c in found.values() if c["score"] >= 2 and c["duration"] >= 8), key=lambda c: -rank(c))[:limit]
    if not restoration_topic(topic):                       # oyun/haber/yayin konulari: en cok izlenen ve konuyla uyusan CC BY videolar once
        ranked = sorted((c for c in found.values() if c["score"] >= 6 and c["duration"] >= 20), key=lambda c: -(c["score"] + min(c.get("views", 0), 2_000_000) / 400_000))[:limit]
    if not ranked:
        notes.append("Uygun (konuyla ilgili) ücretsiz klip bulunamadı; kendi videonu seçebilirsin.")
    return ranked, notes


def attribution(c: dict) -> str:
    """kaynaklar.txt satiri (CC BY icin zorunlu atif)."""
    tail = "  [ATIF GEREKLİ: açıklamaya yaz]" if c.get("attribution_needed") else ""
    return f"{c['title']} — {c['author']} — {c['source']} — {c['license']} — {c['page']}{tail}"


def download(c: dict, folder: Path, progress: Optional[common.Progress] = None,
             opener: Callable = urllib.request.urlopen) -> Path:
    """YALNIZ kullanici onayindan sonra cagrilir. Indirilen dosya ffmpeg ile dogrulanir."""
    folder.mkdir(parents=True, exist_ok=True)
    if c["source"].startswith("YouTube"):
        from . import pipeline
        p = pipeline.resolve_source(c["url"], progress)
    else:
        host = urllib.parse.urlparse(c["url"]).hostname or ""
        if not c["url"].startswith("https://") or host not in ALLOWED:
            raise RuntimeError("İndirme adresi izinli değil: " + host)
        name = re.sub(r"[^\w.-]+", "_", c["id"]) + ".mp4"
        p = folder / name
        tmp = p.with_suffix(".part")
        got = 0
        with opener(urllib.request.Request(c["url"], headers=UA), timeout=30) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_BYTES:
                    f.close()
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("Dosya çok büyük; iptal edildi.")
                f.write(chunk)
                if progress:
                    progress.check()
                    progress.set(f"indiriliyor: {c['title'][:30]}", 5 + 20 * min(1.0, got / max(1, c.get("size") or got)))
        tmp.replace(p)
    info = common.probe(common.find_ffmpeg(), p)          # acilamayan dosya burada RuntimeError verir
    if info["duration"] < 3 or not info["width"]:
        raise RuntimeError("İndirilen dosya geçerli bir video değil.")
    try:
        from . import kaynak
        kaynak.add_download(c, p)          # hakki dogrulanmis (serbest lisansli) kaynak defterine
    except Exception:  # noqa: BLE001
        log.exception("kaynak defterine yazilamadi")
    return p
