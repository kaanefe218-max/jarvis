"""Kulak bekcisi: oturum kullaniciyi hic duymuyorsa yenilenir; normal durumda asla."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import kulak  # noqa: E402


class Kulak(unittest.TestCase):
    def setUp(self):
        self.k, self.t, self.s = kulak.Kulak(), 100.0, object()

    def go(self, sec, level, busy=False, muted=False):
        out = []
        for _ in range(int(sec * 10)):
            self.t += 0.1
            out.append(self.k.step(self.t, level, busy, muted, self.s))
        return any(out)

    def test_konustu_duyulmadi_yeniler(self):
        self.go(2, 100)
        self.assertFalse(self.go(2, 2000))
        self.assertFalse(self.k.slow(self.t))
        self.assertFalse(self.go(20, 100))         # yavas sunucuda yazi 18 sn sonra gelebilir: oturuma dokunma
        self.assertTrue(self.k.slow(self.t))       # ama bir kez 'yavas' de
        self.assertFalse(self.k.slow(self.t))
        self.assertTrue(self.go(7, 100))

    def test_duyulduysa_yenilemez(self):
        self.go(2, 2000)
        self.k.heard()
        self.assertFalse(self.go(20, 100))
        self.go(2, 2000)
        self.assertFalse(self.go(20, 100))

    def test_sessizlik_kisa_tik_jarvis_konusurken_ve_mikrofon_kapali_yenilemez(self):
        self.assertFalse(self.go(30, 200))
        self.go(0.4, 5000)
        self.assertFalse(self.go(15, 100))
        self.go(5, 5000, busy=True)
        self.assertFalse(self.go(15, 100))
        self.go(5, 5000, muted=True)
        self.assertFalse(self.go(15, 100))

    def test_uzun_konusma_surerken_kesmez(self):
        self.assertFalse(self.go(30, 2000))

    def test_sonsuz_yenileme_yok(self):
        n = 0
        for _ in range(8):
            self.s = object()
            self.go(2, 2000)
            n += self.go(28, 100)
            self.go(60, 100)
        self.assertEqual(n, kulak.MAX_RENEW)
        self.k.heard()                               # duyunca sayac sifirlanir
        self.s = object()
        self.go(2, 2000)
        self.assertTrue(self.go(28, 100))

    def test_oturum_yokken_yenilemez(self):
        self.s = None
        self.go(2, 2000)
        self.assertFalse(self.go(10, 100))


class Baglanti(unittest.TestCase):
    def test_core_emit_kullanici_sozunu_kulaga_bildirir(self):
        import queue
        import jarvis
        c = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))
        c.kulak.s, c.kulak.renewed = object(), 2
        c.emit("text", ("jarvis", "a"))
        self.assertEqual(c.kulak.renewed, 2)
        c.emit("text", ("user", "a"))
        self.assertEqual(c.kulak.renewed, 0)


if __name__ == "__main__":
    unittest.main()
