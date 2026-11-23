"""Secilen konu icin YouTube'da GERCEK referans videolari bulur (yt-dlp, anahtarsiz, ucretsiz) ve dururken degerlendirir.

Her referans icin: baglanti, baslik, kanal, yayin tarihi, sure, Shorts mu, izlenme (erisilebiliyorsa), yasa gore gunluk ortalama izlenme,
ERISIM DURUMU. Erisim durumu durustce yazilir:
  "başlık+kapak+metrikler"   -> yalniz baslik, kapak ve sayisal veriler goruldu (videonun icindeki anlar gorulmedi)
  "transkript"               -> otomatik/elle altyazi metni alindi (konusma icerigi okundu; goruntu/ses analizi YOK)
  "CC BY: indirilebilir"     -> platform CC BY bildiriyor: onaylanirsa indirilip goruntu+ses analizi ve kurgu yapilabilir
Goruntu+ses analizi yalnizca kaynak defterindeki (kaynak.py) hakki dogrulanmis dosyalarda yapilir.
Izlenme yasla birlikte degerlendirilir: toplam izlenme degil `izlenme/gun` ve ayni yas kuşagindaki referanslara gore kiyas gosterilir;
cok yeni videolarda hiz tahmini zayif oldugu belirtilir; veri yoksa "veri yok" yazilir.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.yt_ara")

UA = {"User-Agent": "Mozilla/5.0 (JARVIS Studio)"}
STOP = set("the a an and or of to in on for with how to my your this that is are it its i you we from by at as be "
           "video shorts short new full part best top".split())


def _age_days(upload_date: Optional[str], today: Optional[dt.date] = None) -> Optional[int]:
    try:
        d = dt.datetime.strptime(str(upload_date), "%Y%m%d").date()
        return max(0, ((today or dt.date.today()) - d).days)
    except Exception:  # noqa: BLE001
        return None


def age_bucket(age: Optional[int]) -> str:
    if age is None:
        return "?"
    return "<30g" if age < 30 else "<1y" if age < 365 else "<3y" if age < 1095 else "3y+"


def make_ref(info: dict, today: Optional[dt.date] = None) -> dict:
    dur = float(info.get("duration") or 0)
    views = info.get("view_count")
    age = _age_days(info.get("upload_date"), today)
    lic = str(info.get("license") or "")
    cc = "creative commons" in lic.lower()
    subs = (info.get("subtitles") or {}), (info.get("automatic_captions") or {})
    has_caps = any(k.startswith("en") for d in subs for k in d)
    ref = {"id": info.get("id", ""), "title": str(info.get("title") or "")[:110], "channel": str(info.get("channel") or info.get("uploader") or "")[:60],
           "url": info.get("webpage_url") or f"https://www.youtube.com/watch?v={info.get('id')}", "date": info.get("upload_date") or "",
           "age_days": age, "views": int(views) if isinstance(views, (int, float)) else None, "duration": dur,
           "is_short": 0 < dur <= 60, "license": lic[:60], "cc": cc, "captions": has_caps, "likes": info.get("like_count"),
           "thumb": info.get("thumbnail") or ""}
    ref["vpd"] = round(ref["views"] / max(age if age else 1, 1), 1) if (ref["views"] is not None and age is not None) else None
    ref["access"] = "başlık+kapak+metrikler"
    ref["access_note"] = "Yalnızca başlık, kapak ve sayısal veriler görüldü; videonun içindeki anlar izlenmedi."
    if cc:
        ref["access"] = "CC BY: indirilebilir"
        ref["access_note"] = "Platform CC BY bildiriyor (atıf gerekir). Onaylarsan indirilip görüntü+ses analizi ve kurgu yapılabilir."
    return ref


def evaluate(refs: list[dict]) -> list[dict]:
    """Izlenmeyi yasla birlikte degerlendirir: yas kusagi ici siralama (yuzdelik) + uyari notlari."""
    groups: dict[str, list[dict]] = {}
    for r in refs:
        groups.setdefault(age_bucket(r["age_days"]), []).append(r)
    for b, g in groups.items():
        vals = sorted(x["vpd"] for x in g if x["vpd"] is not None)
        for r in g:
            if r["vpd"] is None:
                r["tier"] = "izlenme verisi yok"
            elif len(vals) < 3:
                r["tier"] = "kıyas için aynı yaş kuşağında yeterli video yok"
            else:
                pct = 100 * sum(1 for v in vals if v <= r["vpd"]) / len(vals)
                r["tier"] = f"yaş kuşağında (%{pct:.0f}) {'üst' if pct >= 67 else 'orta' if pct >= 34 else 'alt'} dilim"
            if r["age_days"] is not None and r["age_days"] < 14:
                r["tier"] += " · çok yeni: hız tahmini zayıf"
    for r in refs:
        r["tier_pct"] = 0.0
        if r["vpd"] is not None:
            vals = [x["vpd"] for x in groups[age_bucket(r["age_days"])] if x["vpd"] is not None]
            r["tier_pct"] = sum(1 for v in vals if v <= r["vpd"]) / max(1, len(vals))
    return sorted(refs, key=lambda r: (-(r["tier_pct"] if r["vpd"] is not None else -1), -(r["views"] or 0)))


def _extract(vid: str) -> Optional[dict]:
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
                               "socket_timeout": 15}) as y:
            return y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except Exception:  # noqa: BLE001
        return None


def search(query: str, progress: Optional[common.Progress] = None, want: int = 16, budget_s: float = 55.0) -> tuple[list[dict], dict]:
    """(referanslar, ham bilgi). Hicbir video indirmez; yalniz metadata okur."""
    import yt_dlp

    t0 = time.time()
    qs = [query, f"{query} before and after", f"{query} shorts"]
    ids: list[str] = []
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "socket_timeout": 15}) as y:
        for i, q in enumerate(qs):
            if progress:
                progress.set(f"YouTube'da aranıyor ({i + 1}/{len(qs)}): {q}", 8 + 12 * i)
            try:
                res = y.extract_info(f"ytsearch10:{q}", download=False) or {}
            except Exception as exc:  # noqa: BLE001
                log.info("youtube aramasi olmadi: %s", exc)
                continue
            for e in res.get("entries") or []:
                if e.get("id") and e["id"] not in ids:
                    ids.append(e["id"])
    refs: list[dict] = []
    stats = {"aranan": len(ids), "okunan": 0}
    ex = ThreadPoolExecutor(max_workers=8)
    futs = [ex.submit(_extract, v) for v in ids[:want * 2]]
    total = len(futs)
    try:
        for f in as_completed(futs, timeout=max(5.0, budget_s - (time.time() - t0))):
            try:
                info = f.result()
            except Exception:  # noqa: BLE001
                info = None
            if info:
                refs.append(make_ref(info))
                stats["okunan"] += 1
            if progress:
                progress.check()
                progress.set(f"referanslar okunuyor ({stats['okunan']}/{total})", 25 + 30 * stats["okunan"] / max(1, total))
            if len(refs) >= want:
                break
    except TimeoutError:
        log.info("referans okuma suresi doldu (%d/%d)", stats["okunan"], total)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return evaluate(refs), stats


def fetch_transcript(info_url: str, max_words: int = 400) -> Optional[str]:
    """Varsa Ingilizce altyazi metni (en cok max_words kelime). Altyazi yoksa/alinamazsa None."""
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 15}) as y:
            info = y.extract_info(info_url, download=False)
        caps = None
        for src in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
            for k, v in src.items():
                if k.startswith("en"):
                    caps = next((f for f in v if f.get("ext") == "json3"), None)
                    break
            if caps:
                break
        if not caps or not str(caps.get("url", "")).startswith("https://"):
            return None
        host = re.sub(r"^https://([^/]+)/.*", r"\1", caps["url"])
        if not host.endswith("youtube.com"):
            return None
        with urllib.request.urlopen(urllib.request.Request(caps["url"], headers=UA), timeout=20) as r:
            d = json.loads(r.read(3_000_000).decode("utf-8", "replace"))
        words = []
        for ev in d.get("events", []):
            for sg in ev.get("segs") or []:
                t = str(sg.get("utf8") or "").strip()
                if t:
                    words.append(t)
        txt = re.sub(r"\s+", " ", " ".join(words)).strip()
        return " ".join(txt.split()[:max_words]) or None
    except Exception:  # noqa: BLE001
        return None


def add_transcripts(refs: list[dict], top: int = 5, progress: Optional[common.Progress] = None) -> None:
    """En iyi referanslarin altyazisini almayi dener; alinabilirse erisim 'transkript' olur (goruntu analizi DEGIL)."""
    n = 0
    for r in refs:
        if n >= top:
            break
        if not r["captions"] or r["cc"]:
            continue
        n += 1
        if progress:
            progress.check()
            progress.set(f"transkript alınıyor ({n}/{top})", 60 + 4 * n)
        t = fetch_transcript(r["url"])
        if t:
            r["transcript"] = t
            r["access"] = "transkript"
            r["access_note"] = f"Altyazı metni okundu ({len(t.split())} kelime); videonun görüntüsü/sesi analiz edilmedi."
        else:
            r["access_note"] += " Altyazı alınamadı ya da boş."


def title_vocab(refs: list[dict], k: int = 3) -> list[str]:
    """Izlenme kusaginda ust dilimdeki referans basliklarinda en cok gecen ayirt edici kelimeler (baslik onerisi icin)."""
    top = [r for r in refs if r.get("tier_pct", 0) >= 0.5 and r["vpd"] is not None] or refs[:6]
    c: Counter = Counter()
    for r in top:
        for w in set(re.findall(r"[A-Za-z]{4,}", r["title"].lower())):
            if w not in STOP:
                c[w] += 1
    return [w for w, n in c.most_common(k * 3) if n >= 2][:k]
