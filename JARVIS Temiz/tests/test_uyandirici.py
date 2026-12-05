"""Uyandirici: cift cirpma mantigi sentetik ses duzeyi dizileriyle (mikrofon/gercek JARVIS acilmaz)."""
import os
import unittest

import uyandirici as u


def calis(olaylar, sure=6.0, taban=120.0):
    """olaylar: [(baslangic_sn, sure_sn, rms)]. Sonuc: cift cirpma yakalandigi an listesi."""
    d, out, t = u.ClapDetector(), [], 0.0
    while t < sure:
        rms = taban
        for b, s, r in olaylar:
            if b <= t < b + s:
                rms = r
        if d.feed(rms, t):
            out.append(round(t, 2))
        t += 0.02
    return out


class CiftCirpma(unittest.TestCase):
    def test_cift_cirpma_yakalanir(self):
        self.assertEqual(len(calis([(1.0, 0.06, 9000), (1.5, 0.06, 9000)])), 1)

    def test_tek_cirpma_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 9000)]), [])

    def test_uc_vurus_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 9000), (1.4, 0.06, 9000), (1.8, 0.06, 9000)]), [])

    def test_cok_uzak_aralik_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 9000), (2.6, 0.06, 9000)]), [])

    def test_cok_yakin_vurus_acmaz(self):
        self.assertEqual(calis([(1.0, 0.04, 9000), (1.1, 0.04, 9000)]), [])

    def test_uzun_yuksek_ses_konusma_sayilmaz(self):
        self.assertEqual(calis([(1.0, 0.4, 9000), (1.6, 0.4, 9000)]), [])

    def test_dusuk_ses_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 3000), (1.5, 0.06, 3000)]), [])

    def test_gurultulu_odada_esik_yukselir(self):
        self.assertEqual(calis([(1.0, 0.06, 6000), (1.5, 0.06, 6000)], taban=2400), [])

    def test_yanlis_alarm_sonrasi_tekrar_calisir(self):
        self.assertEqual(len(calis([(1.0, 0.06, 9000), (1.4, 0.06, 9000), (1.8, 0.06, 9000), (4.0, 0.06, 9000), (4.5, 0.06, 9000)], sure=8.0)), 1)


class Kurulum(unittest.TestCase):
    def test_betik_ve_modul_mevcut(self):
        kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.isfile(os.path.join(kok, "kur_uyandirici.ps1")))
        src = open(os.path.join(kok, "uyandirici.py"), encoding="utf-8").read()
        for yasak in ("genai", "requests", "urllib", "socket", "wave.open", "write_bytes", ".wav"):
            self.assertNotIn(yasak, src, "uyandirici ses/ag kullanmamali: " + yasak)


if __name__ == "__main__":
    unittest.main()
