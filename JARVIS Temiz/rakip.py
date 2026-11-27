"""Rakip YouTube kanallari: GERCEK veri (yt-dlp, anahtarsiz, ucretsiz, salt okunur; hicbir sey indirilmez).

Neden (2026-11-27 canli test): "3 rakip kanalin son video izlenmeleri ve tarihleri" istendi; genel web aramasi (research_start)
bu veriyi veremez, rapor yalniz istatistik siteleri ozetledi. Bu arac konu icin YouTube'da arar, farkli kanallari secer ve her
kanalin SON videosunu dogrudan YouTube'dan okur: kanal adi, abone (varsa), son video basligi, yayin tarihi, izlenme, baglanti.
Okunamayan kanal "erisilemedi" diye acikca yazilir (rakam UYDURULMAZ). Sonuc rapor dosyasina yazilir, is defterinde dogrulanir.
Arka planda calisir (canli konusma beklemez); bitince bildirim.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.rakip")
NOTIFY: Optional[Callable[[str], None]] = None        # yoksa studio notifier kullanilir
BUDGET_S = 60.0


def _ydl(flat: bool):
    import yt_dlp
    o = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 15}
    if flat:
        o["extract_flat"] = True
    else:
        o["noplaylist"] = True
    return yt_dlp.YoutubeDL(o)


def search_channels(topic: str, want: int = 3) -> list[dict]:
    """Konu aramasindaki ilk FARKLI kanallar: [{'name','id','url','from_video'}]"""
    out, seen = [], set()
    with _ydl(True) as y:
        res = y.extract_info(f"ytsearch20:{topic}", download=False) or {}
    for e in res.get("entries") or []:
        cid = e.get("channel_id") or ""
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append({"name": e.get("channel") or e.get("uploader") or cid, "id": cid,
                    "url": e.get("channel_url") or f"https://www.youtube.com/channel/{cid}",
                    "from_video": e.get("title") or ""})
        if len(out) >= want + 2:          # yedek: biri okunamazsa siradaki
            break
    return out


def channel_latest(ch: dict) -> dict:
    """Kanalin son videosu (YouTube'dan dogrudan). Hata olursa {'ok': False, 'why'}."""
    r = {**ch, "ok": False, "why": ""}
    try:
        with _ydl(True) as y:
            pl = y.extract_info(ch["url"].rstrip("/") + "/videos", download=False) or {}
        ents = [e for e in (pl.get("entries") or []) if e.get("id")]
        if not ents:
            r["why"] = "kanalda video listesi okunamadı"
            return r
        vid = ents[0]["id"]
        with _ydl(False) as y:
            info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False) or {}
        ud = info.get("upload_date") or ""
        r.update(ok=True, video_title=info.get("title") or ents[0].get("title") or "", video_url=f"https://www.youtube.com/watch?v={vid}",
                 views=info.get("view_count"), date=f"{ud[:4]}-{ud[4:6]}-{ud[6:]}" if len(ud) == 8 else "",
                 subs=info.get("channel_follower_count"), name=info.get("channel") or ch["name"],
                 recent_views=[e.get("view_count") for e in ents[:5] if e.get("view_count") is not None])
    except Exception as exc:  # noqa: BLE001
        r["why"] = re.sub(r"\s+", " ", str(exc))[:140] or type(exc).__name__
    return r


def _n(x) -> str:
    return f"{int(x):,}".replace(",", ".") if isinstance(x, (int, float)) else "veri yok"


def analyze(topic: str, want: int = 3, budget: float = BUDGET_S) -> dict:
    t0 = time.time()
    chans = search_channels(topic, want)
    ex = ThreadPoolExecutor(max_workers=5)
    futs = [ex.submit(channel_latest, c) for c in chans]
    rows = []
    for f, c in zip(futs, chans):
        try:
            rows.append(f.result(timeout=max(3.0, budget - (time.time() - t0))))
        except Exception:  # noqa: BLE001
            rows.append({**c, "ok": False, "why": "zaman aşımı"})
    ex.shutdown(wait=False, cancel_futures=True)
    good = [r for r in rows if r["ok"]][:want]
    bad = [r for r in rows if not r["ok"]]
    return {"topic": topic, "rows": good, "failed": bad, "searched": len(chans)}


def to_markdown(res: dict) -> str:
    L = [f"# Rakip kanallar: {res['topic']}", "",
         f"_Tarih: {dt.datetime.now():%d.%m.%Y %H:%M} · JARVIS · kaynak: YouTube (yt-dlp ile doğrudan okundu, tahmin yok)_", "",
         "| # | Kanal | Abone | Son video | Yayın tarihi | İzlenme |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(res["rows"], 1):
        L.append(f"| {i} | [{r['name']}]({r['url']}) | {_n(r.get('subs'))} | [{r['video_title'][:60]}]({r['video_url']}) | "
                 f"{r.get('date') or 'veri yok'} | {_n(r.get('views'))} |")
    if res["failed"]:
        L += ["", "## Erişilemeyenler (rakam yazılmadı)"]
        L += [f"- {r['name']} ({r['url']}): {r['why']}" for r in res["failed"]]
    L += ["", "Not: abone sayısı YouTube'un yuvarladığı değerdir; izlenme okunduğu andaki sayıdır."]
    return "\n".join(L) + "\n"


def _notify(msg: str) -> None:
    fn = NOTIFY
    if fn is None:
        try:
            from studio.pipeline import STUDIO
            fn = STUDIO.notifier
        except Exception:  # noqa: BLE001
            fn = None
    if fn:
        try:
            fn(msg)
        except Exception:  # noqa: BLE001
            log.exception("rakip bildirimi")


def run_job(topic: str, count: int, jid: int) -> str:
    import arastirma
    import isdefteri
    try:
        res = analyze(topic, count)
        if not res["rows"]:
            msg = (f"Rakip kanal verisi alınamadı (iş #{jid}): {res['searched']} kanal denendi, hiçbiri okunamadı"
                   + (f" ({res['failed'][0]['why']})" if res["failed"] else "") + ". Rakam söyleme.")
            isdefteri.fail(jid, msg)
            return msg
        name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", topic).strip(" .")[:40] or "rakip"
        p = arastirma.report_dir() / f"{dt.datetime.now():%Y-%m-%d_%H-%M} - Rakip kanallar - {name}.md"
        p.write_text(to_markdown(res), encoding="utf-8")
        srcs = [{"title": r["name"], "url": r["video_url"]} for r in res["rows"]]
        v = isdefteri.finish(jid, [str(p)], srcs, summary=f"{len(res['rows'])} kanal okundu, {len(res['failed'])} erişilemedi",
                             min_bytes=100)
        parts = [f"{r['name']}: son video '{r['video_title'][:60]}', {r.get('date') or 'tarih yok'}, {_n(r.get('views'))} izlenme"
                 for r in res["rows"]]
        msg = (f"Rakip kanal analizi bitti (iş #{jid}, YouTube'dan doğrudan okundu): " + " | ".join(parts) + ".")
        if len(res["rows"]) < count:
            msg += f" İstenen {count} kanaldan yalnız {len(res['rows'])} tanesi okunabildi."
        if res["failed"]:
            msg += " Erişilemeyen: " + ", ".join(f"{r['name']} ({r['why'][:60]})" for r in res["failed"][:3]) + "."
        msg += (f" Rapor: {p.name}, klasör {p.parent}." if v["ok"] else f" Rapor dosyası doğrulanamadı: {v['why']}.")
        return msg
    except Exception as exc:  # noqa: BLE001
        log.exception("rakip analizi")
        msg = f"Rakip kanal analizi yapılamadı (iş #{jid}): {str(exc)[:120]}. Rakam söyleme."
        isdefteri.fail(jid, msg)
        return msg


def rakip_kanal(topic: str = "", count: int = 3, **_) -> str:
    topic = (topic or "").strip()
    if len(topic) < 3:
        return "Hangi konu/niş için rakip kanal arayayım? (ör. 'car restoration asmr')"
    count = max(1, min(5, int(count or 3)))
    import isdefteri
    jid = isdefteri.start("rakip", topic)

    def work():
        msg = run_job(topic, count, jid)
        log.info("rakip bitti: %s", msg[:160])
        _notify(msg)
    threading.Thread(target=work, daemon=True, name="rakip-kanal").start()
    return (f"YouTube'dan {count} rakip kanalın gerçek verisini okuyorum (iş #{jid}); bitince söylerim. Henüz rakam yok, "
            "rakam söyleme.")


DECLARATIONS = [{
    "name": "rakip_kanal",
    "description": ("Bir konu/nis icin YouTube'daki rakip kanallarin GERCEK verisi: kanal adi, abone, son video, yayin tarihi, izlenme "
                    "(YouTube'dan dogrudan; arka planda, bitince haber verir). 'Rakip kanallar', 'benzer kanallarin izlenmeleri' "
                    "icin research_start yerine bunu kullan. Konu Ingilizce kanal icin Ingilizce yaz."),
    "parameters": {"type": "OBJECT", "properties": {
        "topic": {"type": "STRING", "description": "Nis / arama ifadesi (ör. 'car restoration asmr')"},
        "count": {"type": "INTEGER", "description": "Kanal sayisi (varsayilan 3)"}}, "required": ["topic"]}}]
HANDLERS = {"rakip_kanal": rakip_kanal}
