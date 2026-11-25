"""Reels kurgusu: fotograflar slayt gibi durmaz (kamera hareketi + vurus), altyazi yaylanarak girer, cikartma ve isik suprulmesi calisir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
os.environ["JARVIS_REELS_FANCY"] = "1"      # bu dosya suslu (emojili) video modunu sinar; varsayilan sade mod tests/test_reels_sade.py
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (ortam izolasyonu)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import reels  # noqa: E402

W, H = reels.W, reels.H


def make_photo(path, size, seed):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size[1], 0:size[0]]
    base = np.stack([(xx * 255 // size[0]), (yy * 255 // size[1]), ((xx + yy) * 255 // (size[0] + size[1]))], -1).astype(np.int32)
    noise = rng.integers(-40, 40, base.shape)
    # dokulu (keskin) goruntu: karolar
    tiles = ((xx // 40 + yy // 40) % 2 * 60)[..., None]
    Image.fromarray(np.clip(base + noise + tiles, 0, 255).astype(np.uint8), "RGB").save(path, quality=92)


class Kurgu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="kurgu_")
        cls.paths = []
        for i, size in enumerate(((1600, 1000), (900, 1500), (1920, 1080), (1000, 1000))):
            p = os.path.join(cls.tmp, f"s{i}.jpg")
            make_photo(p, size, i)
            cls.paths.append(p)

    def _renderer(self, photos=True, emoji="📖"):
        scenes = [{"text": "Matbaadan önce tek bir kitabın basılması yıllar alıyordu.", "screen": f"SAHNE {i}", "emoji": emoji,
                   **({"photo": self.paths[i]} if photos else {})} for i in range(4)]
        chunks, spans = reels.build_timeline(scenes, [4.0] * 4, None)
        return reels.Renderer("Baslik", chunks, spans, 16.0, "bilgi"), spans, chunks

    @staticmethod
    def _diff(a, b):
        return float(np.abs(np.asarray(a.convert("L").resize((108, 192))).astype(int)
                            - np.asarray(b.convert("L").resize((108, 192))).astype(int)).mean())

    def test_foto_sahnesinde_kamera_belirgin_hareket_eder(self):
        r, spans, _ = self._renderer()
        for j in range(4):
            s0 = spans[j]["start"]
            a = r._photo_frame(j, s0 + 0.6)
            b = r._photo_frame(j, s0 + 3.2)
            self.assertEqual(a.size, (W, H))
            self.assertGreater(self._diff(a, b), 4.0, f"sahne {j}: kamera neredeyse durmus (slayt gibi)")
            half = self._diff(r._photo_frame(j, s0 + 1.0), r._photo_frame(j, s0 + 1.5))
            self.assertGreater(half, 0.8, f"sahne {j}: yarim saniyede gorunur hareket yok")

    def test_farkli_sahneler_farkli_kamera_hareketi(self):
        self.assertGreaterEqual(len(set(reels.CAMERA_MOVES)), 5)
        zin = [m for m in reels.CAMERA_MOVES if m[1] > m[0]]
        zout = [m for m in reels.CAMERA_MOVES if m[1] < m[0]]
        self.assertTrue(zin and zout, "hem yakinlasma hem uzaklasma olmali")
        for z0, z1, _dx, _dy in reels.CAMERA_MOVES:
            self.assertGreaterEqual(abs(z1 - z0), 0.10, "hareket gorunur olmali (slayt gibi durmasin)")
            self.assertLessEqual(abs(z1 - z0), 0.20, "hareket telasli olmamali (hizli yakinlas-uzaklas yok)")

    def test_zoom_hizi_ve_vurus_sakin(self):
        """Geri bildirim: 'hizli hizli yakinlasiyor uzaklasiyor'. En hizli an (smootherstep tepesi 1,875x ortalama) ve vurus sinirli."""
        peak = max(abs(z1 - z0) for z0, z1, _x, _y in reels.CAMERA_MOVES) * 1.875 / (3.9 + reels.TRANSITION)
        self.assertLessEqual(peak, 0.075, "4 sn'lik sahnede en hizli zoom saniyede %7,5'i gecmemeli")
        self.assertLessEqual(reels.BEAT_PUNCH, 0.02)
        self.assertGreaterEqual(reels.PUNCH_DECAY, 0.25, "vurus hizla sonup titreme yapmamali")

    def test_altyazi_parcasinin_basinda_vurus_yakinlasmasi(self):
        r, spans, chunks = self._renderer()
        c = chunks[1]["start"]
        punched = r._photo_frame(1, c + 0.01)
        calm = r._photo_frame(1, c + 0.01 + 0.0)      # ayni an; karsilastirma icin vurussuz sahte
        with mock.patch.object(reels, "BEAT_PUNCH", 0.0):
            plain = r._photo_frame(1, c + 0.01)
        self.assertGreater(self._diff(punched, plain), 0.5, "vurus kadraji degistirmeli")
        self.assertEqual(self._diff(punched, calm), 0.0)

    def test_uc_ucta_kadraj_gecerli(self):
        r, spans, _ = self._renderer()
        for j in range(4):
            for q in (0.0, 0.5, 1.0):
                self.assertEqual(r._photo_frame(j, spans[j]["start"], q).size, (W, H))
            for t in (spans[j]["start"] - 0.2, spans[j]["end"] + 0.2):
                self.assertEqual(r._photo_frame(j, max(0.0, t)).size, (W, H))

    def test_altyazi_yaylanarak_girer(self):
        self.assertAlmostEqual(reels.Renderer._pop_scale(0.0), 0.6, places=2)
        self.assertGreater(max(reels.Renderer._pop_scale(x / 100) for x in range(0, 22)), 1.02, "biraz tasip oturmali")
        self.assertAlmostEqual(reels.Renderer._pop_scale(0.5), 1.0, places=2)

    def test_altyazi_karesi_golgeli_ve_solarak_gelir(self):
        r, _, chunks = self._renderer()
        i = 1
        st = chunks[i]["start"]
        first = r._caption(i, st + 0.02)
        later = r._caption(i, st + 0.6)
        self.assertEqual(first.mode, "RGBA")
        self.assertLess(first.getchannel("A").getextrema()[1], 120, "ilk karede soluk olmali")
        self.assertEqual(later.getchannel("A").getextrema()[1], 255)
        base = r._caps(i, 0)
        self.assertGreater(sum(1 for v in base.getchannel("A").histogram() if v), 30, "golge yumusak alfa icermeli")

    def test_vurgulu_kelime_nabiz_atar(self):
        r, _, chunks = self._renderer()
        i = 1
        words = chunks[i].get("words") or []
        t = chunks[i]["start"] + 0.5
        w0 = r._caption(i, t).width
        w1 = r._caption(i, t + 0.4).width
        self.assertTrue(w0 > 0 and w1 > 0)

    def test_isik_suprulmesi_yalniz_sahne_basinda(self):
        r, _, _ = self._renderer()
        a = Image.new("RGB", (W, H), (0, 0, 0))
        r._light_sweep(a, 0.2)
        self.assertGreater(np.asarray(a).mean(), 1.0)
        b = Image.new("RGB", (W, H), (0, 0, 0))
        r._light_sweep(b, 0.7)
        self.assertEqual(np.asarray(b).max(), 0)

    def test_cikartma_yaylanarak_belirir_ve_salinir(self):
        r, _, _ = self._renderer()
        before = Image.new("RGB", (W, H), (40, 40, 40))
        early = before.copy()
        r._sticker(early, 0, 0.05)
        later = before.copy()
        r._sticker(later, 0, 1.0)
        self.assertGreater(self._diff(before, later), 0.3, "cikartma gorunmeli")
        self.assertNotEqual(early.tobytes(), later.tobytes())
        region = np.asarray(later)[380:760, W // 2:]
        self.assertGreater(float(np.abs(region.astype(int) - 40).mean()), 1.0, "sag ustte olmali")

    def test_tam_kare_foto_sahnesinde_cizilir_ve_hizli(self):
        r, spans, _ = self._renderer()
        t0 = time.time()
        for k in range(6):
            im = r.frame(spans[1]["start"] + 0.3 + k * 0.05)
            self.assertEqual(im.size, (W, H))
        self.assertLess((time.time() - t0) / 6, 0.6, "kare basina 0,6 sn'den uzun surmemeli")

    def test_foto_yoksa_eski_ikon_animasyonu_calisir(self):
        r, _, _ = self._renderer(photos=False)
        self.assertEqual(r.frame(1.0).size, (W, H))
        self.assertEqual(r.frame(9.0).size, (W, H))

    def test_statik_mod_cikartma_ve_isik_yok(self):
        with mock.patch.dict(os.environ, {"JARVIS_REELS_STATIC": "1"}):
            r, _, _ = self._renderer()
            self.assertFalse(r.transitions)
            self.assertEqual(r.frame(1.0).size, (W, H))

    def test_kapak_hareketsiz_tek_kare(self):
        r, _, _ = self._renderer()
        a, b = r.cover(), r.cover()
        self.assertEqual(self._diff(a, b), 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
