"""Reels animasyonu (reels_anim.py + reels.Renderer): emoji secimi, hareketin gercekten degismesi, yedek yollar.
Ag, anahtar ve gercek %APPDATA% kullanmaz; yalniz Pillow ile bellekte kare uretir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
os.environ["JARVIS_REELS_FANCY"] = "1"      # bu dosya suslu (emojili) video modunu sinar; varsayilan sade mod tests/test_reels_sade.py
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_reels_anim_test_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))

import reels  # noqa: E402
import reels_anim  # noqa: E402

SCENES = [
    {"text": "Paran neden hep biter, hiç düşündün mü?", "screen": "PARAN NEREYE GİDİYOR", "emoji": "💸"},
    {"text": "Çünkü her ay küçük harcamalar sessizce büyüyor.", "screen": "KÜÇÜK HARCAMALAR", "emoji": ""},
    {"text": "Zaman da böyle, boşa harcarsan geri gelmez.", "screen": "ZAMAN", "emoji": "bozuk metin"},
    {"text": "Bir plan yap ve hemen başla.", "screen": "PLAN YAP", "emoji": "🚀"},
]
DURS = [3.0, 3.2, 3.4, 3.0]


def make_renderer(tone="motivasyon"):
    scenes = [dict(s) for s in SCENES]
    reels.assign_emojis(scenes, tone)
    chunks, spans = reels.build_timeline(scenes, DURS)
    return reels.Renderer("Paran Neden Hep Biter", chunks, spans, sum(DURS), tone), scenes, spans


class EmojiSecimi(unittest.TestCase):
    def test_gecerli_emoji_korunur(self):
        self.assertEqual(reels_anim.pick_emoji("🚀", "x", "", "ciddi"), "🚀")

    def test_zwj_ve_ten_rengi_tek_temel_karaktere_iner(self):
        self.assertEqual(reels_anim.clean_emoji("👨‍💻"), "👨")
        self.assertEqual(reels_anim.clean_emoji("👍🏽"), "👍")
        self.assertEqual(reels_anim.clean_emoji("❤️"), "❤")

    def test_yazi_emoji_sayilmaz(self):
        for bad in ("", "abc", "bozuk metin", "—", "…", "1", None):
            self.assertEqual(reels_anim.clean_emoji(bad), "", bad)

    def test_bos_emoji_metinden_turetilir(self):
        self.assertEqual(reels_anim.pick_emoji("", "Her ay maaşın bitiyor", "", "ciddi"), "💰")
        self.assertEqual(reels_anim.pick_emoji("", "Zamanını boşa geçirme", "", "ciddi"), "⏰")

    def test_kisa_kelime_baska_kelimenin_icine_takilmaz(self):
        # "ses" -> "sessizce" eskiden muzik notasi veriyordu
        self.assertNotEqual(reels_anim.pick_emoji("", "sessizce büyüyor", "", "ciddi"), "🎵")
        self.assertEqual(reels_anim.pick_emoji("", "sesi aç", "", "ciddi"), "🎵")

    def test_hicbir_sey_yoksa_tona_gore_varsayilan(self):
        self.assertEqual(reels_anim.pick_emoji("", "lorem ipsum dolor", "", "hikaye"), "📖")
        self.assertEqual(reels_anim.pick_emoji("", "lorem ipsum dolor", "", "yok"), "✨")

    def test_normalize_script_emojiyi_tasir_ve_assign_doldurur(self):
        obj = {"baslik": "T", "sahneler": [{"metin": "Para biter", "ekran": "PARA", "emoji": "💸"},
                                           {"metin": "Sonra ne olur", "ekran": "SONRA"}]}
        sc = reels.normalize_script(obj, "", "konu")
        self.assertEqual(sc["scenes"][0]["emoji"], "💸")
        reels.assign_emojis(sc["scenes"], "bilgi")
        self.assertTrue(all(s["emoji"] for s in sc["scenes"]))

    def test_komut_isteminde_emoji_alani_var(self):
        self.assertIn('"emoji"', reels.script_prompt("konu", "makara", 30))


class Animasyon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.scenes, cls.spans = make_renderer()

    def test_hareket_katmani_acik(self):
        self.assertIsNotNone(self.r.motion)

    def test_kare_boyutu_ve_modu(self):
        im = self.r.frame(1.0)
        self.assertEqual(im.size, (reels.W, reels.H))
        self.assertEqual(im.mode, "RGB")

    def test_her_sahnede_kare_uretilir(self):
        for sp in self.spans:
            for dt_ in (0.0, 0.1, 0.5, 1.5, sp["end"] - sp["start"] - 0.01):
                self.assertEqual(self.r.frame(sp["start"] + max(0.0, dt_)).size, (reels.W, reels.H))
        self.assertEqual(self.r.frame(sum(DURS) + 0.3).size, (reels.W, reels.H))

    def test_ardisik_kareler_birbirinden_farkli(self):
        """Eskiden bos arka plan neredeyse sabitti; simdi hero/parcacik/efekt hareket eder."""
        from PIL import ImageChops
        a, b = self.r.frame(5.00), self.r.frame(5.40)
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
        # hero bolgesi (yazilarin disinda) degismeli
        box = (200, 560, 880, 1040)
        self.assertIsNotNone(ImageChops.difference(a.crop(box), b.crop(box)).getbbox())

    def test_hareketsiz_surum_hero_bolgesini_bos_birakir(self):
        with mock.patch.dict(os.environ, {"JARVIS_REELS_STATIC": "1"}):
            static, _, _ = make_renderer()
        self.assertIsNone(static.motion)
        from PIL import ImageChops
        box = (300, 650, 780, 950)
        animated = self.r.frame(5.0).crop(box)
        plain = static.frame(5.0).crop(box)
        self.assertIsNotNone(ImageChops.difference(animated, plain).getbbox())

    def test_sahne_gecisi_iki_sahneyi_karistirir(self):
        from PIL import ImageChops
        for k in (1, 2, 3):   # push / zoom / wipe gecisleri
            t0 = self.spans[k]["start"]
            mid = self.r.frame(t0)
            self.assertIsNotNone(ImageChops.difference(mid, self.r.frame(t0 - 0.35)).getbbox())
            self.assertIsNotNone(ImageChops.difference(mid, self.r.frame(t0 + 0.35)).getbbox())

    def test_kapak_ikonlu(self):
        cov = self.r.cover()
        self.assertEqual(cov.size, (reels.W, reels.H))

    def test_animasyon_modulu_bozulursa_video_yazili_kalir(self):
        class Boom:
            def __init__(self, *a, **k):
                raise RuntimeError("bozuk")
        with mock.patch.object(reels_anim, "Motion", Boom):
            r, _, _ = make_renderer()
        self.assertIsNone(r.motion)
        self.assertEqual(r.frame(2.0).size, (reels.W, reels.H))
        self.assertEqual(r.cover().size, (reels.W, reels.H))

    def test_emoji_yazi_tipi_yoksa_kure_yedegi(self):
        with mock.patch.object(reels_anim, "emoji_sprite", return_value=None):
            r, _, _ = make_renderer()
            im = r.frame(1.0)
            self.assertEqual(im.size, (reels.W, reels.H))
            self.assertIsNotNone(r.motion.hero_sprite(0))

    def test_hero_giris_animasyonlari_sinirli(self):
        for k in (0.0, 0.1, 0.3, 0.55, 5.0):
            self.assertTrue(0.0 <= reels_anim.ease_out_cubic(k) <= 1.0)
            self.assertTrue(0.0 <= reels_anim.ease_out_bounce(k) <= 1.0 + 1e-9)
        self.assertAlmostEqual(reels_anim.ease_out_back(1.0), 1.0, places=6)

    def test_takvim_sahne_bulma(self):
        m = self.r.motion
        self.assertEqual(m.scene_at(0.0), 0)
        self.assertEqual(m.scene_at(self.spans[2]["start"] + 0.1), 2)
        self.assertEqual(m.scene_at(999.0), len(self.spans) - 1)


if __name__ == "__main__":
    unittest.main()
