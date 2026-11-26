"""İzleyici dikkati analiz motoru: yayın ÖNCESİ TAHMİNİ puanlar (0-10) + zayıf sahne listesi.

Puanlar ölçülebilir kurallardan gelir (senaryo metni, Bible tutarlılığı, zaman çizelgesi, çıktı videonun kareleri ve sesi). Bunlar
izlenme TAHMİNİ değildir, garanti hiç değildir: yalnız bilinen iyi uygulamalara ne kadar uyulduğunu gösterir. Gerçek izleyici verisi
geldikçe (`ogren.py`) dersler ayrıca kaydedilir.
"""
from __future__ import annotations

import difflib
import math
import re
import subprocess
from pathlib import Path
from typing import Optional

from . import bible as B
from . import sozluk as S
from . import teknik

NOTE = "Bu puanlar TAHMİNİDİR (kurallara uyum ölçüsü); gerçek izlenme ya da başarı garantisi değildir."
CRITERIA = {"ilk_3_saniye": "İlk 3 saniyenin etkisi", "merak": "Merak seviyesi", "tutarlilik": "Hikâye tutarlılığı",
            "duygu": "Duygusal etki", "gorsel": "Görsel kalite", "karakter": "Karakter tutarlılığı", "ses": "Ses kalitesi",
            "tempo": "Kurgu temposu", "son": "Bölüm sonunun etkisi", "sonraki": "Sonraki bölüme yönlendirme"}


def _clip(x: float) -> float:
    return round(max(0.0, min(10.0, x)), 1)


def _q(text: str) -> bool:
    t = text.lower()
    return "?" in t or any(re.search(rf"\b{re.escape(w)}\b", t) for w in S.THREAT_WORDS)


def script_scores(b: dict, script: dict, target_s: Optional[float] = None) -> dict:
    from .hikaye import est_seconds
    scenes = script.get("scenes", [])
    lines = [ln for sc in scenes for ln in sc["lines"]]
    p: dict = {}
    notes: list[str] = []
    first = lines[0]["text"] if lines else ""
    s = 0.0
    if first and len(first.split()) <= 10:
        s += 3
    else:
        notes.append("İlk replik 10 kelimeden uzun ya da yok.")
    if first and _q(first):
        s += 3
    else:
        notes.append("İlk replikte soru/tehdit yok.")
    if scenes and scenes[0]["purpose"] in ("hook", "twist", "reveal"):
        s += 2
    if scenes and scenes[0]["tension"] >= 6:
        s += 2
    p["ilk_3_saniye"] = _clip(s)
    qs = sum(1 for ln in lines if "?" in ln["text"])
    s = min(4, qs) + (2 if script.get("plants") else 0) + (2 if lines and _q(lines[-1]["text"]) else 0) + (2 if script.get("teaser") else 0)
    p["merak"] = _clip(s)
    issues = B.check_script(b, script, script.get("ep", 1))
    locks = B.check_locks(b)
    p["tutarlilik"] = _clip(10 - 2.5 * len(issues) - 2 * len(locks))
    emos = {ln["emotion"] for ln in lines}
    tens = [sc["tension"] for sc in scenes] or [0]
    s = min(4, len(emos)) + (3 if emos & {"sad", "worried", "scared"} else 0) + (3 if max(tens) - min(tens) >= 3 else 1)
    p["duygu"] = _clip(s)
    p["karakter"] = _clip(10 - 3 * len(locks) - 2 * sum(1 for i in issues if i["tur"] in ("karakter", "konusan")))
    words = [len(ln["text"].split()) for ln in lines] or [0]
    avg = sum(words) / len(words)
    dur = est_seconds(script)
    tgt = target_s or float(b.get("seconds") or 45)
    rep = _repeats(lines)
    s = (3 if avg <= 12 else 1) + (3 if 0.7 * tgt <= dur <= 1.3 * tgt else 1) + \
        (2 if scenes and sum(len(sc["shots"]) for sc in scenes) / len(scenes) >= 1.5 else 1) + (2 if not rep else 0)
    p["tempo"] = _clip(s)
    if not (0.7 * tgt <= dur <= 1.3 * tgt):
        notes.append(f"Tahmini süre {dur:.0f} sn, hedef {tgt:.0f} sn.")
    last = scenes[-1] if scenes else {"purpose": "", "tension": 0, "lines": []}
    s = (4 if last["purpose"] in ("cliffhanger", "twist", "reveal") else 1) + (3 if last["lines"] and _q(last["lines"][-1]["text"]) else 0) + \
        (3 if last["tension"] >= max(tens) - 1 else 0)
    p["son"] = _clip(s)
    p["sonraki"] = _clip((4 if script.get("teaser") else 0) + p["son"] * 0.6)
    weak = weak_scenes(script)
    vals = [v for v in p.values() if v is not None]
    return {"puanlar": p, "toplam": round(sum(vals) / len(vals), 2), "weak": weak, "notlar": notes, "tutarsizlik": issues + [
        {"sahne": -1, "tur": "kilit", "mesaj": m} for m in locks], "tahmini_sure": dur, "uyari": NOTE}


def _repeats(lines: list) -> list[tuple[int, int]]:
    out = []
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if difflib.SequenceMatcher(None, lines[i]["text"].lower(), lines[j]["text"].lower()).ratio() > 0.85:
                out.append((i, j))
    return out


def weak_scenes(script: dict) -> list[dict]:
    """Sahne bazında ölçülebilir zayıflıklar (amaçsız, tekrar, gerilim düşüşü, dolgu/açıklama, uzun replik)."""
    out: list[dict] = []
    scenes = script.get("scenes", [])
    for i, sc in enumerate(scenes):
        probs = []
        if not sc["lines"] and len(sc["shots"]) <= 1 and sc["purpose"] not in ("hook", "cliffhanger"):
            probs.append(("Sahnenin hikâyeye katkısı yok (diyalogsuz tek çekim).", "Bir bilgi, tehdit ya da seçim ekle ya da sahneyi çıkar."))
        if i > 0 and sc["purpose"] == scenes[i - 1]["purpose"] and sc["purpose"] in ("setup", "plant"):
            probs.append(("Önceki sahneyle aynı işlev (tekrar).", "Bu sahneyi ters köşe ya da ikileme çevir."))
        if 0 < i < len(scenes) - 1 and scenes[i - 1]["tension"] - sc["tension"] >= 3:
            probs.append(("Gerilim birden düşüyor (tempo kaybı).", "Tehdidi canlı tut: saat, yaklaşan tehlike ya da yeni soru."))
        if i > 0 and sc["summary"] and scenes[i - 1]["summary"] and \
                difflib.SequenceMatcher(None, sc["summary"].lower(), scenes[i - 1]["summary"].lower()).ratio() > 0.8:
            probs.append(("Olay bir önceki sahneyi tekrarlıyor.", "Durumu değiştiren yeni bir olay yaz (AMA/BU YÜZDEN)."))
        txt = " ".join(ln["text"].lower() for ln in sc["lines"])
        for kind, words in teknik.WEAK_SIGNS.items():
            if any(w in txt for w in words):
                probs.append((f"Sıkıcı/dolgu ifade ({kind}).", "Dolgu ve açıklamayı at, alt metinle göster."))
                break
        if any(len(ln["text"].split()) > 16 for ln in sc["lines"]):
            probs.append(("Çok uzun replik (açıklama yığını).", "Repliği ≤14 kelimeye böl ya da eylemle göster."))
        for pr, fix in probs:
            out.append({"scene": i, "problem": pr, "fix": fix, "kaynak": "olcum"})
    return out


# ---------------------------------------------------------------- video ölçümleri
def video_scores(file: Path, render_info: dict, b: dict) -> dict:
    """Çıktı videonun görsel/ses ölçümleri → gorsel, ses puanları + bulgular. Kare başına parlaklık/keskinlik/siyah kare, LUFS/tepe."""
    import cv2
    import numpy as np
    from studio import common
    ff = common.find_ffmpeg()
    sw, sh = render_info.get("size") or [1080, 1920]
    W, H = (270, 480) if sh > sw else (480, 270)
    cmd = [ff, "-v", "error", "-i", str(file), "-vf", f"fps=2,scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True, creationflags=0x08000000).stdout
    n = len(raw) // (W * H)
    fr = np.frombuffer(raw[: n * W * H], np.uint8).reshape(n, H, W) if n else np.zeros((0, H, W), np.uint8)
    end = render_info.get("story_end")
    if end:                       # bitiş kartı (koyu zemin, bilerek) ölçüme girmez
        fr = fr[: max(1, int(end * 2))]
        n = len(fr)
    found: list[str] = []
    bright = fr.reshape(n, -1).mean(axis=1) if n else np.array([0.0])
    black = int((bright < 12).sum())
    sharp = [float(cv2.Laplacian(f, cv2.CV_32F).var()) for f in fr] or [0.0]
    dark_secs = [round(i / 2, 1) for i, v in enumerate(bright) if v < 22]
    s = 10.0
    if black > 1:
        s -= min(4, black * 0.5)
        found.append(f"{black} siyah kare (0,5 sn örnekle).")
    if len(dark_secs) > max(2, n * 0.15):
        s -= 2
        found.append(f"Çok karanlık bölümler: {dark_secs[:6]} sn.")
    if float(np.median(sharp)) < 25:
        s -= 2
        found.append("Görüntü genel olarak yumuşak/bulanık.")
    if n and float(bright.std()) < 4:
        s -= 2
        found.append("Görüntü neredeyse hiç değişmiyor (slayt gibi).")
    diffs = [float(np.abs(fr[i].astype(np.int16) - fr[i - 1]).mean()) for i in range(1, n)]
    still = sum(1 for d in diffs if d < 0.6)
    if diffs and still > len(diffs) * 0.35:
        s -= 2
        found.append(f"Kareler arası hareket az ({still}/{len(diffs)} örnek neredeyse durağan).")
    gorsel = _clip(s)
    lufs, peak = loudness(file)
    s = 10.0
    if lufs is None:
        s, ses_note = 3.0, "Ses ölçülemedi."
        found.append(ses_note)
    else:
        if abs(lufs + 16) > 2.5:
            s -= 3
            found.append(f"Ses düzeyi {lufs:.1f} LUFS (hedef -16).")
        if peak is not None and peak > -0.5:
            s -= 3
            found.append(f"Ses tepesi {peak:.1f} dBTP (kırpılma riski).")
    if not render_info.get("tts", True):
        s = min(s, 2.0)
        found.append("Kokoro yok: diyalog sessiz yer tutucuyla üretildi.")
    return {"gorsel": gorsel, "ses": _clip(s), "bulgular": found, "olcum": {"ornek": n, "siyah": black, "lufs": lufs, "tepe": peak,
                                                                           "netlik_medyan": round(float(np.median(sharp)), 1),
                                                                           "durgun_oran": round(still / max(1, len(diffs)), 2)}}


def loudness(file: Path) -> tuple[Optional[float], Optional[float]]:
    from studio import common
    ff = common.find_ffmpeg()
    r = subprocess.run([ff, "-hide_banner", "-nostats", "-i", str(file), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True,
                       creationflags=0x08000000)
    txt = r.stderr.decode(errors="ignore")
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", txt)
    pk = re.findall(r"Peak:\s+(-?\d+(?:\.\d+)?) dBFS", txt)
    return (float(m[-1]) if m else None), (float(pk[-1]) if pk else None)


def first_seconds(render_info: dict) -> dict:
    """İlk 3 sn: konuşma ne zaman başlıyor, ilk kesim ne zaman."""
    tl = render_info.get("timeline") or []
    first_line = min((ln["start"] for bt in tl for ln in bt["lines"]), default=None)
    cuts = [bt["start"] for bt in tl[1:]]
    return {"ilk_soz_sn": first_line, "ilk_kesim_sn": cuts[0] if cuts else None,
            "ok": first_line is not None and first_line <= 0.8 and bool(cuts) and cuts[0] <= 4.0}


def report(b: dict, script: dict, render_info: Optional[dict] = None, file: Optional[Path] = None) -> dict:
    sc = script_scores(b, script)
    p = dict(sc["puanlar"])
    p["gorsel"], p["ses"] = None, None
    found: list[str] = list(sc["notlar"])
    vid = None
    if render_info and file and Path(file).exists():
        vid = video_scores(Path(file), render_info, b)
        p["gorsel"], p["ses"] = vid["gorsel"], vid["ses"]
        found += vid["bulgular"]
        fs = first_seconds(render_info)
        if not fs["ok"]:
            p["ilk_3_saniye"] = _clip(p["ilk_3_saniye"] - 2)
            found.append(f"İlk söz {fs['ilk_soz_sn']} sn, ilk kesim {fs['ilk_kesim_sn']} sn (hedef ≤0,8 / ≤4).")
        dur = render_info.get("story_end") or 0
        tgt = float(b.get("seconds") or 45)
        if dur and not (0.6 * tgt <= dur <= 1.5 * tgt):
            found.append(f"Gerçek süre {dur:.0f} sn (hedef {tgt:.0f}).")
    vals = [v for v in p.values() if v is not None]
    return {"puanlar": p, "adlar": CRITERIA, "toplam": round(sum(vals) / len(vals), 2) if vals else None, "zayif_sahneler": sc["weak"],
            "tutarsizlik": sc["tutarsizlik"], "bulgular": found, "video": vid["olcum"] if vid else None, "uyari": NOTE}


def scene_brightness(file: Path, render_info: dict) -> dict[int, float]:
    """Sahne başına ortalama parlaklık (karanlık sahneyi yeniden üretmek için)."""
    import numpy as np
    from studio import common
    ff = common.find_ffmpeg()
    W, H = 90, 160
    raw = subprocess.run([ff, "-v", "error", "-i", str(file), "-vf", f"fps=4,scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, creationflags=0x08000000).stdout
    n = len(raw) // (W * H)
    br = np.frombuffer(raw[: n * W * H], np.uint8).reshape(n, -1).mean(axis=1) if n else []
    out: dict[int, list] = {}
    for bt in render_info.get("timeline") or []:
        for i in range(int(bt["start"] * 4), min(n, int(math.ceil(bt["end"] * 4)))):
            out.setdefault(bt["scene"], []).append(float(br[i]))
    return {k: round(sum(v) / len(v), 1) for k, v in out.items() if v}
