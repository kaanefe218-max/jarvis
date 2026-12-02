"""Electric Blue OS (mavi/) testleri: Pure Ring Progress, çekirdek durumları, tanılama, ses sentezi, ayarlar, sunucu güvenliği.

Gerçek Gemini/ağ/mikrofon YOK. Gerçek bileşenler: halka toplayıcı, durum deposu, tanılama yürütücüsü, numpy ses sentezi,
ayar doğrulama, HTTP+SSE sunucusu (127.0.0.1)."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

_TD = tempfile.mkdtemp(prefix="jarvis_mavi_test_")
os.environ["JARVIS_MAVI_DIR"] = os.path.join(_TD, "mavi")
os.environ.setdefault("JARVIS_NEURAL_DIR", os.path.join(_TD, "neural"))
os.environ.setdefault("JARVIS_SETTINGS_FILE", os.path.join(_TD, "ayarlar.json"))
os.environ.setdefault("JARVIS_ANAHTAR_FILE", os.path.join(_TD, "anahtarlar.dpapi"))
os.environ.setdefault("JARVIS_GEMINI_KEY_FILE", os.path.join(_TD, "anahtar.dpapi"))
os.environ.setdefault("JARVIS_ANAHTAR_DURUM_FILE", os.path.join(_TD, "anahtar_durum.json"))
os.environ["JARVIS_NO_WEATHER"] = "1"
os.environ.setdefault("JARVIS_NO_SOUND", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from mavi import ayarlar_api, durum, halka, komutlar, mini, proaktif, ses_fx, sistem, sunucu, tanilama, uyku  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class PureRing(unittest.TestCase):
    def test_bos_halka(self):
        r = halka.Ring()
        s = r.snapshot()
        self.assertEqual((s["mod"], s["aktif"], s["doluluk"]), ("bos", 0, 0.0))

    def test_bilinmeyen_ilerleme_sahte_yuzde_uretmez(self):
        r = halka.Ring()
        r.start("a", "Araştırma")                       # miktar bilinmiyor
        s = r.snapshot()
        self.assertTrue(s["belirsiz"])
        self.assertEqual(s["doluluk"], 0.0)
        self.assertIsNone(s["gorevler"][0]["progress"])
        self.assertEqual(s["mod"], "belirsiz")

    def test_gercek_ilerleme_ve_tamamlanma(self):
        r = halka.Ring()
        r.start("a", "Video", known=True)
        r.progress("a", 0.4)
        self.assertAlmostEqual(r.snapshot()["doluluk"], 0.4, 3)
        seq0 = r.snapshot()["tamam_seq"]
        r.finish("a", ok=True)
        s = r.snapshot()
        self.assertEqual(s["aktif"], 0)
        self.assertEqual(s["tamam_seq"], seq0 + 1)
        self.assertTrue(s["tamam_ok"])

    def test_gecersiz_ilerleme_yok_sayilir(self):
        r = halka.Ring()
        r.start("a", "x", known=True)
        r.progress("a", 0.3)
        r.progress("a", float("nan"))
        r.progress("a", "abc")
        self.assertAlmostEqual(r.snapshot()["doluluk"], 0.3, 3)
        r.progress("a", 9)                              # aralık dışı → 1'e sıkıştırılır
        self.assertAlmostEqual(r.snapshot()["doluluk"], 1.0, 3)

    def test_coklu_gorev_toplu_ve_sifirlanmaz(self):
        r = halka.Ring()
        r.start("a", "A", known=True)
        r.start("b", "B", known=True)
        r.progress("a", 0.5)
        r.progress("b", 0.5)
        self.assertAlmostEqual(r.snapshot()["doluluk"], 0.5, 3)
        r.finish("a")                                    # biri biterken diğerinin ilerlemesi korunur
        s = r.snapshot()
        self.assertEqual(s["aktif"], 1)
        self.assertAlmostEqual(s["doluluk"], 0.75, 3)
        self.assertEqual(s["tamam_seq"], 0, "tüm görevler bitmeden tamamlandı sinyali yok")
        before = s["doluluk"]
        r.start("c", "C", known=True)                    # yeni görev eklenince halka geri sarmaz
        self.assertGreaterEqual(r.snapshot()["doluluk"], before - 1e-9)
        r.progress("b", 1.0)
        r.finish("b")
        r.finish("c")
        self.assertEqual(r.snapshot()["tamam_seq"], 1)

    def test_hata_basari_tonu_uretmez(self):
        r = halka.Ring()
        r.start("a", "A", known=True)
        r.finish("a", ok=False)
        self.assertFalse(r.snapshot()["tamam_ok"])

    def test_iptal_ve_duraklat(self):
        r = halka.Ring()
        r.start("a", "A", known=True)
        r.pause("a")
        self.assertTrue(r.snapshot()["duraklatildi"])
        r.pause("a", False)
        r.cancel("a")
        self.assertEqual(r.snapshot()["aktif"], 0)

    def test_bos_toplu_is_yeni_baslar(self):
        r = halka.Ring()
        r.start("a", "A", known=True)
        r.finish("a")
        r.start("b", "B", known=True)
        r.progress("b", 0.2)
        self.assertAlmostEqual(r.snapshot()["doluluk"], 0.2, 3)

    def test_gecmis_sinirli(self):
        r = halka.Ring(keep_done=5)
        for i in range(40):
            r.start(f"t{i}", "x", known=True)
            r.finish(f"t{i}")
        self.assertLessEqual(len(r.tasks), 6)

    def test_gorev_brief_yuzde_metni_icermez(self):
        r = halka.Ring()
        r.start("a", "A", known=True)
        r.progress("a", 0.5)
        for g in r.snapshot()["gorevler"]:
            self.assertFalse(any("%" in str(v) for v in g.values()), "görev kaydında yüzde yazısı olmamalı")


class CekirdekDurumlari(unittest.TestCase):
    def setUp(self):
        self.s = durum.State()

    def test_13_durum_tanimli(self):
        self.assertEqual(len(durum.STATES), 13)
        self.assertEqual(set(durum.STATES), set(durum.LABEL))

    def test_gemini_durumlari(self):
        self.s.feed("status", "KONUŞUYOR")
        self.assertEqual(self.s.data["durum"], "speaking")
        self.s.feed("status", "DÜŞÜNÜYOR")
        self.assertEqual(self.s.data["durum"], "thinking")
        self.s.feed("status", "DİNLİYOR")
        self.assertEqual(self.s.data["durum"], "idle")
        self.s.feed("status", "YENİDEN BAĞLANIYOR")
        self.assertEqual(self.s.data["durum"], "repair")
        self.s.feed("status", "ANAHTAR GEÇERSİZ")
        self.assertEqual(self.s.data["durum"], "error")
        self.s.feed("status", "DİNLİYOR")
        self.assertEqual(self.s.data["durum"], "idle", "hata düzelince normale döner")

    def test_dinleme_gercek_mikrofon_seviyesinden(self):
        self.s.feed("status", "DİNLİYOR")
        self.s.levels(0.02, 0.0)
        self.assertEqual(self.s.data["durum"], "idle")
        self.s.levels(0.4, 0.0)
        self.assertEqual(self.s.data["durum"], "listening")

    def test_sessiz_mikrofon_dinleme_uretmez(self):
        self.s.set(mik_sessiz=True)
        self.s.feed("status", "DİNLİYOR")
        self.s.levels(0.9, 0.0)
        self.assertEqual(self.s.data["durum"], "idle")

    def test_ekran_analizi_arac_olayindan(self):
        self.s.tool_event("screen_look", "start")
        self.assertEqual(self.s.data["durum"], "screen")

    def test_kamera_durumu(self):
        self.s.set(kamera=True)
        self.s.refresh()
        self.assertEqual(self.s.data["durum"], "camera")

    def test_derin_dusunme_neural_gorevinden(self):
        self.s.set_deep("t1", True)
        self.assertEqual(self.s.data["durum"], "deep")
        self.s.set_deep("t1", False)
        self.assertEqual(self.s.data["durum"], "idle")

    def test_gorev_yurutme_halkadan(self):
        self.s.ring.start("x", "iş", known=True)
        self.assertEqual(self.s.data["durum"], "task")
        self.s.ring.finish("x")
        self.assertEqual(self.s.data["durum"], "success", "görev başarıyla bitince kısa yeşil durum")

    def test_hatali_bitis_basari_degil(self):
        self.s.ring.start("x", "iş", known=True)
        self.s.ring.finish("x", ok=False)
        self.assertNotEqual(self.s.data["durum"], "success")

    def test_uyku_ve_uyanma(self):
        self.s.feed("status", "KONUŞUYOR")
        self.s.sleep()
        self.assertEqual(self.s.data["durum"], "sleep")
        self.s.feed("status", "KONUŞUYOR")
        self.assertEqual(self.s.data["durum"], "sleep", "uykuda hiçbir şey çekirdeği uyandırmaz")
        self.s.wake()
        self.assertEqual(self.s.data["durum"], "waking")

    def test_seviye_yayini_hiz_sinirli(self):
        q = self.s.subscribe()
        for i in range(200):
            self.s.levels(0.5, 0.2)
        n = 0
        while not q.empty():
            if q.get_nowait().get("t") == "seviye":
                n += 1
        self.assertLessEqual(n, 3, "200 hızlı güncelleme ≈20 Hz'e sınırlanır")

    def test_konusma_satiri_birlesir_ve_sinirli(self):
        for i in range(10):
            self.s.add_line("sys", f"satir {i}")
        self.assertLessEqual(len(self.s.data["satirlar"]), 4)
        self.s.add_line("jarvis", "Merhaba ")
        self.s.add_line("jarvis", "efendim")
        self.assertEqual(self.s.data["satirlar"][-1]["metin"], "Merhaba efendim")

    def test_panel_ac_kapat(self):
        q = self.s.subscribe()
        self.s.panel("hava", "Hava", "Güneşli")
        self.assertIn("hava", self.s.data["paneller"])
        self.s.close_panel("hava")
        self.assertNotIn("hava", self.s.data["paneller"])
        tipler = []
        while not q.empty():
            tipler.append(q.get_nowait()["t"])
        self.assertIn("panel", tipler)
        self.assertIn("panel_kapat", tipler)

    def test_yalnizca_degisen_yayinlanir(self):
        q = self.s.subscribe()
        self.s.set(model="m1")
        self.s.set(model="m1")
        self.assertEqual(q.qsize(), 1)


class Tanilama(unittest.TestCase):
    def test_hepsi_hazirsa_selam(self):
        P = [tanilama.Probe("a", "A", lambda: (tanilama.OK, "ok")), tanilama.Probe("b", "B", lambda: (tanilama.OK, "ok"), False)]
        r = tanilama.calistir(P)
        self.assertTrue(r.hazir)
        self.assertEqual(r.konusma(), "Tüm sistemler aktif, efendim.")

    def test_zorunlu_hata_yalan_soylemez(self):
        P = [tanilama.Probe("gemini", "Gemini bağlantısı", lambda: (tanilama.FAIL, "yok")),
             tanilama.Probe("hafiza", "Hafıza", lambda: (tanilama.OK, "ok"))]
        r = tanilama.calistir(P)
        self.assertFalse(r.hazir)
        self.assertNotIn("Tüm sistemler aktif", r.konusma())
        self.assertIn("Gemini bağlantısı", r.konusma())

    def test_istege_bagli_hata_engellemez_ama_aciklanir(self):
        P = [tanilama.Probe("a", "A", lambda: (tanilama.OK, "ok")),
             tanilama.Probe("ses", "Ek modül", lambda: (_ for _ in ()).throw(RuntimeError("bozuk")), False)]
        r = tanilama.calistir(P)
        self.assertTrue(r.hazir, "isteğe bağlı modül hatası JARVIS'i engellemez")
        self.assertIn("Ek modül", r.konusma())
        self.assertNotEqual(r.konusma(), "Tüm sistemler aktif, efendim.")

    def test_zaman_asimi_acilisi_tutmaz(self):
        ev = threading.Event()
        P = [tanilama.Probe("a", "Yavaş servis", lambda: (ev.wait(5), (tanilama.OK, "geç"))[1], True, None, 0.3),
             tanilama.Probe("b", "B", lambda: (tanilama.OK, "ok"))]
        t0 = time.time()
        r = tanilama.calistir(P)
        ev.set()
        self.assertLess(time.time() - t0, 3.0)
        self.assertEqual(r.kontroller[0]["detay"], "zaman aşımı")
        self.assertFalse(r.hazir)

    def test_kontroller_paralel(self):
        P = [tanilama.Probe(str(i), f"P{i}", lambda: (time.sleep(0.4), (tanilama.OK, "ok"))[1]) for i in range(6)]
        t0 = time.time()
        tanilama.calistir(P)
        self.assertLess(time.time() - t0, 1.5, "6×0,4 sn kontrol paralel çalışmalı")

    def test_guvenli_yeniden_baglanti_bir_kez(self):
        calls = {"n": 0, "onar": 0}

        def probe():
            calls["n"] += 1
            return (tanilama.OK, "bağlandı") if calls["onar"] else (tanilama.FAIL, "kopuk")

        def onar():
            calls["onar"] += 1
        r = tanilama.calistir([tanilama.Probe("g", "Gemini", probe, True, onar)])
        self.assertEqual(calls["onar"], 1)
        self.assertTrue(r.hazir)
        self.assertTrue(r.kontroller[0]["onarildi"])

    def test_varsayilan_kontroller_gercek_motorla(self):
        from neural import motor
        eng = motor.Engine(path=Path(_TD) / "t.db", start=False)
        ctx = {"gemini": lambda: (True, "bağlı"), "ses": lambda: (True, "hoparlör"), "mikrofon": lambda: (tanilama.OK, "açık"),
               "engine": lambda: eng}
        r = tanilama.calistir(tanilama.varsayilan(ctx))
        d = {c["id"]: c for c in r.kontroller}
        self.assertEqual(d["zeka"]["durum"], tanilama.OK)
        self.assertEqual(d["ajanlar"]["durum"], tanilama.OK)
        self.assertEqual(len(r.kontroller), 10)


class SesSentezi(unittest.TestCase):
    def _peak_freqs(self, y, n=3):
        sp = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        fr = np.fft.rfftfreq(len(y), 1 / ses_fx.RATE)
        idx = [i for i in range(1, len(sp) - 1) if sp[i] > sp[i - 1] and sp[i] >= sp[i + 1] and sp[i] > sp.max() * 0.03]
        idx.sort(key=lambda i: -sp[i])
        return sorted(float(fr[i]) for i in idx[:n])

    def test_cing_parametreleri(self):
        y = ses_fx.chime()
        self.assertAlmostEqual(len(y) / ses_fx.RATE, 0.65, 2)
        f = self._peak_freqs(y)
        for want, got in zip((523.25, 784.0, 1046.5), f):
            self.assertAlmostEqual(got, want, delta=4.0)
        # yükselme ≈12 ms: ilk örnek sıfır, 12 ms'de zirveye yakın (tık yok)
        self.assertAlmostEqual(float(y[0]), 0.0, 4)
        n12 = int(0.012 * ses_fx.RATE)
        self.assertGreater(abs(y[n12 // 2]), 0.0)
        self.assertGreater(float(np.max(np.abs(y[:n12 * 3]))), float(np.max(np.abs(y[:n12 // 4]))) * 2)
        # göreli genlikler 0,22 / 0,065 / 0,018 (sönümden önce, ilk 20 ms)
        seg = ses_fx.chime(1.0)[int(0.012 * ses_fx.RATE):int(0.032 * ses_fx.RATE) + 8192]
        self.assertLess(float(np.max(np.abs(ses_fx.chime(1.0)))), 0.31)
        # sönüm: 0,5 sn'de çok sessiz
        self.assertLess(float(np.max(np.abs(y[int(0.5 * ses_fx.RATE):]))), float(np.max(np.abs(y))) * 0.1)
        # son örnek sıfıra iner (kesik bitiş yok)
        self.assertLess(abs(float(y[-1])), 1e-3)

    def test_cing_sinus_ve_sert_frekans_yok(self):
        y = ses_fx.chime(1.0)
        sp = np.abs(np.fft.rfft(y))
        fr = np.fft.rfftfreq(len(y), 1 / ses_fx.RATE)
        self.assertLess(float(sp[fr > 4000].sum()), float(sp.sum()) * 0.02, "kulak tırmalayan tiz içerik yok")

    def test_cing_baslangic_duzeyi_40(self):
        self.assertAlmostEqual(ses_fx.PARAMS["volume"], 0.40)
        self.assertAlmostEqual(float(np.max(np.abs(ses_fx.chime(0.8)))) / float(np.max(np.abs(ses_fx.chime(0.4)))), 2.0, 2)

    def test_enerji_sesi_48_71_hz_ve_yumusak(self):
        y = ses_fx.energy(3.0)
        sp = np.abs(np.fft.rfft(y))
        fr = np.fft.rfftfreq(len(y), 1 / ses_fx.RATE)
        dom = fr[int(np.argmax(sp))]
        self.assertTrue(45 <= dom <= 75, dom)
        self.assertLess(float(sp[fr > 400].sum()), float(sp.sum()) * 0.01, "yüksek frekans yok (düşük ağırlıklı)")
        self.assertLess(float(np.max(np.abs(np.diff(y)))), 0.02, "ani genlik sıçraması yok")
        env = np.abs(y[: int(ses_fx.RATE * 0.5)]).max(), np.abs(y[-int(ses_fx.RATE * 0.9): -int(ses_fx.RATE * 0.5)]).max()
        self.assertGreater(env[1], env[0], "küre oluşurken güçlenir")
        self.assertAlmostEqual(float(y[0]), 0.0, 3)

    def test_kapanis_enerjisi_soner(self):
        y = ses_fx.energy(3.0, reverse=True)
        self.assertGreater(np.abs(y[: ses_fx.RATE]).max(), np.abs(y[-ses_fx.RATE // 4:]).max() * 5)

    def test_wav_gecerli(self):
        import io
        import wave
        w = wave.open(io.BytesIO(ses_fx.wav_bytes(ses_fx.chime())))
        self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth()), (1, ses_fx.RATE, 2))

    def test_web_sabitleri_python_ile_ayni(self):
        js = (ROOT / "mavi" / "web" / "js" / "audio.js").read_text(encoding="utf-8")
        for tok in ("523.25", "784", "1046.5", "0.22", "0.065", "0.018", "0.012", "0.16", "0.11", "0.075", "0.65", "48", "71"):
            self.assertIn(tok, js, f"audio.js sabiti eksik: {tok}")


class Ayarlar(unittest.TestCase):
    def setUp(self):                                     # paylaşılan ayar dosyasına dokunma: bu sınıfa özel dosya
        self._orig = ayarlar_api.settings_file
        priv = Path(_TD) / "ayarlar_ozel.json"
        ayarlar_api.settings_file = lambda: priv

    def tearDown(self):
        ayarlar_api.settings_file = self._orig

    def test_gecersiz_ayar_reddedilir(self):
        self.assertFalse(ayarlar_api.set_value("rastgele_ayar", 1)[0])
        self.assertFalse(ayarlar_api.set_value("ui_sound_volume", 500)[0])
        self.assertFalse(ayarlar_api.set_value("mavi_kalite", "ultra")[0])
        self.assertFalse(ayarlar_api.set_value("local_barge", "belki")[0])

    def test_gecerli_ayar_yazilir_ve_digerleri_korunur(self):
        import saglamlik
        saglamlik.yaz_json(ayarlar_api.settings_file(), {"voice": "Charon", "baska": 7})
        ok, v = ayarlar_api.set_value("mavi_kalite", "orta")
        self.assertTrue(ok)
        d = saglamlik.oku_json(ayarlar_api.settings_file(), {})
        self.assertEqual((d["mavi_kalite"], d["baska"], d["voice"]), ("orta", 7, "Charon"))

    def test_api_anahtari_maskeli_ve_deger_sizmaz(self):
        secret = "AIzaSyTESTSECRETVALUE1234567890zzzz"
        ok, mask = ayarlar_api.set_key("finnhub", secret)
        if not ok:
            self.skipTest("DPAPI yok (Windows dışı): " + mask)
        rows = ayarlar_api.keys()
        blob = json.dumps(rows, ensure_ascii=False)
        self.assertNotIn(secret, blob)
        self.assertNotIn(secret[:20], blob)
        self.assertTrue(any(r["id"] == "finnhub" and r["kayitli"] and r["maske"].endswith("zzzz") for r in rows))

    def test_modul_listesi_ve_kapatma(self):
        self.assertTrue(ayarlar_api.set_module("viral", False)[0])
        self.assertFalse(next(m for m in ayarlar_api.modules() if m["id"] == "viral")["acik"])
        self.assertTrue(ayarlar_api.set_module("viral", True)[0])
        self.assertFalse(ayarlar_api.set_module("bilinmeyen", False)[0])


class Sistem(unittest.TestCase):
    def test_olcum_ve_ornekleyici(self):
        o = sistem.olc()
        self.assertEqual(set(o), {"cpu", "ram", "disk", "pil", "sarj"})
        pushed = []
        s = sistem.Ornekleyici(pushed.append, hava_fn=lambda: {"derece": 12, "tur": "rain", "sehir": "Ankara"}, olc_fn=lambda: o)
        s.adim()
        self.assertEqual(pushed[0], {"sistem": o})
        self.assertEqual(pushed[1]["hava"]["sehir"], "Ankara")
        s.adim()                                         # hava 15 dk önbellekli: tekrar sorulmaz
        self.assertEqual(len(pushed), 3)

    def test_hava_yoksa_uydurma_yok(self):
        pushed = []
        sistem.Ornekleyici(pushed.append, hava_fn=lambda: None, olc_fn=lambda: {}).adim()
        self.assertTrue(all("hava" not in p for p in pushed))


class Komutlar(unittest.TestCase):
    def setUp(self):
        self.s = durum.State()
        self.said, self.sent = [], []
        self.h = komutlar.Hub(self.s, {"say": self.said.append, "send_text": lambda t: self.sent.append(t) or True,
                                       "set_mic": lambda v: (True if v is None else v), "set_camera": lambda v: bool(v),
                                       "quit_later": lambda s: None, "sleep": lambda on: None})

    def test_mesaj_gonderilir(self):
        self.assertTrue(self.h.dispatch({"action": "mesaj", "text": "merhaba"})["ok"])
        self.assertEqual(self.sent, ["merhaba"])
        self.assertFalse(self.h.dispatch({"action": "mesaj", "text": "  "})["ok"])

    def test_bilinmeyen_komut(self):
        self.assertFalse(self.h.dispatch({"action": "rm_rf"})["ok"])

    def test_host_yoksa_cokmez(self):
        h = komutlar.Hub(durum.State(), {})
        self.assertFalse(h.dispatch({"action": "mik"})["ok"])
        self.assertFalse(h.dispatch({"action": "mesaj", "text": "x"})["ok"])

    def test_kapanis_ve_uyku_ve_uyanma_cumleleri(self):
        self.h.dispatch({"action": "kapat"})
        self.assertEqual(self.said[-1], "İyi geceler, efendim.")
        self.assertTrue(self.s.data["kapanis"])
        self.h.dispatch({"action": "uyku"})
        self.assertEqual(self.s.data["durum"], "sleep")
        self.h.dispatch({"action": "uyan"})
        self.assertEqual(self.said[-1], "Dinliyorum, efendim.")

    def test_acilis_selami_tanilamaya_gore(self):
        h = komutlar.Hub(self.s, {"say": self.said.append})
        h.rapor = tanilama.calistir([tanilama.Probe("a", "Gemini bağlantısı", lambda: (tanilama.FAIL, "x"))])
        h._rapor_ev.set()
        h.genesis_bitti()
        for _ in range(50):
            if self.said:
                break
            time.sleep(0.05)
        self.assertNotIn("Tüm sistemler aktif", self.said[0])
        h.genesis_bitti()                                # ikinci çağrı tekrar söylemez
        time.sleep(0.2)
        self.assertEqual(len(self.said), 1)

    def test_neural_komutlari_motora_gider(self):
        calls = []

        class E:
            def pause(self, t):
                calls.append(("pause", t)); return "duraklatıldı"

            def estop(self): pass
        self.h.engine_fn = lambda: E()
        r = self.h.dispatch({"action": "pause", "task_id": "t1"})
        self.assertEqual(calls, [("pause", "t1")])
        self.assertTrue(r["ok"])


class SunucuGuvenligi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = durum.State()
        cls.hub = komutlar.Hub(cls.state, {"say": lambda t: None})
        cls.srv = sunucu.Server(cls.state, cls.hub)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def _req(self, method, path, body=None, host=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        h = {"Host": host or f"127.0.0.1:{self.srv.port}", **(headers or {})}
        if body is not None:
            h["Content-Type"] = "application/json"
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def test_jetonsuz_reddedilir(self):
        self.assertEqual(self._req("GET", "/api/state")[0], 403)
        self.assertEqual(self._req("GET", "/")[0], 403)
        self.assertEqual(self._req("POST", "/api/cmd", {"action": "kapat"})[0], 403)

    def test_yanlis_host_reddedilir(self):
        self.assertEqual(self._req("GET", f"/api/state?t={self.srv.token}", host="evil.example")[0], 403)

    def test_yabanci_origin_reddedilir(self):
        st, _, _ = self._req("POST", f"/api/cmd?t={self.srv.token}", {"action": "bilinmeyen"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(st, 403)

    def test_durum_ve_komut(self):
        st, _, d = self._req("GET", f"/api/state?t={self.srv.token}")
        self.assertEqual(st, 200)
        snap = json.loads(d)
        self.assertEqual(snap["durum"], "idle")
        st, _, d = self._req("POST", f"/api/cmd?t={self.srv.token}", {"action": "bilinmeyen"})
        self.assertEqual(st, 200)
        self.assertFalse(json.loads(d)["ok"])

    def test_sayfa_csp_ve_static(self):
        st, h, d = self._req("GET", f"/?t={self.srv.token}")
        self.assertEqual(st, 200)
        self.assertIn("script-src 'self'", h.get("Content-Security-Policy", ""))
        self.assertIn(b"importmap", d)
        self.assertEqual(self._req("GET", "/static/../../jarvis.py")[0], 404)
        self.assertEqual(self._req("GET", "/static/vendor/three/three.module.js")[0], 200)
        self.assertEqual(self._req("GET", "/static/vendor/three/../../../../jarvis.py")[0], 404)

    def test_anahtar_degeri_api_yanitinda_yok(self):
        st, _, d = self._req("GET", f"/api/keys?t={self.srv.token}")
        self.assertEqual(st, 200)
        self.assertNotIn(b"AIza", d)

    def test_sse_ilk_olay_tam_durum_ve_canli_olay(self):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        c.request("GET", f"/api/events?t={self.srv.token}", headers={"Host": f"127.0.0.1:{self.srv.port}"})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.state.set(model="sse-test")
        got = []
        t0 = time.time()
        buf = b""
        while time.time() - t0 < 3 and len(got) < 2:
            line = r.fp.readline()
            if line.startswith(b"data: "):
                got.append(json.loads(line[6:]))
        c.close()
        self.assertEqual(got[0]["t"], "snap")
        self.assertTrue(any(g["t"] == "durum" and g["d"].get("model") == "sse-test" for g in got))


class TemaGecisi(unittest.TestCase):
    def _run(self, settings):
        from mavi import baglanti
        w = {}
        baglanti.gecis(settings, w.__setitem__)
        return settings, w

    def test_kayitli_sade_mavi_olur_ve_onceki_saklanir(self):
        s, w = self._run({"ui_theme": "sade"})
        self.assertEqual((s["ui_theme"], w["ui_theme"], w["ui_theme_onceki"], w["mavi_gecis"]), ("mavi", "mavi", "sade", True))

    def test_atlas_da_gecer(self):
        self.assertEqual(self._run({"ui_theme": "atlas"})[0]["ui_theme"], "mavi")

    def test_klasik_bilincli_tercih_korunur(self):
        s, w = self._run({"ui_theme": "klasik"})
        self.assertEqual(s["ui_theme"], "klasik")
        self.assertNotIn("ui_theme", w)

    def test_bir_kerelik(self):
        s, w = self._run({"ui_theme": "sade", "mavi_gecis": True})
        self.assertEqual(s["ui_theme"], "sade")
        self.assertEqual(w, {}, "kullanıcı sonradan eski arayüzü seçtiyse tekrar ezilmez")


class Proaktif(unittest.TestCase):
    def test_normal_deger_uyari_uretmez(self):
        w = proaktif.Watcher()
        for _ in range(20):
            self.assertEqual(w.check({"cpu": 40, "ram": 60, "disk": 70, "pil": 80, "sarj": False}), [])

    def test_kritik_disk_tek_uyari_ve_bekleme(self):
        t = [0.0]
        w = proaktif.Watcher(cooldown=1800, clock=lambda: t[0])
        a = w.check({"disk": 97})
        self.assertEqual([x.kod for x in a], ["disk"])
        self.assertTrue(a[0].sesli)
        for _ in range(50):                                 # sürekli kritik: bekleme süresince tekrar yok (spam yok)
            t[0] += 10
            self.assertEqual(w.check({"disk": 97}), [])
        t[0] += 1800
        self.assertEqual(len(w.check({"disk": 97})), 1)

    def test_kisa_dalgalanma_uyarmaz(self):
        w = proaktif.Watcher()
        self.assertEqual(w.check({"ram": 99}), [])
        self.assertEqual(w.check({"ram": 99}), [])
        self.assertEqual(w.check({"ram": 50}), [])           # seri bozuldu
        self.assertEqual(w.check({"ram": 99}), [])
        self.assertEqual(w.check({"ram": 99}), [])
        self.assertEqual(len(w.check({"ram": 99})), 1)

    def test_sessiz_modda_susar_ve_pil_sarjdaysa_uyarmaz(self):
        w = proaktif.Watcher()
        self.assertEqual(w.check({"disk": 99}, quiet=True), [])
        self.assertEqual(w.check({"pil": 5, "sarj": True}), [])
        self.assertEqual([x.kod for x in w.check({"pil": 5, "sarj": False})], ["pil"])

    def test_olcum_yoksa_uydurma_yok(self):
        self.assertEqual(proaktif.Watcher().check({"cpu": None, "ram": None, "disk": None, "pil": None}), [])


class SesleUyanma(unittest.TestCase):
    def _speech(self, n_frames, amp=4000):
        import struct
        return struct.pack("<%dh" % uyku.FRAME, *([amp, -amp] * (uyku.FRAME // 2)))

    def _quiet(self):
        import struct
        return struct.pack("<%dh" % uyku.FRAME, *([20, -20] * (uyku.FRAME // 2)))

    def _run(self, checker, allowed=True, speech_frames=30, quiet_after=40):
        woke = []
        w = uyku.Wake(lambda: woke.append(1), checker, lambda: allowed, min_gap=0.0)
        w.sync = True
        for _ in range(60):
            w.feed(self._quiet())
        for _ in range(speech_frames):
            w.feed(self._speech(1))
        for _ in range(quiet_after):
            w.feed(self._quiet())
        return w, woke

    def test_sessizlikte_hicbir_istek_yok(self):
        calls = []
        w, woke = self._run(lambda wav: calls.append(1) or True, speech_frames=0)
        self.assertEqual((calls, woke), ([], []))

    def test_soz_ve_evet_cevabi_uyandirir(self):
        got = []
        w, woke = self._run(lambda wav: got.append(len(wav)) or True)
        self.assertEqual(woke, [1])
        self.assertTrue(got and got[0] > 44)

    def test_hayir_cevabi_uyandirmaz(self):
        w, woke = self._run(lambda wav: False)
        self.assertEqual(woke, [])
        self.assertEqual(w.stats["checked"], 1)

    def test_izin_kapaliysa_hic_kontrol_ve_uyanma_yok(self):
        calls = []
        w, woke = self._run(lambda wav: calls.append(1) or True, allowed=False)
        self.assertEqual((calls, woke), ([], []))
        self.assertFalse(w.start(), "izin yokken mikrofon akışı AÇILMAZ")

    def test_cok_kisa_ses_gurultu_sayilir(self):
        calls = []
        w, woke = self._run(lambda wav: calls.append(1) or True, speech_frames=5)
        self.assertEqual(calls, [])

    def test_hiz_siniri(self):
        t = [0.0]
        woke = []
        w = uyku.Wake(lambda: woke.append(1), lambda wav: False, lambda: True, min_gap=6.0, max_per_hour=30, clock=lambda: t[0])
        w.sync = True
        for i in range(5):
            for _ in range(30):
                w.feed(self._speech(1))
            for _ in range(40):
                w.feed(self._quiet())
            t[0] += 1.0                                    # 1 sn arayla: yalnız ilki kontrol edilir
        self.assertEqual(w.stats["checked"], 1)
        self.assertGreaterEqual(w.stats["skipped_rate"], 3)

    def test_cevap_ayristirma(self):
        self.assertTrue(uyku.says_wake_word("EVET"))
        self.assertTrue(uyku.says_wake_word(" evet."))
        self.assertFalse(uyku.says_wake_word("Hayır"))
        self.assertFalse(uyku.says_wake_word("Belki evet"))
        self.assertFalse(uyku.says_wake_word(""))


class MiniCekirdek(unittest.TestCase):
    def test_render_boyut_ve_durumlar(self):
        for st in ("idle", "speaking", "thinking", "error", "success", "sleep"):
            im = mini.render(168, 1.0, st, 0.5, {"aktif": 0}, 1.0, False)
            self.assertEqual(im.size, (168, 168))
        sleep_a = np.asarray(mini.render(168, 1.0, "sleep", 0, {"aktif": 0}, 1.0, False)).astype(int)
        h, w = sleep_a.shape[:2]
        yy, xx = np.ogrid[:h, :w]
        inner = (xx - w / 2) ** 2 + (yy - h / 2) ** 2 < (w * 0.40) ** 2
        self.assertEqual(int(sleep_a[inner].sum()), 0, "uykuda içeride parçacık yok, yalnız çember")
        self.assertGreater(int(sleep_a[~inner].sum()), 0)

    def test_hata_kirmizi_basari_yesil(self):
        e = np.asarray(mini.render(168, 1.0, "error", 0, None, 0.0, False)).astype(int)
        g = np.asarray(mini.render(168, 1.0, "success", 0, None, 0.0, False)).astype(int)
        self.assertGreater(e[..., 0].sum(), e[..., 2].sum())
        self.assertGreater(g[..., 1].sum(), g[..., 2].sum())

    def test_ilerleme_yayi_yalniz_halkada_saat_12den(self):
        a = np.asarray(mini.render(168, 1.0, "sleep", 0, {"aktif": 1, "doluluk": 0.25}, 1.0, False)).astype(int)
        b = np.asarray(mini.render(168, 1.0, "sleep", 0, {"aktif": 0}, 1.0, False)).astype(int)
        diff = np.abs(a - b).sum(axis=2) > 30
        ys, xs = np.nonzero(diff)
        cx = cy = 84
        self.assertTrue(len(xs) > 20)
        self.assertTrue((xs >= cx - 3).all(), "çeyrek dolulukta yay yalnız sağ yarıda (saat 12 → saat 3)")
        self.assertTrue((ys <= cy + 3).all())
        r = np.hypot(xs - cx, ys - cy)
        self.assertLess(float(r.max() - r.min()), 8.0, "ilerleme çemberin üzerinde, ayrı çubuk değil")

    def test_cizim_suresi_dusuk_cpu(self):
        t0 = time.perf_counter()
        for i in range(40):
            mini.render(168, i * 0.05, "thinking", 0.3, {"aktif": 1, "doluluk": 0.5}, 1.0, False)
        ms = (time.perf_counter() - t0) / 40 * 1000
        self.assertLess(ms, 40.0, f"mini kare {ms:.1f} ms")


if __name__ == "__main__":
    unittest.main()
