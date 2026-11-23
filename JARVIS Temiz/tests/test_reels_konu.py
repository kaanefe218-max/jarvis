"""Reels: kullanici konu soylemeden "reels hazirla" derse JARVIS konuyu kendisi secip hemen baslar (eskiden soru soruyor/durum
araci cagiriyor ve hicbir sey baslamiyordu)."""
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
