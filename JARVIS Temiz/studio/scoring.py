"""Onemli an secimi: konusma + ses + goruntu birlikte degerlendirilir.

1. Konusma cumlelere bolunur; adaylar cumle sinirlarindan baslayip biter (cumle ortasinda kesilmez).
2. Her aday sezgisel olarak 0-100 puanlanir: acilis gucu, enerji/ton, tepki (kahkaha/alkis benzeri),
   metin (soru, sayi, guclu kelime), konusma yogunlugu, gorsel hareket/yuz, butunluk, anlasilirlik.
3. En iyi adaylar dil modeline (Gemini -> yerel Ollama) verilir; model komik/saskinlik/duygu/merak puani,
   baslik, aciklama, hashtag verir. Nihai puan iki puanin birlesimidir. Model yoksa sezgisel puan kullanilir.
Puan izlenme garantisi degildir; yalnizca ayni videodaki bolumleri birbiriyle karsilastirir.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

import numpy as np

from . import common, llm

log = logging.getLogger("jarvis.studio.scoring")

CONNECT_START = {"and", "but", "so", "because", "also", "or", "then", "which", "ve", "ama", "fakat", "çünkü",
                 "yani", "ayrıca", "sonra", "ki", "ya", "de", "da"}
FILLER = {"um", "uh", "uhm", "eh", "ee", "ıı", "şey", "hmm"}
HOT = {"incredible", "unbelievable", "crazy", "insane", "shocking", "never", "worst", "best", "secret", "wow",
       "amazing", "stupid", "funny", "huge", "terrible", "massive", "disaster", "war", "money", "killed", "dead",
       "love", "hate", "fired", "wrong", "lie", "truth", "biggest", "greatest", "billion", "million", "nobody",
       "everybody", "mistake", "fake", "scary", "dangerous", "impossible",
       "inanılmaz", "şok", "çılgın", "delilik", "asla", "sır", "vay", "komik", "korkunç", "muhteşem", "gerçek",
       "yalan", "para", "savaş", "aşk", "nefret", "rezalet", "felaket", "kimse", "hiç", "şaşırdım", "milyon",
       "milyar", "hata", "sahte", "tehlikeli", "imkansız", "imkânsız", "ölümcül", "efsane"}
ABBREV = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "u.s.", "no.", "sn.", "prof.", "jr.", "sr."}
_END = re.compile(r"[.!?…]['\")\]]*$")


def _norm_word(w: str) -> str:
    return re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", w.lower().replace("I", "ı").replace("İ", "i"))


# ---------------------------------------------------------------- cumleler

def build_sentences(words: list[dict]) -> list[dict]:
    sents: list[dict] = []

    def mk(i0: int, i1: int) -> dict:
        return {"s": words[i0]["s"], "e": words[i1]["e"], "i0": i0, "i1": i1,
                "text": " ".join(w["w"] for w in words[i0:i1 + 1])}

    i0 = 0
    for i, w in enumerate(words):
        gap = (words[i + 1]["s"] - w["e"]) if i + 1 < len(words) else 99.0
        end = bool(_END.search(w["w"])) and w["w"].lower() not in ABBREV
        # noktalamasiz uzun durak da cumle sonu sayilir, ama virgul/iki nokta sonrasi dramatik durak sayilmaz
        pause_end = gap > 1.5 or (gap > 0.9 and not w["w"].rstrip("\"')").endswith((",", ";", ":", "-", "—", "–")))
        if end or pause_end:
            sents.append(mk(i0, i))
            i0 = i + 1
    if i0 < len(words):
        sents.append(mk(i0, len(words) - 1))
    return sents


# ---------------------------------------------------------------- sinyal yardimcilari

def _rank(a: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    a = np.asarray(a, float)
    out = np.zeros(len(a))
    idx = np.where(mask)[0] if mask is not None else np.arange(len(a))
    if len(idx) < 2:
        return out
    order = a[idx].argsort().argsort()
    out[idx] = order / (len(idx) - 1)
    return out


def _smooth(a: np.ndarray, k: int) -> np.ndarray:
    return np.convolve(np.asarray(a, float), np.ones(k) / k, mode="same")


class Ctx:
    """Videonun saniye basina normalize edilmis sinyalleri."""

    def __init__(self, words: list[dict], sig: dict, duration: float) -> None:
        n = int(duration) + 1
        self.n = n

        def fit(a) -> np.ndarray:
            a = np.asarray(a, float)
            if len(a) < n:
                a = np.pad(a, (0, n - len(a)))
            return a[:n]

        speech = np.zeros(n, bool)
        for w in words:
            speech[int(w["s"]):min(n, int(w["e"]) + 1)] = True
        self.speech = speech
        rms = fit(sig["rms"])
        self.rms_r = _rank(_smooth(rms, 3))
        self.pitch_r = _rank(fit(sig["pitch"]), speech & (fit(sig["pitch"]) > 0))
        self.cent_r = _rank(fit(sig["cent"]), speech)
        flat_r = _rank(fit(sig["flat"]))
        self.laugh = flat_r * (rms > np.median(rms)) * (~speech | (self.rms_r > 0.7))
        self.arousal = 0.4 * self.rms_r + 0.3 * self.pitch_r + 0.15 * self.cent_r + 0.15 * self.laugh
        self.motion_r = _rank(_smooth(fit(sig["motion"]), 3))
        self.faces = fit(sig["faces"])
        self.area = fit(sig["area"])
        self.cuts = np.array(sig.get("cuts") or [], float)
        self.rms = rms
        self.words = words
        self._starts = [w["s"] for w in words]

    def slice(self, s: float, e: float) -> list[dict]:
        """[s, e] icindeki kelimeler (ikili arama; uzun videolarda hizli)."""
        import bisect

        i = bisect.bisect_left(self._starts, s - 0.01)
        j = bisect.bisect_right(self._starts, e)
        return [w for w in self.words[i:j] if w["e"] <= e + 0.01]


# ---------------------------------------------------------------- aday puanlama

def _text_score(text: str, wcount: int) -> float:
    q = min(text.count("?"), 2) / 2
    ex = min(text.count("!"), 2) / 2
    nums = min(len(re.findall(r"\d", text)), 4) / 4
    toks = [_norm_word(t) for t in text.split()]
    hot = min(sum(1 for t in toks if t in HOT) / max(wcount, 1) * 12, 1.0)
    laugh = 1.0 if re.search(r"haha|hehe|\blol\b|laugh|gül", text.lower()) else 0.0
    return min(1.0, 0.22 * q + 0.18 * ex + 0.15 * nums + 0.30 * hot + 0.15 * laugh + 0.1)


def _hook_score(first_text: str, hook_arousal: float, first_word: str) -> float:
    toks = first_text.split()
    short = 1.0 if 3 <= len(toks) <= 14 else 0.5
    q = 0.25 if "?" in first_text else 0.0
    num = 0.15 if re.search(r"\d", first_text) else 0.0
    ex = 0.1 if "!" in first_text else 0.0
    hot = 0.2 if any(_norm_word(t) in HOT for t in toks) else 0.0
    base = 0.35 * short + q + num + ex + hot + 0.3 * hook_arousal
    if _norm_word(first_word) in CONNECT_START:
        base *= 0.55     # onceki cumleye bagli baslangic: baglam eksik
    if _norm_word(first_word) in FILLER:
        base *= 0.7
    return float(min(1.0, base))


def score_window(s: float, e: float, words: list[dict], ctx: Ctx) -> tuple[float, dict, list[str]]:
    a, b = int(s), min(ctx.n, int(e) + 1)
    dur = max(e - s, 1.0)
    ww = ctx.slice(s, e)
    wc = len(ww)
    text = " ".join(w["w"] for w in ww)
    issues: list[str] = []
    ar = ctx.arousal[a:b]
    hook_ar = float(ctx.arousal[a:min(b, a + 4)].mean()) if b > a else 0.0
    sp = ctx.speech[a:b]
    comps = {
        "acilis": _hook_score(" ".join(w["w"] for w in ww[:14]), hook_ar, ww[0]["w"] if ww else ""),
        "enerji": float(0.5 * ar.mean() + 0.3 * np.percentile(ar, 90) + 0.2 * (ctx.pitch_r[a:b].mean())) if len(ar) else 0,
        # tepki: en az ~3 sn suren, videonun en yuksek %25'ine giren gurultulu/yuksek ses (kahkaha, alkis)
        "tepki": float(np.clip((_smooth(ctx.laugh[a:b], 3).max() - 0.6) / 0.35, 0, 1)) if b - a >= 3 else 0.0,
        "metin": _text_score(text, wc),
    }
    wps = wc / dur
    comps["yogunluk"] = float(np.clip(1.0 - abs(wps - 2.6) / 2.6, 0, 1)) * (0.6 + 0.4 * float(sp.mean() if len(sp) else 0))
    face_ratio = float((ctx.faces[a:b] > 0).mean()) if b > a else 0.0
    cuts_in = int(((ctx.cuts >= s) & (ctx.cuts <= e)).sum()) if len(ctx.cuts) else 0
    cut_rate = cuts_in / dur * 10
    cut_ok = 1.0 if 0.3 <= cut_rate <= 3 else 0.6
    comps["gorsel"] = float(0.4 * ctx.motion_r[a:b].mean() + 0.4 * face_ratio + 0.2 * cut_ok) if b > a else 0.0
    probs = [w.get("p", 0.9) for w in ww]
    pm = float(np.mean(probs)) if probs else 0.0
    low = float(np.mean([p < 0.45 for p in probs])) if probs else 1.0
    comps["anlasilirlik"] = float(np.clip((pm - 0.5) / 0.4, 0, 1)) * (1 - low)
    # tekrar eden / dagınık konusma (ornegin gazeteci sesleri, "Mr. President" tekrarlari)
    toks = [_norm_word(w["w"]) for w in ww]
    bigrams = list(zip(toks, toks[1:]))
    rep = 1 - len(set(bigrams)) / len(bigrams) if bigrams else 0.0
    if rep > 0.12:
        comps["anlasilirlik"] *= float(np.clip(1 - rep * 2.5, 0.2, 1))
        issues.append("Tekrarlayan ya da dağınık konuşma var.")
    # butunluk: bitis cumle sonu (uretim geregi); baslangic baglac mi?
    first = _norm_word(ww[0]["w"]) if ww else ""
    comps["butunluk"] = 0.4 if first in CONNECT_START else 1.0
    if low > 0.25:
        issues.append("Bazı kelimeler net anlaşılmıyor (konuşma tanıma güveni düşük).")
    if len(sp) and sp.mean() < 0.55:
        issues.append("Bölümde uzun sessizlikler var.")
    if first in CONNECT_START:
        issues.append("Bölüm önceki cümleye bağlı başlıyor; bağlam eksik olabilir.")
    if face_ratio < 0.3:
        issues.append("Yüz az görünüyor; kadraj ortalamaya dönecek.")
    W = {"acilis": 18, "enerji": 20, "tepki": 8, "metin": 16, "yogunluk": 8, "gorsel": 12, "butunluk": 10,
         "anlasilirlik": 8}
    total = sum(W[k] * float(np.clip(comps[k], 0, 1)) for k in W)
    return float(total), {k: round(float(v), 3) for k, v in comps.items()}, issues


# ---------------------------------------------------------------- aday uretimi

def gen_candidates(sents: list[dict], words: list[dict], duration: float, min_len: float, max_len: float) -> list[dict]:
    cands: list[dict] = []
    n = len(sents)
    for i in range(n):
        i0 = sents[i]["i0"]
        while i0 <= sents[i]["i1"] and _norm_word(words[i0]["w"]) in FILLER:
            i0 += 1
        if i0 > sents[i]["i1"]:
            continue
        start = words[i0]["s"]
        extra = 0
        for j in range(i, n):
            end = sents[j]["e"]
            dur = end - start
            if dur > max_len:
                break
            if dur >= min_len:
                nxt = sents[j + 1]["s"] if j + 1 < n else duration
                cands.append({"s": max(0.0, start - 0.25), "e": min(end + 0.35, nxt - 0.05 if nxt - 0.05 > end else end,
                                                                  duration)})
                extra += 1
                if extra >= 3:
                    break
    return cands


def _overlap(a: dict, b: dict) -> float:
    inter = max(0.0, min(a["e"], b["e"]) - max(a["s"], b["s"]))
    return inter / max(1e-6, min(a["e"] - a["s"], b["e"] - b["s"]))


def nms(items: list[dict], k: int, key: str, max_overlap: float = 0.2) -> list[dict]:
    out: list[dict] = []
    for c in sorted(items, key=lambda x: x[key], reverse=True):
        if all(_overlap(c, o) <= max_overlap for o in out):
            out.append(c)
        if len(out) >= k:
            break
    return out


# ---------------------------------------------------------------- dil modeli degerlendirmesi

_PROMPT = """Sen deneyimli bir kısa video (YouTube Shorts / Reels) editörüsün. Aşağıda uzun bir videonun aday \
bölümlerinin konuşma dökümü var.
Her aday için dürüstçe 0-100 puan ver: komik, şaşırtıcı, duygusal, merak uyandıran, heyecanlı ya da çok öğretici \
olup olmadığına, ilk 3 saniyedeki açılış gücüne ve tek başına anlaşılırlığına bak. Sıradan, bağlamı eksik ya da \
sıkıcı bölümlere düşük puan ver. Puan izlenme garantisi değildir; yalnızca adayları birbiriyle karşılaştırır.
Başlık, açıklama ve hashtag'ler konuşmanın GERÇEK anlamını yansıtsın; yanıltıcı ya da uydurma olmasın. \
Başlık/açıklama dili: {dil}.
SADECE şu biçimde bir JSON dizisi yaz (her aday için bir öğe):
[{{"id":0,"puan":72,"tur":"komik|saskinlik|duygusal|bilgi|merak|gerilim","baslik":"en fazla 60 karakter",\
"aciklama":"en fazla 140 karakter","hashtags":["#a","#b","#c"],"kanca":"açılış neden güçlü/zayıf","sorun":"anlaşılmayan \
ya da eksik bağlam varsa kısa not, yoksa boş","neden":"kısa gerekçe"}}]

ADAYLAR:
{adaylar}
"""


RATING_SCHEMA = {
    "type": "object",
    "properties": {"adaylar": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"}, "puan": {"type": "integer"}, "tur": {"type": "string"},
            "baslik": {"type": "string"}, "aciklama": {"type": "string"},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "kanca": {"type": "string"}, "sorun": {"type": "string"}, "neden": {"type": "string"}},
        "required": ["id", "puan", "baslik", "aciklama", "hashtags"]}}},
    "required": ["adaylar"],
}


def _cand_text(c: dict, maxc: int = 650) -> str:
    t = c["text"]
    if len(t) > maxc:
        t = t[: maxc - 220] + " [...] " + t[-200:]
    return f"#{c['cid']} ({c['e'] - c['s']:.0f} sn): {t}"


def rate_with_llm(cands: list[dict], language: str, mode: str, progress: Optional[common.Progress]) -> str:
    """Adaylara 'llm' alani ve ust veri ekler. Kullanilan modeli dondurur."""
    dil = {"tr": "Türkçe", "en": "İngilizce"}.get(language, "videonun dili")
    used = "yok"
    batch = 24 if mode != "local" else 6
    for b0 in range(0, len(cands), batch):
        if progress:
            progress.set("aday bölümler yapay zekâ ile değerlendiriliyor",
                         58 + 22 * b0 / max(1, len(cands)))
        chunk = cands[b0:b0 + batch]
        prompt = _PROMPT.format(dil=dil, adaylar="\n\n".join(_cand_text(c) for c in chunk))
        obj, used_now = llm.ask_json(prompt, mode, RATING_SCHEMA)
        if used_now != "yok":
            used = used_now
        if isinstance(obj, dict):           # {"adaylar":[...]} ya da tek nesne
            obj = obj.get("adaylar") or ([obj] if "id" in obj else None)
        if not isinstance(obj, list):
            continue
        by_id = {c["cid"]: c for c in chunk}
        for r in obj:
            if not isinstance(r, dict):
                continue
            try:
                c = by_id.get(int(r.get("id")))
            except (TypeError, ValueError):
                continue
            if not c:
                continue
            try:
                c["llm"] = float(np.clip(float(r.get("puan", 0)), 0, 100))
            except (TypeError, ValueError):
                continue
            c["kind"] = str(r.get("tur") or "")[:20]
            c["title"] = str(r.get("baslik") or "").strip()[:80]
            c["desc"] = str(r.get("aciklama") or "").strip()[:200]
            tags = r.get("hashtags") or []
            c["hashtags"] = [("#" + re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", str(t))) for t in tags if str(t).strip("# ")][:8]
            c["hook_note"] = str(r.get("kanca") or "")[:160]
            c["reason"] = str(r.get("neden") or "")[:200]
            prob = str(r.get("sorun") or "").strip()
            if prob and prob.lower() not in ("yok", "-", "none", "n/a"):
                c.setdefault("issues", []).append(prob[:160])
    return used


# ---------------------------------------------------------------- ana giris

def find_moments(asr: dict, sig: dict, duration: float, count: int = 5, min_len: float = 25.0,
                 max_len: float = 55.0, llm_mode: str = "auto",
                 progress: Optional[common.Progress] = None) -> dict:
    words = asr.get("words") or []
    if len(words) < 15:
        raise RuntimeError("Videoda yeterli konuşma bulunamadı; konuşmasız videolar şimdilik desteklenmiyor.")
    ctx = Ctx(words, sig, duration)
    sents = build_sentences(words)
    cands = gen_candidates(sents, words, duration, min_len, max_len)
    if not cands:
        raise RuntimeError("Uygun uzunlukta aday bölüm bulunamadı.")
    if progress:
        progress.set("aday bölümler puanlanıyor", 55)
    for i, c in enumerate(cands):
        sc, comps, issues = score_window(c["s"], c["e"], words, ctx)
        c.update(heur=sc, comps=comps, issues=issues, text=" ".join(w["w"] for w in ctx.slice(c["s"], c["e"])))
        c["final"] = sc
    k_llm = min(24, max(count * 3, count + 4))
    top = nms(cands, k_llm, "heur")
    for i, c in enumerate(top):
        c["cid"] = i
    used = "yok"
    if llm_mode != "off":
        used = rate_with_llm(top, asr.get("language", ""), llm_mode, progress)
    rated = [c for c in top if "llm" in c]
    wl = 0.55 if used == "gemini" else 0.35      # kucuk yerel modele daha az guven
    for c in top:
        if "llm" in c:
            c["final"] = wl * c["llm"] + (1 - wl) * c["heur"]
        else:
            c["final"] = c["heur"] * (0.9 if rated else 1.0)
    chosen = nms(top, count, "final", 0.15)
    for r, c in enumerate(chosen, 1):
        c["rank"] = r
        c["score"] = int(round(float(np.clip(c["final"], 0, 100))))
        c["words"] = ctx.slice(c["s"], c["e"])
        import bisect
        k = bisect.bisect_right(ctx._starts, c["e"])           # kapanis payi icin sonraki kelimenin baslangici
        c["next_s"] = ctx._starts[k] if k < len(ctx._starts) else None
    log.info("%d aday, %d degerlendirildi (%s), %d secildi", len(cands), len(rated), used, len(chosen))
    # dikkat egrisi: 10 sn'lik ortalama enerji (arayuzde isi haritasi icin)
    curve = [round(float(ctx.arousal[i:i + 10].mean()), 3) for i in range(0, ctx.n, 10)]
    return {"moments": chosen, "llm_used": used, "n_candidates": len(cands), "curve": curve,
            "language": asr.get("language", "")}
