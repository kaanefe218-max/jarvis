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


import numpy as np


def _cirpma(rng, siddet=8000):
    """Sentetik el cirpmasi: keskin baslayan, ~8 ms sonen genis bantli gurultu."""
    n = 960
    return (rng.normal(0, siddet, n) * np.exp(-np.arange(n) / 130.0)).astype(np.float32)


def _tus(rng, siddet=8000):
    """Sentetik laptop tusu: kasadan gelen alcak frekansli 'tok' ses (dar bant, yavas sonme)."""
    n = 960
    t = np.arange(n) / 16000.0
    return (siddet * np.sin(2 * np.pi * 280 * t) * np.exp(-np.arange(n) / 500.0) + rng.normal(0, 80, n)).astype(np.float32)


def _akis(olaylar, rng, sure=4.0):
    """olaylar: [(baslangic_sn, ornekler)] -> 20 ms'lik (rms, t, kare) dizisi."""
    x = rng.normal(0, 100, int(sure * 16000)).astype(np.float32)
    for b, w in olaylar:
        i = int(b * 16000)
        x[i:i + len(w)] += w
    x = np.clip(x, -32767, 32767).astype(np.int16)
    for k in range(0, len(x) - 319, 320):
        f = x[k:k + 320]
        yield float(np.sqrt(np.mean(f.astype(np.float32) ** 2))), k / 16000.0, f


def _ogret(rng):
    """Kalibrasyon araci gibi: vuruslar gercek akistan (oda gurultusuyle) gecirilip ozellikleri toplanir."""
    def topla(uret, siddetler):
        out = []
        d = u.ClapDetector(None, on_vurus=lambda oz, k: out.append(oz))
        for k in range(100):
            d.feed(100.0, -2.0 + k * 0.02)
        olaylar = [(0.5 + i * 1.3, uret(rng, s)) for i, s in enumerate(siddetler)]
        for r, t, f in _akis(olaylar, rng, sure=0.5 + 1.3 * len(siddetler) + 1):
            d.feed(r, t, f)
        return out
    cir = topla(_cirpma, (4000, 6000, 8000, 10000, 12000, 7000, 9000, 5000))
    tus = topla(_tus, (3000, 5000, 8000, 11000))
    return cir, tus


class BicimeGoreCirpma(unittest.TestCase):
    def test_ozellik_cirpma_ile_tusu_ayirir(self):
        rng = np.random.default_rng(3)
        c = u.ozellik(_cirpma(rng).astype(np.int16))
        t = u.ozellik(_tus(rng).astype(np.int16))
        self.assertGreater(c["yuksek"], t["yuksek"] + 0.3)
        self.assertGreater(c["duzluk"], t["duzluk"])

    def test_kalibrasyon_ayirt_edemezse_kaydetmez(self):
        rng = np.random.default_rng(4)
        cir, _ = _ogret(rng)
        kal, bilgi = u.Kalibrasyon.ogren(cir, cir[:3])
        self.assertIsNone(kal)
        self.assertIn("ayirt edilemedi", bilgi)
        self.assertIsNone(u.Kalibrasyon.ogren(cir[:3], [])[0])

    def test_kalibre_dedektor_tus_cift_vurusunda_acmaz_cirpmada_acar(self):
        rng = np.random.default_rng(5)
        cir, tus = _ogret(rng)
        kal, _ = u.Kalibrasyon.ogren(cir, tus)
        self.assertIsNotNone(kal)
        def say(olaylar):
            d = u.ClapDetector(kal)
            for k in range(100):
                d.feed(100.0, -2.0 + k * 0.02)
            return sum(d.feed(r, t, f) for r, t, f in _akis(olaylar, rng))
        self.assertEqual(say([(1.0, _cirpma(rng, 8000)), (1.5, _cirpma(rng, 8000))]), 1)
        self.assertEqual(say([(1.0, _tus(rng, 8000)), (1.5, _tus(rng, 8000))]), 0)
        self.assertEqual(say([(1.0, _cirpma(rng, 8000)), (1.3, _tus(rng, 8000)), (1.6, _cirpma(rng, 8000))]), 0)

    def test_kalibrasyon_dosyasi_yaz_oku(self):
        import tempfile
        from pathlib import Path
        rng = np.random.default_rng(6)
        cir, tus = _ogret(rng)
        kal, bilgi = u.Kalibrasyon.ogren(cir, tus)
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "k.json"
            kal.kaydet(yol, bilgi)
            k2 = u.Kalibrasyon.yukle(yol)
            self.assertEqual(k2.sinir, kal.sinir)
            yol.write_text("bozuk", encoding="utf-8")
            self.assertIsNone(u.Kalibrasyon.yukle(yol))


class HeyJarvisKelime(unittest.TestCase):
    def test_gurultu_ve_tiklar_acmaz(self):
        import uyandirma_kelime as uk
        if not uk.hazir():
            self.skipTest("hey_jarvis modelleri yok")
        rng = np.random.default_rng(7)
        x = rng.normal(0, 60, 16000 * 10)
        for b in rng.uniform(0, 10, 60):
            i = int(b * 16000)
            x[i:i + 200] += rng.normal(0, 6000, 200) * np.exp(-np.arange(200) / 30)
        x = np.clip(x, -32767, 32767).astype(np.int16)
        det = uk.HeyJarvis()
        self.assertFalse(any(det.feed(x[i:i + 320]) for i in range(0, len(x), 320)))


class KisiselJarvisSablonu(unittest.TestCase):
    def _blok(self, rng, merkez, gurultu=0.15):
        import uyandirma_kelime as uk
        return merkez + rng.normal(0, gurultu, (uk.K, 96))

    def test_benzer_soyleyisler_ogrenilir_farkli_ses_acmaz(self):
        import uyandirma_kelime as uk
        rng = np.random.default_rng(8)
        m = rng.normal(0, 1, (uk.K, 96))
        poz = [self._blok(rng, m) for _ in range(8)]
        neg = [rng.normal(0, 1, (uk.K, 96)) for _ in range(200)]
        sab, bilgi = uk.Sablon.ogren(poz, neg)
        self.assertIsNotNone(sab, bilgi)
        self.assertGreaterEqual(sab.puan(self._blok(rng, m)), sab.esik)
        self.assertFalse(any(sab.puan(b) >= sab.esik for b in neg))

    def test_ayrilmazsa_kaydetmez(self):
        import uyandirma_kelime as uk
        rng = np.random.default_rng(9)
        m = rng.normal(0, 1, (uk.K, 96))
        poz = [self._blok(rng, m) for _ in range(8)]
        self.assertIsNone(uk.Sablon.ogren(poz, [self._blok(rng, m, 0.05)])[0])
        self.assertIsNone(uk.Sablon.ogren(poz[:3] + [None] * 5, [])[0])

    def test_kaydet_yukle(self):
        import tempfile
        from pathlib import Path
        import uyandirma_kelime as uk
        rng = np.random.default_rng(10)
        m = rng.normal(0, 1, (uk.K, 96))
        sab, bilgi = uk.Sablon.ogren([self._blok(rng, m) for _ in range(6)], [rng.normal(0, 1, (uk.K, 96)) for _ in range(20)])
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "s.json"
            sab.kaydet(yol, bilgi)
            s2 = uk.Sablon.yukle(yol)
            self.assertAlmostEqual(s2.esik, sab.esik, places=5)
            b = self._blok(rng, m)
            self.assertAlmostEqual(s2.puan(b), sab.puan(b), places=3)
            yol.write_text("{}", encoding="utf-8")
            self.assertIsNone(uk.Sablon.yukle(yol))

    def test_blok_sozun_sonuna_hizalanir(self):
        import uyandirma_kelime as uk
        kayit = [(np.full(96, float(i)), 100.0) for i in range(30)]
        for i in range(10, 16):
            kayit[i] = (kayit[i][0], 3000.0)
        b = uk.blok_cikar(kayit)
        self.assertEqual(b[-1][0], 15 + uk.SON_PAY)
        self.assertIsNone(uk.blok_cikar([(np.zeros(96), 100.0)] * 30))


class KisiselHeyEsigi(unittest.TestCase):
    def test_gercek_puanlarla_esik_ogrenilir(self):
        import uyandirma_kelime as uk
        esik, bilgi = uk.hey_esik_ogren([0.57, 0.35, 0.68, 0.61, 0.52], 0.12)
        self.assertIsNotNone(esik, bilgi)
        self.assertLess(esik, 0.52)                       # zayif deneme (0,35) atlanir, digerleri tutar
        self.assertGreater(esik, 0.22)

    def test_konusmadan_ayrilmazsa_kaydetmez(self):
        import uyandirma_kelime as uk
        self.assertIsNone(uk.hey_esik_ogren([0.4, 0.42, 0.38, 0.45], 0.40)[0])
        self.assertIsNone(uk.hey_esik_ogren([0.9, 0.9], 0.0)[0])

    def test_hey_kaydet_yukle_ve_dedektor_esigi(self):
        import tempfile
        from pathlib import Path
        import uyandirma_kelime as uk
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "h.json"
            uk.hey_kaydet(0.42, "deneme", yol)
            self.assertEqual(uk.hey_yukle(yol), (0.42, 1))
            yol.write_text('{"esik": 5}', encoding="utf-8")
            self.assertIsNone(uk.hey_yukle(yol))


class AykiriCirpmaDayanikliligi(unittest.TestCase):
    def test_cirpma_adimindaki_aykiri_vurus_klavyeyi_iceri_almaz(self):
        """Gercek olcumdeki durum: 36 tutarli cirpma + 2 aykiri (yanki/tik); klavyenin biri aykiriya yakin."""
        rng = np.random.default_rng(11)
        def oz(alcak, orta, merkez):
            return {"alcak": alcak, "orta": orta, "yuksek": 1 - alcak - orta, "merkez": merkez, "duzluk": 0.15,
                    "keskinlik": 2.2, "sonme_ms": 5.0}
        cir = [oz(rng.uniform(0, 0.18), rng.uniform(0.64, 0.96), rng.uniform(860, 2650)) for _ in range(36)]
        cir += [oz(0.47, 0.49, 900.0), oz(0.45, 0.50, 880.0)]
        tus = [oz(rng.uniform(0.82, 1.0), rng.uniform(0, 0.17), rng.uniform(138, 520)) for _ in range(48)] + [oz(0.48, 0.52, 744.0)]
        kal, bilgi = u.Kalibrasyon.ogren(cir, tus)
        self.assertIsNotNone(kal, bilgi)
        self.assertFalse(any(kal.uyar(t) for t in tus))
        self.assertGreaterEqual(sum(kal.uyar(c) for c in cir), 34)


if __name__ == "__main__":
    unittest.main()
