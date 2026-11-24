"""Sahneye gore kurgu plani (restorasyon / ASMR Shorts), LLM'siz.

Hikaye iskeleti (kronolojik; ayni kaynak araligi ASLA iki kez kullanilmaz, malzeme kisaysa doldurma YOK):
  1. ACILIS  : hasar net gorunur -> aletin ilk temasi (ilk 1-2 sn'de "neye bakiyorum, neden devam edeyim")
  2. SUREC   : her kesit yeni bir asama; kesimler hareketin dip noktasina (vurus/firca donusu) oturur
  3. SONUC   : sonuc net, sabit kadrajda tatmin edici sure tutulur (kuyruk payi; video biter bitmez kesilmez)
Hedef ~20-35 sn. Her kesit icin kaynak zamanlari, kadraj (9:16 / 4:5+bulanik / tam kare), kadraj yolu, ses durumu ve
"emin degilim" bayragi plana yazilir; onizlemede tek tek duzeltilebilir. Otomatik zoom ve gosterisli gecis YOKTUR.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Optional

import numpy as np

from . import dislama, sahne

log = logging.getLogger("jarvis.studio.kurgu")


@dataclass
class StoryOptions:
    target: float = 28.0          # hedef sure (sn)
    min_len: float = 20.0
    max_len: float = 35.0
    min_clip: float = 1.8
    max_clip: float = 4.8
    opening: float = 3.2          # acilis kesidi (hasar -> ilk temas)
    result_len: float = 3.8       # sonuc kesidi (kuyruk payi dahil)
    layout: str = "auto"          # auto | fill | wide | fit
    topic: str = ""
    lead: bool = True             # acilista hasar (bekleme) kadrajini de goster; False: dogrudan eylemle ac
    result: bool = True           # sonuc kesidi ekle
    exclude: list = field(default_factory=list)   # [[s, e, neden], ...] kurguya girmeyecek araliklar (konusan yuz, baslik karti)


# ---------------------------------------------------------------- kadraj

def window_frac(W0: int, H0: int, layout: str) -> float:
    """Kaynak genisliginin kacta kaci cikis penceresine girer."""
    if layout == "fit":
        return 1.0
    ar = 9 / 16 if layout == "fill" else 0.8
    return float(min(1.0, (H0 * ar) / max(1, W0)))


def choose_layout(feat: dict, W0: int, H0: int, force: str = "auto") -> dict:
    """Eylem kutusunu (el + alet + yuzey) penceresine sigdiran en dar kadraji secer; sigmiyorsa genisletir."""
    box, cx_path = feat["box"], feat["cx_path"]
    act = feat.get("kind") == "eylem"
    portrait = W0 / max(1, H0) <= 0.62
    if portrait:
        return {"layout": "fill", "cx0": 0.5, "cx1": 0.5, "win": 1.0, "inside": True, "reason": "dikey kaynak"}
    bw = box[2] - box[0]
    need = bw + 0.06
    w9, w45 = window_frac(W0, H0, "fill"), window_frac(W0, H0, "wide")
    if force in ("fill", "wide", "fit"):
        lay = force
    elif need <= w9:
        lay = "fill"
    elif need <= w45:
        lay = "wide"
    elif not act or need <= 0.85:
        lay = "wide"                                       # eylem pencereden genis: kadraj eylemi takip eder (asagida isaretlenir)
    else:
        lay = "fit"
    win = window_frac(W0, H0, lay)
    if lay == "fit":
        return {"layout": "fit", "cx0": 0.5, "cx1": 0.5, "win": 1.0, "inside": True,
                "reason": "eylem alani dar pencereye sığmıyor: tam kare"}

    def fit_c(c: float) -> float:
        lo, hi = box[2] + 0.03 - win / 2, box[0] - 0.03 + win / 2          # kutu icerde kalacak merkez araligi
        if lo <= hi:
            c = min(max(c, lo), hi)
        else:
            c = (box[0] + box[2]) / 2                                       # sigmiyor: kutuyu ortala
        return float(min(max(c, win / 2), 1 - win / 2))
    c0, c1 = fit_c(cx_path[0]), fit_c(cx_path[1])
    if abs(c1 - c0) < 0.03:                                                 # kucuk fark: sabit kadraj (titremesin)
        c0 = c1 = fit_c(feat["center"][0])
    # yakin cekimde (el/alet kareyi dolduruyor) hicbir pencere sigdiramaz: pencerenin %25'i kadar tasma "sigiyor" sayilir
    inside = (not act) or need <= win * 1.25 or (c0 - win / 2 <= box[0] + 0.005 and c0 + win / 2 >= box[2] - 0.005)
    reason = {"fill": "9:16 kırpma", "wide": "4:5 pencere + bulanık zemin"}[lay]
    if not inside:
        reason += " (eylem kutusu tam sığmıyor)"
    return {"layout": lay, "cx0": round(c0, 3), "cx1": round(c1, 3), "win": round(win, 3), "inside": bool(inside),
            "reason": reason}


# ---------------------------------------------------------------- puan

def clip_score(f: dict) -> float:
    a = f["audio"]
    s = (0.34 * min(1.0, f["act"] / 1.2) + 0.22 * f["sharp"] + 0.10 * f["expo"]
         + 0.12 * (0.0 if a["silent"] else 1.0) + 0.12 * min(1.0, f["progress"] * 2.5 + 0.15) + 0.10)
    if f["jitter"] > 0.8:
        s -= 0.25
    if f["blur_rel"] < 0.6:
        s -= 0.2
    s -= min(0.3, 0.1 * a["spikes"])
    if a["tonal"] > 0.5:
        s -= 0.15
    return float(max(0.0, s))


def _rhythm(d: "sahne.Data", acts: list[dict]) -> float:
    gaps: list[float] = []
    for r in acts:
        m = d.local_minima(r["s"], r["e"], 0.8)
        gaps += list(np.diff(m))
    return float(np.median(gaps)) if len(gaps) >= 3 else 2.0


def _windows(r: dict, d: "sahne.Data", o: StoryOptions, period: float) -> list[dict]:
    """Eylem araligini hareketin dip noktalarinda kesit adaylarina boler (kesim = hareketin basi/sonu)."""
    pts = [r["s"]] + [t for t in d.local_minima(r["s"], r["e"], 0.8) if r["s"] + 0.6 < t < r["e"] - 0.6] + [r["e"]]
    pref = float(np.clip(np.ceil(2.8 / period) * period if period > 0.3 else 3.0, o.min_clip + 0.6, o.max_clip - 0.6))
    out: list[tuple[float, float]] = []
    i = 0
    while i < len(pts) - 1:
        j = i + 1
        while j < len(pts) - 1 and pts[j] - pts[i] < pref:
            j += 1
        a, b = pts[i], pts[j]
        if b - a > o.max_clip:                                   # dip noktasi yoksa sabit parcala
            n = int(np.ceil((b - a) / pref))
            edges = np.linspace(a, b, n + 1)
            out += [(float(edges[k]), float(edges[k + 1])) for k in range(n)]
        elif b - a >= o.min_clip:
            out.append((a, b))
        i = j
    if not out and r["e"] - r["s"] >= o.min_clip:
        out = [(r["s"], min(r["e"], r["s"] + o.max_clip))]
    return [d.feat(a, b, "eylem") for a, b in out]


def _tdiff(d: "sahne.Data", t_a: float, t_b: float) -> float:
    return float(np.abs(d.thumb_at(t_a).astype(np.float32) - d.thumb_at(t_b).astype(np.float32)).mean())


# ---------------------------------------------------------------- eksik cekim tarifi

def shot_list(topic: str = "") -> list[str]:
    t = f" ({topic})" if topic else ""
    return [f"Hasar{t}: sabit, net ve iyi ışıklı yakın plan, 3-4 sn; pas/kir/çatlak tam görünsün.",
            "İlk temas: alet yüzeye ilk değdiği an, el + alet + yüzey aynı kadrajda, 2-3 sn.",
            "Süreç: her aşamada (kaba temizlik, ince işlem, parlatma) 3-5 sn'lik 3-4 ayrı çekim; kamera sabit, ses temiz.",
            "Ara sonuç: işlemin yarısında 'şurası bitti, burası kaldı' karşılaştırması gösteren geniş açı, 2-3 sn.",
            "Sonuç: aynı açıdan temiz yüzey, ışık yansıması hareket ederken 4-5 sn; çekimi biter bitmez kesme."]


# ---------------------------------------------------------------- ana plan

def _clip(role: str, f: dict, W0: int, H0: int, o: StoryOptions, why: list[str], uncertain: list[str]) -> dict:
    lay = choose_layout(f, W0, H0, o.layout)
    a = f["audio"]
    if not lay["inside"]:
        uncertain.append("eylem alanı pencereden geniş; kadraj eylemi takip ediyor, önizlemede kontrol et")
    if a["silent"] and f["kind"] != "foto":
        uncertain.append("kaynak ses sessiz")
    if a["tonal"] > 0.5:
        uncertain.append("kaynak sesinde konuşma/müzik olabilir")
    if f["jitter"] > 0.8:
        uncertain.append("kamera sarsıntısı var")
    if a["spikes"]:
        uncertain.append("ani yüksek ses var (ses işleme yumuşatır)")
    return {"role": role, "s": round(f["s"], 2), "e": round(f["e"], 2), "dur": round(f["e"] - f["s"], 2),
            "layout": lay["layout"], "cx0": lay["cx0"], "cx1": lay["cx1"], "win": lay["win"], "inside": lay["inside"],
            "score": round(clip_score(f), 3), "act": f["act"], "sharp": f["sharp"], "box": f["box"],
            "audio": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.items()},
            "why": why, "uncertain": uncertain, "enabled": True, "text": ""}


def plan(analysis: dict, data: "sahne.Data", o: Optional[StoryOptions] = None) -> dict:
    o = o or StoryOptions()
    W0, H0, D = analysis["width"], analysis["height"], analysis["duration"]
    cands = dislama.cut_candidates(analysis["candidates"], o.exclude)
    acts = [c for c in cands if c["kind"] == "eylem" and c["dur"] >= o.min_clip - 0.3]
    idles = [c for c in cands if c["kind"] == "bekleme" and c["dur"] >= 1.0]
    notes: list[str] = []
    missing: list[str] = []
    if analysis["audio_summary"].get("silent"):
        notes.append("Kaynak ses sessiz ya da çok kısık: ASMR sürümü sessiz olur; kendi sesini ekleyebilir ya da anlatımlı sürümü seçebilirsin.")
    if not acts:
        missing = ["Videoda belirgin bir işlem/eylem bulunamadı."] + shot_list(o.topic)
        return {"v": 1, "clips": [], "total": 0.0, "notes": notes, "missing": missing, "options": asdict(o),
                "source": {"w": W0, "h": H0, "duration": D}}
    period = _rhythm(data, acts)
    first = acts[0]
    clips: list[dict] = []
    used: list[tuple[float, float]] = []

    # --- SONUC: kaynagin son kararli bolumu
    res_run = None
    tail = [c for c in idles if c["e"] >= D - 0.35 * max(D, 1) and c["sharp"] >= 0.3 and c["s"] > first["s"]]
    if tail:
        # sonuc: sonda kararli, yeterince uzun (>=2,5 sn) en son bekleme araligi; yoksa en uzunu. (Video sonu cogu zaman kisa
        # bir "izlediginiz icin tesekkurler/abone ol" karti olur: kisa son aralik yerine uzun kararli sahne tercih edilir.)
        long_ok = [c for c in tail if c["dur"] >= 2.5]
        res_run = long_ok[-1] if long_ok else max(tail, key=lambda c: c["dur"])
    elif acts[-1]["e"] >= D * 0.7:
        res_run = acts[-1]
    res_win = None
    if res_run is not None:
        e = res_run["e"]
        s = max(res_run["s"], e - o.result_len)
        if res_run["kind"] == "eylem":
            res_win = data.feat(max(res_run["s"], e - o.result_len), e, "eylem")
        else:
            res_win = data.feat(s, e, "bekleme")
        if res_win["e"] - res_win["s"] < 2.0:
            missing.append("Sonucu gösteren sabit kadraj kısa (<2 sn); son kare kısa süre tutulacak. Sonucu ~4-5 sn çek.")
    else:
        missing.append("Sonucu net gösteren sabit bir final kadrajı bulunamadı: temiz yüzeyi aynı açıdan 4-5 sn çek.")

    if not o.result:
        res_win = None
        missing = [m for m in missing if not m.startswith("Sonuc")]

    # --- ACILIS: hasar (bekleme) -> ilk temas
    pre = next((c for c in reversed(idles) if c["e"] <= first["s"] + 0.3 and first["s"] - c["e"] < 4.0), None)
    lead = 0.0
    if pre is not None and pre["dur"] >= 1.0 and o.lead:
        lead = float(min(1.4, pre["dur"] - 0.1))
    elif o.lead:
        missing.append("Hasarı gösteren ayrı, sabit bir yakın plan yok: açılış doğrudan ilk temasla başlıyor; "
                       "hasarı 2-3 sn net çekersen ilk 2 saniye çok daha anlaşılır olur.")
    o_start = first["s"] - lead
    o_end = min(first["e"], first["s"] + max(1.6, o.opening - lead))
    mins = [t for t in data.local_minima(first["s"], first["e"], 0.8) if first["s"] + 1.5 <= t <= first["s"] + o.opening + 0.6]
    if mins:
        o_end = min(first["e"], mins[0])
    if res_win is not None and o_end > res_win["s"]:
        o_end = res_win["s"]
    of = data.feat(o_start, o_end, "eylem")
    if lead > 0:
        of["box"] = first["box"]                    # kadraj, ilk temasin yaptigi eylem alanina gore
        of["cx_path"], of["center"] = first["cx_path"], first["center"]
    why = ["açılış: " + ("hasar görünür, sonra aletin ilk teması" if lead > 0 else "aletin ilk teması")]
    clips.append(_clip("acilis", of, W0, H0, o, why, []))
    used.append((o_start, o_end))

    # --- SUREC
    budget = o.target - (o_end - o_start) - ((res_win["e"] - res_win["s"]) if res_win else 0.0)
    lo_t = o_end
    hi_t = res_win["s"] if res_win else D
    wins: list[dict] = []
    for r in acts:
        a, b = max(r["s"], lo_t), min(r["e"], hi_t)
        if b - a < o.min_clip:
            continue
        sub = dict(r, s=a, e=b)
        wins += _windows(sub, data, o, period)
    wins = [w for w in wins if w["act"] >= 0.25 and w["e"] - w["s"] >= o.min_clip - 0.05]
    for w in wins:
        w["_sc"] = clip_score(w)
    mean_len = float(np.mean([w["e"] - w["s"] for w in wins])) if wins else 3.0
    n_proc = int(max(0, min(len(wins), round(budget / max(mean_len, 1.5)))))
    chosen: list[dict] = []
    if n_proc > 0 and wins:
        edges = np.linspace(lo_t, hi_t, n_proc + 1)
        prev_t = None
        for k in range(n_proc):
            grp = [w for w in wins if edges[k] <= w["mid_t"] < edges[k + 1] + (1e-6 if k == n_proc - 1 else 0)]
            grp.sort(key=lambda w: w["_sc"], reverse=True)
            pick = None
            for w in grp:
                ref_t = (chosen[-1]["mid_t"] if chosen else (o_start + o_end) / 2)
                if _tdiff(data, ref_t, w["mid_t"]) >= 2.5 or not chosen:   # yeni asama: onceki kesitten gorsel fark
                    pick = w
                    break
            if pick is None and grp:
                continue                                                    # ayni gorunuyor: tekrar sayilir, atla
            if pick is not None:
                pick["_alt"] = grp[1]["_sc"] if len(grp) > 1 else 0.0
                chosen.append(pick)
    # hedefe ulasilamadiysa ve kullanilmamis ayri kesit varsa ekle (tekrar/doldurma yok)
    def total_len() -> float:
        return (o_end - o_start) + sum(c["e"] - c["s"] for c in chosen) + ((res_win["e"] - res_win["s"]) if res_win else 0.0)
    rest = sorted([w for w in wins if all(abs(w["mid_t"] - c["mid_t"]) > 1.0 for c in chosen)], key=lambda w: -w["_sc"])
    for w in rest:
        if total_len() >= o.target - 1.0:
            break
        if all(_tdiff(data, w["mid_t"], c["mid_t"]) >= 2.5 for c in chosen):
            chosen.append(w)
    chosen.sort(key=lambda w: w["s"])
    while total_len() > o.max_len and len(chosen) > 1:
        chosen.remove(min(chosen, key=lambda w: w["_sc"]))
    for k, w in enumerate(chosen, 1):
        unc: list[str] = []
        why = [f"süreç {k}: eylem {w['act']:.2f}, netlik {w['sharp']:.2f}", "önceki kesitten görsel olarak farklı aşama"]
        if w.get("_alt", 0) and abs(w["_sc"] - w["_alt"]) < 0.04:
            unc.append("aynı bölgede neredeyse eşit puanlı başka kesit var")
        clips.append(_clip("surec", w, W0, H0, o, why, unc))
        used.append((w["s"], w["e"]))

    # --- sonuc en sonda
    if res_win is not None:
        hold = ["sonuç: sabit kadraj, kuyruk payıyla tutulur"]
        unc = [] if res_win["e"] - res_win["s"] >= 2.0 else ["sonuç kısa"]
        rc = _clip("sonuc", res_win, W0, H0, o, hold, unc)
        rc["tail_hold"] = round(max(0.0, 2.2 - (res_win["e"] - res_win["s"])), 2)
        clips.append(rc)
    total = sum(c["dur"] + c.get("tail_hold", 0.0) for c in clips)
    if total < o.min_len:
        notes.append(f"Kullanılabilir görüntü kısa: {total:.0f} sn (hedef {o.min_len:.0f}-{o.max_len:.0f} sn). "
                     "Aynı görüntüyü tekrarlayıp doldurmadım. Daha fazla çekim eklersen süre uzar.")
        if len(clips) < 3:
            missing += shot_list(o.topic)
    for i, c in enumerate(clips, 1):
        c["id"] = i
    # tekrar korumasi (planin kendi tutarliligi)
    for i, a in enumerate(clips):
        for b in clips[i + 1:]:
            if min(a["e"], b["e"]) - max(a["s"], b["s"]) > 0.05:
                notes.append(f"Uyarı: kesit {a['id']} ve {b['id']} kaynakta çakışıyor.")
    return {"v": 1, "clips": clips, "total": round(total, 1), "notes": notes, "missing": missing,
            "options": asdict(o), "source": {"w": W0, "h": H0, "duration": D}, "rhythm_s": round(period, 2)}


# ---------------------------------------------------------------- yalniz fotograf: kisa once-sonra

def plan_photos(paths: list[str], topic: str = "") -> dict:
    """Yalniz fotograf varsa: dürüst, kısa ÖNCE–SONRA. Islem gosterilmez (yapilmamis islem olmus gibi gosterilmez)."""
    if len(paths) < 2:
        return {"v": 1, "clips": [], "total": 0.0, "notes": [], "options": {}, "source": {},
                "missing": ["Önce–sonra için en az 2 fotoğraf gerekir: biri hasarlı hâl, biri sonuç."] + shot_list(topic)}
    first, last = paths[0], paths[-1]
    mk = lambda i, role, p, dur, txt: {"id": i, "role": role, "photo": p, "s": 0.0, "e": dur, "dur": dur,  # noqa: E731
                                       "layout": "fill", "cx0": 0.5, "cx1": 0.5, "win": 1.0, "inside": True, "score": 0.0,
                                       "why": ["fotoğraf: işlem gösterilmez"], "uncertain": [], "enabled": True, "text": txt,
                                       "audio": {"silent": True, "spikes": 0, "tonal": 0.0, "rms": -90.0}}
    clips = [mk(1, "acilis", first, 2.8, "BEFORE"), mk(2, "sonuc", last, 3.6, "AFTER")]
    return {"v": 1, "clips": clips, "total": 6.4, "options": {}, "source": {}, "photo_only": True,
            "notes": ["Yalnız fotoğraf var: kısa önce–sonra hazırlandı (~6 sn). Fotoğraflardan işlem görüntüsü uydurulmadı; "
                      "20-35 sn'lik süreçli Shorts için işlem videosu gerekir."], "missing": shot_list(topic)}
