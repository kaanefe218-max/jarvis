"""Instagram Reels / YouTube Shorts hazirlayici: konu -> metin -> seslendirme -> altyazi -> dikey video.

JARVIS'e sesle "disiplin hakkinda bir reels hazirla" denince Gemini make_reels aracini cagirir.
Is arka planda calisir; bitince Masaustu\\JARVIS Reels\\<tarih> - <konu> klasoru acilir:
  video.mp4 (1080x1920, 30 fps, altyazili) | seslendirme.mp3 | altyazi.srt | kapak.png |
  metin.txt (baslik, aciklama + hashtag, zamanli metin)
Metin: Gemini (JARVIS'in anahtari). Ses: Edge TTS. Video: Pillow + ffmpeg (imageio-ffmpeg).
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("jarvis.reels")

W, H, FPS = 1080, 1920, 30
MIN_SEC, MAX_SEC, DEFAULT_SEC = 15, 90, 40
KB_PAD = 1.42                      # Ken Burns icin fotografin kadrajdan fazla buyuk olma orani (genis kamera hareketi icin)
# Kamera hareketleri (sahne sirasina gore doner): (zoom baslangic, zoom bitis, yatay kayma, dikey kayma)
# (2026-11-23 "hizli hizli yakinlasip uzaklasiyor" geri bildirimi: eskiden %26-30 zoom + her altyazida %5,5 vurus + titreme = nabiz gibi
# titriyordu. Belgesel/Ken Burns kurali: yavas, yumusak (ease), tek yonlu hareket; hiz sahne uzunluguna gore sabit kalir.)
CAMERA_MOVES = ((1.0, 1.15, 0.0, 0.0), (1.14, 1.0, 1.0, 0.0), (1.0, 1.13, -1.0, -0.6), (1.13, 1.0, 0.0, 1.0),
                (1.0, 1.15, 1.0, 0.0), (1.03, 1.16, 0.0, -1.0))
BEAT_PUNCH = 0.012                 # altyazi parcasinin basinda cok hafif nefes (kadrajin %1,2'si, yavasca soner)
PUNCH_DECAY = 0.30                 # vurusun sonme suresi (sn)
TRANSITION = 0.4                   # sahne gecis suresi (sn)
TRANSITIONS = ("push", "zoom", "wipe", "fade")

TONES = {
    "makara": "esprili, samimi, gunluk konusma dili ama kufursuz; abartili benzetmeler ve kucuk bir punchline",
    "ciddi": "net, guven veren, ogretici; gereksiz espri yok",
    "motivasyon": "enerjik, tempolu, izleyiciyi harekete geciren",
    "hikaye": "kisa bir hikaye ya da karakter uzerinden anlatim, sonda ders",
    "bilgi": "merak uyandiran ilginc bilgiler, 'bunu biliyor muydun' tadinda, sade ve dogru",
}
_TONE_WORDS = [
    ("makara", "makara"), ("komik", "makara"), ("eğlenceli", "makara"), ("esprili", "makara"),
    ("ciddi", "ciddi"), ("motivasyon", "motivasyon"), ("motive", "motivasyon"),
    ("hikaye", "hikaye"), ("hikâye", "hikaye"), ("bilgi", "bilgi"), ("ilginç", "bilgi"),
]
# accent RGB, background top, background bottom
THEMES = {
    "makara": ((255, 196, 0), (38, 10, 58), (120, 20, 90)),
    "ciddi": ((0, 229, 255), (4, 12, 28), (8, 40, 70)),
    "motivasyon": ((255, 90, 40), (30, 6, 6), (110, 30, 10)),
    "hikaye": ((255, 210, 120), (10, 24, 30), (20, 70, 70)),
    "bilgi": ((120, 255, 170), (4, 20, 24), (10, 60, 60)),
}
VOICES = {"ahmet": "tr-TR-AhmetNeural", "emel": "tr-TR-EmelNeural"}

_lock = threading.RLock()
_KEY = ""
_NOTIFY = None   # bitince JARVIS penceresine mesaj yazan fonksiyon
JOB: dict[str, Any] = {}          # the current / last job
LAST_IDEAS: list[str] = []
_cancel = threading.Event()


class Cancelled(Exception):
    pass


def configure(key: str, notify=None) -> None:
    """JARVIS acilirken cagirir: Gemini anahtari ve bitis bildirimi."""
    global _KEY, _NOTIFY
    _KEY, _NOTIFY = key, notify


# ================================================================ paths / helpers

def shorts_root() -> Path:
    override = os.environ.get("JARVIS_REELS_DIR") or os.environ.get("JARVIS_SHORTS_DIR")
    if override:
        root = Path(override)
    else:
        home = Path.home()
        cands = []
        onedrive = os.environ.get("OneDrive")
        if onedrive:
            cands += [Path(onedrive) / "Masaüstü", Path(onedrive) / "Desktop"]
        cands += [home / "Desktop", home / "Masaüstü", home / "OneDrive" / "Masaüstü", home / "OneDrive" / "Desktop"]
        desktop = next((p for p in cands if p.is_dir()), home)
        root = desktop / "JARVIS Reels"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_name(text: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", text).strip(" .")
    return (re.sub(r"\s+", " ", name)[:48] or "shorts").strip(" .")


def _tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def _tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def _open_path(path: Path) -> None:
    if os.environ.get("JARVIS_SHORTS_NO_OPEN"):
        return
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


# Gozlemciler (or. Neural System V9 ajan agi): fn(jeton, olay, **alanlar); olay: start | phase | progress | end. Hatasi isi bozmaz.
OBSERVERS: list = []


def _tell(event: str, **f) -> None:
    token = JOB.get("_token") or ""
    for fn in list(OBSERVERS):
        try:
            fn(token, event, **f)
        except Exception:  # noqa: BLE001
            log.debug("reels gozlemcisi hata verdi", exc_info=True)


def _stage(stage: str, **kw: Any) -> None:
    if _cancel.is_set():
        raise Cancelled()
    with _lock:
        changed = JOB.get("stage") != stage
        JOB.update(stage=stage, **kw)
    if JOB.get("_token"):
        _tell("phase" if changed else "progress", stage=stage, pct=kw.get("progress"))


# ================================================================ language model

def _strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


RETRY_WAITS = (4, 8, 15, 25, 40)   # Google "yogun" (503/504) derse tur arasi bekleme (sn); toplam 6 tur (arka plan isi, sabirli)


def _transient(exc: object) -> bool:
    """Gecici hata mi (Google yogun, zaman asimi, kota dalgalanmasi)? 404/guvenlik filtresi/bos cevap gecici degildir."""
    msg = (type(exc).__name__ + " " + str(exc)).lower()
    if "404" in msg or "not_found" in msg or "not found" in msg:
        return False
    return any(x in msg for x in ("503", "unavailable", "504", "deadline", "429", "resource_exhausted", "quota", "overloaded",
                                  "timed out", "timeout", "connect", "disconnected", "reset"))


def _quota(exc: object) -> bool:
    """Ucretsiz kota/dakika siniri (429): saniyeler icinde duzelmez, ayni cagrida o modele tekrar gidilmez."""
    msg = (type(exc).__name__ + " " + str(exc)).lower()
    return "429" in msg or "resource_exhausted" in msg or "quota" in msg


def llm(prompt: str, temperature: float = 0.9, quick: bool = False) -> str:
    """Metni Gemini yazar (JARVIS'in anahtariyla, ucretsiz katmandaki metin modelleri).
    Google gecici olarak yogunsa (503/504) tum modeller birlikte dusebilir: vazgecmeden once bekleme araliklarla birkac tur denenir.
    Kotasi dolan (429) modellere ayni cagrida tekrar gidilmez. quick=True: ek/isteğe bagli cagrilar icin tek tur, en fazla 3 model,
    15 sn sinir (kota ve sure harcamaz; olmazsa hemen vazgecilir)."""
    key = _KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtari yok.")
    from google import genai
    from google.genai import types

    try:  # kota yuzunden beklemeye takilmasin: 40 sn sinir, otomatik tekrar yok
        opts = types.HttpOptions(timeout=40_000, retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001 - eski SDK
        opts = types.HttpOptions(timeout=40_000)
    client = genai.Client(api_key=key, http_options=opts)
    import modeller
    errors: list = []
    quota_dead: set = set()
    rounds = 1 if quick else len(RETRY_WAITS) + 1
    for rnd in range(rounds):
        if rnd == 0:
            models = modeller.text_models(extra_first=os.environ.get("JARVIS_REELS_MODEL", ""), limit=3 if quick else None)
        else:   # soguma suresindeki (20 dk) modeller de yeniden denenir (yogunluk gecer), kotasi dolanlar denenmez
            models = [m for m in modeller.BEST[:2] + modeller.LITE if "gemini-2.5" not in m and m not in quota_dead]
            if not models:
                break
        transient = False
        for model in models:
            t0 = time.time()
            try:
                cfg = dict(temperature=temperature,
                           automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
                try:        # yavas/yogun "en iyi" modeller 12 sn'de birakilir (eskiden her biri 40 sn bekliyor, tek isi dakikalar surebiliyordu)
                    cfg["http_options"] = types.HttpOptions(timeout=modeller.attempt_timeout(model, 15_000 if quick else 40_000))
                except Exception:  # noqa: BLE001 - eski SDK: istemcinin 40 sn sinirina kalir
                    pass
                resp = client.models.generate_content(model=model, contents=prompt,
                                                      config=types.GenerateContentConfig(**cfg))
                text = _strip_think(str(getattr(resp, "text", "") or ""))
                if text:
                    modeller.mark_ok(model)
                    log.info("metin yazildi: %s (%.1f sn)", model, time.time() - t0)
                    return text
                errors.append(f"{model}: bos cevap")
            except Exception as exc:  # noqa: BLE001 - siradaki modeli dene
                modeller.mark_failed(model, exc)
                if _quota(exc):
                    quota_dead.add(model)
                transient = transient or (_transient(exc) and not _quota(exc))
                log.info("metin modeli olmadi: %s (%.1f sn) %s", model, time.time() - t0, str(exc)[:150])
                errors.append(f"{model}: {str(exc)[:80]}")
        if not transient or rnd == rounds - 1:
            break
        wait = RETRY_WAITS[rnd]
        _stage(f"Gemini yoğun, tekrar deniyorum ({rnd + 2}/{rounds})")
        log.info("tum metin modelleri mesgul; %s sn sonra tekrar (%s/%s)", wait, rnd + 2, rounds)
        if _cancel.wait(wait):
            raise Cancelled()
    log.warning("metin yazilamadi: %s", errors)
    busy = any("503" in e or "504" in e or "UNAVAILABLE" in e.upper() or "DEADLINE" in e.upper() for e in errors)
    quota = bool(quota_dead) or any("429" in e or "RESOURCE_EXHAUSTED" in e.upper() for e in errors)
    if quota and busy:
        raise RuntimeError("Gemini şu an hem yoğun hem ücretsiz kotası dolu görünüyor; birkaç dakika (kota dakikalıksa) ya da yarın tekrar dene.")
    if quota:
        raise RuntimeError("Gemini ücretsiz kotası dolu görünüyor; biraz bekleyip tekrar dene (kota dakikalık ya da günlük olabilir).")
    if busy:
        raise RuntimeError("Gemini şu an çok yoğun (Google tarafında); birkaç dakika sonra tekrar dene.")
    raise RuntimeError("Gemini metin yazamadı (anahtar ya da kota sorunu olabilir).")


def script_prompt(topic: str, tone: str, seconds: int, brief: Optional[dict] = None) -> str:
    words = int(seconds * 2.3)  # Turkce seslendirme ~2.3 kelime/sn
    try:
        import viral
        viral_rules, lo_hi = viral.rules_for_prompt(seconds), viral.scene_target(seconds)
        extra = viral.brief_for_prompt(brief)
    except Exception:  # noqa: BLE001 - viral modulu bozuksa eski istem kullanilir
        viral_rules, lo_hi, extra = "", (5, 8), ""
    return f"""Sen viral Instagram Reels / YouTube Shorts metinleri yazan bir Turk icerik yazarisin.

KONU: {topic}
TON: {TONES.get(tone, TONES['makara'])}
SURE: yaklasik {seconds} saniye, TOPLAM en fazla {words} kelime seslendirme.
{extra}
KURALLAR:
- Ilk cumle izleyiciyi 2 saniyede durduran bir KANCA olsun.
- Kisa cumleler, dogal ve akici Turkce. Seslendirilecegi icin emoji, madde isareti, parantez kullanma.
- GERCEKLIK (kesin): yalniz bilimsel/tarihsel olarak kabul gormus bilgileri yaz. Komplo teorisi, "gizli giris", "kayip medeniyet",
  dogrulanmamis ya da tartismali iddia ve uydurma rakam YAZMA; emin olmadigin cumleyi hic yazma. Merak uyandir ama YANILTMA
  (kanca gercek ve sasirtici bir bilgiyle olsun). "Dunyanin en buyugu/ilk/tek" gibi ustunluk iddialarini yalniz %100 eminsen
  yaz (ornek hata: Vostok "dunyanin en buyuk golu" DEGIL, en buyuk buzul alti goller arasinda); emin degilsen "en buyuklerinden"
  gibi guvenli soyle ya da cikar. "Devasa", "binlerce" gibi olculeri abartma.
- Bilgi dogru olsun; finans/saglik konularinda kesin vaat verme, uydurma istatistik verme.
- Sonda akilda kalan bir kapanis ve kisa bir takip/yorum/gonderme cagrisi olsun.
- {lo_hi[0]} ile {lo_hi[1]} arasi sahne yaz. Her sahnenin "ekran" alani ekranda buyuk yazacak 1-4 kelimelik baslik.
- Her sahnenin "emoji" alani, o sahneyi gorsel olarak anlatan TEK bir emoji olsun (ekranda buyuk, hareketli ikon
  olarak cikacak). Sahneden sahneye farkli, konuyla ilgili ve basit emojiler sec (ornek: para -> 💰, zaman -> ⏰).
- Her sahnenin "foto" alani, o sahne icin GERCEK bir fotograf aratacak 2-4 kelimelik INGILIZCE arama ifadesi olsun.
  Somut, gorsel bir sey yaz (nesne, yer, hayvan, insan eylemi; ornek: "coffee beans", "vintage car", "busy street");
  soyut kavram, kisi adi, marka ya da yazi iceren sey yazma. Her sahnenin ifadesi farkli olsun.

{viral_rules}
SADECE asagidaki JSON'u yaz, baska hicbir sey yazma:
{{"baslik": "en fazla 60 karakter, merak uyandiran baslik; konuyla ve sahnelerle birebir uyumlu olsun (Antarktika=GUNEY, yanlis yon/yer yazma); Turkce karakterleri (ç ğ ı ö ş ü İ) DOGRU yaz, ASCII'ye cevirme",
 "sahneler": [{{"metin": "seslendirilecek cumle(ler)", "ekran": "KISA BASLIK", "emoji": "💡", "foto": "coffee beans"}}],
 "aciklama": "1-2 cumlelik video aciklamasi",
 "hashtagler": ["#reels", "#..."]}}
"""


def _extract_json(text: str) -> Optional[dict]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                esc = (c == "\\" and not esc)
                if c == '"' and not esc:
                    in_str = False
                elif c != "\\":
                    esc = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    return None


def _clean_line(s: str) -> str:
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)|[*#_`>•]", " ", s)
    s = re.sub(r"^\s*(kanca|metin|sahne\s*\d*|\d+[.)-])\s*[:.-]?\s*", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" -–")


def normalize_script(obj: Optional[dict], raw: str, topic: str) -> dict:
    """Turn whatever the model returned into {title, scenes[{text, screen}], description, tags}."""
    scenes: list[dict] = []
    if obj:
        for s in obj.get("sahneler") or obj.get("scenes") or []:
            if isinstance(s, str):
                s = {"metin": s}
            if not isinstance(s, dict):
                continue
            text = _clean_line(str(s.get("metin") or s.get("text") or ""))
            if text:
                scenes.append({"text": text, "screen": _clean_line(str(s.get("ekran") or s.get("screen") or ""))[:40],
                               "emoji": str(s.get("emoji") or s.get("simge") or "")[:8],
                               "photo_q": re.sub(r"\s+", " ", str(s.get("foto") or s.get("photo") or "")).strip()[:60]})
    if not scenes:  # free text fallback: one scene per sentence pair
        body = re.sub(r"(?im)^\s*(baslik|başlık|aciklama|açıklama|hashtag\w*)\s*:.*$", "", raw)
        sentences = [x for x in (_clean_line(p) for p in re.split(r"(?<=[.!?])\s+|\n+", body)) if len(x) > 3]
        for i in range(0, len(sentences), 2):
            scenes.append({"text": " ".join(sentences[i:i + 2]), "screen": ""})
    if not scenes:
        raise RuntimeError("Dil modeli kullanilabilir bir metin yazmadi.")
    title = _clean_line(str((obj or {}).get("baslik") or (obj or {}).get("title") or "")) or topic
    tags = (obj or {}).get("hashtagler") or (obj or {}).get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    tags = ["#" + re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", str(t)) for t in tags if str(t).strip("# ")]
    for must in ("#shorts", "#reels"):
        if must not in [t.lower() for t in tags]:
            tags.insert(0, must)
    return {"title": title[:90], "scenes": scenes[:12],
            "description": _clean_line(str((obj or {}).get("aciklama") or (obj or {}).get("description") or "")),
            "tags": list(dict.fromkeys(tags))[:10]}


def write_script(topic: str, tone: str, seconds: int, research: bool = True) -> dict:
    """Senaryo: viral oyun kitabi kurallari + (varsa) konunun internetteki guncel acilari -> taslak -> puanla -> eksik varsa bir kez duzelt."""
    brief = None
    if research:
        try:
            import viral
            _stage("internette viral analiz", progress=2)
            brief = viral.live_brief(topic)
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - analiz olmadan da yazilir
            log.info("viral analiz atlandi: %s", str(exc)[:100])
    prompt = script_prompt(topic, tone, seconds, brief)
    raw = llm(prompt)
    obj = _extract_json(raw)
    if obj is None:  # small local models sometimes chat first; ask once more for JSON only
        raw2 = llm(prompt + "\nONEMLI: Cevabin { ile baslayip } ile bitsin.", 0.6)
        obj, raw = _extract_json(raw2), raw2
    sc = normalize_script(obj, raw, topic)
    try:
        import viral
        rev = viral.review(sc, seconds)
        if rev["score"] < 75 and rev["advice"]:
            log.info("senaryo viral skoru %s; duzeltiliyor: %s", rev["score"], rev["advice"])
            _stage("senaryo iyileştiriliyor")
            try:
                obj2 = _extract_json(llm(viral.improve_prompt(sc, rev, seconds), 0.7, quick=True))
                sc2 = normalize_script(obj2, "", topic) if obj2 else None
                if sc2:
                    rev2 = viral.review(sc2, seconds)
                    if rev2["score"] > rev["score"]:
                        sc, rev = sc2, rev2
            except Cancelled:
                raise
            except Exception as exc:  # noqa: BLE001 - ilk taslakla devam
                log.info("senaryo iyilestirilemedi: %s", str(exc)[:100])
        sc["viral"] = {"score": rev["score"], "text": viral.analysis_text(rev, brief), "brief": brief}
        log.info("senaryo viral skoru: %s/100", rev["score"])
    except Cancelled:
        raise
    except Exception:  # noqa: BLE001
        log.exception("viral puanlama")
    assign_emojis(sc["scenes"], tone)
    return sc


def assign_emojis(scenes: list[dict], tone: str) -> None:
    """Her sahneye animasyonlu ikon: modelin emojisi gecerliyse o, degilse metinden/tondan turetilir."""
    try:
        import reels_anim
    except Exception:  # noqa: BLE001 - animasyon modulu yoksa video sadece yazili olur
        return
    for s in scenes:
        s["emoji"] = reels_anim.pick_emoji(s.get("emoji"), s.get("text", ""), s.get("screen", ""), tone)


def ideas(topic: str = "") -> list[str]:
    prompt = ("Instagram Reels / YouTube Shorts icin Turkce, viral olabilecek 5 video fikri yaz"
              + (f", konu: {topic}" if topic else ", farkli konulardan") +
              ". Her fikir tek satir, en fazla 12 kelime, numarasiz ve aciklamasiz olsun. "
              "SADECE JSON dizisi yaz: [\"fikir 1\", \"fikir 2\", ...]")
    raw = llm(prompt, 1.0)
    found: list[str] = []
    m = re.search(r"\[.*\]", raw, flags=re.S)
    if m:
        try:
            found = [str(x).strip() for x in json.loads(m.group(0)) if str(x).strip()]
        except ValueError:
            found = []
    if not found:
        found = [_clean_line(x) for x in raw.splitlines() if len(_clean_line(x)) > 5]
    return found[:5]


# ================================================================ voice (Edge TTS)

_BR = {True: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
       False: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def mp3_duration(data: bytes) -> float:
    """Length of MPEG audio layer III data in seconds (frame walk, no decoder needed)."""
    i, total, n = 0, 0.0, len(data)
    if data[:3] == b"ID3" and n > 10:
        i = 10 + ((data[6] & 0x7F) << 21 | (data[7] & 0x7F) << 14 | (data[8] & 0x7F) << 7 | (data[9] & 0x7F))
    while i + 4 <= n:
        b1, b2 = data[i + 1], data[i + 2]
        if data[i] != 0xFF or (b1 & 0xE0) != 0xE0:
            i += 1
            continue
        ver, layer = (b1 >> 3) & 3, (b1 >> 1) & 3
        bri, sri, pad = (b2 >> 4) & 15, (b2 >> 2) & 3, (b2 >> 1) & 1
        if ver == 1 or layer != 1 or bri in (0, 15) or sri == 3:
            i += 1
            continue
        mpeg1 = ver == 3
        sr = _SR[ver][sri]
        flen = (144 if mpeg1 else 72) * _BR[mpeg1][bri] * 1000 // sr + pad
        if flen < 4:
            i += 1
            continue
        total += (1152 if mpeg1 else 576) / sr
        i += flen
    return total


def tts_edge(text: str, voice: str, rate: str = "+6%") -> tuple[bytes, list[tuple[str, float, float]]]:
    """Edge TTS: (mp3, [(kelime, basla_sn, bit_sn)]). Kelime zamanlari servisin WordBoundary olaylarindan gelir."""
    import asyncio

    import edge_tts

    async def fetch():
        buf, marks = bytearray(), []
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        except TypeError:   # eski surum: kelime zamani yok
            comm = edge_tts.Communicate(text, voice, rate=rate)
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                buf += chunk["data"]
            elif chunk.get("type") == "WordBoundary":
                s = float(chunk.get("offset", 0)) / 1e7
                marks.append((str(chunk.get("text", "")), s, s + float(chunk.get("duration", 0)) / 1e7))
        return bytes(buf), marks

    box: dict = {}

    def runner() -> None:  # own loop: we may be called from a thread that has one
        try:
            box["v"] = asyncio.run(fetch())
        except BaseException as exc:  # noqa: BLE001
            box["e"] = exc

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    t.join(120)
    if "e" in box:
        raise box["e"]
    if not box.get("v") or not box["v"][0]:
        raise RuntimeError("Seslendirme bos dondu.")
    return box["v"]


def tts_mp3(text: str, voice: str, rate: str = "+6%") -> bytes:
    return tts_edge(text, voice, rate)[0]


def voice_scenes(scenes: list[dict], voice: str) -> tuple[bytes, list[float]]:
    """Eski arayuz (yalniz Edge, kelime zamansiz); narrate() kullanilir."""
    audio, durations = bytearray(), []
    for k, s in enumerate(scenes):
        _stage("seslendiriliyor", progress=int(100 * k / len(scenes)))
        mp3 = tts_mp3(s["text"], voice)
        audio += mp3
        durations.append(max(0.6, mp3_duration(mp3)))
    return bytes(audio), durations


def _gemini_voice() -> str:
    env = os.environ.get("JARVIS_REELS_VOICE", "").strip()
    if env:
        return env
    try:
        import router

        return str(router.setting_get("reels_voice", "") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def narrate_edge(scenes: list[dict], voice: str) -> dict:
    audio, durations, words, t = bytearray(), [], [], 0.0
    for k, s in enumerate(scenes):
        _stage("seslendiriliyor", progress=int(100 * k / len(scenes)))
        mp3, marks = tts_edge(s["text"], voice)
        d = max(0.6, mp3_duration(mp3))
        toks = s["text"].split()
        if len(marks) == len(toks):   # servis kelimeleri bizimkilerle ayni sayida: gercek zamanlar
            w = [{"t": tok, "s": round(t + ms, 3), "e": round(t + max(me, ms + 0.05), 3)}
                 for tok, (_, ms, me) in zip(toks, marks)]
        else:                          # sayi tutmadi (sayilar, birlesik sozcukler): orantili tahmin
            w = [{"t": tok, "s": round(t + a, 3), "e": round(t + b, 3)}
                 for tok, (a, b) in zip(toks, _estimate(toks, d))]
        words.append(w)
        audio += mp3
        durations.append(d)
        t += d
    return {"audio": bytes(audio), "ext": "mp3", "durations": durations, "words": words, "engine": "edge"}


def _estimate(toks: list[str], dur: float) -> list[tuple[float, float]]:
    try:
        import reels_ses

        return reels_ses.estimate_times(toks, dur)
    except Exception:  # noqa: BLE001
        total = float(sum(len(w) + 2 for w in toks)) or 1.0
        out, t = [], 0.0
        for w in toks:
            d = dur * (len(w) + 2) / total
            out.append((t, t + d))
            t += d
        return out


def narrate(scenes: list[dict], tone: str, edge_voice: str) -> dict:
    """Seslendirme: once dogal Gemini TTS (anahtar varsa), olmazsa Edge TTS. Donus:
    {"audio": bayt, "ext": "wav"|"mp3", "durations": [...], "words": [[{"t","s","e"}]], "engine": ...}"""
    key = _KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    engine = os.environ.get("JARVIS_REELS_TTS", "gemini").lower()
    ses = None
    if key and engine != "edge":
        try:
            import reels_ses as ses
        except Exception as exc:  # noqa: BLE001
            log.warning("reels_ses yuklenemedi: %s", exc)
    if ses is not None:
        try:
            _stage("seslendiriliyor", progress=0)
            res = ses.narrate_gemini(scenes, tone, _gemini_voice(), key, _cancel,
                                     progress=lambda p: _stage("seslendiriliyor", progress=p))
            res["audio"], res["ext"] = res.pop("wav"), "wav"
            return res
        except ses.Cancelled:
            raise Cancelled()
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - kota/ag: tek ses tutarli kalsin diye hepsini Edge ile yap
            log.warning("gemini seslendirme olmadi, Edge TTS'e dusuluyor: %s", exc)
    return narrate_edge(scenes, edge_voice)


# ================================================================ subtitles

def caption_chunks(text: str, start: float, dur: float, max_words: int = 3) -> list[dict]:
    """Split a scene into short caption chunks timed in proportion to their length."""
    words = text.split()
    groups: list[list[str]] = []
    cur: list[str] = []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.!?,;:]$", w):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    weights = [sum(len(w) for w in g) + 2 * len(g) for g in groups] or [1]
    total = float(sum(weights))
    out, t = [], start
    for g, wgt in zip(groups, weights):
        d = dur * wgt / total
        out.append({"text": " ".join(g).strip(" ,;:"), "start": t, "end": t + d})
        t += d
    return out


def group_words(words: list[dict], max_words: int = 3, max_chars: int = 20) -> list[list[dict]]:
    """Kelime zamanli listeyi okunakli altyazi gruplarina bol: en fazla 3 kelime/20 harf, noktalamada biter,
    tek kisa kelime ayri kalmaz."""
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and (len(cur) >= max_words or sum(len(x["t"]) + 1 for x in cur) + len(w["t"]) > max_chars):
            groups.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.!?,;:…]$", w["t"]):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out: list[list[dict]] = []
    for g in groups:   # sondaki tek kisa kelimeyi (de, mi, bu...) onceki gruba kat
        if out and len(g) == 1 and len(g[0]["t"]) <= 3 and len(out[-1]) < 4 and not re.search(r"[.!?]$", out[-1][-1]["t"]):
            out[-1].append(g[0])
        else:
            out.append(g)
    return out


def chunks_from_words(words: list[dict], scene_end: float) -> list[dict]:
    """Kelime zamanlarindan altyazi parcalari; her parca kelime listesini tasir (karaoke vurgusu icin)."""
    groups = group_words(words)
    out = []
    starts = [max(0.0, g[0]["s"] - 0.04) for g in groups]
    for gi, g in enumerate(groups):
        start = starts[gi]
        nxt = starts[gi + 1] if gi + 1 < len(groups) else None
        # bir sonraki parca yakinsa ona kadar (cakisma/bosluk yok), uzaksa (duraklama) konusma bitince biraz sonra kapan
        end = nxt if nxt is not None and nxt - g[-1]["e"] < 0.5 else min(scene_end, g[-1]["e"] + 0.3)
        out.append({"text": " ".join(x["t"] for x in g).strip(" ,;:"), "start": start, "end": max(end, start + 0.2),
                    "words": [{"t": x["t"].strip(" ,;:"), "s": x["s"], "e": x["e"]} for x in g]})
    return out


def _fill_word_times(chunk: dict) -> dict:
    """Kelime zamani olmayan parcaya (eski yol) orantili kelime zamani koy; vurgu yine calissin."""
    if "words" not in chunk:
        toks = chunk["text"].split() or [chunk["text"]]
        total = float(sum(len(w) + 1 for w in toks))
        t, words = chunk["start"], []
        for w in toks:
            d = (chunk["end"] - chunk["start"]) * (len(w) + 1) / total
            words.append({"t": w, "s": t, "e": t + d})
            t += d
        chunk["words"] = words
    return chunk


def build_timeline(scenes: list[dict], durations: list[float],
                   words: Optional[list[list[dict]]] = None) -> tuple[list[dict], list[dict]]:
    """Sahne araliklari + altyazi parcalari. `words` (sahne basina kelime zamanlari, mutlak sn) verilirse altyazi
    gercek zamanlardan, verilmezse metne orantili tahminden uretilir."""
    chunks, spans, t = [], [], 0.0
    for idx, (s, d) in enumerate(zip(scenes, durations)):
        spans.append({"start": t, "end": t + d, "screen": s.get("screen", ""), "index": idx,
                      "emoji": s.get("emoji", ""), "photo": s.get("photo", ""),
                      "focus": s.get("photo_focus") or (0.5, 0.5)})
        if words is not None and idx < len(words) and words[idx]:
            chunks += chunks_from_words(words[idx], t + d)
        else:
            chunks += caption_chunks(s["text"], t, d)
        t += d
    return [_fill_word_times(c) for c in chunks], spans


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def to_srt(chunks: list[dict]) -> str:
    return "\n".join(f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n{c['text']}\n"
                     for i, c in enumerate(chunks, 1))


# ================================================================ rendering (Pillow)

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\calibrib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font(size: int):
    from PIL import ImageFont

    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _text_block(text: str, size: int, max_w: int, fill, stroke=(0, 0, 0), accent=None,
                stroke_w: int = 10, max_lines: int = 3, hi: Optional[int] = None):
    """RGBA image of centred, outlined, wrapped text. The longest word gets the accent colour
    (hi verilirse hi. kelime: karaoke vurgusu)."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    while True:
        font = _font(size)
        lines = _wrap(probe, text, font, max_w)
        widest = max((probe.textlength(w, font=font) for w in text.split()), default=0)
        if (len(lines) <= max_lines and widest <= max_w) or size <= 40:
            break
        size -= 6
    asc, desc = font.getmetrics()
    lh = asc + desc + 8
    pad = stroke_w + 6
    width = int(max(probe.textlength(l, font=font) for l in lines)) + 2 * pad
    img = Image.new("RGBA", (max(width, 8), lh * len(lines) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    key = max(text.split(), key=len) if accent and hi is None and text.split() else None
    wi = 0
    for n, line in enumerate(lines):
        x = (img.width - d.textlength(line, font=font)) / 2
        y = pad + n * lh
        for w in line.split(" "):
            on = accent and ((hi is not None and wi == hi) or (key is not None and w == key))
            d.text((x, y), w, font=font, fill=accent if on else fill, stroke_width=stroke_w, stroke_fill=stroke)
            x += d.textlength(w + " ", font=font)
            wi += 1
    return img


def make_background(theme: tuple, height: int):
    """Tall, slowly scrolled backdrop: gradient, soft light blobs, faint HUD grid, vignette."""
    import numpy as np
    from PIL import Image

    accent, top, bottom = (np.array(c, dtype=np.float32) for c in theme)
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
    img = top * (1 - y) + bottom * y
    img = np.broadcast_to(img, (height, W, 3)).copy()
    rng = np.random.default_rng(42)
    yy, xx = np.mgrid[0:height:4, 0:W:4].astype(np.float32)
    glow = np.zeros_like(yy)
    for _ in range(7):
        cx, cy = rng.uniform(0, W), rng.uniform(0, height)
        r = rng.uniform(180, 420)
        glow += rng.uniform(0.25, 0.6) * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))
    glow = np.kron(np.clip(glow, 0, 1), np.ones((4, 4), dtype=np.float32))[:height, :W, None]
    img = img + glow * accent * 0.45
    img[::90, :, :] += accent * 0.06
    img[:, ::90, :] += accent * 0.06
    vx = np.linspace(-1, 1, W, dtype=np.float32)[None, :, None]
    img *= 1 - 0.35 * vx ** 2
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


class Renderer:
    def __init__(self, title: str, chunks: list[dict], spans: list[dict], total: float, tone: str):
        from PIL import Image

        self.theme = THEMES.get(tone, THEMES["ciddi"])
        self.accent = self.theme[0]
        self.total = max(total, 0.1)
        self.bg = make_background(self.theme, int(H * 1.5))
        self.chunks, self.spans = chunks, spans
        self.starts = [c["start"] for c in chunks]
        self.span_starts = [s["start"] for s in spans]
        self.cap_cache: dict[int, list] = {}
        self.head_cache: dict[int, Any] = {}
        self.title_text = title
        self.title = _text_block(title, 74, W - 160, (255, 255, 255), accent=self.accent, stroke_w=8, max_lines=4)
        self.Image = Image
        self.motion = None   # hareketli gorsel katmani (reels_anim); yuklenemezse video eskisi gibi sadece yazili olur
        # SADE (varsayilan, kullanici karari 2026-11-24: "emoji falan koymasin, sadece alt yazi olsun ekranda asagida"):
        # emoji/ikon, parcacik, baslik yazilari, isik suprulmesi YOK; yalniz arka plan (foto/gradyan) + altta altyazi.
        # JARVIS_REELS_FANCY=1 eski suslu videoyu geri getirir.
        self.minimal = os.environ.get("JARVIS_REELS_FANCY") != "1"
        if os.environ.get("JARVIS_REELS_STATIC") != "1" and not self.minimal:
            try:
                import reels_anim

                emojis = [str(s.get("emoji") or "") for s in spans]
                self.motion = reels_anim.Motion(self.accent, spans, emojis, [c["start"] for c in chunks])
            except Exception as exc:  # noqa: BLE001
                log.warning("reels animasyonu kapali (%s): video sadece yazili uretilecek", exc)
        # gercek fotograflar (reels_foto) ve sahne gecisleri
        self.photos = [str(s.get("photo") or "") for s in spans]
        self.has_photos = any(p and os.path.isfile(p) for p in self.photos)
        self.src_cache: dict[int, Any] = {}
        self._shade_mask = None
        self.transitions = (self.motion is not None or self.has_photos) and os.environ.get("JARVIS_REELS_STATIC") != "1"
        self.trans_kinds = ("fade",) if self.minimal else TRANSITIONS

    # ---- gercek fotograf: Ken Burns (yavas yakinlasma/uzaklasma + kayma), okunur olsun diye karartma
    def _scene_at(self, t: float) -> int:
        return max(0, bisect.bisect_right(self.span_starts, t) - 1)

    def _photo_src(self, j: int):
        path = self.photos[j] if 0 <= j < len(self.photos) else ""
        if not path:
            return None
        if j in self.src_cache:
            return self.src_cache[j]
        try:
            with self.Image.open(path) as raw:
                im = raw.convert("RGB")
            s = max(KB_PAD * W / im.width, KB_PAD * H / im.height)
            im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), self.Image.LANCZOS)
            im = self._enhance(im)
        except Exception as exc:  # noqa: BLE001 - dosya bozuk/silinmis: bu sahne ikonlu animasyona doner
            log.info("sahne fotografi acilamadi (%s): %s", path, exc)
            self.photos[j] = ""
            return None
        while len(self.src_cache) >= 3:
            self.src_cache.pop(next(iter(self.src_cache)))
        self.src_cache[j] = im
        return im

    @staticmethod
    def _enhance(im):
        """Sahne basina bir kez: hafif keskinlestirme + canlilik (sinema hissi), kareler arasi ek maliyet yok."""
        from PIL import ImageEnhance, ImageFilter

        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=55, threshold=3))
        im = ImageEnhance.Contrast(im).enhance(1.06)
        return ImageEnhance.Color(im).enhance(1.10)

    def _photo_frame(self, j: int, t: float, q: Optional[float] = None):
        """Kamera hareketi: sahneye gore zoom giris/cikis + kayma (CAMERA_MOVES), her altyazi parcasinda kisa vurus (punch),
        hafif el titremesi. q verilirse (kapak) hareketsiz tek kare."""
        im = self._photo_src(j)
        sp = self.spans[j]
        moving = q is None
        if q is None:
            q = (t - (sp["start"] - TRANSITION / 2)) / (max(0.5, sp["end"] - sp["start"]) + TRANSITION)
        q = min(1.0, max(0.0, q))
        e = q * q * q * (q * (q * 6 - 15) + 10)            # yumusak baslangic/bitis (smootherstep)
        z0, z1, mdx, mdy = CAMERA_MOVES[j % len(CAMERA_MOVES)]
        z = z0 + (z1 - z0) * e
        sway_x = sway_y = 0.0
        if moving and not self.minimal:        # sade modda her hecede/altyazida kamera vurusu ve el titremesi YOK (kullanici karari)
            i = bisect.bisect_right(self.starts, t) - 1
            if 0 <= i < len(self.starts):
                z *= 1.0 + BEAT_PUNCH * math.exp(-(t - self.starts[i]) / PUNCH_DECAY)       # hafif nefes
            sway_x, sway_y = 4.0 * math.sin(t * 0.8 + j), 3.0 * math.sin(t * 0.6 + 2 * j)   # yavas, belli belirsiz el hissi
        ww, hh = min(W * KB_PAD / z, float(im.width)), min(H * KB_PAD / z, float(im.height))   # yuvarlama tasmasin
        fx, fy = (sp.get("focus") or (0.5, 0.5))
        # pencere ana ozneye (Gemini'nin verdigi odak) ortalanir; kayma, pencerenin goruntu icinde kalacagi kadar
        cx0 = min(max(fx * im.width, ww / 2), im.width - ww / 2)
        cy0 = min(max(fy * im.height, hh / 2), im.height - hh / 2)
        mx = max(0.0, min(cx0 - ww / 2, im.width - ww / 2 - cx0))
        my = max(0.0, min(cy0 - hh / 2, im.height - hh / 2 - cy0))
        cx = cx0 + mdx * (e * 2 - 1) * mx * 0.85 + sway_x
        cy = cy0 + mdy * (e * 2 - 1) * my * 0.85 + sway_y
        cx = min(max(cx, ww / 2), im.width - ww / 2)
        cy = min(max(cy, hh / 2), im.height - hh / 2)
        return im.resize((W, H), self.Image.BILINEAR, box=(cx - ww / 2, cy - hh / 2, cx + ww / 2, cy + hh / 2))

    def _sweep_mask(self):
        """Capraz yumusak isik seridi (3 genislikte, yatay kaydirilarak sahne basinda gecer); bir kez uretilir."""
        if getattr(self, "_sweep", None) is None:
            import numpy as np

            ys = np.arange(H, dtype=np.float32)[:, None]
            xs = np.arange(3 * W, dtype=np.float32)[None, :]
            d = (xs - W) + 0.55 * ys - W
            a = np.exp(-(d / 150.0) ** 2) * 255
            self._sweep = self.Image.fromarray(a.astype(np.uint8), "L")
        return self._sweep

    def _light_sweep(self, img, ts: float) -> None:
        """Her sahnenin ilk ~0,55 sn'sinde soldan saga bir isik suprulmesi (hareket hissi)."""
        if ts >= 0.55:
            return
        u = ts / 0.55
        off = int((1 - u) * 1.7 * W + 0.1 * W)
        m = self._sweep_mask().crop((off, 0, off + W, H)).point(lambda v: int(v * 0.30 * (1 - u * u)))
        img.paste((255, 255, 255), mask=m)

    def _sticker(self, img, j: int, ts: float) -> None:
        """Fotograf sahnesinde: sahnenin emojisi sag ustte yaylanarak belirir, sonra salinir (hareketli cikartma)."""
        if self.motion is None:
            return
        try:
            sp = self.motion.hero_sprite(j)
        except Exception:  # noqa: BLE001
            return
        u = min(1.0, ts / 0.38)
        c1 = 1.70158
        back = 1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2        # easeOutBack: biraz tasip yerine oturur
        scale = max(0.01, back)
        size = 230 * scale
        spr = sp.resize((max(2, int(size * sp.width / max(sp.size))), max(2, int(size * sp.height / max(sp.size)))), self.Image.BILINEAR)
        spr = spr.rotate(8 * math.sin(ts * 2.2) + (1 - u) * 25, resample=self.Image.BICUBIC, expand=True)
        x = W - 150 - spr.width // 2
        y = int(560 + 16 * math.sin(ts * 3.1) - spr.height / 2)
        self._paste_fade(img, spr, (x, y), min(1.0, ts / 0.15))

    def _shade(self):
        if self._shade_mask is None:
            import numpy as np

            y = np.linspace(0, 1, H, dtype=np.float32)[:, None]

            def sm(a, b, x):
                u = np.clip((x - a) / (b - a), 0, 1)
                return u * u * (3 - 2 * u)

            a = 0.16 + 0.52 * sm(0.5, 1.0, y) + 0.22 * (1 - sm(0.0, 0.2, y))
            self._shade_mask = self.Image.fromarray(
                (np.broadcast_to(a, (H, W)) * 255).astype(np.uint8), "L")
        return self._shade_mask

    def _backdrop(self, t: float, j: int):
        """Yazilarin altindaki goruntu: gercek fotograf (varsa) ya da gradyan + ikon animasyonu."""
        if self.photos[j] and self._photo_src(j) is not None:
            img = self._photo_frame(j, t)
            img.paste((0, 0, 0), mask=self._shade())
            if self.motion is not None:
                self.motion._particles_draw(img, t)
            return img
        off = int((self.bg.height - H) * min(1.0, t / self.total))
        img = self.bg.crop((0, off, W, off + H))
        if self.motion is not None:   # lekeler, parcaciklar, efekt, hareketli ikon
            self.motion.under(img, t, j)
        return img

    def _mix(self, a, b, p: float, kind: str):
        """a (giden) -> b (gelen) gecis goruntusu; p 0..1."""
        e = p * p * (3 - 2 * p)
        if kind == "push":
            off = int(e * W)
            out = self.Image.new("RGB", (W, H))
            if off < W:
                out.paste(a.crop((off, 0, W, H)), (0, 0))
            if off > 0:
                out.paste(b.crop((0, 0, off, H)), (W - off, 0))
            return out
        if kind == "zoom":
            k = 1 + 0.45 * e
            cw, ch = W / k, H / k
            az = a.resize((W, H), self.Image.BILINEAR, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
            return self.Image.blend(az, b, e)
        if kind == "wipe":
            y = int(e * H)
            out = a.copy()
            if y > 0:
                out.paste(b.crop((0, 0, W, y)), (0, 0))
            if 0 < y < H:
                from PIL import ImageDraw

                ImageDraw.Draw(out).rectangle((0, y - 6, W, y + 6), fill=self.accent)
            return out
        return self.Image.blend(a, b, e)

    @staticmethod
    def _paste_fade(img, sprite, xy: tuple, opacity: float) -> None:
        if opacity >= 0.98:
            img.paste(sprite, xy, sprite)
        elif opacity > 0.01:
            import reels_anim

            img.paste(sprite, xy, sprite.getchannel("A").point(reels_anim.lut(opacity)))

    def _caps(self, i: int, wi: int = 0):
        """i. altyazi parcasi, wi. kelime vurgulu (karaoke); okunurluk icin yumusak golgeli. Onbellekte tek RGBA doner."""
        key = (i, wi)
        if key not in self.cap_cache:
            if self.cap_cache and next(iter(self.cap_cache))[0] != i:
                self.cap_cache = {}  # keep memory small: only the current chunk's variants
            from PIL import ImageFilter

            base = _text_block(_tr_upper(self.chunks[i]["text"]), 112, W - 120, (255, 255, 255),
                               accent=self.accent, stroke_w=12, max_lines=3, hi=wi)
            pad = 26
            canvas = self.Image.new("RGBA", (base.width + 2 * pad, base.height + 2 * pad), (0, 0, 0, 0))
            shadow = self.Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            blur = self.Image.new("L", canvas.size, 0)
            blur.paste(base.getchannel("A"), (pad, pad + 10))
            shadow.putalpha(blur.filter(ImageFilter.GaussianBlur(11)).point(lambda v: int(v * 0.7)))
            canvas.alpha_composite(shadow)
            canvas.alpha_composite(base, (pad, pad))
            self.cap_cache[key] = canvas
        return self.cap_cache[key]

    @staticmethod
    def _pop_scale(tc: float) -> float:
        """Altyazi parcasi girisi: 0,6'dan yaylanarak (easeOutBack) 1'e, ~0,22 sn."""
        u = min(1.0, max(0.0, tc / 0.22))
        c1 = 1.70158
        return 0.6 + 0.4 * (1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2)

    def _caption(self, i: int, t: float):
        """O anki altyazi karesi: giriste yaylanan buyume + solma, her yeni kelimede kisa nabiz (vurgu)."""
        ch = self.chunks[i]
        wi = self._word_index(i, t)
        base = self._caps(i, wi)
        tc = t - ch["start"]
        words = ch.get("words") or []
        tw = (t - words[wi]["s"]) if words and wi < len(words) else tc
        s = self._pop_scale(tc) * (1.0 + 0.07 * math.exp(-max(0.0, tw) * 14.0))
        if abs(s - 1.0) > 0.004:
            base = base.resize((max(1, int(base.width * s)), max(1, int(base.height * s))), self.Image.BILINEAR)
        if tc < 0.1 and tc >= 0:
            a = base.getchannel("A").point(lambda v, k=tc / 0.1: int(v * k))
            base = base.copy()
            base.putalpha(a)
        return base

    def _word_index(self, i: int, t: float) -> int:
        words = self.chunks[i].get("words") or []
        if not words:
            return 0
        return max(0, min(len(words) - 1, bisect.bisect_right([w["s"] for w in words], t + 0.02) - 1))

    def _head(self, j: int):
        if j not in self.head_cache:
            text = self.spans[j]["screen"]
            self.head_cache[j] = _text_block(_tr_upper(text), 70, W - 200, self.accent, stroke_w=7,
                                             max_lines=2) if text else None
        return self.head_cache[j]

    def frame(self, t: float):
        from PIL import ImageDraw

        j = self._scene_at(t)
        fancy = self.transitions
        img = None
        if fancy:  # sahne sinirinda ~0,4 sn'lik gecis (kaydirma / yakinlasma / silme / eriyerek)
            half = TRANSITION / 2
            jn, jp = self._scene_at(t + half), self._scene_at(t - half)
            if jn != jp:
                p = (t - (self.span_starts[jn] - half)) / TRANSITION
                img = self._mix(self._backdrop(t, jp), self._backdrop(t, jn), min(1.0, max(0.0, p)),
                                self.trans_kinds[(jn - 1) % len(self.trans_kinds)])
        if img is None:
            img = self._backdrop(t, j)
        ts = t - self.spans[j]["start"]
        top = 170 if fancy else 300      # ikon/fotograf varken basliklar ustte kalir
        if self.minimal:
            pass     # baslik/ekran yazisi yok: yalniz altyazi
        elif t < 2.2 and j == 0:  # opening title card above the first captions
            a = self.title
            self._paste_fade(img, a, ((W - a.width) // 2, top + 30), 1.0 if t < 1.9 else (2.2 - t) / 0.3)
        else:
            head = self._head(j)
            if head is not None:
                slide = (1 - min(1.0, ts / 0.35)) ** 3 if fancy else 0.0
                self._paste_fade(img, head, ((W - head.width) // 2, int(top + 60 + slide * 70)),
                                 min(1.0, ts / 0.25) if fancy else 1.0)
        if fancy and not self.minimal:
            self._light_sweep(img, ts)
            if self.photos[j] and self._photo_src(j) is not None:
                self._sticker(img, j, ts)
        i = bisect.bisect_right(self.starts, t) - 1
        if 0 <= i < len(self.chunks) and t < self.chunks[i]["end"] + 0.25:
            c = self._caption(i, t) if fancy else self._caps(i, self._word_index(i, t))
            cy = int(H * (0.76 if self.minimal else 0.70 if fancy else 0.56))
            img.paste(c, ((W - c.width) // 2, cy - c.height // 2), c)
        d = ImageDraw.Draw(img)
        d.rectangle((0, H - 14, int(W * min(1.0, t / self.total)), H), fill=self.accent)
        return img

    def cover(self):
        from PIL import ImageDraw

        on_photo = bool(self.photos and self.photos[0] and self._photo_src(0) is not None)
        if on_photo:   # kapak: ilk sahnenin gercek fotografi
            img = self._photo_frame(0, 0.0, 0.5)
            img.paste((0, 0, 0), mask=self._shade())
        else:
            img = self.bg.crop((0, 0, W, H))
        a = _text_block(_tr_upper(self.title_text), 118, W - 120, (255, 255, 255), accent=self.accent,
                        stroke_w=14, max_lines=5)
        ty = (H - a.height) // 2 + (150 if self.motion is not None and not on_photo else 0)
        if self.motion is not None and not on_photo and not self.minimal:   # kapakta da ilk sahnenin ikonu
            hero = self.motion.hero_sprite(0)
            s = 440 / max(hero.size)
            hero = hero.resize((max(1, int(hero.width * s)), max(1, int(hero.height * s))), self.Image.LANCZOS)
            img.paste(hero, ((W - hero.width) // 2, max(60, ty - hero.height - 60)), hero)
        img.paste(a, ((W - a.width) // 2, ty), a)
        d = ImageDraw.Draw(img)
        d.rectangle((120, ty + a.height + 40, W - 120, ty + a.height + 52), fill=self.accent)
        return img


# ================================================================ encoding

def find_ffmpeg() -> Optional[str]:
    exe = os.environ.get("JARVIS_FFMPEG") or shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        pass
    link = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    return str(link) if link.is_file() else None


def video_support() -> dict:
    out = {"pillow": False, "numpy": False, "ffmpeg": bool(find_ffmpeg()), "pyav": False, "edge_tts": False}
    for mod, k in (("PIL", "pillow"), ("numpy", "numpy"), ("edge_tts", "edge_tts")):
        try:
            __import__(mod)
            out[k] = True
        except ImportError:
            pass
    if not out["ffmpeg"]:
        try:
            import av  # noqa: F401

            out["pyav"] = True
        except ImportError:
            pass
    out["video"] = out["pillow"] and out["numpy"] and (out["ffmpeg"] or out["pyav"])
    return out


def _frames(renderer: Renderer, total: float):
    n = int(total * FPS) + int(0.4 * FPS)
    for f in range(n):
        if f % FPS == 0:
            _stage("video işleniyor", progress=int(100 * f / n))
        yield renderer.frame(f / FPS)


LOUDNORM = "loudnorm=I=-16:TP=-1.5:LRA=11"     # Shorts/Reels icin onerilen -14...-16 LUFS (bilinen sorun #27: Gemini TTS ~-22 LUFS cikiyordu)


def encode_ffmpeg(ffmpeg: str, renderer: Renderer, total: float, audio: Path, out: Path) -> None:
    af = [] if os.environ.get("JARVIS_REELS_NO_LOUDNORM") == "1" else ["-af", LOUDNORM + ",aresample=48000"]
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio), "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           *af, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for img in _frames(renderer, total):
            proc.stdin.write(img.tobytes())  # type: ignore[union-attr]
        proc.stdin.close()  # type: ignore[union-attr]
        err = proc.stderr.read().decode("utf-8", "replace")  # type: ignore[union-attr]
        proc.stderr.close()  # type: ignore[union-attr]
        if proc.wait(timeout=300) != 0 or not out.is_file():
            raise RuntimeError("ffmpeg video olusturamadi: " + err[-300:])
    except BaseException:
        proc.kill()
        raise


def encode_pyav(renderer: Renderer, total: float, audio: Path, out: Path) -> None:
    """Fallback when no ffmpeg executable exists; PyAV ships its own FFmpeg libraries."""
    from fractions import Fraction

    import av

    container = av.open(str(out), "w")
    try:
        vs = None
        for codec, opts in (("libx264", {"crf": "20", "preset": "veryfast"}), ("h264_mf", {}),
                            ("libopenh264", {}), ("mpeg4", {})):
            try:
                vs = container.add_stream(codec, rate=FPS, options=opts)
                break
            except Exception:  # noqa: BLE001
                continue
        if vs is None:
            raise RuntimeError("Video kodlayici bulunamadi.")
        vs.width, vs.height, vs.pix_fmt = W, H, "yuv420p"
        if vs.codec_context.name != "libx264":
            vs.bit_rate = 8_000_000
        a_out = container.add_stream("aac", rate=44100)
        try:
            a_out.layout = "stereo"
        except Exception:  # noqa: BLE001
            pass
        for img in _frames(renderer, total):
            for pkt in vs.encode(av.VideoFrame.from_image(img)):
                container.mux(pkt)
        for pkt in vs.encode():
            container.mux(pkt)
        src = av.open(str(audio))
        res = av.AudioResampler(format="fltp", layout="stereo", rate=44100)
        fifo, pts = av.AudioFifo(), 0
        for frame in src.decode(audio=0):
            for rf in res.resample(frame):
                fifo.write(rf)
            while fifo.samples >= 1024:
                f = fifo.read(1024)
                f.pts, f.time_base = pts, Fraction(1, 44100)
                pts += 1024
                for pkt in a_out.encode(f):
                    container.mux(pkt)
        src.close()
        for pkt in a_out.encode():
            container.mux(pkt)
    finally:
        container.close()


# ================================================================ the job

def _notify(text: str) -> None:
    log.info(text)
    if _NOTIFY:
        try:
            _NOTIFY(text)
        except Exception:  # noqa: BLE001
            pass


def write_text_file(folder: Path, topic: str, tone: str, sc: dict, spans: list[dict]) -> Path:
    lines = [f"BAŞLIK: {sc['title']}", "", "AÇIKLAMA (Instagram/YouTube'a yapıştır):",
             (sc["description"] + "\n\n" if sc["description"] else "") + " ".join(sc["tags"]), "",
             f"KONU: {topic} | TON: {tone}", "", "METİN:"]
    for s, sp in zip(sc["scenes"], spans or [{}] * len(sc["scenes"])):
        when = f"[{sp['start']:.0f}-{sp['end']:.0f} sn] " if sp else ""
        head = f"({s['screen']}) " if s.get("screen") else ""
        lines.append(f"{when}{head}{s['text']}")
    if sc.get("viral", {}).get("text"):
        lines += ["", sc["viral"]["text"]]
    if sc.get("credits"):
        lines += ["", sc["credits"]]
    path = folder / "metin.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def save_audio(folder: Path, narr: dict) -> Path:
    """Seslendirmeyi klasore yaz. Gemini WAV'i varsa ffmpeg ile mp3'e cevirir (olmazsa WAV kalir)."""
    if narr.get("ext") == "mp3":
        p = folder / "seslendirme.mp3"
        p.write_bytes(narr["audio"])
        return p
    wav = folder / "seslendirme.wav"
    wav.write_bytes(narr["audio"])
    ff = find_ffmpeg()
    if ff:
        mp3 = folder / "seslendirme.mp3"
        try:
            r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "192k",
                                str(mp3)], capture_output=True, timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0 and mp3.is_file() and mp3.stat().st_size > 1000:
                wav.unlink(missing_ok=True)
                return mp3
        except Exception as exc:  # noqa: BLE001
            log.info("wav->mp3 cevrilemedi: %s", exc)
    return wav


def run_job(topic: str, tone: str, seconds: int, video: bool, voice: str) -> dict:
    """Synchronous pipeline. Returns the job record. Used by the thread and by tests."""
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = shorts_root() / f"{stamp} - {_safe_name(topic)}"
    folder.mkdir(parents=True, exist_ok=True)
    _stage("metin yazılıyor", folder=str(folder), progress=0)
    sc = write_script(topic, tone, seconds)
    _stage("metin yazılıyor", title=sc["title"])
    write_text_file(folder, topic, tone, sc, [])
    notes = []
    support = video_support()
    if not support["edge_tts"]:
        notes.append("Seslendirme paketi edge-tts yok; sadece metni hazırladım.")
        return {"folder": folder, "title": sc["title"], "video": None, "notes": notes}
    photo_box: dict = {}
    photo_thread = None
    if video and support["video"] and os.environ.get("JARVIS_REELS_NO_PHOTOS") != "1" and any(
            s.get("photo_q") for s in sc["scenes"]):
        def _photos() -> None:   # seslendirmeyle paralel: gercek fotograflari ara/indir
            try:
                import reels_foto

                photo_box["r"] = reels_foto.find_photos([s.get("photo_q", "") for s in sc["scenes"]], folder, _cancel,
                                                        key=_KEY or os.environ.get("GEMINI_API_KEY", "").strip())
            except Exception as exc:  # noqa: BLE001 - fotograf olmazsa emoji animasyonu kullanilir
                log.warning("reels fotograflari bulunamadi: %s", exc)

        photo_thread = threading.Thread(target=_photos, daemon=True, name="jarvis-reels-foto")
        photo_thread.start()
    try:
        narr = narrate(sc["scenes"], tone, voice)
        durations = narr["durations"]
    except Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - usually no internet
        log.warning("shorts tts failed: %s", exc)
        notes.append("Seslendirme yapılamadı, internet bağlantısını kontrol edin. Metin hazır.")
        return {"folder": folder, "title": sc["title"], "video": None, "notes": notes}
    log.info("seslendirme: %s, %.1f sn", narr["engine"], sum(durations))
    if photo_thread is not None:
        _stage("fotoğraflar bulunuyor", progress=0)
        photo_thread.join(90)
        found = photo_box.get("r") or []
        for s, r in zip(sc["scenes"], found):
            if r:
                s["photo"] = r["path"]
                s["photo_focus"] = r.get("focus") or (0.5, 0.5)
        if any(found):
            import reels_foto

            sc["credits"] = reels_foto.credits_text(found)
        else:
            notes.append("Gerçek fotoğraf bulunamadı (internet?), sahneler ikonlu animasyonla yapıldı.")
    mp3 = save_audio(folder, narr)
    chunks, spans = build_timeline(sc["scenes"], durations, narr.get("words"))
    total = sum(durations)
    (folder / "altyazi.srt").write_text(to_srt(chunks), encoding="utf-8")
    write_text_file(folder, topic, tone, sc, spans)
    out_video = None
    if video:
        if not support["video"]:
            notes.append("Video için ffmpeg gerekiyor; JARVIS'i kapatıp JARVIS.bat ile yeniden açınca kurulur. "
                         "Metin, ses ve altyazı hazır.")
        else:
            _stage("video işleniyor", progress=0)
            r = Renderer(sc["title"], chunks, spans, total, tone)
            r.cover().save(folder / "kapak.png")
            out_video = folder / "video.mp4"
            ff = find_ffmpeg()
            try:
                if ff:
                    encode_ffmpeg(ff, r, total, mp3, out_video)
                else:
                    encode_pyav(r, total, mp3, out_video)
            except Cancelled:
                out_video.unlink(missing_ok=True)
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("shorts video failed: %s", exc)
                out_video.unlink(missing_ok=True)
                out_video = None
                notes.append("Video kodlanamadı; metin, ses, altyazı ve kapak hazır.")
    return {"folder": folder, "title": sc["title"], "video": out_video, "notes": notes,
            "seconds": round(total), "viral_score": (sc.get("viral") or {}).get("score")}


def _active_project() -> str:
    try:
        import proje
        return proje.active()
    except Exception:  # noqa: BLE001
        return ""


def _worker(topic: str, tone: str, seconds: int, video: bool, voice: str, pid: str = "") -> None:
    try:
        res = run_job(topic, tone, seconds, video, voice)
        if pid:                                       # is basladiginda aktif olan kanal projesine baglanir (dosyalar yerinde)
            try:
                import proje
                proje.link(pid, str(res["folder"]), "üretim")
            except Exception as exc:  # noqa: BLE001
                log.info("reels projeye baglanamadi: %s", type(exc).__name__)
        what = "Reels videon hazır" if res["video"] else "Reels metnin hazır"
        msg = f"{what}: {res['title']}. Masaüstündeki JARVIS Reels klasöründe."
        if res.get("viral_score") is not None:
            msg += f" Viral kurallarına uyum skoru {res['viral_score']}/100 (ayrıntı metin.txt'de)."
        if res["notes"]:
            msg += " " + " ".join(res["notes"])
        with _lock:
            JOB.update(stage="bitti", progress=100, done=True, message=msg, folder=str(res["folder"]))
        _tell("end", state="bitti", message=msg, file=str(res["video"] or ""), folder=str(res["folder"]))   # kalite kapısı için
        _open_path(Path(res["folder"]))
        _notify(msg)
    except Cancelled:
        _drop_empty_folder()
        with _lock:
            JOB.update(stage="iptal edildi", done=True, message="Reels işi iptal edildi.")
        _tell("end", state="iptal", message="Reels işi iptal edildi.")
    except Exception as exc:  # noqa: BLE001
        log.exception("shorts job failed")
        _drop_empty_folder()
        msg = f"Reels hazırlanamadı: {exc}"
        with _lock:
            JOB.update(stage="hata", done=True, message=msg)
        _tell("end", state="hata", message=msg)
        _notify(msg)


def _drop_empty_folder() -> None:
    """Is basarisiz/iptal olursa masaustunde bos klasor kalmasin (yalniz BOS klasor silinir; icinde dosya varsa dokunulmaz)."""
    with _lock:
        folder = JOB.get("folder")
    try:
        if folder and Path(folder).is_dir() and not any(Path(folder).iterdir()):
            Path(folder).rmdir()
    except OSError:
        pass


def busy() -> bool:
    with _lock:
        return bool(JOB) and not JOB.get("done")


# Kullanici konu soylemeden "reels hazirla" derse JARVIS kendisi secer: ilginc, genel kultur, kisa videoya uygun konular.
GENERIC_TOPICS = {"reels", "reels videosu", "video", "kisa video", "kısa video", "shorts", "bir konu", "herhangi bir konu", "rastgele",
                  "konu", "bilmiyorum", "sen sec", "sen seç", "fark etmez", "farketmez"}
AUTO_TOPICS = [
    "kahvenin tarihi", "uykunun neden gerekli olduğu", "karadeliklerin gizemi", "arıların dansı", "Mısır piramitlerinin sırrı",
    "insan beyninin %10 efsanesi", "uzayda zamanın yavaşlaması", "okyanusun en derin noktası", "Türk kahvesinin UNESCO hikayesi",
    "Leonardo da Vinci'nin icatları", "dünyanın en eski şehri", "hafızayı güçlendiren alışkanlıklar", "kuşlar neden göç eder",
    "yapay zekânın kısa tarihi", "Titanik'in batış nedeni", "paranın kısa tarihi", "denizanasının ölümsüzlüğü", "Mars'ta yaşam var mı",
    "satrancın doğuşu", "ışık hızı neden aşılamaz", "Göbeklitepe'nin sırları", "kedilerin neden mırladığı", "dünyanın en hızlı hayvanı",
    "uyku felci nedir", "Tesla ile Edison rekabeti", "yıldızlar neden parlar", "internetin icadı", "Antarktika'nın gizli gölleri",
    "çikolatanın hikayesi", "dinozorlar neden yok oldu", "ses hızından hızlı uçaklar", "kutup ışıklarının oluşumu",
    "insan DNA'sının şaşırtıcı gerçekleri", "Ay'a ilk ayak basış", "depremler neden olur", "mavi balinanın dev kalbi",
    "kitabın ve matbaanın tarihi", "gökkuşağının fiziği", "Fibonacci dizisinin doğadaki yeri", "bir günde ne kadar su içmeli",
]


def _topics_file() -> Path:
    env = os.environ.get("JARVIS_REELS_TOPICS_FILE")
    if env:
        return Path(env)
    return Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "reels_konular.json"


def pick_topic() -> str:
    """Son 15 secilenden farkli, listeden rastgele bir konu; secimi kaydeder (hata olursa yine de bir konu doner)."""
    import random
    path = _topics_file()
    recent: list = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        recent = [str(x) for x in data] if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        recent = []
    pool = [t for t in AUTO_TOPICS if t not in recent[-15:]] or list(AUTO_TOPICS)
    topic = random.choice(pool)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps((recent + [topic])[-40:], ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.warning("reels konu gecmisi yazilamadi")
    return topic


def start(topic: str, tone: str = "makara", seconds: int = DEFAULT_SEC, video: bool = True,
          voice: str = "") -> str:
    topic = re.sub(r"\s+", " ", topic or "").strip(" .,:;!?\"'")
    auto = len(topic) < 2 or topic.lower() in GENERIC_TOPICS
    if auto:                       # konu soylenmedi: sormak yerine JARVIS secer (kullanici "reels hazirla" diyince hemen baslasin)
        topic = pick_topic()
        tone = "bilgi"               # secilen konular bilgi iceriklidir; modelin rastgele verdigi ton (motivasyon vb.) uymaz
    tone = tone if tone in TONES else "makara"
    seconds = min(MAX_SEC, max(MIN_SEC, int(seconds or DEFAULT_SEC)))
    voice = voice or VOICES.get(os.environ.get("JARVIS_SHORTS_VOICE", "ahmet"), "tr-TR-AhmetNeural")
    with _lock:
        if busy():
            return f"Şu an \"{JOB.get('topic')}\" Reels'i hazırlanıyor ({JOB.get('stage')}). Bitince yenisine geçerim."
        _cancel.clear()
        JOB.clear()
        JOB.update(topic=topic, tone=tone, seconds=seconds, video=video, stage="başlıyor", progress=0,
                   started=time.time(), done=False, _token=f"reels-{time.time_ns()}")
    _tell("start", what="Reels videosu", detail=topic)
    threading.Thread(target=_worker, args=(topic, tone, seconds, video, voice, _active_project()), daemon=True,
                     name="jarvis-shorts").start()
    kind = "Reels videosunu" if video else "Reels metnini ve sesini"
    pre = f"Konu söylemediğin için ben \"{topic}\" konusunu seçtim. " if auto else ""
    return (f"{pre}Tamam, {topic} hakkında {seconds} saniyelik {tone} tonunda {kind} hazırlıyorum. "
            "Bu birkaç dakika sürebilir, bitince haber vereceğim.")


def status_text() -> str:
    with _lock:
        if not JOB:
            return "Şu an hazırlanan bir Reels yok."
        if JOB.get("done"):
            return JOB.get("message", "Son Reels işi bitti.")
        p = JOB.get("progress")
        return f"\"{JOB.get('topic')}\" Reels'i: {JOB.get('stage')}" + (f", yüzde {p}." if p else ".")


def cancel() -> str:
    if not busy():
        return "İptal edilecek bir Reels işi yok."
    _cancel.set()
    return "Reels işini iptal ediyorum."


def open_folder() -> str:
    with _lock:
        folder = JOB.get("folder")
    path = Path(folder) if folder and Path(folder).is_dir() else shorts_root()
    _open_path(path)
    return "Reels klasörünü açtım."


# ================================================================ Gemini araclari

DECLARATIONS = [
    {"name": "make_reels",
     "description": ("Instagram Reels / YouTube Shorts videosu hazirlar: metin, Turkce seslendirme, altyazi ve "
                     "1080x1920 dikey video. Kullanici reels, shorts, kisa video, tiktok videosu hazirlamani "
                     "istediginde HEMEN bunu cagir. Konu soylemediyse SORMA ve baska arac cagirma: topic'i bos birak, "
                     "konuyu JARVIS secer (sonucta hangi konuyu sectigini soyle). Is arka planda birkac dakika surer; "
                     "bittiginde kullaniciya haber verilir, sen 'hazirlamaya basladim' de."),
     "parameters": {"type": "OBJECT", "properties": {
         "topic": {"type": "STRING", "description": "Videonun konusu (kullanici soylemediyse bos birak)"},
         "tone": {"type": "STRING", "enum": list(TONES), "description": "makara, ciddi, motivasyon, hikaye, bilgi"},
         "seconds": {"type": "INTEGER", "description": f"Sure, {MIN_SEC}-{MAX_SEC} saniye (varsayilan {DEFAULT_SEC})"},
         "video": {"type": "BOOLEAN", "description": ("VARSAYILAN true (animasyonlu video). false YALNIZ kullanici "
                                                     "acikca 'sadece metin/ses, video olmasin' derse")}}}},
    {"name": "reels_status",
     "description": ("YALNIZ kullanici suan hazirlanan Reels'in durumunu sorarsa ('hazir mi', 'ne durumda'). "
                     "Yeni reels/video istenince ASLA bunu cagirma, make_reels cagir."),
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "reels_cancel",
     "description": "Hazirlanmakta olan Reels isini iptal eder.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "reels_open_folder",
     "description": "Hazirlanan Reels videolarinin bulundugu klasoru acar.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]


def run_tool(name: str, args: dict) -> str:
    if name == "make_reels":
        return start(str(args.get("topic", "")), str(args.get("tone", "makara")),
                     int(args.get("seconds") or DEFAULT_SEC), bool(args.get("video", True)))
    if name == "reels_status":
        return status_text()
    if name == "reels_cancel":
        return cancel()
    if name == "reels_open_folder":
        return open_folder()
    return "Böyle bir Reels aracı yok."


HANDLERS = {d["name"]: (lambda n: (lambda **kw: run_tool(n, kw)))(d["name"]) for d in DECLARATIONS}
