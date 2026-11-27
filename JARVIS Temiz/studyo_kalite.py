"""Studio kalite kapısı (Evaluation Engine — video): üretilen her videoyu ÖLÇEREK denetler.

Yakalanan sorunlar (şartname: "slayt gibi video, robotik ses, bozuk karakter tutarlılığı, düşük kaliteli montaj"):
* Teknik: dosya, çözünürlük/biçim, ses kanalı, süre, açılışta siyah (Shorts için mevcut `studio.dogrula.verify_output`).
* Slayt gibi video: 4 kare/sn küçük gri karelerde ardışık fark (hareket enerjisi) ölçülür; saniyelerin çoğunda hareket
  yoksa "slayt şüphesi" (yavaş Ken Burns bile ölçülebilir fark bırakır; tamamen durağan görüntü bırakmaz).
* Monoton / robotik ses: sesli kısımlarda temel frekans (F0) özilinti ile bulunur; perde oynaklığı (yarım ton cinsinden
  standart sapma) çok düşükse "monoton (düz perde) ses". ÖLÇÜLDÜ (2026-11-27): Windows SAPI "Zira" gibi eski robotik
  sesler perde/mikro-perde/ritim ölçüleriyle doğal nöral seslerden AYRILAMIYOR (SAPI 2,58 yt; Edge 2,25; Gemini 2,65-4,1).
  Bu yüzden robotik motor ayrıca üretim hattının bildirdiği motor adından işaretlenir (`tts_motor="sapi"`).
* Montaj: ortada uzun sessizlik, ses seviyesi (LUFS) aralık dışı, görüntü/ses süresi uyuşmazlığı.
* Karakter tutarlılığı (dizi): Series Bible kilitleri (`dizi.bible.check_locks`) — görünüş/ses gerekçesiz değişmiş mi.

Puanlar ölçüm eşikleridir, "izlenme garantisi" değildir. Hiçbir şey yüklenmez/silinmez; yalnız okunur.
"""
from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger("jarvis.studyo_kalite")
_NOWIN = 0x08000000

STATIC_MOTION = 0.35        # 0-255 ölçeğinde ortalama mutlak kare farkı; altı = o saniye durağan
SLIDE_RATIO = 0.6           # saniyelerin bu oranından fazlası durağansa slayt şüphesi
MONO_SEMITONE = 1.3         # sesli kısımda perde std'si (yarım ton) bunun altındaysa monoton/robotik şüphesi
MIN_VOICED_S = 3.0
LUFS_RANGE = (-20.0, -9.0)
GAP_S = 1.6                 # videonun ortasında bundan uzun sessizlik = montaj boşluğu


def _ffmpeg() -> str:
    from studio import common
    return common.find_ffmpeg()


def _run(args: list, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NOWIN)


def probe(path: Path) -> dict:
    from studio import common
    return common.probe(_ffmpeg(), Path(path))


# ----------------------------------------------------------------------- hareket (slayt)
def motion_profile(path: Path, fps: int = 4, w: int = 96, h: int = 170, max_s: float = 180) -> dict:
    r = _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-t", str(max_s), "-i", str(path), "-an",
              "-vf", f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"], timeout=180)
    buf = np.frombuffer(r.stdout, dtype=np.uint8)
    n = buf.size // (w * h)
    if n < 2:
        return {"kare": n, "saniye": 0, "durgun_oran": None, "kesim": 0, "ort_hareket": None}
    fr = buf[: n * w * h].reshape(n, h, w).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))           # ardışık fark (kare başı)
    cuts = int((d > 25).sum())
    per_s = [float(np.median(d[i:i + fps])) for i in range(0, len(d), fps)]
    static = sum(1 for v in per_s if v < STATIC_MOTION)
    return {"kare": n, "saniye": len(per_s), "durgun_oran": round(static / max(1, len(per_s)), 3), "kesim": cuts,
            "ort_hareket": round(float(np.median(d)), 3)}


# ----------------------------------------------------------------------- ses (robotik/monoton, sessizlik)
def audio_samples(path: Path, sr: int = 16000, max_s: float = 180) -> np.ndarray:
    r = _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-t", str(max_s), "-i", str(path), "-vn", "-ac", "1",
              "-ar", str(sr), "-f", "s16le", "-"], timeout=180)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def pitch_profile(x: np.ndarray, sr: int = 16000) -> dict:
    """Sesli kareler için F0 (özilinti, 70-400 Hz) ve perde oynaklığı (yarım ton std)."""
    if x.size < sr:
        return {"sesli_s": 0.0, "perde_std_yt": None, "f0_medyan": None}
    win, hop = int(0.04 * sr), int(0.02 * sr)
    lo, hi = int(sr / 400), int(sr / 70)
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop]
    rms = np.sqrt((frames ** 2).mean(axis=1))
    thr = max(0.01, 0.15 * float(np.percentile(rms, 95)))
    f0 = []
    for fr, e in zip(frames, rms):
        if e < thr:
            continue
        zc = np.mean(np.abs(np.diff(np.sign(fr)))) / 2
        if zc > 0.25:                                    # ünsüz/gürültü
            continue
        fr = fr - fr.mean()
        ac = np.correlate(fr, fr, "full")[win - 1:]
        if ac[0] <= 0:
            continue
        seg = ac[lo:hi]
        k = int(np.argmax(seg))
        if seg[k] / ac[0] < 0.45:                          # periyodik değil
            continue
        f0.append(sr / (lo + k))
    voiced_s = len(f0) * hop / sr
    if len(f0) < 20:
        return {"sesli_s": round(voiced_s, 2), "perde_std_yt": None, "f0_medyan": None}
    f = np.array(f0)
    med = float(np.median(f))
    st = 12 * np.log2(f / med)
    st = st[np.abs(st) < 7]                                # oktav hatalarını at
    return {"sesli_s": round(voiced_s, 2), "perde_std_yt": round(float(np.std(st)), 2) if st.size >= 20 else None,
            "f0_medyan": round(med, 1)}


def silence_gaps(path: Path, total: float) -> list[tuple[float, float]]:
    r = _run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", f"silencedetect=noise=-45dB:d={GAP_S}",
              "-f", "null", "-"])
    txt = r.stderr.decode(errors="ignore")
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?\d+(?:\.\d+)?)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(\d+(?:\.\d+)?)", txt)]
    gaps = []
    for s, e in zip(starts, ends + [total] * (len(starts) - len(ends))):
        if s > 1.0 and e < total - 1.0:                    # açılış/kapanış sessizliği montaj boşluğu sayılmaz
            gaps.append((round(max(0.0, s), 2), round(e, 2)))
    return gaps


def loudness(path: Path) -> Optional[float]:
    r = _run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", r.stderr.decode(errors="ignore"))
    return float(m[-1]) if m else None


# ----------------------------------------------------------------------- birleşik denetim
ROBOTIC_ENGINES = {"sapi": "Windows SAPI", "zira": "Windows SAPI (Zira)", "espeak": "eSpeak"}


def check_video(path, kind: str = "shorts", bible: Optional[dict] = None, expect_speech: bool = True,
                max_len: float = 90.0, tts_motor: str = "") -> dict:
    """Doner: {'ok', 'gecti', 'puan' (0-10), 'kategoriler': {...}, 'sorunlar': [...], 'olcumler': {...}}.
    `ok` = denetim çalıştı; `gecti` = kritik sorun yok."""
    path = Path(path)
    issues: list[str] = []
    critical = False
    cats: dict = {}
    m: dict = {}
    if not path.is_file():
        return {"ok": False, "gecti": False, "puan": 0.0, "kategoriler": {}, "sorunlar": ["Video dosyası yok."], "olcumler": {}}
    try:
        p = probe(path)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "gecti": False, "puan": 0.0, "kategoriler": {}, "sorunlar": [f"Video okunamadı: {exc}"], "olcumler": {}}
    m["sure_s"] = round(p["duration"], 2)
    m["boyut"] = f"{p['width']}x{p['height']}"
    # --- teknik
    tech = 10.0
    if kind == "shorts":
        try:
            from studio import dogrula
            v = dogrula.verify_output(path, max_len=max_len)
            for s in v["sorunlar"]:
                issues.append("Teknik: " + s)
                tech -= 3
            critical |= not v["ok"]
        except Exception as exc:  # noqa: BLE001
            issues.append(f"Teknik denetim çalışmadı: {exc}")
            tech -= 3
    elif not p["has_audio"]:
        issues.append("Teknik: ses kanalı yok.")
        critical, tech = True, tech - 5
    cats["teknik"] = max(0.0, tech)
    # --- görüntü hareketi
    mo = motion_profile(path)
    m.update({"durgun_oran": mo["durgun_oran"], "kesim": mo["kesim"], "ort_hareket": mo["ort_hareket"]})
    vis = 10.0
    if mo["durgun_oran"] is None:
        issues.append("Görüntü karesi okunamadı.")
        vis, critical = 0.0, True
    elif mo["durgun_oran"] > SLIDE_RATIO:
        issues.append(f"Slayt gibi: saniyelerin %{int(mo['durgun_oran'] * 100)}'inde görüntü hareketsiz.")
        vis = max(0.0, 10 - 10 * mo["durgun_oran"])
        critical = True
    elif mo["durgun_oran"] > 0.35:
        issues.append(f"Görüntü yer yer durağan (%{int(mo['durgun_oran'] * 100)}).")
        vis = 7.0
    cats["gorsel_hareket"] = round(vis, 1)
    # --- ses
    aud = 10.0
    if p["has_audio"]:
        x = audio_samples(path)
        pp = pitch_profile(x)
        m.update({"sesli_s": pp["sesli_s"], "perde_std_yarimton": pp["perde_std_yt"], "f0_medyan_hz": pp["f0_medyan"]})
        if expect_speech and pp["sesli_s"] < MIN_VOICED_S:
            issues.append(f"Konuşma neredeyse yok ({pp['sesli_s']} sn sesli bölüm).")
            aud -= 4
        elif expect_speech and pp["perde_std_yt"] is not None and pp["perde_std_yt"] < MONO_SEMITONE:
            issues.append(f"Monoton ses (düz perde): perde oynaklığı {pp['perde_std_yt']} yarım ton (< {MONO_SEMITONE}).")
            aud -= 5
        robot = ROBOTIC_ENGINES.get((tts_motor or "").strip().lower())
        if robot:
            issues.append(f"Robotik ses motoru: {robot} (doğal ses için Kokoro/Gemini TTS/Edge ya da kendi kaydın).")
            aud -= 5
        m["tts_motor"] = tts_motor or "bildirilmedi"
        lufs = loudness(path)
        m["lufs"] = lufs
        if lufs is not None and not (LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]):
            issues.append(f"Ses seviyesi {lufs:.1f} LUFS (önerilen {LUFS_RANGE[0]:.0f}…{LUFS_RANGE[1]:.0f}).")
            aud -= 2
    cats["ses"] = max(0.0, aud)
    # --- montaj
    cut = 10.0
    if p["has_audio"]:
        gaps = silence_gaps(path, p["duration"])
        m["sessiz_bosluk"] = gaps[:5]
        if gaps:
            issues.append(f"Montaj: ortada {len(gaps)} uzun sessizlik (ör. {gaps[0][0]}-{gaps[0][1]} sn).")
            cut -= 3 * min(2, len(gaps))
    cats["montaj"] = max(0.0, cut)
    # --- karakter tutarlılığı (yalnız dizi)
    if bible is not None:
        try:
            from dizi import bible as dbible
            locks = dbible.check_locks(bible)
        except Exception as exc:  # noqa: BLE001
            locks = [f"Bible denetlenemedi: {exc}"]
        cats["karakter_tutarliligi"] = 10.0 if not locks else 2.0
        for s in locks:
            issues.append("Tutarlılık: " + s)
        critical |= bool(locks)
    else:
        cats["karakter_tutarliligi"] = None          # ölçülmedi (dizi değil)
    vals = [v for v in cats.values() if v is not None]
    score = round(sum(vals) / len(vals), 1) if vals else 0.0
    return {"ok": True, "gecti": not critical and score >= 6.0, "puan": score, "kategoriler": cats, "sorunlar": issues,
            "olcumler": m, "not": "Ölçüm eşikleridir; izlenme garantisi değildir."}
