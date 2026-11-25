"""Reels seslendirme + altyazi kalitesi (reels_ses.py, reels.narrate/build_timeline/Renderer karaoke). Ag/Gemini/whisper YOK."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_reels_ses_test_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))

import numpy as np  # noqa: E402

import reels  # noqa: E402
import reels_ses  # noqa: E402

SR = reels_ses.SR


def tone_pcm(seconds: float, amp: float = 0.2, lead: float = 0.5, tail: float = 0.7) -> bytes:
    """Bas ve sonunda sessizligi olan sentetik 'konusma' (modulasyonlu sinus), int16 PCM."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    a = amp * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    full = np.concatenate([np.zeros(int(lead * SR)), a, np.zeros(int(tail * SR))])
    return (full * 32767).astype(np.int16).tobytes()


class SesIsleme(unittest.TestCase):
    def test_bas_son_sessizlik_kirpilir(self):
        out = reels_ses.process_clip(tone_pcm(2.0))
        self.assertAlmostEqual(out.size / SR, 2.0 + reels_ses.LEAD_S + reels_ses.TAIL_S, delta=0.12)

    def test_seviye_dengelenir_ve_tepe_sinirlanir(self):
        quiet = reels_ses.process_clip(tone_pcm(1.5, amp=0.03))
        loud = reels_ses.process_clip(tone_pcm(1.5, amp=0.9))
        for out in (quiet, loud):
            self.assertLessEqual(float(np.abs(out).max()), 0.951)
        rq = float(np.sqrt(np.mean(quiet[np.abs(quiet) > 0.01] ** 2)))
        rl = float(np.sqrt(np.mean(loud[np.abs(loud) > 0.01] ** 2)))
        self.assertLess(abs(rq - rl) / max(rq, rl), 0.45)           # iki klip benzer seviyeye gelir

    def test_bos_ve_cok_kisa_girdi_cokmez(self):
        self.assertEqual(reels_ses.process_clip(b"").size, 0)
        self.assertEqual(reels_ses.process_clip(b"\x01").size, 0)
        self.assertGreaterEqual(reels_ses.process_clip(np.zeros(100, dtype=np.int16).tobytes()).size, 0)

    def test_wav_gecerli(self):
        import io
        import wave
        raw = reels_ses.to_wav_bytes(np.zeros(SR // 2, dtype=np.float32))
        with wave.open(io.BytesIO(raw)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, SR))
            self.assertEqual(w.getnframes(), SR // 2)


class Hizalama(unittest.TestCase):
    def test_tahmin_toplami_sureyi_doldurur_ve_artar(self):
        ts = reels_ses.estimate_times("Merhaba dünya nasılsın, iyi misin?".split(), 4.0)
        self.assertEqual(len(ts), 5)
        self.assertAlmostEqual(ts[-1][1], 4.0, places=5)
        self.assertTrue(all(b[0] >= a[1] - 1e-9 for a, b in zip(ts, ts[1:])))

    def test_dogru_taninan_kelimeler_aynen_eslenir(self):
        script = "Her gün kahve içerim".split()
        rec = [("Her", 0.0, 0.4), ("gün", 0.4, 0.7), ("kahve", 0.9, 1.3), ("içerim", 1.3, 1.9)]
        ts = reels_ses.map_to_script(script, rec, 2.0)
        self.assertEqual(ts, [(0.0, 0.4), (0.4, 0.7), (0.9, 1.3), (1.3, 1.9)])

    def test_yanlis_taninan_kelime_yine_zamanlanir(self):
        script = "Bunu biliyor muydun? Evet.".split()
        rec = [("Bunu", 0.0, 0.3), ("biliyonuydu", 0.3, 1.1), ("Evet", 1.4, 1.8)]
        ts = reels_ses.map_to_script(script, rec, 2.0)
        self.assertEqual(len(ts), 4)
        self.assertGreaterEqual(ts[1][0], 0.29)
        self.assertLessEqual(ts[2][1], 1.45)                         # 'muydun?' zamanin sinirinda
        self.assertTrue(all(b[0] >= a[0] for a, b in zip(ts, ts[1:])))   # tek yonlu artan

    def test_hic_taninmadiysa_tahmine_doner_ve_tr_normalizasyon(self):
        script = "Çok İyi".split()
        self.assertEqual(len(reels_ses.map_to_script(script, [], 1.0)), 2)
        self.assertEqual(reels_ses.norm_word("İYİ!"), reels_ses.norm_word("iyi"))
        self.assertEqual(reels_ses.norm_word("Çığ,"), "cig")

    def test_whisper_yoksa_hizalama_tahmin_kullanir(self):
        with mock.patch.object(reels_ses, "_asr_model", return_value=None):
            ts = reels_ses.align_scene(np.zeros(SR * 2, dtype=np.float32) + 0.1, "bir iki üç")
        self.assertEqual(len(ts), 3)


class OkunanTalimat(unittest.TestCase):
    """2026-11-24: Gemini TTS stil talimatini sesli okudu ('Biliyor muydun tadinda hizli tempoda' + asil metin)."""
    REC = [("Biliyor", 0.0, 0.3), ("muydun", 0.3, 0.6), ("tadında", 0.66, 1.1), ("hızlı", 1.22, 1.6), ("tempoda", 1.76, 2.1),
           ("tarihin", 2.22, 2.6), ("en", 3.3, 3.5), ("acımasız", 3.56, 4.0), ("rekabeti", 4.04, 4.5)]
    SCRIPT = "Tarihin en acımasız rekabeti".split()

    def test_okunan_talimat_kesilir(self):
        cut = reels_ses.lead_in_cut(self.SCRIPT, self.REC)
        self.assertIsNotNone(cut)
        self.assertAlmostEqual(cut, 2.16, delta=0.05)

    def test_normal_baslangic_kesilmez(self):
        rec = [("Tarihin", 0.0, 0.4), ("en", 0.4, 0.6), ("acımasız", 0.6, 1.0), ("rekabeti", 1.0, 1.5)]
        self.assertIsNone(reels_ses.lead_in_cut(self.SCRIPT, rec))
        self.assertIsNone(reels_ses.lead_in_cut(self.SCRIPT, []))
        self.assertIsNone(reels_ses.lead_in_cut(["tek"], rec))

    def test_senaryo_basi_hic_bulunmazsa_kesilmez(self):
        rec = [("alakasız", 0.0, 0.4), ("başka", 0.5, 0.9), ("şeyler", 1.0, 1.4), ("daha", 1.5, 1.8)]
        self.assertIsNone(reels_ses.lead_in_cut(self.SCRIPT, rec))

    def test_stil_talimatinda_konusma_diline_benzeyen_ifade_yok(self):
        for tone, st in reels_ses.STYLE.items():
            self.assertNotIn("'", st, tone)                      # tirnakli ifade sesli okunabiliyordu ('biliyor muydun')
            self.assertNotIn("muydun", st.lower(), tone)

    def test_tek_istekli_anlatimda_sesin_basindaki_talimat_atilir(self):
        sr = reels_ses.SR
        samples = (np.random.default_rng(0).random(int(8 * sr)).astype(np.float32) - 0.5) * 0.1
        scenes = [{"text": "Tarihin en acımasız rekabeti"}, {"text": "Edison doğru akımı savundu"}]
        rec = list(self.REC) + [("Edison", 5.0, 5.4), ("doğru", 5.4, 5.7), ("akımı", 5.7, 6.1), ("savundu", 6.1, 6.6)]
        with mock.patch.object(reels_ses, "_asr_model", return_value=object()), mock.patch.object(reels_ses, "gemini_tts_clip", return_value=b""),                 mock.patch.object(reels_ses, "process_clip", return_value=samples), mock.patch.object(reels_ses, "_recognize", return_value=rec):
            out = reels_ses.narrate_gemini_batch(scenes, "bilgi", "Puck", "k")
        self.assertLess(sum(out["durations"]), 8.0 - 2.0)         # ~2,16 sn kesildi
        self.assertAlmostEqual(out["words"][0][0]["s"], 0.06, delta=0.1)   # asil metin ses basinda baslar


class Altyazi(unittest.TestCase):
    WORDS = [{"t": w, "s": 0.2 + i * 0.35, "e": 0.2 + i * 0.35 + 0.3}
             for i, w in enumerate("Her gün içtiğin kahvenin aslında bir meyve olduğunu biliyor muydun?".split())]

    def test_gruplar_kisa_ve_noktalamada_biter(self):
        groups = reels.group_words(self.WORDS)
        self.assertTrue(all(1 <= len(g) <= 4 for g in groups))
        self.assertEqual([w["t"] for g in groups for w in g], [w["t"] for w in self.WORDS])   # kelime kaybi yok
        self.assertTrue(groups[-1][-1]["t"].endswith("?"))

    def test_tek_kisa_kelime_yalniz_kalmaz(self):
        words = [{"t": t, "s": i * 0.3, "e": i * 0.3 + 0.25} for i, t in enumerate(["Bugün", "hava", "çok", "güzel", "bu"])]
        groups = reels.group_words(words)
        self.assertFalse(any(len(g) == 1 and len(g[0]["t"]) <= 3 for g in groups))

    def test_parcalar_gercek_zamanlardan(self):
        chunks = reels.chunks_from_words(self.WORDS, 5.0)
        self.assertAlmostEqual(chunks[0]["start"], max(0.0, self.WORDS[0]["s"] - 0.04), places=3)
        self.assertTrue(all(c["end"] > c["start"] for c in chunks))
        self.assertTrue(all(b["start"] >= a["start"] for a, b in zip(chunks, chunks[1:])))
        self.assertTrue(all(c["words"] for c in chunks))
        self.assertEqual(chunks[0]["text"].split()[0], "Her")

    def test_zaman_timeline_kelime_zamanlarini_kullanir_yoksa_tahmin(self):
        scenes = [{"text": "Her gün kahve", "screen": "A"}, {"text": "Bir meyve", "screen": "B"}]
        words = [[{"t": "Her", "s": 0.3, "e": 0.6}, {"t": "gün", "s": 0.7, "e": 1.0}, {"t": "kahve", "s": 1.1, "e": 1.6}],
                 [{"t": "Bir", "s": 2.2, "e": 2.4}, {"t": "meyve", "s": 2.5, "e": 3.0}]]
        chunks, spans = reels.build_timeline(scenes, [2.0, 1.5], words)
        self.assertAlmostEqual(chunks[0]["start"], 0.26, places=2)
        self.assertGreaterEqual(chunks[1]["start"], 2.0)
        chunks2, _ = reels.build_timeline(scenes, [2.0, 1.5])          # kelime zamani yok: eski yol, yine vurgulu
        self.assertTrue(all(c["words"] for c in chunks2))
        self.assertIn("-->", reels.to_srt(chunks))

    def test_karaoke_vurgusu_kelime_degisince_degisir(self):
        from PIL import ImageChops
        scenes = [{"text": "Her gün içtiğin kahvenin", "screen": "A", "emoji": "☕"}]
        words = [[{"t": "Her", "s": 0.2, "e": 0.6}, {"t": "gün", "s": 0.7, "e": 1.1},
                  {"t": "içtiğin", "s": 1.2, "e": 1.8}, {"t": "kahvenin", "s": 1.9, "e": 2.6}]]
        chunks, spans = reels.build_timeline(scenes, [3.0], words)
        r = reels.Renderer("Deneme", chunks, spans, 3.0, "bilgi")
        a, b = r.frame(0.9), r.frame(2.1)
        box = (0, 1100, reels.W, 1650)
        self.assertIsNotNone(ImageChops.difference(a.crop(box), b.crop(box)).getbbox())
        self.assertEqual(r._word_index(0, 0.25), 0)
        self.assertEqual(r._word_index(0, 0.75), 1)
        self.assertEqual(r._word_index(0, 1.25), 2)


class Anlatim(unittest.TestCase):
    SC = [{"text": "Bir iki üç dört."}, {"text": "Beş altı yedi sekiz dokuz?"}]

    def test_gemini_anlatimi_sureleri_ve_kelimeleri_dondurur(self):
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda *a, **k: tone_pcm(2.0)):
            res = reels_ses.narrate_gemini(self.SC, "bilgi", "Puck", "k", align=False)
        self.assertEqual(res["engine"], "gemini")
        self.assertEqual(len(res["durations"]), 2)
        self.assertAlmostEqual(sum(res["durations"]) , len(res["wav"]) / (2 * SR), delta=0.2)   # ses ile sure tutarli
        self.assertEqual([len(w) for w in res["words"]], [4, 5])
        self.assertGreater(res["words"][1][0]["s"], res["durations"][0] - 0.01)                  # ikinci sahne kaymis
        self.assertEqual(res["words"][0][0]["t"], "Bir")

    def test_bilinmeyen_ses_adi_varsayilana_doner(self):
        seen = []
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda t, tone, voice, *a, **k:
                               seen.append(voice) or tone_pcm(1.0)):
            reels_ses.narrate_gemini(self.SC[:1], "bilgi", "HalaBirSes", "k", align=False)
        self.assertEqual(seen, [reels_ses.DEFAULT_VOICE])

    def test_gemini_olmazsa_hepsi_edge_ile_yapilir(self):
        edge = {"audio": b"mp3", "ext": "mp3", "durations": [1.0, 1.0], "words": [[], []], "engine": "edge"}
        with mock.patch.object(reels_ses, "narrate_gemini", side_effect=RuntimeError("kota")), \
                mock.patch.object(reels, "narrate_edge", return_value=edge) as ne, \
                mock.patch.object(reels, "_KEY", "anahtar"):
            res = reels.narrate(self.SC, "bilgi", "tr-TR-AhmetNeural")
        self.assertEqual(res["engine"], "edge")
        ne.assert_called_once()

    def test_edge_zorlanirsa_gemini_hic_denenmez_ve_anahtarsiz_edge(self):
        edge = {"audio": b"mp3", "ext": "mp3", "durations": [1.0], "words": [[]], "engine": "edge"}
        with mock.patch.object(reels_ses, "narrate_gemini") as ng, mock.patch.object(reels, "narrate_edge", return_value=edge), \
                mock.patch.dict(os.environ, {"JARVIS_REELS_TTS": "edge"}), mock.patch.object(reels, "_KEY", "anahtar"):
            reels.narrate(self.SC[:1], "bilgi", "v")
        ng.assert_not_called()
        with mock.patch.object(reels_ses, "narrate_gemini") as ng, mock.patch.object(reels, "narrate_edge", return_value=edge), \
                mock.patch.object(reels, "_KEY", ""), mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            reels.narrate(self.SC[:1], "bilgi", "v")
        ng.assert_not_called()

    def test_iptal_gemini_anlatimindan_iptal_olarak_cikar(self):
        with mock.patch.object(reels_ses, "narrate_gemini", side_effect=reels_ses.Cancelled()), \
                mock.patch.object(reels, "_KEY", "anahtar"):
            with self.assertRaises(reels.Cancelled):
                reels.narrate(self.SC, "bilgi", "v")

    def test_kisa_ses_gecersiz_sayilir(self):
        class R:
            class candidates:  # noqa: N801
                pass
        fake = mock.MagicMock()
        fake.candidates = [mock.MagicMock()]
        fake.candidates[0].content.parts = [mock.MagicMock()]
        fake.candidates[0].content.parts[0].inline_data.data = b"\x00\x00" * 100        # ~4 ms
        with mock.patch("google.genai.Client") as cli:
            cli.return_value.models.generate_content.return_value = fake
            with self.assertRaises(RuntimeError):
                reels_ses.gemini_tts_clip("Bu bir deneme cümlesidir", "bilgi", "Puck", "k", models=["m-yok-1"])

    B_SC = [{"text": "Bir iki üç dört"}, {"text": "Beş altı yedi sekiz dokuz?"}, {"text": "On on bir."}]

    @classmethod
    def _rec(cls, scramble=False):
        """Sahte whisper cikisi: sahne icinde 0,4 sn/kelime, sahneler arasi 0,4 sn sessizlik."""
        rec, t = [], 0.1
        for sc in cls.B_SC:
            for w in sc["text"].split():
                rec.append(("xyz" if scramble else w, t, t + 0.4))
                t += 0.4
            t += 0.4
        return rec

    def test_tek_istekle_tum_senaryo_okutulur_sinirlar_whisperden_bulunur(self):
        calls = []
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda *a, **k: calls.append(a[0]) or tone_pcm(6.0)), \
                mock.patch.object(reels_ses, "_asr_model", return_value=object()), \
                mock.patch.object(reels_ses, "_recognize", return_value=self._rec()), mock.patch.object(reels_ses, "release_asr"):
            res = reels_ses.narrate_gemini(self.B_SC, "bilgi", "Puck", "k")
        self.assertEqual(len(calls), 1, "tum senaryo TEK istekte okutulmali (ucretsiz kota gunde 10)")
        self.assertIn("Beş altı", calls[0])
        self.assertIn("\n", calls[0])
        self.assertTrue(calls[0].count(".") >= 2, "sahneler duraklama icin noktalanir")
        self.assertEqual(res["engine"], "gemini")
        self.assertEqual([len(w) for w in res["words"]], [4, 5, 3])
        d = res["durations"]
        self.assertAlmostEqual(d[0], 1.9, delta=0.02)        # (1,7 + 2,1) / 2
        self.assertAlmostEqual(d[1], 2.4, delta=0.02)        # 4,3 - 1,9
        self.assertGreater(d[2], 1.0)
        import wave as _w, io as _io
        with _w.open(_io.BytesIO(res["wav"])) as wf:
            self.assertAlmostEqual(wf.getnframes() / SR, sum(d), delta=0.05)
        self.assertLess(res["words"][1][0]["s"], res["words"][1][-1]["s"])
        self.assertGreaterEqual(res["words"][1][0]["s"], d[0] - 0.01)      # 2. sahnenin kelimeleri 2. sahne icinde

    def test_zayif_eslesme_sahne_sahne_yonteme_doner(self):
        calls = []
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda *a, **k: calls.append(a[0]) or tone_pcm(2.0)), \
                mock.patch.object(reels_ses, "_asr_model", return_value=object()), \
                mock.patch.object(reels_ses, "_recognize", return_value=self._rec(scramble=True)), \
                mock.patch.object(reels_ses, "release_asr"):
            res = reels_ses.narrate_gemini(self.B_SC, "bilgi", "Puck", "k")
        self.assertEqual(len(calls), 1 + 3, "tek istek + sahne basi 3 istek")
        self.assertEqual(len(res["durations"]), 3)

    def test_whisper_yoksa_tek_istek_harcanmaz(self):
        calls = []
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda *a, **k: calls.append(a[0]) or tone_pcm(2.0)), \
                mock.patch.object(reels_ses, "_asr_model", return_value=None):
            with self.assertRaises(reels_ses.BatchUnusable):
                reels_ses.narrate_gemini_batch(self.B_SC, "bilgi", "Puck", "k")
        self.assertEqual(calls, [], "sinirlar bulunamayacaksa TTS istegi bosa harcanmamali")

    def test_tek_istek_ortam_degiskeniyle_kapatilir(self):
        calls = []
        with mock.patch.object(reels_ses, "gemini_tts_clip", side_effect=lambda *a, **k: calls.append(a[0]) or tone_pcm(2.0)), \
                mock.patch.object(reels_ses, "narrate_gemini_batch") as nb, mock.patch.dict(os.environ, {"JARVIS_REELS_TTS_BATCH": "0"}), \
                mock.patch.object(reels_ses, "align_scene", return_value=[(0.0, 0.5)] * 5), mock.patch.object(reels_ses, "release_asr"):
            reels_ses.narrate_gemini(self.B_SC, "bilgi", "Puck", "k")
        nb.assert_not_called()
        self.assertEqual(len(calls), 3)

    def test_bir_sahne_cok_kisa_cikarsa_sinirlar_guvenilmez(self):
        scenes = [{"text": "Bir"}, {"text": "iki üç dört"}]
        rec = [("Bir", 0.10, 0.30), ("iki", 0.35, 0.80), ("üç", 0.80, 1.20), ("dört", 1.20, 1.60)]      # ilk sahne ~0,3 sn
        with mock.patch.object(reels_ses, "gemini_tts_clip", return_value=tone_pcm(2.0)), \
                mock.patch.object(reels_ses, "_asr_model", return_value=object()), \
                mock.patch.object(reels_ses, "_recognize", return_value=rec), mock.patch.object(reels_ses, "release_asr"):
            with self.assertRaises(reels_ses.BatchUnusable):
                reels_ses.narrate_gemini_batch(scenes, "bilgi", "Puck", "k")

    @staticmethod
    def _good_reply():
        ok = mock.MagicMock()
        ok.candidates = [mock.MagicMock()]
        ok.candidates[0].content.parts = [mock.MagicMock()]
        ok.candidates[0].content.parts[0].inline_data.data = b"\x01\x00" * (SR * 3)          # 3 sn
        return ok

    def test_dakikalik_kota_beklenip_ayni_sesle_yeniden_denenir(self):
        """Geri bildirim: 'seslendirmeyi bozmussun' = Gemini TTS 429 verince tum is Edge'e dusuyordu. Dakikalik sinirda beklenmeli."""
        reels_ses._dead.clear()
        calls = {"n": 0}

        def fake(**kw):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 0.2s")
            return self._good_reply()
        try:
            with mock.patch("google.genai.Client") as cli, mock.patch.object(reels_ses, "_retry_delay", return_value=0.6):
                cli.return_value.models.generate_content.side_effect = lambda **kw: fake(**kw)
                pcm = reels_ses.gemini_tts_clip("Bir iki üç", "bilgi", "Puck", "k", models=["m-a", "m-b"])
        finally:
            reels_ses._dead.clear()
        self.assertGreater(len(pcm), SR)
        self.assertEqual(calls["n"], 3, "iki 429'dan sonra bekleyip ucuncuda olmali")

    def test_gunluk_kota_beklemeden_vazgecer(self):
        reels_ses._dead.clear()
        try:
            with mock.patch("google.genai.Client") as cli, mock.patch.object(reels_ses.time, "sleep") as sl:
                cli.return_value.models.generate_content.side_effect = RuntimeError(
                    "429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel")
                with self.assertRaises(RuntimeError):
                    reels_ses.gemini_tts_clip("Bir iki üç", "bilgi", "Puck", "k", models=["m-gun"])
            sl.assert_not_called()
        finally:
            reels_ses._dead.clear()

    def test_retry_delay_ayristirilir_ve_sinirlanir(self):
        self.assertEqual(reels_ses._retry_delay("Please retry in 12.5s"), 12.5)
        self.assertEqual(reels_ses._retry_delay("hata"), 20.0)
        self.assertEqual(reels_ses._retry_delay("retry in 500s"), reels_ses.MAX_WAIT)
        self.assertEqual(reels_ses._retry_delay("retry in 1s"), 5.0)

    def test_wav_mp3e_cevrilir_ffmpeg_yoksa_wav_kalir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        wav = reels_ses.to_wav_bytes(np.zeros(SR, dtype=np.float32))
        with mock.patch.object(reels, "find_ffmpeg", return_value=None):
            p = reels.save_audio(d, {"audio": wav, "ext": "wav"})
        self.assertEqual(p.name, "seslendirme.wav")
        p2 = reels.save_audio(d, {"audio": b"ID3", "ext": "mp3"})
        self.assertEqual(p2.name, "seslendirme.mp3")

    def test_edge_kelime_sayisi_tutmazsa_tahmine_doner(self):
        with mock.patch.object(reels, "tts_edge", return_value=(b"x" * 100, [("tek", 0.0, 0.2)])), \
                mock.patch.object(reels, "mp3_duration", return_value=2.0):
            res = reels.narrate_edge([{"text": "bir iki üç"}], "v")
        self.assertEqual(len(res["words"][0]), 3)
        self.assertAlmostEqual(res["words"][0][-1]["e"], 2.0, places=2)

    def test_edge_gercek_kelime_zamanlari_kullanilir(self):
        marks = [("bir", 0.1, 0.4), ("iki", 0.5, 0.8), ("üç", 0.9, 1.3)]
        with mock.patch.object(reels, "tts_edge", return_value=(b"x" * 100, marks)), \
                mock.patch.object(reels, "mp3_duration", return_value=2.0):
            res = reels.narrate_edge([{"text": "bir iki üç"}, {"text": "bir iki üç"}], "v")
        self.assertEqual(res["words"][0][1]["s"], 0.5)
        self.assertAlmostEqual(res["words"][1][1]["s"], 2.5, places=3)       # ikinci sahne 2 sn kayar


if __name__ == "__main__":
    unittest.main()
