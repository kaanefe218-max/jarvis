"""Gece akıcılık çalışması (2026-12-06): cümle bölünmesi, istenmeden üretim, araç yönlendirme.

Canlı ölçümler `tests/canli_vad_olcum.py` (gerçek Gemini Live, elle); bu dosya ağsız birim testleridir.
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import niyet  # noqa: E402


def _gate(tool, text):
    with mock.patch.object(niyet, "last_user_text", return_value=text):
        return niyet.gate(tool, {})


class UretimKapisi(unittest.TestCase):
    def test_yarim_cumlede_uretim_baslamaz(self):
        # canlı ölçümde görüldü: "YouTube kanalım için" + 0,9 sn duraklama → kanal_uret başlamıştı
        for t in ("YouTube kanalım için", "Bana bir reels şey", "Kanal için bir", "Şey, mesela"):
            self.assertIsNotNone(_gate("kanal_uret", t), t)
            self.assertIn("yarım", _gate("make_reels", t))

    def test_acik_uretim_istegi_calisir(self):
        for t in ("Bu kanala bugün yeni bir video üret.", "Reels videosu hazırla", "Shorts hazırlayalım",
                  "Bana bir animasyon dizisi oluştur", "Uzay hakkında kısa video yap"):
            self.assertIsNone(_gate("kanal_uret", t), t)
            self.assertIsNone(_gate("make_reels", t), t)
            self.assertIsNone(_gate("dizi_olustur", t), t)

    def test_onay_ve_sen_sec_calisir(self):
        for t in ("Evet.", "Olur, hadi.", "Tamam", "Sen seç", "Fark etmez"):
            self.assertIsNone(_gate("make_reels", t), t)

    def test_fikir_istegi_uretim_degildir(self):
        why = _gate("kanal_uret", "YouTube kanalım için kısa video fikirleri lazım, üç tane söyler misin?")
        self.assertIsNotNone(why)
        self.assertIn("fikir", why)
        self.assertIsNone(_gate("kanal_uret", "Fikir güzel, şimdi bu fikirle video üret"))

    def test_belirsiz_soz_once_sorulur(self):
        why = _gate("kanal_uret", "YouTube kanalım hakkında konuşalım")
        self.assertIsNotNone(why)
        self.assertIn("sor", why)

    def test_dokum_yoksa_engellemez(self):
        self.assertIsNone(_gate("make_reels", ""))

    def test_uretim_disi_araclar_etkilenmez(self):
        self.assertIsNone(_gate("get_weather", "Şey bugün hava nasıl için"))
        self.assertIsNone(_gate("set_reminder", "Bana bir hatırlatıcı kurar mısın"))

    def test_selam_kurali_once_gelir(self):
        self.assertIn("selam", _gate("make_reels", "Merhaba"))


class ArastirmaAjanEkibine(unittest.TestCase):
    """#34: 'ajan ekibinle araştır' denince research_start seçilse bile iş ajan motoruna gider."""

    def setUp(self):
        import panel_arac
        self.pa = panel_arac

    def _run(self, said, query, team_reply="Görev ekibe verildi: X (araştırma modu, 4 ajan). Bitince haber vereceğim."):
        from neural import ses as nses
        with mock.patch.object(niyet, "last_user_text", return_value=said), \
                mock.patch.object(nses, "neural_gorev", return_value=team_reply) as ng, \
                mock.patch("threading.Thread") as th:
            out = self.pa.research_start(query=query)
        return out, ng, th

    def test_ajan_ekibi_istenince_devreder(self):
        out, ng, th = self._run("Ajan ekibinle yapay zeka ajanlarını araştır", "yapay zeka ajanları")
        self.assertTrue(out.startswith("Görev ekibe verildi"))
        ng.assert_called_once()
        th.assert_not_called()                        # tek başına araştırma başlamadı

    def test_derinlemesine_de_devreder(self):
        out, ng, _ = self._run("Bunu derinlemesine araştır", "kuantum bilgisayarlar")
        self.assertTrue(out.startswith("Görev ekibe verildi"))

    def test_normal_arastirma_devretmez(self):
        import isdefteri
        with mock.patch.object(isdefteri, "start", return_value=7):
            out, ng, th = self._run("Kuantum bilgisayarları araştır", "kuantum bilgisayarlar")
        ng.assert_not_called()
        th.assert_called()

    def test_motor_basit_derse_tek_basina_arastirir(self):
        import isdefteri
        with mock.patch.object(isdefteri, "start", return_value=8):
            out, ng, th = self._run("Ekiple bak: bugün hava", "bugün hava", team_reply="Bu basit bir istek; ...")
        ng.assert_called_once()
        th.assert_called()


if __name__ == "__main__":
    unittest.main()
