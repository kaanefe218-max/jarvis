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

    def test_cok_farkli_siddette_iki_vurus_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 9000), (1.5, 0.06, 1800)]), [])

    def test_dusuk_ses_acmaz(self):
        self.assertEqual(calis([(1.0, 0.06, 600), (1.5, 0.06, 600)]), [])

    def test_gurultulu_odada_esik_yukselir(self):
        self.assertEqual(calis([(1.0, 0.06, 6000), (1.5, 0.06, 6000)], taban=2400), [])

    def test_yanlis_alarm_sonrasi_tekrar_calisir(self):
        self.assertEqual(len(calis([(1.0, 0.06, 9000), (1.4, 0.06, 9000), (1.8, 0.06, 9000), (4.0, 0.06, 9000), (4.5, 0.06, 9000)], sure=8.0)), 1)


# GERCEK mikrofon olcumu (2026-12-05, yalniz 20 ms'lik ses DUZEYI degerleri, ses degil): kullanicinin iki yumusak cirpmasi, ~0,25 sn arayla
GERCEK = [[0.004, 377], [0.024, 414], [0.044, 372], [0.064, 370], [0.084, 338], [0.104, 534], [0.124, 866], [0.145, 534], [0.164, 660], [0.184, 620], [0.204, 505], [0.225, 318], [0.244, 344], [0.264, 449], [0.284, 587], [0.304, 624], [0.324, 679], [0.344, 849], [0.364, 428], [0.384, 290], [0.404, 219], [0.424, 246], [0.444, 212], [0.464, 189], [0.484, 191], [0.504, 186], [0.524, 215], [0.544, 320], [0.564, 300], [0.584, 265], [0.604, 232], [0.624, 157], [0.644, 126], [0.664, 114], [0.684, 135], [0.704, 268], [0.724, 384], [0.744, 949], [0.764, 1470], [0.784, 1314], [0.804, 694], [0.824, 872], [0.844, 1333], [0.864, 1802], [0.884, 1400], [0.904, 1056], [0.924, 575], [0.944, 448], [0.964, 292], [0.984, 520], [1.004, 1131], [1.024, 1375], [1.044, 1452], [1.064, 857], [1.084, 379], [1.105, 331], [1.124, 595], [1.144, 742], [1.164, 515], [1.184, 287], [1.204, 70], [1.225, 101], [1.244, 78], [1.264, 77], [1.284, 81], [1.304, 73], [1.324, 87], [1.344, 74], [1.364, 76], [1.384, 80], [1.404, 65], [1.424, 88], [1.444, 76], [1.464, 64], [1.484, 107], [1.504, 111], [1.524, 97], [1.544, 115], [1.564, 118], [1.584, 138], [1.605, 156], [1.624, 166], [1.644, 104], [1.664, 93], [1.684, 87], [1.704, 85], [1.724, 90], [1.744, 195], [1.764, 176], [1.784, 125], [1.804, 188], [1.824, 140], [1.844, 256], [1.864, 110], [1.884, 115], [1.904, 231], [1.924, 119], [1.944, 81], [1.964, 83], [1.984, 111], [2.004, 120], [2.024, 121], [2.044, 111], [2.064, 132], [2.084, 106], [2.104, 102], [2.124, 103], [2.144, 92], [2.164, 506], [2.184, 349], [2.204, 310], [2.224, 164], [2.244, 162], [2.264, 277], [2.284, 422], [2.304, 194], [2.324, 444], [2.344, 372], [2.364, 289], [2.384, 233], [2.404, 141], [2.424, 119], [2.444, 108], [2.464, 92], [2.484, 85], [2.504, 108], [2.524, 119], [2.544, 132], [2.564, 113], [2.584, 105], [2.604, 69], [2.624, 60], [2.644, 68], [2.664, 60], [2.684, 91], [2.704, 93], [2.724, 101], [2.744, 83], [2.764, 109], [2.784, 92]]


class GercekKayit(unittest.TestCase):
    def test_gercek_cift_cirpma_yakalanir(self):
        d = u.ClapDetector()
        for k in range(100):                                             # oda gurultusu ogrenilsin (gercekte surekli calisir)
            d.feed(186.0, -2.0 + k * 0.02)
        self.assertEqual(len([t for t, r in GERCEK if d.feed(r, t)]), 1)

    def test_gercek_tek_cirpma_acmaz(self):
        d = u.ClapDetector()
        for k in range(100):
            d.feed(186.0, -2.0 + k * 0.02)
        tek = [(t, r) for t, r in GERCEK if not (t > 1.0)]          # yalniz ilk cirpmaya kadar
        self.assertEqual([t for t, r in tek if d.feed(r, t)], [])

    def test_konusma_benzeri_uzun_patlamalar_acmaz(self):
        self.assertEqual(calis([(1.0, 0.35, 2500), (1.7, 0.35, 2500)]), [])


class Kurulum(unittest.TestCase):
    def test_betik_ve_modul_mevcut(self):
        kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.isfile(os.path.join(kok, "kur_uyandirici.ps1")))
        src = open(os.path.join(kok, "uyandirici.py"), encoding="utf-8").read()
        for yasak in ("genai", "requests", "urllib", "socket", "wave.open", "write_bytes", ".wav"):
            self.assertNotIn(yasak, src, "uyandirici ses/ag kullanmamali: " + yasak)


if __name__ == "__main__":
    unittest.main()
