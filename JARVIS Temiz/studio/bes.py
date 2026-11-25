"""Konu -> YouTube arastirmasi -> guclu anlar -> BES farkli Shorts (yerel analiz + yerel render).

Girdi: hakki dogrulanmis kaynaklar (`kaynak.py`: kullanicinin kendi videolari, CC BY / Pixabay lisansli indirilmis klipler) ve
YouTube referans arastirmasi (`yt_ara.py`). Referans videolar yalnizca arastirma/baslik dili icindir; kurguya GIRMEZ.
Her Short ayri bir sablonla ve ayri kaynak araligindan kurulur (araliklar Shortlar arasinda cakismaz):
  1 hikaye      hasar -> surec -> sonuc (klasik once-sonra)
  2 kanca-once  en carpici islem ani ilk karede, sonra hikaye
  3 asmr        dogrudan eylemle acilir, islem sesi one cikar
  4 yakin-plan  sikica kadraj (9:16 kirpma) ve ayrinti
  5 hizli       ~16 sn'lik hizli once-sonra
Malzeme yetmezse uretilebilen kadar Short uretilir ve eksik cekim tarif edilir (doldurma/tekrar yok).
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Optional

import numpy as np

from . import common, kontrol, konu, kurgu, montaj, sahne

log = logging.getLogger("jarvis.studio.bes")

TEMPLATES = [
    {"id": "hikaye", "ad": "Önce–sonra hikâyesi", "text": "Before & After"},
    {"id": "kanca", "ad": "Kanca önce (en çarpıcı an)", "text": "Wait for it"},
    {"id": "asmr", "ad": "ASMR: işlem sesi önde", "text": "Sound on"},
    {"id": "yakin", "ad": "Yakın plan ayrıntı", "text": "Look closer"},
    {"id": "hizli", "ad": "Hızlı önce–sonra", "text": ""},
    {"id": "dongu", "ad": "Tatmin edici işlem döngüsü", "text": ""},       # yedek: yukarıdakilerden biri üretilemezse
]


# ---------------------------------------------------------------- kaynak hazirlama

def text_lines(bgr) -> int:
    """Altta yatay beyaz yazi satiri sayisi (OCR yok: acik renkli, ince, uzun, parcali seritler)."""
    import cv2
    im = cv2.resize(bgr, (960, int(bgr.shape[0] * 960 / bgr.shape[1])))
    h = im.shape[0]
    band = im[int(h * 0.74):]
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 2] > 215) & (hsv[..., 1] < 45)).astype(np.uint8) * 255
    grad = cv2.morphologyEx(cv2.cvtColor(band, cv2.COLOR_BGR2GRAY), cv2.MORPH_BLACKHAT, np.ones((9, 9), np.uint8))
    m[cv2.dilate((grad > 25).astype(np.uint8), np.ones((5, 5))) == 0] = 0        # harf araligi: yaninda koyu ayrinti olmali
    cl = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 19), np.uint8))
    n = 0
    for c in cv2.findContours(cl, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, hh = cv2.boundingRect(c)
        fill = m[y:y + hh, x:x + w].mean() / 255
        if 0.018 * h < hh < 0.075 * h and w > 7 * hh and 0.12 < fill < 0.75:
            n += 1
    return n


def burned_text(video: Path, n: int = 40) -> bool:
    """Kaynakta gomulu altyazi var mi? (varsa yan kirpma yaziyi yarida keser -> tam kare kullanilir)"""
    import cv2
    cap = cv2.VideoCapture(str(video))
    hit = tot = 0
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        for k in range(n):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + 0.5) / n))
            ok, f = cap.read()
            if ok:
                tot += 1
                hit += text_lines(f) > 0
    finally:
        cap.release()
    return tot > 0 and hit / tot >= 0.2


def prepare(entry: dict, progress: Optional[common.Progress] = None) -> dict:
    video = Path(entry["path"])
    ff = common.find_ffmpeg()
    info = common.probe(ff, video)
    key = common.video_key(video)
    sc = sahne.analyze(video, key, info, progress)
    data = sahne.Data.load(key)
    if data is None:
        raise RuntimeError("Sahne verisi okunamadı: " + video.name)
    return {"entry": entry, "video": video, "info": info, "key": key, "scene": sc, "data": data, "title": entry.get("title") or video.stem,
            "burned": burned_text(video)}


# ---------------------------------------------------------------- an puani + aciklamalar

def _luma_word(l: float) -> str:
    return "parlak" if l >= 150 else "koyu" if l <= 80 else "orta ışıklı"


def score_window(f: dict) -> dict:
    """Aciklanabilir bilesenler (0-1). Yuksek ses/hizli hareket TEK BASINA belirleyici degil: eylem agirligi dusuk, ses yalniz temizse puan alir."""
    a = f["audio"]
    hook = 0.5 * f["sharp"] + 0.2 * f["expo"] + 0.3 * min(1.0, f["act_peak"] / 1.2)
    ba = min(1.0, (f["progress"] * 2.0 + abs(f["trend_luma"]) / 50 + abs(f["trend_sat"]) / 50) / 2.0)
    sound = 0.0 if a["silent"] else float(np.clip(1 - 0.3 * min(3, a["spikes"]) - (0.4 if a["tonal"] > 0.5 else 0), 0, 1))
    ctx = 0.6 * (1.0 if f.get("inside", True) else 0.4) + 0.4 * f["sharp"]
    act = min(1.0, f["act"] / 1.2)
    total = 0.30 * hook + 0.25 * ba + 0.20 * sound + 0.15 * ctx + 0.10 * act
    if f["jitter"] > 0.8 or f["blur_rel"] < 0.6:
        total *= 0.6
    return {"acilis": round(hook, 2), "once_sonra": round(ba, 2), "ses": round(sound, 2), "baglam": round(ctx, 2),
            "eylem": round(act, 2), "toplam": round(float(total), 3)}


def opening_text(d: "sahne.Data", f: dict) -> str:
    """Ilk 2 sn'de izleyicinin gorecegi: YALNIZ olculen ipuclarindan (nesne taniniyor degil)."""
    f2 = d.feat(f["s"], min(f["e"], f["s"] + 2.0), f["kind"])
    luma = float(np.mean(d.luma[int(f["s"] * sahne.AFPS):max(int(f["s"] * sahne.AFPS) + 1, int((f["s"] + 2) * sahne.AFPS))]))
    bw = f["box"][2] - f["box"][0]
    parts = [("el/alet hareketi daha ilk karelerde başlıyor" if f2["act"] >= 0.35 else "görüntü ilk 2 sn'de neredeyse sabit (hareket sonradan başlıyor)"),
             ("yakın plan: işlem alanı kareyi dolduruyor" if bw > 0.55 else "orta/geniş plan: işlem alanı kadrajın bir bölümünde"),
             f"{'net' if f2['sharp'] >= 0.6 else 'yumuşak'}, {_luma_word(luma)} kare",
             ("işlem sesi duyuluyor" if not f2["audio"]["silent"] else "kaynak sessiz")]
    return "; ".join(parts)


def result_text(f: dict, role: str = "") -> str:
    tl, ts = f["trend_luma"], f["trend_sat"]
    if abs(tl) >= 8 or abs(ts) >= 8:
        what = "yüzey belirgin biçimde " + ("aydınlanıyor" if tl > 0 else "koyulaşıyor") + (" ve rengi değişiyor" if abs(ts) >= 8 else "")
        return f"Pencere sonunda {what} (parlaklık {tl:+.0f}, doygunluk {ts:+.0f})."
    return "Pencere içindeki görsel fark küçük; sonuç etkisi sonraki/sonuç kesitinde aranmalı."


def potential(total: float, ref_signal: float, src_ok: bool) -> dict:
    s = 0.7 * total + 0.3 * ref_signal
    if not src_ok:
        s = min(s, 0.6)                    # kadraj/kaynak sorunu varsa "yuksek" denmez
    lvl = "yüksek" if s >= 0.65 else "orta" if s >= 0.45 else "düşük"
    r = [f"an puanı {total:.2f} (açılış/önce–sonra/ses/bağlam bileşenlerinden)",
         f"konu referans sinyali {ref_signal:.2f} (benzer videoların yaşa göre izlenme dilimi)"]
    if not src_ok:
        r.append("işlem alanı dikey kadraja tam sığmayan kesitler var: seviye en çok 'orta' sayıldı")
    return {"seviye": lvl, "gerekce": r, "not": "Gerekçeli tahmindir; izlenme garantisi değildir."}


# ---------------------------------------------------------------- aralik cikarma

def subtract(sc: dict, data: "sahne.Data", used: list[tuple[float, float]], pad: float = 0.3) -> dict:
    out = []
    for c in sc["candidates"]:
        segs = [(c["s"], c["e"])]
        for ua, ub in used:
            new = []
            for a, b in segs:
                if ub + pad <= a or ua - pad >= b:
                    new.append((a, b))
                    continue
                if ua - pad > a:
                    new.append((a, ua - pad))
                if ub + pad < b:
                    new.append((ub + pad, b))
            segs = new
        for a, b in segs:
            if b - a >= (1.6 if c["kind"] == "eylem" else 1.0):
                out.append(data.feat(a, b, c["kind"]))
    sc2 = dict(sc)
    sc2["candidates"] = out
    return sc2


def _remaining_act(sc: dict) -> float:
    return sum(c["dur"] for c in sc["candidates"] if c["kind"] == "eylem")


# ---------------------------------------------------------------- sablon planlari

def _best_window(src: dict, sc2: dict, o: kurgu.StoryOptions) -> Optional[dict]:
    d = src["data"]
    acts = [c for c in sc2["candidates"] if c["kind"] == "eylem" and c["dur"] >= o.min_clip]
    if not acts:
        return None
    period = kurgu._rhythm(d, acts)
    wins = []
    for r in acts:
        wins += kurgu._windows(r, d, o, period)
    wins = [w for w in wins if w["act"] >= 0.25]
    if not wins:
        return None
    return max(wins, key=lambda w: score_window(w)["toplam"])


def build_plan(src: dict, template: str, used: list[tuple[float, float]], topic_en: str) -> Optional[dict]:
    d = src["data"]
    sc2 = subtract(src["scene"], d, used)
    info = src["scene"]
    W0, H0 = info["width"], info["height"]
    o = kurgu.StoryOptions(topic=topic_en)
    if src.get("burned"):
        if template == "yakin":
            return None                           # yakin kirpma gomulu yaziyi keser
        o.layout = "fit"
    hook = None
    if template == "hikaye":
        pass
    elif template == "kanca":
        hook = _best_window(src, sc2, o)
        if hook is None:
            return None
        hook = d.feat(hook["s"], min(hook["e"], hook["s"] + 2.4), "eylem")
        sc2 = subtract(sc2, d, [(hook["s"], hook["e"])])
        o.target = 26.0
        o.opening = 3.0
    elif template == "asmr":
        o.lead = False
        o.target = 24.0
    elif template == "yakin":
        w9 = kurgu.window_frac(W0, H0, "fill")
        fit = [c for c in sc2["candidates"] if c["kind"] != "eylem" or (c["box"][2] - c["box"][0] + 0.06) <= w9]
        if sum(1 for c in fit if c["kind"] == "eylem" and c["dur"] >= 3.0) < 2:
            return None                       # dikey 9:16 pencereye sigan yakin plan islem yok: kirpilmis/yarim kadraj uretme
        sc2["candidates"] = fit
        o.layout = "fill"
        o.target = 22.0
        o.result = False
    elif template == "dongu":
        o.lead = False
        o.result = False
        o.target = 20.0
    elif template == "hizli":
        o.target, o.min_len, o.max_len = 16.0, 12.0, 20.0
        o.opening, o.result_len, o.max_clip = 2.0, 3.0, 3.2
    plan = kurgu.plan(sc2, d, o)
    if not plan["clips"]:
        return plan if template == "hikaye" else None
    if hook is not None:
        c = kurgu._clip("acilis", hook, W0, H0, o, ["kanca: en çarpıcı işlem anı ilk karede"], [])
        for x in plan["clips"]:
            if x["role"] == "acilis":
                x["role"] = "surec"
                x["why"] = ["giriş: hasar → ilk temas"] + x.get("why", [])[1:]
        plan["clips"].insert(0, c)
        for i, x in enumerate(plan["clips"], 1):
            x["id"] = i
        plan["total"] = round(sum(x["dur"] + x.get("tail_hold", 0.0) for x in plan["clips"]), 1)
    last = plan["clips"][-1]
    if last["role"] == "sonuc" and last["dur"] < 2.4 and len(plan["clips"]) > 3:      # kisa/zayif sonuc (genelde bitis karti) yerine hic koyma
        plan["clips"].pop()
        plan["notes"] = plan.get("notes", []) + ["Zayıf (kısa) sonuç kesidi çıkarıldı: kalan görüntüde net bir son kadraj yok."]
        plan["total"] = round(sum(x["dur"] + x.get("tail_hold", 0.0) for x in plan["clips"]), 1)
    tpl = next(t for t in TEMPLATES if t["id"] == template)
    txt = tpl["text"] or (f"In {int(round(plan['total']))} seconds" if plan["total"] else "")
    if txt and plan["clips"]:
        plan["clips"][0]["text"] = txt
    plan["template"] = template
    return plan


def used_ranges(plan: dict) -> list[tuple[float, float]]:
    return [(c["s"], c["e"]) for c in plan["clips"] if not c.get("photo")]


# ---------------------------------------------------------------- basliklar

GENERIC = {"restoration", "restore", "restoring", "rusty", "rust", "old", "cleaning", "clean", "before", "after", "satisfying", "asmr",
           "how", "the", "and", "with", "from", "your", "this", "new", "best", "easy", "diy", "removal", "remove", "polish", "polishing",
           "cleaning", "deep", "car", "part", "tool", "tools", "pressure", "washing"}


def relevant(entry: dict, topic_en: str) -> bool:
    """Kaynak konuyla uyusuyor mu? Kullanicinin kendi videosu her zaman kabul (adi ipucu vermeyebilir); indirilmis klipte konunun AYIRT EDICI
    kelimeleri (genel olmayanlar) baslikta (5 harflik kok esleşmesiyle) gecmeli. Ayirt edici kelime yoksa kabul."""
    if entry.get("kind") == "user":
        return True
    from . import konu_uyum
    sub = konu_uyum.subject(topic_en)
    if sub["num"]:                                        # surumlu ad (GTA 6): "GTA 5" uymaz, cumledeki genel kelimeler (en populer anlar) aranmaz
        return konu_uyum.match(sub, entry.get("title") or "")
    spec = [w for w in re.findall(r"[a-z0-9]{3,}", topic_en.lower()) if w not in GENERIC]   # 'gta', 'bmw' gibi 3 harflik adlar da ayirt edici (eskiden 'GTA 6' bos kalip her kaynagi kabul ediyordu)
    if not spec:
        return True
    title = (entry.get("title") or "").lower()
    toks = re.findall(r"[a-z0-9]{3,}", title)
    return all(any(t[:5] == w[:5] for t in toks) for w in spec)


def subject_phrase(src_title: str, topic_en: str) -> str:
    """Basliktaki konu ifadesi: kaynagin gercek icerigiyle UYUSMALI. Konu kelimeleri (genel olanlar haric) kaynak basliginda
    geciyorsa konu ifadesi, gecmiyorsa kaynagin kendi basligindaki ifade kullanilir (ornegin pense videosuna 'car part' denmez)."""
    topic_words = {w for w in re.findall(r"[a-z]+", topic_en.lower()) if w not in GENERIC}
    src_words = set(re.findall(r"[a-z]+", (src_title or "").lower()))
    if not src_title or (topic_words & src_words):
        return konu.english_phrase(topic_en)
    t = re.sub(r"(?i)^(how to|watch me)\s+", "", src_title)
    t = re.sub(r"[^A-Za-z0-9 &'-]+", " ", t).strip()
    return " ".join(t.split()[:6]).title() or konu.english_phrase(topic_en)


def make_title(template: str, topic_en: str, vocab: list[str], src_title: str = "", total: float = 15.0, lang: str = "") -> str:
    ph = subject_phrase(src_title, topic_en)
    if (lang or "").strip().lower().startswith(("tr", "tür", "tur")):      # kanalin dili Turkce
        return {"hikaye": f"{ph}: Öncesi ve Sonrası", "kanca": f"Sonucu Bekle: {ph}", "asmr": f"{ph} ASMR (Sesi Aç)", "yakin": f"{ph}: Yakın Plan",
                "hizli": f"{int(round(total))} Saniyede {ph}", "dongu": f"{ph}: Rahatlatan Döngü"}[template]
    v = next((w.capitalize() for w in vocab if w not in ph.lower() and w not in GENERIC and w.isalpha() and len(w) > 4), "")
    return {"hikaye": f"{ph}: Before & After",
            "kanca": f"Wait for the Reveal: {ph}",
            "asmr": f"{ph} ASMR (Sound On)",
            "yakin": f"{ph} Up Close: Every Detail",
            "hizli": f"{ph} in {int(round(total))} Seconds",
            "dongu": f"Satisfying {ph} Loop" if "satisfying" not in ph.lower() else f"{ph} Loop"}[template]


def reason_sentence(template: str, plan: dict, mom: dict, src: dict) -> str:
    s = mom["scores"]
    comp = sorted([("açılış gücü", s["acilis"]), ("önce–sonra farkı", s["once_sonra"]), ("temiz işlem sesi", s["ses"]), ("bağlamsız anlaşılırlık", s["baglam"])],
                  key=lambda x: -x[1])[:2]
    base = {"dongu": "Sonuçsuz, sürekli işlem döngüsü", "hikaye": "Tam hasar→süreç→sonuç hikâyesi", "kanca": "En çarpıcı işlem anıyla açılan kurgu",
            "asmr": "İşlem sesini öne çıkaran doğrudan eylem kurgusu", "yakin": "Ayrıntıyı yakın kadrajla gösteren kurgu",
            "hizli": "Kısa, hızlı önce–sonra kurgusu"}[template]
    crop = "ana nesne dikey kadrajda" if all(c.get("inside", True) for c in plan["clips"]) else "bazı kesitlerde işlem alanı kadraja zor sığıyor"
    return f"{base}; en güçlü yanları {comp[0][0]} ({comp[0][1]:.2f}) ve {comp[1][0]} ({comp[1][1]:.2f}), {crop}."


# ---------------------------------------------------------------- ana akis

def run(topic: dict, refs: list[dict], sources: list[dict], count: int, folder: Path,
        progress: Optional[common.Progress] = None, lang: str = "", done: Optional[dict] = None) -> dict:
    """topic: konu.resolve() sonucu. sources: kaynak.usable() girdileri. En cok `count` Short uretir."""
    progress = progress or common.Progress()
    folder.mkdir(parents=True, exist_ok=True)
    from . import yt_ara
    vocab = yt_ara.title_vocab(refs)
    ref_signal = float(np.mean([r["tier_pct"] for r in refs[:8] if r.get("vpd") is not None])) if any(r.get("vpd") is not None for r in refs[:8]) else 0.0
    prepared = []
    for i, e in enumerate(sources):
        progress.set(f"kaynak analiz ediliyor ({i + 1}/{len(sources)}): {e.get('title', '')[:30]}", 5 + 25 * i / max(1, len(sources)))
        try:
            prepared.append(prepare(e, progress))
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("kaynak hazirlanamadi: %s", exc)
    used: dict[str, list] = {p["key"]: [tuple(x) for x in (done or {}).get(str(p["video"]), [])] for p in prepared}   # kanalda daha once YUKLENEN anlar tekrarlanmaz
    # ham an listesi (rapor): her kaynagin en iyi pencereleri
    moments = []
    for p in prepared:
        d = p["data"]
        acts = [c for c in p["scene"]["candidates"] if c["kind"] == "eylem" and c["dur"] >= 1.8]
        if not acts:
            continue
        o = kurgu.StoryOptions()
        period = kurgu._rhythm(d, acts)
        W0, H0 = p["scene"]["width"], p["scene"]["height"]
        for r in acts:
            for w in kurgu._windows(r, d, o, period):
                lay = kurgu.choose_layout(w, W0, H0)
                w["inside"] = lay["inside"]
                sc = score_window(w)
                moments.append({"source": p["title"], "url": p["entry"].get("page") or str(p["video"]), "key": p["key"], "t0": w["s"], "t1": w["e"],
                                "opening_2s": opening_text(d, w), "sonuc": result_text(w), "crop_ok": lay["inside"], "layout": lay["layout"],
                                "usable": True, "license": p["entry"].get("license", ""),
                                "confidence": round(0.5 + 0.3 * w["sharp"] + (0.2 if not w["audio"]["silent"] else 0.0) - (0.2 if not lay["inside"] else 0.0), 2),
                                "scores": sc, "why": _why(sc), "potential": potential(sc["toplam"], ref_signal, lay["inside"])})
    moments.sort(key=lambda m: -m["scores"]["toplam"])
    shorts, unavailable = [], []
    want = max(1, min(5, count))
    n = 0
    for tpl in TEMPLATES:
        if not prepared or len(shorts) >= want:
            break
        n = len(shorts) + 1
        progress.set(f"Short {n}/{want} kuruluyor: {tpl['ad']}", 32 + 62 * (n - 1) / want)
        # en cok kalan eylemi olan kaynak
        order = sorted(prepared, key=lambda p: -_remaining_act(subtract(p["scene"], p["data"], used[p["key"]])))
        plan, src = None, None
        for p in order:
            pl = build_plan(p, tpl["id"], used[p["key"]], topic["query"])
            if pl and pl["clips"] and pl["total"] >= 8:
                plan, src = pl, p
                break
        if plan is None:
            unavailable.append({"n": n, "template": tpl["id"], "ad": tpl["ad"],
                                "neden": ("Dikey 9:16 pencereye sığan yakın plan işlem görüntüsü yok." if tpl["id"] == "yakin" else
                                          "Kalan kullanılabilir eylem görüntüsü bu kurgu için yetersiz (aynı görüntü tekrarlanmadı)."),
                                "eksik": kurgu.shot_list(topic["query"])[:3]})
            continue
        used[src["key"]] += used_ranges(plan)
        title = make_title(tpl["id"], topic["query"], vocab, src["title"], plan["total"], lang)
        name = f"short{n}_{re.sub(r'[^A-Za-z0-9]+', '_', title)[:40].strip('_')}"
        r = montaj.render(src["video"], src["info"], plan, folder, src["key"], "asmr", None, progress, name=name)
        q = kontrol.check(Path(r["file"]), plan, folder=folder, expect_audio=bool(src["info"].get("has_audio")))
        first, last = plan["clips"][0], plan["clips"][-1]
        d = src["data"]
        sc0 = score_window({**d.feat(first["s"], first["e"], "eylem"), "inside": first.get("inside", True)})
        mom = {"scores": sc0}
        shorts.append({"n": n, "template": tpl["id"], "ad": tpl["ad"], "title": title, "file": r["file"], "duration": r["duration"],
                       "reason": reason_sentence(tpl["id"], plan, mom, src),
                       "opening_2s": opening_text(d, d.feat(first["s"], first["e"], "eylem")),
                       "result": result_text(d.feat(last["s"], last["e"], "bekleme" if last["role"] == "sonuc" else "eylem")),
                       "crop_ok": all(c.get("inside", True) for c in plan["clips"]), "scores": sc0,
                       "potential": potential(sc0["toplam"], ref_signal, all(c.get("inside", True) for c in plan["clips"])),
                       "sources": [{"title": src["title"], "url": src["entry"].get("page") or "", "license": src["entry"].get("license", ""),
                                    "attribution": src["entry"].get("attribution", ""), "kind": src["entry"].get("kind", ""), "path": str(src["video"])}],
                       "ranges": [{"clip": c["id"], "role": c["role"], "s": c["s"], "e": c["e"], "layout": c["layout"]} for c in plan["clips"]],
                       "text": plan["clips"][0].get("text", ""), "qc": {"ok": q["ok"], "sorunlar": q["sorunlar"], "uyarilar": q["uyarilar"],
                                                                         "olcumler": q["olcumler"]},
                       "notes": plan.get("notes", []), "missing": plan.get("missing", [])})
    from . import kapak
    tags = [w.capitalize() for w in dict.fromkeys(re.findall(r"[a-z]{4,}", topic["query"].lower()))][:5]
    for s in shorts:
        e = next((x for x in sources if str(x.get("path")) == s["sources"][0]["path"]), {})
        s["rights_note"] = e.get("upload_block", "")
        kapak.enrich(s, tags)
    # farklilik denetimi
    overlap = []
    for i, a in enumerate(shorts):
        for b in shorts[i + 1:]:
            if a["sources"][0]["path"] == b["sources"][0]["path"]:
                for x in a["ranges"]:
                    for y in b["ranges"]:
                        if min(x["e"], y["e"]) - max(x["s"], y["s"]) > 0.05:
                            overlap.append((a["n"], b["n"]))
    out = {"v": 1, "topic": topic, "lang": lang, "folder": str(folder), "shorts": shorts, "unavailable": unavailable, "moments": moments[:12],
           "refs": [{k: r[k] for k in ("title", "channel", "url", "date", "views", "vpd", "is_short", "access", "access_note", "tier")} for r in refs],
           "overlaps": overlap, "created": time.strftime("%Y-%m-%d %H:%M")}
    (folder / "bes_shorts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "bes_ozet.txt").write_text(summary(out), encoding="utf-8")
    progress.set("hazır", 100)
    return out


def _why(sc: dict) -> str:
    comp = sorted([("açılış gücü", sc["acilis"]), ("önce–sonra farkı", sc["once_sonra"]), ("temiz işlem sesi", sc["ses"]), ("bağlam", sc["baglam"])], key=lambda x: -x[1])
    return f"{comp[0][0]} ({comp[0][1]:.2f}) ve {comp[1][0]} ({comp[1][1]:.2f}) öne çıkıyor; yüksek ses/hareket tek başına sayılmadı."


def summary(res: dict) -> str:
    L = [f"BEŞ SHORTS ÖZETİ — {res['topic']['label']} (arama: {res['topic']['query']})", "Üretim yerel; hiçbir şey yüklenmedi. Puanlar gerekçeli tahmindir, izlenme garantisi değildir.", ""]
    L.append("YOUTUBE REFERANSLARI (izlenme yaşa göre değerlendirildi)")
    for r in res["refs"][:12]:
        L.append(f"  - {r['title']} · {r['channel']} · {r['date']} · izlenme {r['views'] if r['views'] is not None else 'veri yok'}"
                 f" ({r['vpd'] if r['vpd'] is not None else '-'}/gün) · {'Shorts' if r['is_short'] else 'uzun'} · {r['tier']} · erişim: {r['access']}\n    {r['url']}")
    for s in res["shorts"]:
        L += ["", f"=== SHORTS {s['n']}: {s['title']}  ({s['duration']} sn, {s['ad']})  kontrol: {'GEÇTİ' if s['qc']['ok'] else 'SORUN VAR'}",
              f"Neden: {s['reason']}", f"İlk 2 sn: {s['opening_2s']}", f"Sonuç: {s['result']}",
              f"Viral potansiyel (tahmin): {s['potential']['seviye']} — " + "; ".join(s['potential']['gerekce']),
              "Kaynak: " + "; ".join(f"{x['title']} ({x['license']}) {x['url']}" + (f" [ATIF: {x['attribution']}]" if x['attribution'] else '') for x in s['sources']),
              "Zamanlar: " + ", ".join(f"{r['role']} {r['s']:.1f}-{r['e']:.1f}" for r in s["ranges"]),
              "Dosya: " + Path(s["file"]).name]
        L += ["Uyarı: " + u for u in s["qc"]["uyarilar"]] + ["Sorun: " + u for u in s["qc"]["sorunlar"]]
    for u in res["unavailable"]:
        L += ["", f"=== SHORTS {u['n']} ({u['ad']}): ÜRETİLEMEDİ — {u['neden']}"] + ["  Eksik çekim: " + x for x in u["eksik"]]
    return "\n".join(L)


def from_speech(topic: dict, refs: list, src: dict, res: dict, by: dict) -> dict:
    """Konusma hattinin ciktisini ayni 1-5 numarali gruba cevirir (aciklama, kapak, kaynak, GERCEK zaman araliklari)."""
    from . import kapak
    tags = [w.upper() if len(w) <= 3 else w.capitalize() for w in re.findall(r"[a-z0-9]+", topic["query"].lower())][:5]
    tags = ["".join(tags)] if tags else []
    shorts = []
    for n, r in enumerate(res["results"], 1):
        m = by.get(r["id"]) or {}
        q = r.get("dogrulama") or {"ok": True, "sorunlar": []}
        text = (m.get("text") or "").strip()
        score = float(r.get("score") or 0)
        s = {"n": n, "template": "konusma", "ad": "En güçlü an (konuşma)", "title": r.get("title") or f"Short {n}", "file": r["file"],
             "duration": round(float(r.get("e") or 0) - float(r.get("s") or 0), 1),
             "rights_note": src.get("upload_block", ""),
             "reason": (m.get("reason") or "Konuşma, ses ve görüntü puanı bu videoda en yüksek bölümlerden")[:200],
             "opening_2s": f"İlk sözler: \"{' '.join(text.split()[:8])}\"" if text else "Konuşma metni yok",
             "result": f"Son sözler: \"{' '.join(text.split()[-8:])}\"" if text else "Konuşma metni yok",
             "potential": {"seviye": "yüksek" if score >= 80 else "orta" if score >= 55 else "düşük", "neden": f"videodaki diğer anlara göre puan {score:.0f}; tahmindir"},
             "sources": [{"title": src.get("title", ""), "url": src.get("page") or "", "license": src.get("license", ""),
                          "attribution": src.get("attribution", ""), "kind": src.get("kind", ""), "path": src["path"]}],
             "ranges": [{"clip": 1, "role": "an", "s": float(r.get("s") or 0), "e": float(r.get("e") or 0), "layout": ""}],
             "qc": {"ok": bool(q.get("ok", True)), "sorunlar": list(q.get("sorunlar") or []), "uyarilar": [], "olcumler": q.get("bilgi") or {}}}
        kapak.enrich(s, tags)
        shorts.append(s)
    out = {"v": 1, "topic": topic, "folder": res["folder"], "shorts": shorts, "unavailable": [], "moments": [], "refs": [
        {k: r.get(k) for k in ("title", "channel", "url", "date", "views", "vpd", "is_short", "access", "access_note", "tier")} for r in refs],
        "overlaps": [], "created": time.strftime("%Y-%m-%d %H:%M")}
    (Path(res["folder"]) / "bes_shorts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
