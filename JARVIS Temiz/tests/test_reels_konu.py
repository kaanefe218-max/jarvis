"""Reels: kullanici konu soylemeden "reels hazirla" derse JARVIS konuyu kendisi secip hemen baslar (eskiden soru soruyor/durum
araci cagiriyor ve hicbir sey baslamiyordu)."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (ortam izolasyonu)

import reels  # noqa: E402


class OtomatikKonu(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="reels_konu_")
        self.env = mock.patch.dict(os.environ, {"JARVIS_REELS_TOPICS_FILE": os.path.join(self.tmp, "konular.json")})
        self.env.start()
        self.addCleanup(self.env.stop)
        with reels._lock:
            reels.JOB.clear()
        self.addCleanup(lambda: reels.JOB.clear())
        # arka plan isi gercekten calismasin
        self.worker = mock.patch.object(reels.threading, "Thread")
        self.thread = self.worker.start()
        self.addCleanup(self.worker.stop)

    def test_bos_konuda_sormaz_baslatir(self):
        out = reels.start("")
        self.assertNotIn("Kullanıcıya hangi konuda", out)
        self.assertIn("seçtim", out)
        self.assertIn(reels.JOB["topic"], reels.AUTO_TOPICS)
        self.assertIn(reels.JOB["topic"], out)
        self.assertEqual(reels.JOB["tone"], "bilgi")
        self.thread.return_value.start.assert_called_once()

    def test_otomatik_konuda_modelin_verdigi_ton_yok_sayilir_acik_konuda_korunur(self):
        reels.start("", tone="motivasyon")
        self.assertEqual(reels.JOB["tone"], "bilgi")
        with reels._lock:
            reels.JOB.clear()
        reels.start("kahve", tone="motivasyon")
        self.assertEqual(reels.JOB["tone"], "motivasyon")

    def test_genel_kelimeler_de_konu_sayilmaz(self):
        for generic in ("reels", "Reels videosu", "video", "sen seç", "rastgele"):
            with reels._lock:
                reels.JOB.clear()
            out = reels.start(generic)
            self.assertIn("seçtim", out, generic)
            self.assertIn(reels.JOB["topic"], reels.AUTO_TOPICS)

    def test_konu_varsa_oldugu_gibi_kullanilir(self):
        out = reels.start("kahvenin tarihi")
        self.assertEqual(reels.JOB["topic"], "kahvenin tarihi")
        self.assertNotIn("seçtim", out)

    def test_son_secilenler_tekrarlanmaz_ve_kaydedilir(self):
        seen = []
        for _ in range(15):
            seen.append(reels.pick_topic())
        self.assertEqual(len(set(seen)), 15, "son 15 secimde tekrar olmamali")
        data = json.loads(Path(os.environ["JARVIS_REELS_TOPICS_FILE"]).read_text(encoding="utf-8"))
        self.assertEqual(data[-15:], seen)

    def test_bozuk_gecmis_dosyasi_konu_secimini_engellemez(self):
        Path(os.environ["JARVIS_REELS_TOPICS_FILE"]).write_text("{bozuk", encoding="utf-8")
        self.assertIn(reels.pick_topic(), reels.AUTO_TOPICS)

    def test_is_surerken_yenisi_baslamaz(self):
        reels.start("")
        with mock.patch.object(reels, "busy", return_value=True):
            out = reels.start("")
        self.assertIn("hazırlanıyor", out)


class BosKlasorTemizligi(unittest.TestCase):
    def setUp(self):
        reels._cancel.clear()
        self.root = Path(tempfile.mkdtemp(prefix="reels_bos_"))
        self.addCleanup(lambda: reels.JOB.clear())

    def _fail(self, exc, files=False):
        folder = self.root / "is"
        folder.mkdir()
        if files:
            (folder / "metin.txt").write_text("x", encoding="utf-8")

        def fake_run(*a, **k):
            with reels._lock:
                reels.JOB.update(folder=str(folder))
            raise exc
        with reels._lock:
            reels.JOB.clear()
        with mock.patch.object(reels, "run_job", side_effect=fake_run), mock.patch.object(reels, "_notify"):
            reels._worker("k", "bilgi", 40, True, "v")
        return folder

    def test_basarisiz_is_bos_klasoru_siler(self):
        self.assertFalse(self._fail(RuntimeError("Gemini yoğun")).exists())

    def test_iptal_bos_klasoru_siler(self):
        self.assertFalse(self._fail(reels.Cancelled()).exists())

    def test_icinde_dosya_olan_klasore_dokunmaz(self):
        folder = self._fail(RuntimeError("seslendirme olmadi"), files=True)
        self.assertTrue((folder / "metin.txt").exists())


class Gerceklik(unittest.TestCase):
    def test_senaryo_istemi_komplo_ve_uydurmayi_yasaklar(self):
        p = reels.script_prompt("Antarktika'nın gizli gölleri", "bilgi", 40)
        self.assertIn("GERCEKLIK", p)
        for word in ("Komplo", "kayip medeniyet", "YANILTMA"):
            self.assertIn(word, p)
        self.assertLess(p.index("GERCEKLIK"), p.index("VIRAL KURALLARI"), "gerceklik viral kurallarindan once gelmeli")


class AracTanimi(unittest.TestCase):
    def test_konu_zorunlu_degil_durum_araci_yeni_video_icin_degil(self):
        decl = {d["name"]: d for d in reels.DECLARATIONS}
        self.assertNotIn("required", decl["make_reels"]["parameters"], "topic zorunlu olmamali")
        self.assertIn("HEMEN", decl["make_reels"]["description"])
        self.assertIn("ASLA", decl["reels_status"]["description"])

    def test_sistem_talimati_hemen_baslatmayi_soyler(self):
        import jarvis
        self.assertIn("HEMEN make_reels", jarvis.SYSTEM_PROMPT)
        self.assertTrue(jarvis.SYSTEM_PROMPT.rstrip().endswith(jarvis.REELS_RULE.strip()), "kural talimatin SONUNDA olmali (en guclu etki)")
        self.assertIn("KONU SORMA", jarvis.REELS_RULE)
        self.assertNotIn("konuyu netlestir", jarvis.SYSTEM_PROMPT)

    def test_calistirici_bos_konuyla_cagrilabilir(self):
        with mock.patch.object(reels, "start", return_value="ok") as st:
            self.assertEqual(reels.run_tool("make_reels", {}), "ok")
        st.assert_called_once()
        self.assertEqual(st.call_args[0][0], "")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class MetinYazmaTekrar(unittest.TestCase):
    """Google gecici yogunken (503/504) vazgecmeden once tekrar denenir; yanlis 'kota dolmus' mesaji yok."""

    def setUp(self):
        reels._cancel.clear()
        self.addCleanup(reels._cancel.clear)
        import modeller
        modeller.reset()
        self.addCleanup(modeller.reset)
        self.waits = mock.patch.object(reels, "RETRY_WAITS", (0, 0, 0, 0, 0))
        self.waits.start()
        self.addCleanup(self.waits.stop)
        self.key = mock.patch.object(reels, "_KEY", "test-anahtari")
        self.key.start()
        self.addCleanup(self.key.stop)

    def _client(self, behaviour):
        calls = []
        self.timeouts = {}

        class Models:
            def generate_content(self_, model, contents, config=None):
                calls.append(model)
                http = getattr(config, "http_options", None)
                self.timeouts[model] = getattr(http, "timeout", None)
                return behaviour(len(calls), model)
        client = mock.Mock()
        client.models = Models()
        return client, calls

    def test_gecici_yogunluktan_sonra_basarir(self):
        def behaviour(n, model):
            if n <= 6:
                raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand")
            return mock.Mock(text='{"ok": true}')
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            self.assertEqual(reels.llm("x"), '{"ok": true}')
        self.assertGreater(len(calls), 6, "ilk turdan sonra tekrar denenmeli")

    def test_surekli_yogunsa_dogru_mesajla_pes_eder(self):
        def behaviour(n, model):
            raise RuntimeError("503 UNAVAILABLE")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError) as cm:
                reels.llm("x")
        self.assertIn("yoğun", str(cm.exception))
        self.assertNotIn("kota dolmuş", str(cm.exception))
        self.assertGreaterEqual(len(calls), 4 * 2, "4 tur denenmeli")

    def test_gecici_olmayan_hatada_tekrar_yok(self):
        def behaviour(n, model):
            raise RuntimeError("404 NOT_FOUND model yok")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError):
                reels.llm("x")
        first_round = len(calls)
        self.assertLessEqual(first_round, 6, "404'te bekleyip tekrar denememeli")

    def test_iptal_edilince_bekleme_kesilir(self):
        def behaviour(n, model):
            raise RuntimeError("503 UNAVAILABLE")
        client, calls = self._client(behaviour)
        reels._cancel.set()
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(reels.Cancelled):
                reels.llm("x")

    def test_yavas_en_iyi_modeller_kisa_sinirla_denenir(self):
        import modeller

        def behaviour(n, model):
            raise RuntimeError("504 DEADLINE_EXCEEDED")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError):
                reels.llm("x")
        for model, ms in self.timeouts.items():
            if model in modeller.BEST:
                self.assertLessEqual(ms, modeller.BEST_TIMEOUT_MS, f"{model} en fazla {modeller.BEST_TIMEOUT_MS} ms beklemeli")
            else:
                self.assertEqual(ms, 40_000, model)
        self.assertTrue(any(m in modeller.BEST for m in self.timeouts), "en iyi modeller denenmis olmali")

    def test_kotasi_dolan_model_ayni_cagrida_tekrar_denenmez(self):
        import modeller

        def behaviour(n, model):
            if model in modeller.BEST:
                raise RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota")
            raise RuntimeError("503 UNAVAILABLE high demand")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError) as cm:
                reels.llm("x")
        for model in modeller.BEST:
            self.assertLessEqual(calls.count(model), 1, f"{model} kotasi doluyken tekrar denenmemeli")
        self.assertGreaterEqual(sum(1 for c in calls if c in modeller.LITE), 6, "kalan (lite) modeller sabirla denenmeli")
        self.assertIn("hem yoğun hem", str(cm.exception))

    def test_yalniz_kota_mesaji(self):
        def behaviour(n, model):
            raise RuntimeError("429 RESOURCE_EXHAUSTED quota")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError) as cm:
                reels.llm("x")
        self.assertIn("kotası dolu", str(cm.exception))
        self.assertNotIn("yoğun", str(cm.exception))

    def test_quick_tek_tur_az_model_kisa_sinir(self):
        def behaviour(n, model):
            raise RuntimeError("503 UNAVAILABLE")
        client, calls = self._client(behaviour)
        with mock.patch("google.genai.Client", return_value=client):
            with self.assertRaises(RuntimeError):
                reels.llm("x", quick=True)
        self.assertLessEqual(len(calls), 3, "quick: en fazla 3 model, tek tur")
        self.assertTrue(all(ms <= 15_000 for ms in self.timeouts.values()), self.timeouts)

    def test_isteğe_bagli_cagrilar_quick_kullanir(self):
        import json as _json
        import viral
        seen = []

        def fake_llm(prompt, temperature=0.9, quick=False):
            seen.append(quick)
            if len(seen) == 1:
                return _json.dumps({"baslik": "t", "sahneler": [{"metin": "Merhaba arkadaşlar bugün anlatıyorum.", "ekran": ""}]})
            return _json.dumps({"baslik": "t", "sahneler": [{"metin": "Çoğu kişi bunu yanlış biliyor.", "ekran": "A"}]})
        with mock.patch.object(reels, "llm", side_effect=fake_llm):
            reels.write_script("kahve", "bilgi", 40, research=False)
        self.assertEqual(seen[:2], [False, True], "ilk cagri tam, duzeltme cagrisi quick olmali")
        with mock.patch.dict(os.environ, {"JARVIS_NO_VIRAL_WEB": ""}), mock.patch.object(reels, "llm", return_value="{}") as m:
            viral._CACHE.clear()
            viral.live_brief("x9", lookup=lambda q: "a" * 200)
        self.assertTrue(m.call_args.kwargs.get("quick"), "canli analiz quick olmali")

    def test_transient_siniflandirma(self):
        for msg in ("503 UNAVAILABLE", "504 Gateway Timeout", "429 RESOURCE_EXHAUSTED", "timed out", "ConnectError reset"):
            self.assertTrue(reels._transient(RuntimeError(msg)), msg)
        for msg in ("404 NOT_FOUND", "SAFETY blocked", "bos"):
            self.assertFalse(reels._transient(RuntimeError(msg)), msg)
