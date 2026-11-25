"""Viral kisa video oyun kitabi: puanlayici, istem kurallari, canli analiz (aga cikmadan), senaryo iyilestirme, sesli arac."""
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
import test_panel  # noqa: E402,F401  (ortam izolasyonu: JARVIS_NO_VIRAL_WEB vb.)

import reels  # noqa: E402
import viral  # noqa: E402


def scene(text, screen="BASLIK"):
    return {"text": text, "screen": screen, "emoji": "💡", "photo_q": "coffee beans"}


GOOD = {"title": "Kahve", "description": "d", "tags": ["#reels"], "scenes": [
    scene("Çoğu kişi kahveyi yanlış biliyor."),
    scene("Kahve aslında bir çekirdek değil, bir meyvenin tohumu."),
    scene("Ilk kez Etiyopya'da keşfedildiği söylenir."),
    scene("Sonra Yemen'de ilk kez demlendi."),
    scene("Avrupa ona önce şeytan içeceği dedi."),
    scene("Bugün dünyada her gün milyarlarca fincan içiliyor."),
    scene("Kahveyi yanlış bilmeyen biri daha olsun, gönder."),
]}
BAD = {"title": "Kahve", "description": "", "tags": [], "scenes": [
    scene("Merhaba arkadaşlar bugün sizlere kahvenin tarihinden uzun uzun ve ayrıntılı biçimde bahsedeceğim, bu videoda her şeyi anlatacağım.", ""),
    scene("Kahve çok eski bir içecektir ve birçok ülkede tüketilir ve birçok farklı yöntemle hazırlanır ve çok sevilir ve ayrıca birçok kişi "
          "tarafından her gün düzenli olarak içilmektedir ve bu uzun zamandır böyledir.", ""),
]}


class Puanlayici(unittest.TestCase):
    def _sc(self, d):
        return json.loads(json.dumps(d))

    def test_iyi_senaryo_yuksek_skor(self):
        rev = viral.review(self._sc(GOOD), 40)
        self.assertGreaterEqual(rev["score"], 85, rev)
        self.assertEqual(rev["advice"], [])

    def test_zayif_senaryo_dusuk_skor_ve_somut_oneriler(self):
        rev = viral.review(self._sc(BAD), 40)
        self.assertLess(rev["score"], 50, rev)
        text = " ".join(rev["advice"])
        for key in ("kanca", "uzun", "ekran"):
            self.assertIn(key, text.lower(), key)

    def test_selamlama_ile_acilis_kanca_sayilmaz(self):
        sc = self._sc(GOOD)
        sc["scenes"][0]["text"] = "Merhaba arkadaşlar kahve nedir?"
        ids = {c["id"]: c["ok"] for c in viral.review(sc, 40)["checks"]}
        self.assertFalse(ids["kanca_kalip"])

    def test_kapanis_dongu_ya_da_cagri(self):
        sc = self._sc(GOOD)
        sc["scenes"][-1]["text"] = "Bu kadar işte."
        self.assertFalse({c["id"]: c["ok"] for c in viral.review(sc, 40)["checks"]}["kapanis"])
        sc["scenes"][-1]["text"] = "Bunu bilmesi gereken birine gönder."
        self.assertTrue({c["id"]: c["ok"] for c in viral.review(sc, 40)["checks"]}["kapanis"])
        sc["scenes"][-1]["text"] = "Yani kahveyi yanlış bilmeyi bırak."      # ilk sahneyle ortak kelime (kahveyi/yanlış) = dongu
        self.assertTrue({c["id"]: c["ok"] for c in viral.review(sc, 40)["checks"]}["kapanis"])

    def test_bos_senaryo(self):
        self.assertEqual(viral.review({"scenes": []}, 40)["score"], 0)

    def test_analiz_metni_durust_not_icerir(self):
        txt = viral.analysis_text(viral.review(self._sc(BAD), 40), {"acilar": ["aci bir", "aci iki"]})
        self.assertIn("✘", txt)
        self.assertIn("aci bir", txt)
        self.assertIn("garantisi vermez", txt)


class Istem(unittest.TestCase):
    def test_kurallar_ve_sahne_sayisi(self):
        r = viral.rules_for_prompt(40)
        for key in ("KANCA", "DONGU", "gonder", "Selamlama"):
            self.assertIn(key, r)
        lo, hi = viral.scene_target(40)
        self.assertLess(lo, hi)
        self.assertGreaterEqual(lo, 4)

    def test_script_prompt_kurallari_ve_arastirmayi_icerir(self):
        p = reels.script_prompt("kahve", "bilgi", 40, {"acilar": ["Etiyopya hikayesi"], "kancalar": ["Kahve yanlış biliniyor"], "anahtar": ["kahve"]})
        self.assertIn("VIRAL KURALLARI", p)
        self.assertIn("GUNCEL ARASTIRMA", p)
        self.assertIn("Etiyopya hikayesi", p)
        self.assertIn("KONU: kahve", p)
        self.assertIn("SADECE asagidaki JSON", p)
        self.assertNotIn("GUNCEL ARASTIRMA", reels.script_prompt("kahve", "bilgi", 40))

    def test_playbook_dürüst_guven_etiketleri(self):
        conf = {r[0]: r[2] for r in viral.PLAYBOOK}
        self.assertEqual(conf["kanca"], "tutarli")
        self.assertEqual(conf["tempo"], "tahmin", "tek/ticari kaynaklı sayısal hedefler 'tahmin' olarak işaretli olmalı")
        for r in viral.PLAYBOOK:
            for src in r[3]:
                self.assertIn(src, viral.SOURCES)
                self.assertTrue(viral.SOURCES[src][1].startswith("https://"))


class CanliAnaliz(unittest.TestCase):
    def setUp(self):
        viral._CACHE.clear()
        self.addCleanup(viral._CACHE.clear)

    def test_aga_cikmaz_ortam_degiskeni(self):
        self.assertIsNone(viral.live_brief("kahve", llm=mock.Mock(), lookup=mock.Mock()))

    def test_arastirma_ozetlenir_ve_onbelleklenir(self):
        web = "kahve videoları en çok tarih ve beyin etkisi açılarıyla izleniyor. " * 5
        llm = mock.Mock(return_value=json.dumps({"acilar": ["tarih", "beyin", "ritüel"], "kancalar": ["Kahve yanlış biliniyor"], "anahtar": ["kahve"]}))
        lookup = mock.Mock(return_value=web)
        with mock.patch.dict(os.environ, {"JARVIS_NO_VIRAL_WEB": ""}):
            b = viral.live_brief("kahve", llm=llm, lookup=lookup)
            b2 = viral.live_brief("kahve", llm=llm, lookup=lookup)
        self.assertEqual(b["acilar"][:2], ["tarih", "beyin"])
        self.assertEqual(b2, b)
        lookup.assert_called_once()
        self.assertIn("GUNCEL ARASTIRMA", viral.brief_for_prompt(b))
        self.assertEqual(viral.brief_for_prompt(None), "")

    def test_hata_olursa_none_senaryo_yine_yazilir(self):
        with mock.patch.dict(os.environ, {"JARVIS_NO_VIRAL_WEB": ""}):
            self.assertIsNone(viral.live_brief("x1", llm=mock.Mock(), lookup=mock.Mock(side_effect=OSError("ag yok"))))
            self.assertIsNone(viral.live_brief("x2", llm=mock.Mock(), lookup=mock.Mock(return_value="kısa")))
            self.assertIsNone(viral.live_brief("x3", llm=mock.Mock(return_value="json degil"), lookup=mock.Mock(return_value="a" * 200)))


def _json(d):
    return json.dumps({"baslik": d["title"], "aciklama": d["description"], "hashtagler": d["tags"], "sahneler": [
        {"metin": s["text"], "ekran": s["screen"], "emoji": s["emoji"], "foto": s["photo_q"]} for s in d["scenes"]]}, ensure_ascii=False)


class SenaryoIyilestirme(unittest.TestCase):
    def setUp(self):
        reels._cancel.clear()
        self.addCleanup(reels._cancel.clear)

    def test_zayif_taslak_bir_kez_duzeltilir(self):
        with mock.patch.object(reels, "llm", side_effect=[_json(BAD), _json(GOOD)]) as m:
            sc = reels.write_script("kahve", "bilgi", 40, research=False)
        self.assertEqual(m.call_count, 2)
        self.assertGreaterEqual(sc["viral"]["score"], 85)
        self.assertIn("Çoğu kişi", sc["scenes"][0]["text"])
        self.assertIn("VİRAL ANALİZ", sc["viral"]["text"])
        self.assertIn("EKSIKLER", m.call_args_list[1][0][0], "ikinci cagri eksikleri listelemeli")

    def test_iyi_taslak_tekrar_yazilmaz(self):
        with mock.patch.object(reels, "llm", side_effect=[_json(GOOD)]) as m:
            sc = reels.write_script("kahve", "bilgi", 40, research=False)
        self.assertEqual(m.call_count, 1)
        self.assertGreaterEqual(sc["viral"]["score"], 85)

    def test_iyilestirme_basarisizsa_ilk_taslakla_devam(self):
        with mock.patch.object(reels, "llm", side_effect=[_json(BAD), RuntimeError("503")]):
            sc = reels.write_script("kahve", "bilgi", 40, research=False)
        self.assertLess(sc["viral"]["score"], 75)
        self.assertTrue(sc["scenes"])

    def test_puani_artirmayan_duzeltme_kabul_edilmez(self):
        worse = json.loads(json.dumps(BAD))
        worse["scenes"][0]["text"] = "Selam arkadaşlar bugün " + worse["scenes"][0]["text"]       # hala kanca degil, daha da uzun
        self.assertLessEqual(viral.review(worse, 40)["score"], viral.review(BAD, 40)["score"])
        with mock.patch.object(reels, "llm", side_effect=[_json(BAD), _json(worse)]):
            sc = reels.write_script("kahve", "bilgi", 40, research=False)
        self.assertIn("Merhaba arkadaşlar", sc["scenes"][0]["text"])

    def test_analiz_metin_dosyasina_yazilir(self):
        with mock.patch.object(reels, "llm", side_effect=[_json(GOOD)]):
            sc = reels.write_script("kahve", "bilgi", 40, research=False)
        folder = Path(tempfile.mkdtemp(prefix="viral_txt_"))
        p = reels.write_text_file(folder, "kahve", "bilgi", sc, [])
        txt = p.read_text(encoding="utf-8")
        self.assertIn("VİRAL ANALİZ", txt)
        self.assertIn("/100", txt)


class SesliArac(unittest.TestCase):
    def test_ozet_ilkeleri_ve_durust_notu_soyler(self):
        out = viral.run_tool("viral_analyze", {})
        for key in ("kanca", "döngü", "gönder", "sessiz", "garantisi yok"):
            self.assertIn(key, out.lower() if key != "garantisi yok" else out)

    def test_konu_verilirse_guncel_acilar_eklenir(self):
        with mock.patch.object(viral, "live_brief", return_value={"acilar": ["tarih", "beyin"]}):
            out = viral.run_tool("viral_analyze", {"topic": "kahve"})
        self.assertIn("kahve", out)
        self.assertIn("tarih; beyin", out)

    def test_arac_kayitli(self):
        import araclar
        self.assertIn("viral_analyze", [d["name"] for d in araclar.DECLARATIONS])
        self.assertIn("viral_analyze", araclar.HANDLERS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
