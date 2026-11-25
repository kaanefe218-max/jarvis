"""Reels sade mod (varsayılan; kullanıcı kararı 2026-11-24): emoji/ikon/başlık yok, yalnız altta altyazı."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_sade_"), "j.log"))

import numpy as np  # noqa: E402

import reels  # noqa: E402

DURS = [2.0, 2.0]


def _make(tone="bilgi", fancy=False):
    env = dict(os.environ)
    env.pop("JARVIS_REELS_FANCY", None)
    if fancy:
        env["JARVIS_REELS_FANCY"] = "1"
    with mock.patch.dict(os.environ, env, clear=True):
        return _build(tone)


def _build(tone):
    spans, chunks, t = [], [], 0.0
    for k, d in enumerate(DURS):
        spans.append({"start": t, "end": t + d, "text": f"deneme cumlesi {k}", "screen": f"BASLIK {k}", "emoji": "💰", "photo": ""})
        chunks.append({"start": t, "end": t + d, "text": f"deneme cumlesi {k}", "words": []})
        t += d
    return reels.Renderer("Baslik", chunks, spans, t, tone)


class SadeMod(unittest.TestCase):
    def test_varsayilan_sade_emoji_animasyonu_yok(self):
        r = _make()
        self.assertTrue(r.minimal)
        self.assertIsNone(r.motion)

    def test_baslik_ve_ust_yazi_yok_altyazi_asagida(self):
        r = _make()
        for t in (0.3, 1.0, 2.6):
            a = np.asarray(r.frame(t).convert("L"), dtype=np.int16)
            H = a.shape[0]
            bg = np.asarray(r._backdrop(t, r._scene_at(t)).convert("L"), dtype=np.int16)
            diff = np.abs(a - bg) > 40
            diff[-30:, :] = False                                   # ilerleme çubuğu
            rows = np.where(diff.any(axis=1))[0]
            self.assertTrue(len(rows) > 0, "altyazı çizilmedi")
            self.assertGreater(rows.min(), H * 0.5, f"t={t}: ekranın üst yarısında yazı/ikon var")
            self.assertLess(rows.max(), H * 0.95)

    def test_her_hecede_kamera_oynamaz(self):
        """Altyazı parçası değişince fotoğraf kadrajı sıçramaz (eskiden her parçada %5,5 'vuruş' zoom'u vardı)."""
        from PIL import Image
        d = tempfile.mkdtemp()
        rng = np.random.default_rng(1)
        pic = os.path.join(d, "f.jpg")
        Image.fromarray((rng.random((1200, 900, 3)) * 255).astype(np.uint8)).save(pic)

        def build(fancy):
            env = dict(os.environ)
            env.pop("JARVIS_REELS_FANCY", None)
            if fancy:
                env["JARVIS_REELS_FANCY"] = "1"
            spans = [{"start": 0.0, "end": 6.0, "text": "a b c d", "screen": "", "emoji": "", "photo": pic}]
            chunks = [{"start": 0.0, "end": 1.5, "text": "a b", "words": []}, {"start": 1.5, "end": 3.0, "text": "c d", "words": []},
                      {"start": 3.0, "end": 6.0, "text": "e f", "words": []}]
            with mock.patch.dict(os.environ, env, clear=True):
                return reels.Renderer("T", chunks, spans, 6.0, "bilgi")

        def jump(r):
            def f(t):
                return np.asarray(r._photo_frame(0, t).convert("L"), dtype=np.float32)
            dt = 1 / 30
            across = np.abs(f(3.0 + dt) - f(3.0 - dt)).mean()
            normal = np.abs(f(2.0 + dt) - f(2.0 - dt)).mean()
            return across, normal

        a, n = jump(build(False))
        self.assertLess(a, n * 1.5 + 0.5, f"sade modda parça değişiminde kadraj sıçradı ({a:.2f} vs {n:.2f})")
        a2, n2 = jump(build(True))
        self.assertGreater(a2, n2 * 1.5, "eski süslü modda vuruş olmalıydı (test geçerli mi?)")

    def test_eski_susli_mod_env_ile_geri_gelir(self):
        r = _make(fancy=True)
        self.assertFalse(r.minimal)
        self.assertIsNotNone(r.motion)


if __name__ == "__main__":
    unittest.main()
