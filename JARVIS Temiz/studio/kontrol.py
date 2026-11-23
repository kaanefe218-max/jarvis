"""Render sonrasi kalite kontrol (restorasyon / ASMR Shorts). Hicbir zaman render'i bozmaz; bulgulari raporlar.

Kontroller: sure/cozunurluk/ses kanali/acilabilirlik (ffmpeg + OpenCV), siyah kare, donmus goruntu (tail_hold disinda),
beklenmedik sessizlik, yanlislikla tekrarlanan kesit (kaynak cakismasi + gorsel ayni), ses seviyesi/tepe.
Ayrica acilis/orta/final kareleri `kontrol/` klasorune ve tek bir iletisim sayfasina yazilir: "ilk iki saniye anlasilir mi,
her sahnede ilerleme var mi, islem kadrajda mi, sonuc net mi" sorulari bu karelere bakilarak (insan ya da gorsel inceleme)
cevaplanir; burada yalniz OLCULEBILIR vekil olcumler uretilir (netlik, hareket, kesitler arasi gorsel fark, final durgunlugu).
"""
from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from . import common, dogrula, meta

log = logging.getLogger("jarvis.studio.kontrol")


def _ff(ffmpeg: str, args: list[str], timeout: int = 180) -> str:
    r = subprocess.run([ffmpeg, "-hide_banner", *args], capture_output=True, text=True, creationflags=common.NO_WINDOW,
                       timeout=timeout, errors="replace")
    return r.stderr or ""


def _frame_at(cv2, cap, t: float):
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, fr = cap.read()
    return fr if ok else None


def _sharp(cv2, fr) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var()) if fr is not None else 0.0


def _small(cv2, fr) -> np.ndarray:
    return cv2.resize(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (48, 85), interpolation=cv2.INTER_AREA).astype(np.float32)


def check(video: Path, plan: dict, ffmpeg: Optional[str] = None, folder: Optional[Path] = None,
          expect_audio: bool = True, max_len: float = 36.0) -> dict:
    import cv2

    ff = ffmpeg or common.find_ffmpeg()
    video = Path(video)
    folder = folder or video.parent
    sorun: list[str] = []
    uyari: list[str] = []
    olc: dict = {}
    clips = [c for c in plan.get("clips", []) if c.get("enabled", True)]

    base = dogrula.verify_output(video, ff, max_len=max_len,
                                 min_bytes=2000 if plan.get("photo_only") else dogrula.MIN_BYTES)   # sabit fotograflar cok kucuk dosya verir
    CRIT = ("Çözünürlük", "Klip çok kısa", "Ses tamamen sessiz", "Çıktı dosyası", "Video okunamadı", "Ses kanalı yok")
    for m in base["sorunlar"]:
        if m == "Ses kanalı yok." and not expect_audio:
            continue                                   # kaynak sessiz: ses kanali beklenmiyor
        (sorun if m.startswith(CRIT) else uyari).append(m)
    if not base["ok"] and not sorun and (expect_audio or base["sorunlar"] != ["Ses kanalı yok."]):
        sorun.append("Çıktı doğrulanamadı.")
    info = base.get("bilgi", {})
    olc["sure"], olc["cozunurluk"] = info.get("duration"), f"{info.get('width')}x{info.get('height')}"
    olc["kodek"], olc["ses_var"], olc["fps"] = info.get("kodek"), info.get("has_audio"), info.get("fps")
    if not video.is_file():
        return {"ok": False, "sorunlar": sorun, "uyarilar": uyari, "olcumler": olc, "kareler": {}, "sorular": {}}
    dur = float(info.get("duration") or 0.0)
    if dur and not (18.0 <= dur <= max_len) and plan.get("total", 0) >= 18:
        uyari.append(f"Süre {dur:.1f} sn (hedef 20-35).")

    # --- acilabilirlik: tum dosya hatasiz cozulmeli
    err = _ff(ff, ["-v", "error", "-i", str(video), "-f", "null", "-"]).strip()
    olc["cozme_hatasi"] = err[:160]
    if err:
        sorun.append("Dosya tam çözülürken hata: " + err[:100])
    cap = cv2.VideoCapture(str(video))
    nfr = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    olc["kare_sayisi"] = nfr
    if dur and abs(nfr - dur * (info.get("fps") or 30)) > 6:
        uyari.append(f"Kare sayısı ({nfr}) süreyle uyumsuz.")
    if not cap.isOpened() or nfr < 10:
        sorun.append("Dosya oynatıcıyla açılamadı.")
        return {"ok": False, "sorunlar": sorun, "uyarilar": uyari, "olcumler": olc, "kareler": {}, "sorular": {}}

    # --- siyah kare
    out = _ff(ff, ["-i", str(video), "-an", "-vf", "blackdetect=d=0.2:pix_th=0.10", "-f", "null", "-"])
    blacks = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", out)]
    olc["siyah"] = blacks
    if blacks:
        sorun.append("Siyah kare(ler): " + ", ".join(f"{a:.1f}-{b:.1f} sn" for a, b in blacks))

    # --- donmus goruntu (tail_hold ve fotograf disinda)
    holds = [(c["out_t1"] - c.get("tail_hold", 0.0), c["out_t1"]) for c in clips if c.get("tail_hold")]
    photos = [(c["out_t0"], c["out_t1"]) for c in clips if c.get("photo")]
    out = _ff(ff, ["-i", str(video), "-an", "-vf", "freezedetect=n=-58dB:d=1.2", "-f", "null", "-"])
    fs = [float(x) for x in re.findall(r"freeze_start:\s*([\d.]+)", out)]
    fd = [float(x) for x in re.findall(r"freeze_duration:\s*([\d.]+)", out)]
    freezes = []
    for a, d in zip(fs, fd):
        if any(a >= h0 - 0.3 for h0, _h1 in holds) or any(p0 - 0.1 <= a < p1 for p0, p1 in photos):
            continue
        freezes.append((round(a, 1), round(d, 1)))
    olc["donmus"] = freezes
    for a, d in freezes:
        uyari.append(f"Görüntü {a:.1f}. sn'den itibaren {d:.1f} sn boyunca neredeyse hiç değişmiyor (donmuş ya da çok durağan).")

    # --- sessizlik
    if info.get("has_audio"):
        out = _ff(ff, ["-i", str(video), "-vn", "-af", "silencedetect=noise=-58dB:d=1.0", "-f", "null", "-"])
        ss = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", out)]
        se = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", out)]
        if len(ss) > len(se):
            se.append(dur)
        sil = [(max(0.0, a), b) for a, b in zip(ss, se)]
        olc["sessiz"] = [(round(a, 1), round(b, 1)) for a, b in sil]
        for a, b in sil:
            for c in clips:
                if c.get("audio", {}).get("silent") is False and min(b, c["out_t1"]) - max(a, c["out_t0"]) > 0.9:
                    sorun.append(f"Beklenmeyen sessizlik {a:.1f}-{b:.1f} sn (kesit {c['id']} kaynağında ses var).")
                    break
        loud = meta.measure_loudness(ff, video)
        olc["lufs"], olc["tepe_dbfs"] = loud.get("lufs"), loud.get("peak")
        if loud.get("peak") is not None and loud["peak"] > -0.9:
            uyari.append(f"Ses tepesi {loud['peak']} dBFS: kırpılma riski.")
        if loud.get("lufs") is not None and loud["lufs"] < -26:
            uyari.append(f"Ses çok kısık ({loud['lufs']} LUFS).")
    elif expect_audio:
        uyari.append("Çıktıda ses yok (kaynak sessiz).")

    # --- tekrar: kaynak cakismasi + gorsel ayni
    for i, a in enumerate(clips):
        for b in clips[i + 1:]:
            if not a.get("photo") and not b.get("photo") and min(a["e"], b["e"]) - max(a["s"], b["s"]) > 0.05:
                sorun.append(f"Kesit {a['id']} ve {b['id']} kaynakta çakışıyor (tekrar).")
    mids = []
    for c in clips:
        fr = _frame_at(cv2, cap, (c["out_t0"] + c["out_t1"]) / 2)
        mids.append(_small(cv2, fr) if fr is not None else None)
    prog_diffs = []
    for i in range(1, len(clips)):
        if mids[i] is not None and mids[i - 1] is not None:
            d = float(np.abs(mids[i] - mids[i - 1]).mean())
            prog_diffs.append(round(d, 1))
            if d < 1.2:
                uyari.append(f"Kesit {clips[i - 1]['id']} ve {clips[i]['id']} görsel olarak neredeyse aynı (ilerleme yok / tekrar).")
    olc["kesit_farklari"] = prog_diffs

    # --- kareler: acilis, orta, final
    kdir = Path(folder) / "kontrol"
    kdir.mkdir(parents=True, exist_ok=True)
    times = {"acilis_0.4s": 0.4, "acilis_1.5s": min(1.5, dur - 0.1), "orta": dur / 2, "final_-1.5s": max(0.0, dur - 1.5),
             "final_son": max(0.0, dur - 0.25)}
    frames, paths = {}, {}
    for k, t in times.items():
        fr = _frame_at(cv2, cap, t)
        if fr is not None:
            frames[k] = fr
            p = kdir / f"{video.stem}_{k}.png"
            cv2.imwrite(str(p), fr)
            paths[k] = str(p)
    if frames:
        sheet = np.hstack([cv2.resize(f, (270, 480), interpolation=cv2.INTER_AREA) for f in frames.values()])
        sp = kdir / f"{video.stem}_kontrol_sayfasi.jpg"
        cv2.imwrite(str(sp), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
        paths["sayfa"] = str(sp)
    # vekil olcumler
    sh = {k: _sharp(cv2, f) for k, f in frames.items()}
    med = float(np.median([_sharp(cv2, f) for f in frames.values()])) if frames else 1.0
    olc["netlik"] = {k: round(v, 0) for k, v in sh.items()}
    if "acilis_0.4s" in frames and "acilis_1.5s" in frames:
        olc["acilis_hareket"] = round(float(np.abs(_small(cv2, frames["acilis_0.4s"]) - _small(cv2, frames["acilis_1.5s"])).mean()), 1)
    if "final_-1.5s" in frames and "final_son" in frames:
        olc["final_degisim"] = round(float(np.abs(_small(cv2, frames["final_-1.5s"]) - _small(cv2, frames["final_son"])).mean()), 1)
    if sh.get("final_son", med) < 0.4 * med:
        uyari.append("Final karesi diğer karelere göre bulanık.")
    if sh.get("acilis_0.4s", med) < 0.4 * med:
        uyari.append("Açılış karesi bulanık.")
    bad_frame = [c["id"] for c in clips if not c.get("inside", True)]
    olc["kadraja_sigmayan_kesitler"] = bad_frame
    if bad_frame:
        uyari.append("Eylem alanının pencereden geniş olabileceği kesitler (önizlemede kontrol et): " + ", ".join(map(str, bad_frame)))
    cap.release()
    ok = not sorun
    sorular = {
        "Açılış (ilk 2 sn) anlaşılır mı?": (
            f"Ölçülen: 0.4 sn↔1.5 sn arası görsel değişim {olc.get('acilis_hareket', '?')} (hareket varsa >3), "
            f"açılış netliği {olc['netlik'].get('acilis_0.4s', '?')}. Kare: {paths.get('acilis_0.4s', '-')}"),
        "Her sahnede ilerleme var mı?": (
            f"Kesitler arası görsel fark: {prog_diffs} (1.2 altı = tekrar şüphesi; hiçbiri altında değilse her kesit farklı görünüyor)."),
        "İşlem kadrajda mı?": ("Plan: eylem kutusu pencereye sığmayan kesit: " + (", ".join(map(str, bad_frame)) or "yok")
                               + "; kontrol sayfası karelerinde gözle doğrulanmalı."),
        "Sonuç net mi?": (f"Final karesi netliği {olc['netlik'].get('final_son', '?')}, son 1.5 sn değişim "
                          f"{olc.get('final_degisim', '?')} (düşük = durağan/net sonuç)."),
    }
    return {"ok": ok, "sorunlar": sorun, "uyarilar": uyari, "olcumler": olc, "kareler": paths, "sorular": sorular}
