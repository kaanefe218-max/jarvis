"""Mekanik/cevresel gurultu (laptopa dokunma, govde surtunmesi, darbe, klavye, ruzgar) JARVIS'in sesini KISMAMALI ve KESMEMELI.

Kullanici sikayeti (2026-11-28): 'laptopa elle dokununca JARVIS sesini kisiyor'. Gercek cihaz kayitlarina (JARVIS konusurken,
tests/ses_fixture/cihaz) sentetik mekanik sesler karistirilir (AEC referansinda olmadiklari icin hem ham hem temiz sese eklenir),
algilayici uretimdeki sirayla oynatilir. Once: 17 gurultunun 16'si kisma/kesme tetikliyordu (3 yanlis KESME). Sonra: 0.
Gercek gövde dokunusu bu kayitlarda YOK (sentetik vekil); gercek cihazda dogrulama EVDE §8.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_mek_"), "j.log"))

import soz_kesme  # noqa: E402

CIHAZ = ROOT / "tests" / "ses_fixture" / "cihaz"
SR = 16000
try:
    import webrtcvad  # noqa: F401
    HAS_VAD = True
except ImportError:
    HAS_VAD = False


def _bp(rng, n, lo, hi):
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, n)


def noises(seed=7):
    rng = np.random.default_rng(seed)
    out = {}
    n = int(0.35 * SR)
    out["surtunme"] = _bp(rng, n, 200, 4000) * np.hanning(n)
    n = int(0.08 * SR)
    t = np.arange(n) / SR
    out["darbe"] = np.sin(2 * np.pi * 110 * t) * np.exp(-t * 45) + 0.6 * _bp(rng, n, 1000, 6000) * np.exp(-t * 200)
    n = int(0.6 * SR)
    x = np.zeros(n)
    for k in range(6):
        s, m = int(k * 0.09 * SR), int(0.012 * SR)
        x[s:s + m] += _bp(rng, m, 800, 7000) * np.exp(-np.arange(m) / (0.002 * SR))
    out["klavye"] = x
    n = int(0.25 * SR)
    out["ruzgar"] = _bp(rng, n, 80, 1500) * np.hanning(n)
    return out


def replay(path: Path, inject: bool):
    z = np.load(path, allow_pickle=False)
    ev = json.loads(str(z["olaylar"]))
    users = [(s, e + 0.8) for _, s, e in ev.get("user", [])]
    far = soz_kesme.FarHistory()
    det = soz_kesme.EchoAwareBargeDetector(far)
    parts, o = [], 0
    for t, n in zip(z["far_t"], z["far_n"]):
        parts.append((float(t), z["far"][o:o + n]))
        o += n
    clean, raw = z["clean"].astype(np.float64), z["raw"].astype(np.float64)
    ts, busy = z["t"], z["busy"]
    placed = []
    if inject:
        ks = list(noises().items())
        i, j = 0, 40
        while j < len(ts) - 40:
            t = float(ts[j])
            if busy[j] and not any(a - 0.5 <= t <= b + 0.5 for a, b in users):
                name, sig = ks[i % len(ks)]
                i += 1
                seg = sig / (np.sqrt(np.mean(sig ** 2)) + 1e-9) * (6000 if i % 2 else 2500)
                s = j * 480
                m = min(len(seg), len(clean) - s)
                clean[s:s + m] += seg[:m]
                raw[s:s + m] += seg[:m]
                placed.append((t, t + m / SR + 0.3, name))
                j += int(1.4 * SR / 480)
            else:
                j += 5
    clean = np.clip(clean, -32768, 32767).astype(np.int16)
    raw = np.clip(raw, -32768, 32767).astype(np.int16)
    pi, frames, prev, ducks, cuts = 0, 0, False, [], []
    for k, (t, b) in enumerate(zip(ts, busy)):
        t = float(t)
        while pi < len(parts) and parts[pi][0] <= t:
            far.add(parts[pi][1], parts[pi][0])
            frames += len(parts[pi][1]) // 160
            pi += 1
        c, r = clean[k * 480:(k + 1) * 480], raw[k * 480:(k + 1) * 480]
        cl, rl = float(np.sqrt(np.mean(c.astype(float) ** 2))), float(np.sqrt(np.mean(r.astype(float) ** 2)))
        if b:
            duck, cut = det.inspect(c.tobytes(), rl, cl, frames >= 20, raw=r.tobytes(), now=t)
            if duck and not prev:
                ducks.append(t)
            prev = duck
            if cut:
                cuts.append(t)
        else:
            prev = False
            det.reset()
            det.idle(cl, t)
    return users, placed, ducks, cuts


@unittest.skipUnless(HAS_VAD and CIHAZ.exists(), "webrtcvad ya da cihaz kayitlari yok")
class MekanikGurultu(unittest.TestCase):
    def test_dokunma_surtunme_darbe_klavye_ruzgar_kismaz_kesmez(self):
        reacted, total = [], 0
        for f in sorted(CIHAZ.glob("*.npz")):
            users, placed, ducks, cuts = replay(f, inject=True)
            total += len(placed)
            for a, b, name in placed:
                if any(a <= t <= b for t in ducks + cuts):
                    reacted.append((f.name, name, round(a, 2)))
        self.assertGreaterEqual(total, 15)
        self.assertEqual(reacted, [], "mekanik gurultu JARVIS'in sesine dokundu")

    def test_gurultu_eklenince_kullanici_yine_yakalanir(self):
        users, placed, ducks, cuts = replay(CIHAZ / "kullanici_klavye_masa_yuk.npz", inject=True)
        for a, b in users:
            self.assertTrue(any(a + 0.25 <= t <= b for t in cuts), f"kullanici sozu kacti ({a:.1f} sn)")

    def test_perde_olcusu_ayirir(self):
        rng = np.random.default_rng(1)
        t = np.arange(480) / SR
        vowel = sum(np.sin(2 * np.pi * 150 * h * t) / h for h in range(1, 8)) * 3000
        self.assertGreater(soz_kesme.voicing(vowel), 0.8)
        self.assertLess(soz_kesme.voicing(_bp(rng, 480, 200, 4000) * 3000), soz_kesme.VOICE_MIN)
        self.assertEqual(soz_kesme.voicing(np.zeros(480)), 0.0)


if __name__ == "__main__":
    unittest.main()
