"""Baslik, aciklama, hashtag, anlasilmayan bolumler ve kalite/kurgu degerlendirmesi.

Dil modeli bir baslik/aciklama uretmisse once konusmayla UYUSUP uyusmadigi denetlenir (uydurma/yaniltici
baslik reddedilir). Model yoksa ya da baslik uyusmuyorsa konusmanin kendisinden turetilir.
Puanlar izlenme garantisi degildir; yalnizca ayni videodaki klipleri karsilastirir.
"""
from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path

from . import common
from .scoring import HOT, _norm_word

STOP = set("""the a an and or but if then than that this these those is are was were be been being to of in on at for with
from by as it its i you he she we they me him her us them my your our their not no yes so just very really there here
what who whom which when where why how do does did have has had will would can could should may might about into over
also all any some more most much many such only own same too out up down off again further once get got going gonna
bir ve ile için ama fakat çok daha en gibi kadar şey bu şu o ben sen biz siz onlar var yok mu mı mi mü de da ki ya
ne neden nasıl hangi değil evet hayır çünkü yani işte zaten sadece artık bile ise olan oldu olur olarak""".split())


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 2]


def _content_words(text: str) -> list[str]:
    return [w for w in (_norm_word(t) for t in text.split()) if len(w) >= 4 and w not in STOP]


def title_matches(title: str, text: str) -> bool:
    """Baslik konusmayla uyusuyor mu? Icerik kelimelerinin en az %40'i metinde gecmeli (kok eslesmesiyle)."""
    tw = _content_words(title)
    if not tw:
        return False
    low = " " + " ".join(_norm_word(t) for t in text.split()) + " "
    hit = sum(1 for w in tw if (" " + w + " ") in low or (len(w) >= 6 and w[: len(w) - 2] in low))
    return hit / len(tw) >= 0.4


def _trim(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-– ") + "…"


def keyword_tags(text: str, k: int = 3) -> list[str]:
    cnt = Counter(w for w in _content_words(text) if len(w) >= 5)
    return ["#" + w for w, _ in cnt.most_common(k)]


def fill_meta(m: dict, language: str) -> None:
    """m icinde title/desc/hashtags yoksa ya da konusmayla uyusmuyorsa uretir. m['meta_source'] belirtilir."""
    text = m.get("text", "")
    sents = _sentences(text)
    src = "yapay zekâ"
    title = (m.get("title") or "").strip()
    if not title or not title_matches(title, text):
        if title:
            m.setdefault("issues", []).append("Modelin önerdiği başlık konuşmayla uyuşmadı; konuşmadan türetildi.")
        # en bilgilendirici cumle: 5-12 kelime, guclu kelime/sayi; kisa soru ("Did you think that?") zayif baslik
        def cs(s: str) -> float:
            n = len(s.split())
            sc = (1.0 if 5 <= n <= 12 else 0.0) + (1.5 if any(t in HOT for t in map(_norm_word, s.split())) else 0.0)
            sc += 0.8 if re.search(r"\d", s) else 0.0
            sc += 0.4 if "!" in s else 0.0
            sc -= 1.0 if ("?" in s and n < 7) else 0.0
            return sc + min(n, 14) * 0.02
        pick = max(sents[:6], key=cs) if sents else "Önemli an"
        title = _trim(pick.rstrip(".!"), 60)
        src = "konuşmadan türetildi"
    desc = (m.get("desc") or "").strip()
    if not desc or not title_matches(desc, text):
        desc = _trim(" ".join(sents[:2]) if sents else title, 140)
    tags = [t for t in (m.get("hashtags") or []) if len(t) > 2]
    tags = keyword_tags(text, 3) + tags if src != "yapay zekâ" or len(tags) < 3 else tags
    base = ["#shorts"]
    tags = list(dict.fromkeys([t.lower() for t in base + tags]))[:8]
    m["title"], m["desc"], m["hashtags"], m["meta_source"] = title, desc, tags, src


def unintelligible_spans(words: list[dict], thr: float = 0.4) -> list[tuple[float, float]]:
    """Konusma tanima guveni dusuk ardisik kelimeler (>=3) -> (bas, bit)."""
    spans, run = [], []
    for w in words:
        if w.get("p", 1.0) < thr:
            run.append(w)
        else:
            if len(run) >= 3:
                spans.append((run[0]["s"], run[-1]["e"]))
            run = []
    if len(run) >= 3:
        spans.append((run[0]["s"], run[-1]["e"]))
    return spans


def measure_loudness(ffmpeg: str, path: Path) -> dict:
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, creationflags=common.NO_WINDOW)
    err = r.stderr or ""
    lufs = re.findall(r"\bI:\s+(-?\d+\.?\d*) LUFS", err)
    peak = re.findall(r"Peak:\s+(-?\d+\.?\d*) dBFS", err)
    return {"lufs": float(lufs[-1]) if lufs else None, "peak": float(peak[-1]) if peak else None}


def quality_report(m: dict, report: dict, loud: dict | None = None) -> dict:
    """'baslangic_kalitesi' (0-100), sorunlar ve kurgu onerileri."""
    comps = m.get("comps", {})
    words = m.get("words", [])
    issues = list(dict.fromkeys(m.get("issues", [])))
    sug: list[str] = []
    start_q = 100 * (0.6 * comps.get("acilis", 0.5) + 0.25 * comps.get("butunluk", 1) + 0.15 * comps.get("anlasilirlik", 1))
    first_gap = (words[0]["s"] - m["s"]) if words else 0
    if first_gap > 0.8:
        sug.append("Açılışta konuşma geç başlıyor; başlangıç noktasını konuşmaya yaklaştır.")
    if comps.get("acilis", 1) < 0.5:
        sug.append("Açılış zayıf: ilk cümleyi kısalt ya da daha çarpıcı bir cümleden başlat.")
    spans = unintelligible_spans(words)
    if spans:
        issues.append("Anlaşılmayan olabilecek bölümler: " + ", ".join(f"{a - m['s']:.0f}-{b - m['s']:.0f}. sn" for a, b in spans[:4]))
        sug.append("Altyazıyı düzenleyip bu bölümleri kontrol et.")
    if report.get("duration", 0) < 15:
        sug.append("Klip 15 saniyeden kısa; biraz uzatmak izlenme süresini artırabilir.")
    if report.get("duration", 0) > 58:
        sug.append("Klip 58 saniyeyi aşıyor; Shorts sınırına dikkat et.")
    if report.get("layout") == "fit":
        sug.append("Yüz algılanamadı; kadraj tam kare olarak ortalandı.")
    if report.get("face_presence", 1) and report.get("face_presence", 1) < 0.5 and report.get("layout") == "face":
        sug.append("Yüz klibin yarısından azında görünüyor.")
    if loud and loud.get("lufs") is not None and not (-17 <= loud["lufs"] <= -12):
        issues.append(f"Ses seviyesi hedef dışı ({loud['lufs']:.1f} LUFS).")
    return {"baslangic_kalitesi": int(round(max(0, min(100, start_q)))), "sorunlar": issues, "oneriler": sug,
            "ses": loud or {}, "not": "Puanlar tahminidir; izlenme ya da viral olma garantisi değildir."}
