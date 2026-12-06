"""Gece bakiminda bulunan sorunlarin regresyon testleri (ag/cihaz yok)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="gece_"), "j.log"))

import konum  # noqa: E402


class Konum(unittest.TestCase):
    """Kayit: dongu dakikada bir konum istiyordu -> her dakika ipapi.co (59 kez HTTP 429) + PowerShell Windows konum sorgusu."""
    def setUp(self):
        konum._cache.update(ip=(0.0, None), win=(0.0, None))
        self.addCleanup(lambda: konum._cache.update(ip=(0.0, None), win=(0.0, None)))

    def test_basarili_konum_bir_sure_yeniden_sorulmaz(self):
        ip = mock.Mock(return_value=(41.0, 29.0, "İstanbul"))
        win = mock.Mock(return_value=None)
        with mock.patch.object(konum, "_ip_location", ip), mock.patch.object(konum, "_windows_location", win):
            for _ in range(60):                                          # bir saatlik dongu
                self.assertEqual(konum.get_location(), (41.0, 29.0, "İstanbul"))
        self.assertEqual((ip.call_count, win.call_count), (1, 1))

    def test_hata_ve_izin_yok_uzun_sure_denenmez(self):
        ip = mock.Mock(return_value=None)
        win = mock.Mock(return_value=None)
        with mock.patch.object(konum, "_ip_location", ip), mock.patch.object(konum, "_windows_location", win):
            for _ in range(29):
                self.assertIsNone(konum.get_location())
        self.assertEqual((ip.call_count, win.call_count), (1, 1))

    def test_sure_dolunca_yeniden_denenir(self):
        ip = mock.Mock(return_value=(1.0, 2.0, "x"))
        with mock.patch.object(konum, "_ip_location", ip), mock.patch.object(konum, "_windows_location", return_value=None), mock.patch.object(konum, "IP_OK_S", 0.05):
            konum.get_location()
            time.sleep(0.08)
            konum.get_location()
        self.assertEqual(ip.call_count, 2)

    def test_windows_konumu_once(self):
        with mock.patch.object(konum, "_ip_location", return_value=(1.0, 2.0, "Ankara")), mock.patch.object(konum, "_windows_location", return_value=(39.9, 32.8, 30.0)):
            self.assertEqual(konum.get_location(), (39.9, 32.8, "Ankara"))
            self.assertEqual(konum.LAST_ACCURACY, 30.0)


FIX = ROOT / "tests" / "ses_fixture"


class Etiket(unittest.TestCase):
    """Gercek paket: konu GTA 6 iken Gemini '#gtavii' (GTA 7) onerdi ve elenmedi."""
    def test_bitisik_baska_surum_elenir(self):
        import yt_yayin
        from studio import konu_uyum
        sub = konu_uyum.subject("GTA 6")
        for t in ("gtavii", "GTA5rp", "gta4", "gtav"):
            self.assertTrue(konu_uyum.glued_version(sub, t), t)
        for t in ("gta6", "GTA6Türkiye", "gtavi", "gaming", "oyun"):
            self.assertFalse(konu_uyum.glued_version(sub, t), t)
        self.assertEqual(yt_yayin._hashtags(sub, ["gtavii", "oyun", "GTA6Türkiye", "gta5rp"], "tr"), ["#Shorts", "#GTA6", "#oyun", "#GTA6Türkiye"])


def _room(delay_ms, gain=1.0, nl=0.0, user_at=None, seed=0):
    """Hoparlor -> oda -> mikrofon benzetimi (dogrusal olmayan laptop hoparloru dahil)."""
    import numpy as np
    import ses_testi
    far24 = ses_testi._wav(FIX / "jarvis_cevap_24k.wav")[:24000 * 6]
    x = ses_testi.to16(far24) / 32768
    if nl:
        x = np.tanh(x * (1 + nl)) / np.tanh(1 + nl)
    rng = np.random.default_rng(seed)
    d, n = int(16 * delay_ms), int(16 * delay_ms) + 1900
    h = np.zeros(n)
    h[d] = 1.0
    h[d:] += rng.normal(0, 0.1, n - d) * np.exp(-np.arange(n - d) / 560)
    mic = np.convolve(x * 32768, h)[: len(x)] * gain + rng.normal(0, 40, len(x))
    if user_at is not None:
        u = ses_testi._wav(FIX / "kullanici_16k.wav").astype(float)
        s = int(user_at * 16000)
        mic[s:s + len(u)] += u[: len(mic) - s]
    return far24, np.clip(mic, -32000, 32000).astype(np.int16)


@unittest.skipUnless((FIX / "kullanici_16k.wav").exists(), "ses kayitlari yok")
class SesTesti(unittest.TestCase):
    """SES_TESTI.bat'in olcum cekirdegi (cihaz yerine oda benzetimi)."""
    def test_gercek_gecikmeyi_bulur(self):
        import ses_testi
        for ms in (120, 260, 420):
            far24, mic = _room(ms)
            d, conf = ses_testi.echo_delay(ses_testi.to16(far24), mic)
            self.assertLessEqual(abs(d - ms), 4, (ms, d, conf))

    def test_temiz_odada_acilir_bozuk_hoparlorde_kapali_kalir(self):
        import ses_testi
        far24, mic = _room(260)
        r1 = ses_testi.analyze(far24, mic, 260)
        far24, mic2 = _room(260, user_at=3.0)
        onset = ses_testi.speech_onset(mic2, 2.8, 1000)
        r2 = ses_testi.analyze(far24, mic2, 260, onset)
        ok, why = ses_testi.decide(r1, r2)
        self.assertTrue(ok, (r1, r2, why))
        self.assertLess(r2["kesme_gecikmesi_ms"], 1000)   # akilli kural (2026-11-27) en az 5 kanit/200 ms ister: ~+150 ms
        far24, mic = _room(260, gain=1.5, nl=3.0)                       # cok yuksek ve bozuk laptop hoparloru
        bad = ses_testi.analyze(far24, mic, 260)
        self.assertFalse(ses_testi.decide(bad, r2)[0], bad)

    def test_ayar_yalniz_uygunsa_ve_yedekle_degisir(self):
        import json
        import ses_testi
        d = Path(tempfile.mkdtemp(prefix="sestesti_"))
        f = d / "ayarlar.json"
        f.write_text(json.dumps({"voice": "Charon", "local_barge": False}), encoding="utf-8")
        self.assertEqual(ses_testi.apply(False, 300, f), "Ayar değişmedi.")
        self.assertIn("araya girme açık", ses_testi.apply(True, 300, f))
        got = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual((got["local_barge"], got["aec_delay_ms"], got["aec_delay_fixed"], got["voice"]), (True, 300, True, "Charon"))
        self.assertTrue((d / "ayarlar.onceki-ses-testi.json").is_file())
        self.assertFalse(f.read_bytes().startswith(bytes([0xEF, 0xBB, 0xBF])))


if __name__ == "__main__":
    unittest.main()
