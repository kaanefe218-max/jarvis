"""Kanal konusu icin YouTube taramasi ve videolarin ICINDEKI anlarin karsilastirilmasi (hicbir sey indirmez).

Tarama : yayin kayitlari, yayin kesitleri, tepki videolari + ayni konuda yeniden kullanima acik (CC BY) videolar; az sonucta ayni konuda genisler.
Anlar  : yorumlardaki zaman damgalari + begenileri, varsa 'en cok tekrar izlenen' grafigi, altyazidaki tepki kumeleri -> aday pencereler;
         her pencere Gemini'ye GORUNTU+SES olarak izletilir. Toplam izlenme yalniz hangi videonun once okunacagini belirler; AN puanina girmez.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from typing import Optional

from . import common, izle, konu_uyum, yt_ara

log = logging.getLogger("jarvis.studio.an_ara")

Q_REF = ["streamer reaction", "stream highlights", "full stream vod", "funny stream moments", "unexpected moment"]
Q_CC = ["stream", "gameplay", "reaction", "what happens if", "details"]
Q_WIDE = ["live stream clip", "npc reaction", "easter egg", "caught on stream", "walkthrough part", "mission"]
Q_TR = ["yayıncı tepkisi", "yayın kesitleri"]
BASE = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 15}
REACT = re.compile(r"\b(oh my god|omg|no way|what the|holy|wait what|are you serious|let's go|bro what|laughter|aga|yok artık|oha|olamaz|inanmıyorum)\b", re.I)
TS = re.compile(r"(?<![\d:])(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?![\d:])")
WIN_PRE, WIN_POST = 45.0, 45.0


def mmss(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def link(vid: str, t: float) -> str:
    return f"https://www.youtube.com/watch?v={vid}&t={int(t)}s"


# ---------------------------------------------------------------- tarama

def _flat(query: str, cc: bool, n: int) -> list[dict]:
    import yt_dlp
    url = ("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query) + "&sp=EgIwAQ%253D%253D") if cc else f"ytsearch{n}:{query}"
    try:
        with yt_dlp.YoutubeDL({**BASE, "extract_flat": True, "playlistend": n}) as y:
            return [e for e in (y.extract_info(url, download=False) or {}).get("entries") or [] if e and len(str(e.get("id") or "")) == 11]
    except Exception as exc:  # noqa: BLE001
        log.info("arama olmadi (%s): %s", query, str(exc)[:90])
        return []


def _info(vid: str) -> Optional[dict]:
    import yt_dlp
    try:
        with yt_dlp.YoutubeDL({**BASE, "noplaylist": True, "getcomments": True,
                               "extractor_args": {"youtube": {"max_comments": ["80", "80", "0", "0"], "comment_sort": ["top"]}}}) as y:
            return y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except Exception as exc:  # noqa: BLE001
        log.info("video okunamadi %s: %s", vid, str(exc)[:90])
        return None


def stamps(comments: list[dict], dur: float) -> list[tuple[float, int]]:
    """Yorumlardaki zaman damgalari (sn, begeni). Yalniz sayi okunur; yorum metni baska hicbir yerde kullanilmaz."""
    out = []
    for c in comments or []:
        for h, m, s in TS.findall(str(c.get("text") or "")):
            t = int(h or 0) * 3600 + int(m) * 60 + int(s)
            if int(s) < 60 and 5 <= t <= dur - 2:
                out.append((float(t), int(c.get("like_count") or 0)))
    return out


def video(info: dict, sub: dict) -> dict:
    dur = float(info.get("duration") or 0)
    r = yt_ara.make_ref(info)
    caps = None
    for src in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        k = next((k for k in src if k.endswith("-orig")), None) or next((k for k in ("en", "tr") if k in src), None)
        if k:
            caps = next((f for f in src[k] if f.get("ext") == "json3"), None)
            break
    ok, why = konu_uyum.check(sub, r["title"], info.get("tags"), info.get("description") or "")
    doubt = konu_uyum.reuse_doubt(r["title"], r["channel"]) if r["cc"] else "lisansı yeniden kullanıma izin vermiyor"
    live = str(info.get("live_status") or "") in ("is_live", "is_upcoming", "post_live")
    return {**r, "duration": dur, "stamps": stamps(info.get("comments") or [], dur), "heatmap": info.get("heatmap") or [],
            "caps_url": (caps or {}).get("url", ""), "ok": ok and dur >= 20 and not live, "why": "canlı yayın sürüyor" if live else why if not ok else "çok kısa" if dur < 20 else why,
            "usable": r["cc"] and not doubt, "doubt": doubt, "lang": info.get("language") or "", "attribution": ""}


def scan(sub: dict, prog: Optional[common.Progress] = None, lang: str = "", want_ref: int = 14, want_cc: int = 20, budget_s: float = 120.0) -> dict:
    """{'videos': [...], 'eliminated': [{title,url,why}], 'queries': [...]}"""
    s = sub["name"]
    seen: dict[str, dict] = {}
    gone: dict[str, dict] = {}
    queries: list[str] = []

    def add(q: str, cc: bool) -> None:
        queries.append(q + (" (CC BY)" if cc else ""))
        for e in _flat(q, cc, 14):
            v = e["id"]
            if v in seen:
                seen[v]["cc"] |= cc
                continue
            t = str(e.get("title") or "")
            if not konu_uyum.match(sub, t):                     # baslikta konu yoksa hic okunmaz: konu disi sizmasin
                gone[v] = {"title": t[:90], "url": "https://www.youtube.com/watch?v=" + v, "why": konu_uyum.check(sub, t)[1]}
                continue
            seen[v] = {"id": v, "cc": cc, "views": int(e.get("view_count") or 0), "dur": float(e.get("duration") or 0), "title": t,
                       "channel": str(e.get("channel") or "")}

    def batch(items: list[tuple[str, bool]], p0: float, p1: float) -> None:
        for i, (q, cc) in enumerate(items):
            if prog:
                prog.set(f"YouTube taranıyor ({i + 1}/{len(items)}): {q}", p0 + (p1 - p0) * i / len(items))
            add(q, cc)

    tr = Q_TR if (lang or "").lower().startswith("t") else []
    batch([(f"{s} {x}", False) for x in Q_REF + tr] + [(f"{s} {x}", True) for x in Q_CC], 3, 18)

    def usable_flat() -> list[dict]:
        return [e for e in seen.values() if e["cc"] and not konu_uyum.reuse_doubt(e["title"], e["channel"]) and (not e["dur"] or e["dur"] >= 20)]
    if len(seen) < 20 or len(usable_flat()) < 8:
        batch([(f"{s} {x}", True) for x in Q_WIDE] + ([(f"{s} {x}", False) for x in Q_WIDE[:3]] if len(seen) < 20 else []), 18, 24)
    refs = sorted((e for e in seen.values() if not e["cc"]), key=lambda e: -e["views"])[:want_ref]
    pool = sorted(usable_flat(), key=lambda e: -e["views"])
    ccs = pool[:want_cc * 3 // 5]
    ccs += [e for e in pool if e not in ccs and (e["dur"] >= 1500 or not e["views"])][:want_cc - len(ccs)]      # yayin kayitlari (uzun) da okunsun
    ccs += sorted((e for e in seen.values() if e["cc"] and e not in ccs), key=lambda e: -e["views"])[:4]
    todo = refs + ccs
    vids: list[dict] = []
    ex = ThreadPoolExecutor(max_workers=8)
    futs = {ex.submit(_info, e["id"]): e for e in todo}
    try:
        for f in as_completed(futs, timeout=budget_s):
            i = f.result()
            if i:
                v = video(i, sub)
                if v["ok"]:
                    vids.append(v)
                else:
                    gone[v["id"]] = {"title": v["title"], "url": v["url"], "why": v["why"]}
            if prog:
                prog.set(f"video verileri ve yorumlar okunuyor ({len(vids)}/{len(todo)})", 24 + 12 * len(vids) / max(1, len(todo)))
    except TimeoutError:
        log.info("video okuma suresi doldu: %d/%d", len(vids), len(todo))
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return {"videos": vids, "eliminated": list(gone.values()), "queries": queries, "found": len(seen) + len(gone)}


# ---------------------------------------------------------------- aday pencereler

def clusters(st: list[tuple[float, int]], gap: float = 12.0) -> list[dict]:
    """Yorum zaman damgalari -> {t, n, likes, w} (guclu once)."""
    out: list[list] = []
    for t, l in sorted(st):
        if out and t - out[-1][-1][0] <= gap:
            out[-1].append((t, l))
        else:
            out.append([(t, l)])
    r = [{"t": g[0][0], "n": len(g), "likes": sum(x[1] for x in g), "w": round(sum(1 + math.log1p(x[1]) for x in g), 2)} for g in out]
    return sorted(r, key=lambda c: -c["w"])


def heat_peaks(hm: list[dict]) -> list[dict]:
    """YouTube 'en cok tekrar izlenen' grafigi (varsa): ilk 15 sn disindaki tepeler."""
    hs = [h for h in hm if h.get("start_time", 0) >= 15]
    if len(hs) < 10:
        return []
    top = sorted(hs, key=lambda h: -float(h.get("value") or 0))[:2]
    return [{"t": float(h["start_time"]), "value": round(float(h.get("value") or 0), 2)} for h in top]


def timed_captions(url: str) -> list[tuple[float, str]]:
    if not url.startswith("https://") or not (urllib.parse.urlparse(url).hostname or "").endswith("youtube.com"):
        return []
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=yt_ara.UA), timeout=15) as r:
            d = json.loads(r.read(12_000_000).decode("utf-8", "replace"))
        return [(ev.get("tStartMs", 0) / 1000, "".join(str(x.get("utf8") or "") for x in ev.get("segs") or []).strip())
                for ev in d.get("events", []) if ev.get("segs")]
    except Exception:  # noqa: BLE001
        return []


def reactions(caps: list[tuple[float, str]], k: int = 2) -> list[float]:
    """Altyazida tepki sozleri (gulme, 'no way'...) en yogun olan yerler."""
    hits = [t for t, x in caps if REACT.search(x)]
    out: list[float] = []
    scored = sorted(hits, key=lambda t: -sum(1 for u in hits if 0 <= u - t <= 20))
    for t in scored:
        if sum(1 for u in hits if 0 <= u - t <= 20) >= 2 and all(abs(t - o) > 90 for o in out):
            out.append(t)
            if len(out) >= k:
                break
    return out


def windows(v: dict, k: int = 2, used: tuple = ()) -> list[dict]:
    """Bir videoda izlenecek araliklar: {a, b, ev}. used: bu kanalda daha once kullanilmis (a, b)."""
    out: list[dict] = []

    def put(t: float, ev: dict) -> None:
        a, b = max(0.0, t - WIN_PRE), min(v["duration"], t + WIN_POST)
        if b - a >= 12 and all(abs(t - o["t"]) > 60 for o in out) and not any(min(b, y) - max(a, x) > 25 for x, y in used):
            out.append({"a": a, "b": b, "t": t, "ev": ev})
    if v["duration"] <= 200:
        return [] if used else [{"a": 0.0, "b": v["duration"], "t": v["duration"] / 2, "ev": {"stamps": clusters(v["stamps"])[:3]}}]
    for h in heat_peaks(v["heatmap"]):
        put(h["t"], {"heat": h["value"]})
    for c in clusters(v["stamps"])[:3]:
        put(c["t"], {"stamps": [c]})
    if len(out) < k and v["caps_url"]:
        for t in reactions(timed_captions(v["caps_url"])):
            put(t, {"tepki_sozu": True})
    if not out and v["duration"] <= 900 and not used:              # sinyal yok ama kisa: tamami izlenir
        out.append({"a": 0.0, "b": v["duration"], "t": v["duration"] / 2, "ev": {}})
    return out[:k]


# ---------------------------------------------------------------- izletme

GORUNTU = {"type": "STRING", "enum": ["kendi_oynayisi", "baskasinin_yayini", "fragman_tv_film", "emin_degilim"],
           "description": "kendi_oynayisi: oyun oynanıyor (karakter/araç/ara sahne, mini harita, menü) ve varsa TEK yayıncının kamerası görünüyor, ya da yükleyen kameraya konuşuyor. "
                          "baskasinin_yayini: birden çok farklı yayıncı, izlenen/tepki verilen bir video penceresi, başka kanal adı/filigranı. fragman_tv_film: resmi fragman, haber, film."}
NOT_OWN = {"baskasinin_yayini": "içinde başkasının yayını görünüyor", "fragman_tv_film": "fragman/TV/film görüntüsü", "emin_degilim": "yükleyenin kendi görüntüsü olduğu doğrulanamadı"}
_S, _N, _B = {"type": "STRING"}, {"type": "NUMBER"}, {"type": "BOOLEAN"}
PROPS = {"konu": {**_B, "description": "kesit gerçekten istenen konudan mı (görüntü/ses)"}, "olay": {**_S, "description": "ne oluyor, Türkçe, en çok 25 kelime"},
         "neden": {**_S, "description": "bu an neden güçlü, Türkçe, küçük harfle başlayan tek cümle, en çok 20 kelime; yalnız görülen/duyulan"},
         "tur": {"type": "STRING", "enum": ["sasirtici_detay", "yayinci_tepkisi", "beklenmedik_gelisme", "komik", "diger"]},
         "zirve_sn": {**_N, "description": "en güçlü anın KESİT BAŞINDAN saniyesi"}, "baglam_sn": {**_N, "description": "anlamak için gereken bağlamın başladığı saniye"},
         "son_sn": {**_N, "description": "tepkinin/sonucun bittiği saniye"}, "guc": {"type": "INTEGER", "description": "0-100: izleyiciyi durdurma gücü (1'er puan hassasiyetle, 5'in katına yuvarlama); sıradan ya da karanlık/anlaşılmaz anlara düşük ver"},
         "tepki": {**_B, "description": "zirveden sonra belirgin tepki ya da sonuç var mı"}, "goruntu": GORUNTU,
         "ucuncu_taraf": {**_S, "description": "YÜKLEYENİN DIŞINDA adı belli bir yayıncı, TV/haber, film, resmi fragman ya da başka kanalın filigranı görülüyorsa adı; yoksa boş"},
         "muzik": {"type": "STRING", "enum": ["yok", "hafif", "belirgin"]}, "uygunsuz": {**_B, "description": "çıplaklık, aşırı kan, nefret söylemi"}}
PROMPT = ("Bir Shorts editörü için bu video kesitini izle (görüntü VE ses). Konu: {konu}. Videonun başlığı: \"{title}\", yükleyen: {kanal}. Kesit, videonun {a}-{b} saniyeleridir. "
          "Kesitteki TEK en güçlü anı seç: şaşırtıcı detay, yayıncının tepkisi ya da beklenmedik gelişme. Tüm saniyeler kesitin BAŞINDAN itibaren sayılır (0 - {d}). "
          "Zirve: olayın gerçekleştiği tam an (tepkinin sonu değil). Başlangıçtan en az 5 saniye sonra olanı tercih et.")


def inspect(v: dict, w: dict, sub: dict) -> Optional[dict]:
    d = w["b"] - w["a"]
    r = izle.watch_url(v["id"], w["a"], w["b"], PROMPT.format(konu=sub["name"], title=v["title"][:90].replace('"', "'"), kanal=v["channel"][:40], a=int(w["a"]), b=int(w["b"]), d=int(d)), PROPS)
    if not r:
        return None
    return moment(v, w, r)


def _f(x, lo: float, hi: float, dflt: float) -> float:
    try:
        return float(min(hi, max(lo, float(x))))
    except (TypeError, ValueError):
        return dflt


def _clean(s, n: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[<>\n\r\t]", " ", str(s or ""))).strip()[:n]


def engagement(v: dict, t: float) -> dict:
    """AN'a ait (zaman damgali) etkilesim: t'nin -15..+6 sn cevresindeki yorum damgalari / tekrar izleme."""
    near = [(x, l) for x, l in v["stamps"] if -15 <= x - t <= 6]
    heat = [float(h.get("value") or 0) for h in v["heatmap"] if h.get("start_time", 0) <= t <= h.get("end_time", 0)]
    return {"stamps": len(near), "likes": sum(l for _x, l in near), "heat": round(heat[0], 2) if heat else None,
            "w": round(min(1.0, sum(1 + math.log1p(l) for _x, l in near) / 10 + (0.5 * heat[0] if heat else 0)), 2)}


def moment(v: dict, w: dict, r: dict, bonus: float = 0.0) -> dict:
    d = w["b"] - w["a"]
    p = _f(r.get("zirve_sn"), 0, d, d / 2)
    t = w["a"] + p
    e = engagement(v, t)
    guc = _f(r.get("guc"), 0, 100, 40)
    doubt = v["doubt"]
    if v["cc"] and not doubt:
        third = _clean(r.get("ucuncu_taraf"), 80)
        if not konu_uyum.own_name(third, v["channel"]):
            doubt = "içinde başkasına ait görüntü var: " + _clean(r.get("ucuncu_taraf"), 80)
        elif r.get("goruntu") in NOT_OWN:
            doubt = NOT_OWN[r["goruntu"]]
        elif r.get("muzik") == "belirgin":
            doubt = "belirgin müzik var; kullanım hakkı doğrulanmadı"
    if r.get("uygunsuz"):
        doubt = doubt or "içerik uygun değil"
    score = round(0.72 * guc + 18 * e["w"] + (6 if r.get("tepki") else 0) + bonus, 1)
    return {"vid": v["id"], "title": v["title"], "channel": v["channel"], "url": v["url"], "t": round(t, 1), "link": link(v["id"], t), "stamp": mmss(t),
            "ctx": round(w["a"] + _f(r.get("baglam_sn"), 0, p, max(0.0, p - 12)), 1), "end": round(w["a"] + _f(r.get("son_sn"), p, d, min(d, p + 12)), 1),
            "konu": r.get("konu") is not False, "olay": _clean(r.get("olay"), 220), "neden": _clean(r.get("neden"), 170), "tur": str(r.get("tur") or "diger"),
            "guc": guc, "eng": e, "score": score, "usable": bool(v["usable"] and not doubt), "doubt": doubt, "duration": v["duration"],
            "license": v["license"], "views": v["views"], "lang": v["lang"], "watched": [round(w["a"], 1), round(w["b"], 1)]}


def evidence(m: dict) -> str:
    """Bir anin zaman damgali kaniti (varsa)."""
    e = m["eng"]
    out = []
    if e["stamps"]:
        out.append(f"{e['stamps']} yorum bu ana zaman damgası vermiş" + (f" ({e['likes']} beğeni)" if e["likes"] else ""))
    if e["heat"] is not None:
        out.append(f"tekrar izleme grafiği {e['heat']:.2f}")
    return ", ".join(out) or "zaman damgalı etkileşim verisi yok; gözleme dayanıyor"


def taken(m: dict, used: Optional[dict]) -> bool:
    """An, bu kanalda daha once kullanilmis bir araligin icinde/hemen yaninda mi? (pencere ortusmesi degil, ZIRVENIN kendisi)"""
    return any(x - 12 <= m["t"] <= y + 12 for x, y in (used or {}).get(m["vid"], ()))


def compare(vids: list[dict], sub: dict, prog: Optional[common.Progress] = None, used: Optional[dict] = None, bonus=None, n_ref: int = 6, n_use: int = 11,
            budget_s: float = 270.0) -> list[dict]:
    """Guclu sinyalli videolarin pencerelerini izletir; puanli anlar (guclu once). Konu disi cikan anlar dusurulur."""
    def sig(v: dict) -> float:
        c = clusters(v["stamps"])
        return (c[0]["w"] if c else 0) + 0.6 * math.log10(1 + (v["views"] or 0)) + (3 if v["heatmap"] else 0)
    refs = sorted((v for v in vids if not v["usable"]), key=lambda v: -sig(v))[:n_ref]
    use = sorted((v for v in vids if v["usable"]), key=lambda v: -sig(v))[:n_use]
    jobs = []
    for v in refs:
        jobs += [(v, w) for w in windows(v, 1)]
    for v in use:
        jobs += [(v, w) for w in windows(v, 2, tuple((used or {}).get(v["id"], ())))]
    out: list[dict] = []
    ex = ThreadPoolExecutor(max_workers=3)
    futs = [ex.submit(inspect, v, w, sub) for v, w in jobs]
    n = 0
    try:
        for f in as_completed(futs, timeout=budget_s):
            n += 1
            if prog:
                prog.set(f"videoların içindeki anlar izleniyor ({n}/{len(jobs)})", 36 + 20 * n / max(1, len(jobs)))
            m = f.result()
            if m and m["konu"] and not taken(m, used):
                if bonus:
                    m["score"] = round(m["score"] + bonus(m), 1)
                out.append(m)
    except TimeoutError:
        log.info("an izleme suresi doldu: %d/%d", n, len(jobs))
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return sorted(out, key=lambda m: -m["score"])


def today() -> str:
    return dt.date.today().isoformat()
