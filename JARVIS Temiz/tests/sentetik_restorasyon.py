"""Sentetik "restorasyon" kaynak videosu uretici (yalniz test/deney icin).

GERCEK goruntu DEGILDIR: paslı bir plaka, fircayi/eli temsil eden hareketli sekil, hazirlik beklemesi, kamera sarsintisi,
sert kamera acisi degisimi, bekleme ve sonuc sahnesi ile gercek bir restorasyon videosunun *yapisini* taklit eder.
Algoritmalari (sahne bolme, eylem/sarsinti ayrimi, rol atama, kadraj, ses) sinamak icindir; kurgu *kalitesi* icin kanit sayilmaz.
Zaman cizelgesi (sn): 0-7 hasar (statik) · 3-4.2 sarsinti · 7-8 alet girer · 8-27 firca (ilerleme) · 18.0 metal "tak" sesi (ani yuksek ses)
 · 30 kamera acisi degisir (sert kesim) · 30-46 firca devam · 46-52 bekleme (eylem yok) · 52-60 sonuc (temiz, statik).
"""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
PLATE = (0.30, 0.28, 0.40, 0.46)        # x, y, w, h (oransal)


def _ff() -> str:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from studio import common
    return common.find_ffmpeg()


def make_audio(path: Path, dur: float, strokes: list[tuple[float, float]], clank_at=(18.0,), seed=3) -> None:
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    x = rng.normal(0, 0.0006, n)                       # oda gurultusu
    env = np.zeros(n)
    for a, b in strokes:
        i0, i1 = int(a * SR), int(b * SR)
        seg = np.linspace(0, np.pi, i1 - i0)
        env[i0:i1] = np.maximum(env[i0:i1], np.sin(seg) ** 0.7)
    noise = rng.normal(0, 1, n)
    # basit bant gecirgen (fircalama dokusu): fark + yavas ortalama
    hp = noise - np.convolve(noise, np.ones(8) / 8, mode="same")
    x += 0.05 * env * hp
    for t in clank_at:                                 # ani yuksek ses (metal tak)
        i = int(t * SR)
        m = min(n - i, int(0.35 * SR))
        tt = np.arange(m) / SR
        x[i:i + m] += 0.85 * np.sin(2 * np.pi * 2100 * tt) * np.exp(-tt * 22)
    x = np.clip(x, -0.98, 0.98)
    pcm = (np.repeat(x[:, None], 2, axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def make_source(path: Path, dur: float = 60.0, w: int = 1280, h: int = 720, fps: int = 30, silent: bool = False) -> dict:
    """Sentetik videoyu yazar; zaman cizelgesini (gercek degerler) dondurur."""
    import cv2

    rng = np.random.default_rng(7)
    kk = w / 1280.0                                      # olcek (kucuk cozunurlukte ayni goruntu orani)
    px, py, pw, ph = int(PLATE[0] * w), int(PLATE[1] * h), int(PLATE[2] * w), int(PLATE[3] * h)
    rust = np.zeros((ph, pw, 3), np.float32)
    base = cv2.resize(rng.random((ph // 8, pw // 8)).astype(np.float32), (pw, ph), interpolation=cv2.INTER_CUBIC)
    fine = rng.random((ph, pw)).astype(np.float32)
    tex = 0.7 * base + 0.3 * fine
    rust[:, :, 0] = 30 + 40 * tex            # B
    rust[:, :, 1] = 55 + 60 * tex            # G
    rust[:, :, 2] = 110 + 90 * tex           # R (pas turuncu-kahve)
    stripes = (np.sin(np.linspace(0, 40, pw))[None, :] * 8).astype(np.float32)
    grad = np.linspace(190, 235, ph)[:, None].astype(np.float32)
    clean = np.stack([grad + stripes] * 3, axis=2) + 5 * fine[:, :, None]
    bg = np.full((h, w, 3), (96, 92, 88), np.float32)
    bg += 10 * cv2.resize(rng.random((h // 16, w // 16)).astype(np.float32), (w, h))[:, :, None]
    mask = np.zeros((ph, pw), np.float32)

    # firca yolu: satir satir (tahta kesim)
    work = [(8.0, 27.0), (30.0, 46.0)]
    strokes: list[tuple[float, float]] = []
    rows = 9
    stroke_t = 1.9
    t = 8.0
    k = 0
    while t < 46.0 - 0.1:
        if 27.0 <= t < 30.0:
            t = 30.0
        a, b = t, t + stroke_t
        strokes.append((a, b))
        t = b
        k += 1
    n = int(dur * fps)
    audio_path = Path(path).with_suffix(".wav")
    if not silent:
        make_audio(audio_path, dur, strokes)
    vid_tmp = Path(path).with_suffix(".tmp.mp4")
    cmd = [_ff(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(vid_tmp)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    last = None
    for i in range(n):
        ts = i / fps
        frame = bg.copy()
        # brush konumu
        bx = by = None
        stroke = next(((j, a, b) for j, (a, b) in enumerate(strokes) if a <= ts < b), None)
        if stroke:
            j, a, b = stroke
            u = (ts - a) / (b - a)
            row = (j % rows) / (rows - 1)
            ycen = 0.08 + 0.84 * row
            xcen = (0.05 + 0.9 * (u if j % 2 == 0 else 1 - u))
            bx, by = int(px + xcen * pw), int(py + ycen * ph)
            cv2.circle(mask, (int(xcen * pw), int(ycen * ph)), int(0.055 * ph + 10 * kk), 1.0, -1)
        elif 7.0 <= ts < 8.0 or 46.0 <= ts < 47.0:       # alet girer / cikar (yaklasma-uzaklasma)
            u = (ts - 7.0) if ts < 8 else 1 - (ts - 46.0)
            bx, by = int(w - 40 * kk - (w - 40 * kk - (px + 0.05 * pw)) * u), int(py + 0.08 * ph)
        elif 47.0 <= ts < 52.0:
            bx, by = None, None
        out_plate = rust * (1 - mask[:, :, None]) + clean * mask[:, :, None]
        if ts >= 52.0:                                    # sonuc: tam temiz + hafif parlama
            out_plate = clean * 1.04
        frame[py:py + ph, px:px + pw] = out_plate
        cv2.rectangle(frame, (px - 6, py - 6), (px + pw + 6, py + ph + 6), (50, 50, 50), 6)
        if bx is not None:
            cv2.ellipse(frame, (int(bx + 40 * kk), int(by + 30 * kk)), (int(62 * kk), int(38 * kk)), -25, 0, 360, (130, 170, 230), -1)   # el
            cv2.rectangle(frame, (int(bx - 28 * kk), int(by - 24 * kk)), (int(bx + 28 * kk), int(by + 24 * kk)), (30, 30, 30), -1)         # firca
        img = frame
        if 30.0 <= ts:                                    # yeni kamera acisi: yakin plan + kayma
            M = np.float32([[1.18, 0, -90 * kk], [0, 1.18, -50 * kk]])
            img = cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
        if 3.0 <= ts < 4.2:                               # kamera sarsintisi + bulaniklik
            dx, dy = (rng.integers(-16, 17, 2) * kk).astype(int)
            M = np.float32([[1, 0, dx], [0, 1, dy]])
            img = cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
            img = cv2.GaussianBlur(img, (0, 0), 3.0 * kk)
        img = np.clip(img + rng.normal(0, 1.5, img.shape), 0, 255).astype(np.uint8)
        enc.stdin.write(img.tobytes())
        last = img
    enc.stdin.close()
    enc.wait()
    if silent:
        Path(vid_tmp).replace(path)
    else:
        subprocess.run([_ff(), "-y", "-v", "error", "-i", str(vid_tmp), "-i", str(audio_path), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "128k", "-shortest", str(path)], check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        vid_tmp.unlink(missing_ok=True)
        audio_path.unlink(missing_ok=True)
    return {"duration": dur, "strokes": strokes, "work": work, "shake": (3.0, 4.2), "angle_cut": 30.0,
            "idle": (46.0, 52.0), "result": (52.0, dur), "clank": [18.0], "plate": (px / w, py / h, pw / w, ph / h)}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sentetik_restorasyon.mp4")
    print(make_source(out))
