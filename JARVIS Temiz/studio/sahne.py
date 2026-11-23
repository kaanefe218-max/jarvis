"""Yerel sahne analizi (restorasyon / ASMR / "satisfying" videolari icin; konusma GEREKTIRMEZ, LLM'siz).

Kaynak 5 kare/sn kucuk (320 px) karelerle taranir; FFmpeg + OpenCV + numpy. Kare basina:
  - genel (kamera) kaymasi: faz korelasyonu -> kamera SARSINTISI ile yerel EYLEM ayrilir.
    Kayma telafi edildikten sonra kalan fark = gercek eylem (el/alet hareketi); sarsinti tek basina eylem sayilmaz.
  - bulaniklik (Laplace varyansi), parlaklik, doygunluk, sert kesim (kamera acisi degisimi)
  - eylem haritasi (nerede hareket var) ve ayrinti haritasi (nerede doku/kenar var) -> 9:16 kadraj kutusu
Ses 10 Hz: seviye, tepe-ortalama farki ("crest": ani tik/tak), tonallik (konusma/muzik suphesi).
Sonuc: hareket durumuna gore ARALIKLAR (eylem / bekleme / bozuk) ve her biri icin aday kaydi:
  baslangic, bitis, eylem, netlik, kadraj kutusu, ses kullanilabilirligi, ilerleme olcusu.
Rol atamasi (hasar/surec/sonuc) ve kurgu `kurgu.py`'de yapilir.
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from . import common

log = logging.getLogger("jarvis.studio.sahne")

AFPS = 5.0          # analiz kare hizi
AW = 320            # analiz genisligi
MW, MH = 40, 24     # eylem/ayrinti haritasi boyutu
TW, TH = 64, 36     # ilerleme/tekrar kiyasi icin kucuk goruntu
V = 3               # onbellek surumu (3: simsiyah kareler "bozuk")


# ---------------------------------------------------------------- kare taramasi

def _open_stream(ffmpeg: str, video: Path, aw: int, ah: int, fps: float):
    fb = aw * ah * 3
    proc, first = None, b""
    for hw in (["-hwaccel", "cuda"], ["-hwaccel", "d3d11va"], []):
        cmd = [ffmpeg, "-v", "error"] + hw + ["-i", str(video), "-an", "-vf", f"fps={fps},scale={aw}:{ah}",
                                              "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=common.NO_WINDOW)
        first = proc.stdout.read(fb)  # type: ignore[union-attr]
        if len(first) == fb:
            break
        proc.kill()
    return proc, first, fb


def scan_frames(video: Path, info: dict, progress: Optional[common.Progress] = None) -> dict:
    import cv2

    ff = common.find_ffmpeg()
    W0, H0 = max(2, info["width"]), max(2, info["height"])
    aw = AW
    ah = max(2, int(round(aw * H0 / W0 / 2)) * 2)
    proc, first, fb = _open_stream(ff, video, aw, ah, AFPS)
    win = cv2.createHanningWindow((aw, ah), cv2.CV_32F)
    n_est = int(info["duration"] * AFPS) + 5
    luma, sat, blur = [], [], []
    dx, dy, resp, diff, act = [], [], [], [], []
    hdist: list[float] = []
    resmaps: list[np.ndarray] = []
    detmaps: list[np.ndarray] = []
    thumbs: list[np.ndarray] = []
    prev_g = prev_h = None
    i = 0
    try:
        while True:
            raw = first if i == 0 else proc.stdout.read(fb)  # type: ignore[union-attr]
            if len(raw) < fb:
                break
            fr = np.frombuffer(raw, np.uint8).reshape(ah, aw, 3)
            g8 = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
            g = g8.astype(np.float32)
            hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
            lap = cv2.Laplacian(g8, cv2.CV_32F)
            luma.append(float(g.mean()))
            sat.append(float(hsv[:, :, 1].mean()))
            blur.append(float(lap.var()))
            h = np.bincount((g8 >> 3).ravel(), minlength=32).astype(np.float32)
            h /= h.sum()
            detmaps.append(cv2.resize(np.abs(lap), (MW, MH), interpolation=cv2.INTER_AREA).astype(np.float16))
            thumbs.append(cv2.resize(fr, (TW, TH), interpolation=cv2.INTER_AREA))
            if prev_g is None:
                dx.append(0.0); dy.append(0.0); resp.append(1.0); diff.append(0.0); act.append(0.0); hdist.append(0.0)
                resmaps.append(np.zeros((MH, MW), np.float16))
            else:
                d_raw = float(np.abs(g - prev_g).mean())
                try:
                    (sx, sy), r = cv2.phaseCorrelate(prev_g.copy(), g.copy(), win)   # (OpenCV girdiyi yerinde pencereler)
                except cv2.error:
                    sx = sy = 0.0
                    r = 0.0
                if not (abs(sx) < aw * 0.25 and abs(sy) < ah * 0.25) or r < 0.03:
                    sx = sy = 0.0           # guvenilmez kayma: telafi etme
                best = None
                for sgn in (1, -1):
                    M = np.float32([[1, 0, sgn * sx], [0, 1, sgn * sy]])
                    al = cv2.warpAffine(prev_g, M, (aw, ah), borderMode=cv2.BORDER_REPLICATE)
                    res = np.abs(g - al)
                    m = float(res.mean())
                    if best is None or m < best[0]:
                        best = (m, res, sgn)
                m, res, sgn = best  # type: ignore[misc]
                res_b = cv2.GaussianBlur(res, (0, 0), 2.0)
                top = np.partition(res_b.ravel(), -int(res_b.size * 0.03))[-int(res_b.size * 0.03):]
                act.append(float(top.mean()))      # yerel hareket: en hareketli %3 (kucuk el/alet de gorunur, kenar etkisi az)
                dx.append(float(sgn * sx)); dy.append(float(sgn * sy)); resp.append(float(r)); diff.append(d_raw)
                hdist.append(float(0.5 * np.abs(h - prev_h).sum()))
                resmaps.append(cv2.resize(res_b, (MW, MH), interpolation=cv2.INTER_AREA).astype(np.float16))
            prev_g, prev_h = g, h
            i += 1
            if progress and i % 100 == 0:
                progress.check()
                progress.set("sahneler taranıyor (hareket, netlik, kadraj)", 10 + 40 * min(1.0, i / max(1, n_est)))
    finally:
        try:
            proc.kill()  # type: ignore[union-attr]
            proc.wait(timeout=5)  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
    if i < 3:
        raise RuntimeError("Videodan yeterli kare okunamadı.")
    f = lambda a: np.asarray(a, np.float32)  # noqa: E731
    return {"luma": f(luma), "sat": f(sat), "blur": f(blur), "dx": f(dx), "dy": f(dy), "resp": f(resp), "diff": f(diff),
            "act": f(act), "hdist": f(hdist), "res": np.stack(resmaps).astype(np.float32),
            "det": np.stack(detmaps).astype(np.float32), "thumbs": np.stack(thumbs), "aw": aw, "ah": ah}


# ---------------------------------------------------------------- ses

def audio_scan(video: Path, key: str, info: dict, progress: Optional[common.Progress] = None) -> dict:
    """10 Hz seviye (dB), tepe-ortalama farki (crest, dB), saniye basina tonallik. Ses yoksa {}."""
    if not info.get("has_audio"):
        return {}
    ff = common.find_ffmpeg()
    try:
        wav = common.extract_audio(ff, video, common.cache_path(key, "audio16k.wav"))
        x = common.load_wav_f32(wav)
    except Exception:  # noqa: BLE001
        log.exception("ses okunamadi")
        return {}
    sr = 16000
    blk = sr // 10
    n = len(x) // blk
    if n < 2:
        return {}
    xb = x[: n * blk].reshape(n, blk)
    rms = 20 * np.log10(np.sqrt((xb ** 2).mean(axis=1)) + 1e-7)
    peak = 20 * np.log10(np.abs(xb).max(axis=1) + 1e-7)
    tonal = np.zeros(int(len(x) / sr) + 1, np.float32)
    try:
        from . import signals
        a = signals.audio_features(wav, len(tonal), progress)
        tonal = (np.asarray(a["pitch"]) > 0).astype(np.float32)
    except Exception:  # noqa: BLE001
        log.info("tonallik olculemedi")
    return {"loc": _med(rms, 31).astype(np.float32), "rms": rms.astype(np.float32), "peak": peak.astype(np.float32), "crest": (peak - rms).astype(np.float32),
            "tonal": tonal}


# ---------------------------------------------------------------- turetilmis seriler

def _med(a: np.ndarray, k: int) -> np.ndarray:
    k = max(1, k | 1)
    pad = k // 2
    p = np.pad(a, (pad, pad), mode="edge")
    return np.array([np.median(p[i:i + k]) for i in range(len(a))])


def derive(sc: dict) -> dict:
    """Kesimler, sarsinti, bulaniklik, hareket durumu (eylem/bekleme/bozuk)."""
    n = len(sc["act"])
    diff, resp, hd = sc["diff"], sc["resp"], sc["hdist"]
    cuts: list[int] = []
    for i in range(2, n):
        loc = float(np.median(diff[max(1, i - 12):i])) if i > 2 else 0.0
        if diff[i] > 3.2 * loc + 6 and diff[i] > 10 and (resp[i] < 0.3 or hd[i] > 0.3):   # nesne girmesi (arka plan sabit) kesim degildir
            if not cuts or i - cuts[-1] > 2:
                cuts.append(i)
    # sarsinti: ardisik kayma farkinin (ivme) 1 sn'lik medyani
    acc = np.hypot(np.diff(sc["dx"], prepend=sc["dx"][0]), np.diff(sc["dy"], prepend=sc["dy"][0]))
    acc = np.where(np.isin(np.arange(n), cuts), 0.0, acc)           # kesim anlari sarsinti sayilmaz
    jitter = _med(acc, int(AFPS) | 1)
    jitter_thr = 0.011 * sc["aw"]
    # bulaniklik: AYNI sahnede +-1,6 sn komsulugunun netligine gore. (Temizlik ilerledikce yuzey duzlesir ve Laplace varyansi
    # yavasca duser: bu bulaniklik degildir; ani dusus - sarsinti/odak kaybi - bulaniklik sayilir.)
    bounds = [0] + cuts + [n]
    blur_rel = np.ones(n, np.float32)
    shot_of = np.zeros(n, int)
    for si in range(len(bounds) - 1):
        a, b = bounds[si], bounds[si + 1]
        shot_of[a:b] = si
        bl = sc["blur"][a:b]
        for i in range(a, b):
            ref = float(np.percentile(bl[max(0, i - a - 8):i - a + 9], 85)) + 1e-6
            blur_rel[i] = sc["blur"][i] / ref
    shaky = jitter > jitter_thr
    blurry = blur_rel < 0.45
    act_s = _med(sc["act"], 5)
    ref = float(np.percentile(act_s, 90)) + 1e-6
    floor = float(np.percentile(act_s, 10))                 # sensor/sikistirma gurultusu tabani
    thr = min(max(0.9, 2.5 * floor, 0.25 * ref), 0.6 * ref)
    on = np.zeros(n, bool)
    cur = False
    for i in range(n):                                  # histerezis: baslamak icin thr, surmek icin 0.55*thr
        cur = act_s[i] > (0.55 * thr if cur else thr)
        on[i] = cur
    dark = sc["luma"] < 14                                  # video sonu/gecis karartmasi: kullanilamaz
    state = np.where(shaky | blurry | dark, "bad", np.where(on, "act", "idle"))
    # tek kare gurultulerini temizle
    st = state.copy()
    for i in range(1, n - 1):
        if st[i] != st[i - 1] and st[i - 1] == st[i + 1]:
            st[i] = st[i - 1]
    return {"cuts": cuts, "bounds": bounds, "shot_of": shot_of, "jitter": jitter, "blur_rel": blur_rel,
            "act_s": act_s, "act_thr": thr, "state": st, "shaky": shaky, "blurry": blurry}


# ---------------------------------------------------------------- araliklar -> adaylar

def _runs(state: np.ndarray, shot_of: np.ndarray, min_gap: int = 6) -> list[tuple[int, int, str]]:
    runs: list[list] = []
    for i, s in enumerate(state):
        if runs and runs[-1][2] == s and shot_of[runs[-1][1] - 1] == shot_of[i]:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1, s])
    # kisa bekleme/bozuk bosluklarini bastaki/sondaki eylemle birlestir (ayni sahne)
    changed = True
    while changed:
        changed = False
        for k in range(1, len(runs) - 1):
            a, b, c = runs[k - 1], runs[k], runs[k + 1]
            if (b[1] - b[0]) < min_gap and a[2] == c[2] == "act" and b[2] != "act" and shot_of[a[0]] == shot_of[c[0]]:
                runs[k - 1:k + 2] = [[a[0], c[1], "act"]]
                changed = True
                break
    return [(a, b, s) for a, b, s in runs]


def _box_from_map(m: np.ndarray, frac_mass: float = 0.94) -> tuple[float, float, float, float, float, float]:
    """Harita agirligindan (x0,y0,x1,y1) + agirlik merkezi (cx,cy); hepsi 0-1."""
    m = np.maximum(m, 0)
    if m.sum() <= 1e-6:
        return 0.15, 0.15, 0.85, 0.85, 0.5, 0.5
    gy, gx = np.mgrid[0:m.shape[0], 0:m.shape[1]]
    tot = m.sum()
    cx = float((m * (gx + 0.5)).sum() / tot / m.shape[1])
    cy = float((m * (gy + 0.5)).sum() / tot / m.shape[0])
    lo = (1 - frac_mass) / 2

    def span(marg: np.ndarray) -> tuple[float, float]:
        c = np.cumsum(marg) / marg.sum()
        a = int(np.searchsorted(c, lo))
        b = int(np.searchsorted(c, 1 - lo))
        return a / len(marg), min(1.0, (b + 1) / len(marg))
    x0, x1 = span(m.sum(axis=0))
    y0, y1 = span(m.sum(axis=1))
    return x0, y0, x1, y1, cx, cy


class Data:
    """Analiz dizileri + pencere ozellikleri. Onbellege .npz olarak yazilir; kurgu planlayicisi ayni dizilerle
    herhangi bir [t0,t1] penceresinin eylem/netlik/kadraj/ses/ilerleme ozelligini yeniden hesaplar."""

    KEYS = ("res", "det", "thumbs", "act_s", "blur", "blur_rel", "jitter", "luma", "sat", "rms", "peak", "loc", "crest",
            "tonal", "state", "shot_of")

    def __init__(self, **kw) -> None:
        for k in self.KEYS:
            setattr(self, k, kw.get(k))
        self.act_ref = float(kw.get("act_ref") or 1.0)
        self.jit_thr = float(kw.get("jit_thr") or 3.5)
        self.n = len(self.act_s)

    @classmethod
    def from_scan(cls, sc: dict, dv: dict, au: dict) -> "Data":
        runs = _runs(dv["state"], dv["shot_of"])
        act_all = [float(np.mean(dv["act_s"][a:b])) for a, b, s in runs if s == "act" and b - a >= 3]
        ref = max(1e-6, float(np.percentile(act_all, 85))) if act_all else 1.0
        z = np.zeros(0, np.float32)
        return cls(res=sc["res"].astype(np.float16), det=sc["det"].astype(np.float16), thumbs=sc["thumbs"],
                   act_s=dv["act_s"].astype(np.float32), blur=sc["blur"], blur_rel=dv["blur_rel"],
                   jitter=dv["jitter"].astype(np.float32), luma=sc["luma"], sat=sc["sat"],
                   rms=au.get("rms", z), peak=au.get("peak", z), loc=au.get("loc", z), crest=au.get("crest", z),
                   tonal=au.get("tonal", z), state=np.array([str(x) for x in dv["state"]]),
                   shot_of=dv["shot_of"].astype(np.int32), act_ref=ref, jit_thr=0.011 * sc["aw"])

    def save(self, key: str) -> None:
        d = {k: getattr(self, k) for k in self.KEYS}
        d["scalars"] = np.array([self.act_ref, self.jit_thr], np.float32)
        np.savez_compressed(common.cache_path(key, "sahne_veri.npz"), **d)

    @classmethod
    def load(cls, key: str) -> Optional["Data"]:
        p = common.cache_path(key, "sahne_veri.npz")
        try:
            z = np.load(p)
            kw = {k: z[k] for k in cls.KEYS}
            kw["act_ref"], kw["jit_thr"] = float(z["scalars"][0]), float(z["scalars"][1])
            return cls(**kw)
        except Exception:  # noqa: BLE001
            return None

    # -- pencere ozellikleri
    def audio(self, t0: float, t1: float) -> dict:
        if len(self.rms) < 2:
            return {"var": False, "rms": -90.0, "crest": 0.0, "spikes": 0, "tonal": 0.0, "silent": True}
        i0 = min(len(self.rms) - 1, int(t0 * 10))
        i1 = max(i0 + 1, min(len(self.rms), int(t1 * 10)))
        rms, loc = self.rms[i0:i1], self.loc[i0:i1]
        sp = int(((rms > loc + 12) | ((self.peak[i0:i1] - loc) > 30)).sum())
        ton = self.tonal[int(t0):max(int(t0) + 1, int(t1))]
        return {"var": True, "rms": float(np.mean(rms)), "crest": float(np.percentile(self.crest[i0:i1], 90)),
                "spikes": sp, "tonal": float(ton.mean()) if len(ton) else 0.0, "silent": float(np.mean(rms)) < -58}

    def feat(self, t0: float, t1: float, kind: str) -> dict:
        a = max(0, min(self.n - 1, int(round(t0 * AFPS))))
        b = max(a + 1, min(self.n, int(round(t1 * AFPS))))
        seg = slice(a, b)
        sharp = float(np.clip(np.mean(self.blur_rel[seg]), 0, 1.2) / 1.2)       # yerel netlik (icerikten bagimsiz)
        luma = float(np.mean(self.luma[seg]))
        act = kind == "eylem"
        m = self.res[seg].astype(np.float32).sum(axis=0) if act else self.det[seg].astype(np.float32).mean(axis=0)
        x0, y0, x1, y1, cx, cy = _box_from_map(m, 0.82 if act else 0.94)
        if not act:                      # bekleme: kadrajin merkezine yari cek (uc noktalara kayma olmasin)
            cx, cy = 0.5 * cx + 0.25, 0.5 * cy + 0.25
        half = max(1, (b - a) // 2)
        paths = []
        for sl in (slice(a, a + half), slice(a + half, b)):
            mm = self.res[sl].astype(np.float32).sum(axis=0) if act else self.det[sl].astype(np.float32).mean(axis=0)
            c = _box_from_map(mm)[4]
            paths.append(c if act else 0.5 * c + 0.25)
        th = self.thumbs[seg].astype(np.float32)
        k = min(3, len(th))
        net = float(np.abs(np.median(th[-k:], axis=0) - np.median(th[:k], axis=0)).mean()) if len(th) >= 2 else 0.0
        mid = (a + b) // 2
        return {"s": round(a / AFPS, 2), "e": round(b / AFPS, 2), "dur": round((b - a) / AFPS, 2), "kind": kind,
                "act": round(float(np.mean(self.act_s[seg])) / self.act_ref, 3),
                "act_peak": round(float(np.max(self.act_s[seg])) / self.act_ref, 3),
                "sharp": round(sharp, 3), "blur_rel": round(float(np.mean(self.blur_rel[seg])), 3),
                "expo": round(1.0 - min(1.0, abs(luma - 120) / 120), 3),
                "jitter": round(float(np.mean(self.jitter[seg])) / self.jit_thr, 3),
                "box": [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)], "center": [round(cx, 3), round(cy, 3)],
                "cx_path": [round(float(paths[0]), 3), round(float(paths[1]), 3)],
                "progress": round(float(np.clip(net / 40.0, 0, 1)), 3),
                "trend_sat": round(float(np.mean(self.sat[max(a, b - k):b]) - np.mean(self.sat[a:a + k])), 1),
                "trend_luma": round(float(np.mean(self.luma[max(a, b - k):b]) - np.mean(self.luma[a:a + k])), 1),
                "audio": self.audio(a / AFPS, b / AFPS), "shot": int(self.shot_of[a]), "mid_t": round(mid / AFPS, 2)}

    def thumb_at(self, t: float) -> np.ndarray:
        return self.thumbs[max(0, min(self.n - 1, int(round(t * AFPS))))]

    def local_minima(self, t0: float, t1: float, min_sep: float = 1.0) -> list[float]:
        """Eylem egrisinin yerel dip noktalari (vurus/firca donusu): kesimleri hareketin basina/sonuna oturtmak icin."""
        a = max(0, int(t0 * AFPS))
        b = min(self.n, int(t1 * AFPS) + 1)
        x = self.act_s[a:b]
        if len(x) < 5:
            return []
        xs = np.convolve(x, np.ones(3) / 3, mode="same")
        lim = 0.8 * float(np.percentile(xs, 60))
        res: list[float] = []
        for i in range(1, len(xs) - 1):
            if xs[i] <= xs[i - 1] and xs[i] < xs[i + 1] and xs[i] < lim:
                t = (a + i) / AFPS
                if not res or t - res[-1] >= min_sep:
                    res.append(t)
        return res


def build_candidates(d: Data, runs: list[tuple[int, int, str]], duration: float) -> list[dict]:
    cands: list[dict] = []
    for a, b, s in runs:
        dur = (b - a) / AFPS
        if dur < 0.8 or (s == "bad" and dur < 0.4):
            continue
        kind = {"act": "eylem", "idle": "bekleme", "bad": "bozuk"}[s]
        cands.append(d.feat(a / AFPS, min(duration, b / AFPS), kind))
    return cands


# ---------------------------------------------------------------- giris noktasi

def analyze(video: Path, key: str, info: dict, progress: Optional[common.Progress] = None, force: bool = False) -> dict:
    cached = None if force else common.cache_load(key, "sahne.json")
    if cached and cached.get("v") == V and Data.load(key) is not None:
        log.info("sahne analizi onbellekten alindi")
        return cached
    progress = progress or common.Progress()
    progress.set("sahneler taranıyor (hareket, netlik, kadraj)", 8)
    sc = scan_frames(video, info, progress)
    progress.set("ses inceleniyor", 52)
    au = audio_scan(video, key, info, progress)
    progress.set("sahneler ayrıştırılıyor", 60)
    dv = derive(sc)
    d = Data.from_scan(sc, dv, au)
    d.save(key)
    runs = _runs(dv["state"], dv["shot_of"])
    cands = build_candidates(d, runs, info["duration"])
    bd = dv["bounds"]
    shots = [{"s": round(bd[i] / AFPS, 2), "e": round(bd[i + 1] / AFPS, 2)} for i in range(len(bd) - 1)]
    res = {"v": V, "duration": info["duration"], "width": info["width"], "height": info["height"],
           "has_audio": info.get("has_audio", False), "cuts": [round(c / AFPS, 2) for c in dv["cuts"]], "shots": shots,
           "act_thr": round(float(dv["act_thr"]), 3), "candidates": cands,
           "audio_summary": ({"rms_mean": round(float(np.mean(au["rms"])), 1), "silent": bool(np.mean(au["rms"]) < -58),
                              "tonal": round(float(np.mean(au["tonal"])), 2)} if au else {"silent": True, "rms_mean": -90})}
    common.cache_save(key, "sahne.json", res)
    log.info("sahne analizi: %d kesim, %d aralik", len(dv["cuts"]), len(cands))
    return res
