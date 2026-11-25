"""Hafiza (bellek.py) testleri. Gecici bir veritabani kullanir; gercek hafizaya DOKUNMAZ."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp(prefix="jarvis_bellek_test_")
os.environ["JARVIS_BELLEK_DB"] = os.path.join(_TMP, "t.db")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TMP, "j.log"))
os.environ["JARVIS_BELLEK_PENDING"] = os.path.join(_TMP, "pending.json")
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"

import bellek  # noqa: E402


def fresh():
    """Temiz veritabani. bellek baska bir test modulunce once iceri alinmis olabilir: DB yolu ortam degiskeninden degil, modulden okunur."""
    bellek.close()
    db = os.path.abspath(str(bellek.DB_PATH))
    assert "JARVIS Temiz" not in db, "test GERCEK hafiza veritabanina dokunamaz: " + db
    folder, name = os.path.dirname(db), os.path.basename(db)
    for f in os.listdir(folder):
        if f.startswith(name):
            os.remove(os.path.join(folder, f))


class Temel(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_kaydet_ve_tekrar_onleme(self):
        mid, st = bellek.save("Fenerbahçeli")
        self.assertEqual(st, "yeni")
        self.assertEqual(bellek.save("fenerbahçeli.")[1], "var")            # ayni, noktalama/harf farki
        self.assertEqual(bellek.save("FENERBAHÇELİ")[1], "var")             # Turkce buyuk harf
        self.assertEqual(len(bellek.list_items()), 1)

    def test_yakin_kopya_birlesir(self):
        bellek.save("Kaan sabahları kahve içmeyi sever")
        mid, st = bellek.save("Kaan sabahları kahve içmeyi çok sever")
        self.assertEqual(st, "guncellendi")
        self.assertEqual(len(bellek.list_items()), 1)

    def test_gizli_bilgi_reddedilir(self):
        for t in ("API anahtarım AIzaSyA1234567890abcdefghijklmnop", "Şifrem 1234abcd", "Kart 4111 1111 1111 1111",
                  "TC kimlik 12345678901", "IBAN TR33 0006 1005 1978 6457 8413 26"):
            mid, st = bellek.save(t)
            self.assertIsNone(mid, t)
            self.assertIn("gizli", st)
        self.assertEqual(bellek.list_items(), [])

    def test_gecici_bilgi_siki_modda_reddedilir(self):
        self.assertIsNone(bellek.save("şu an acıktım", strict=True)[0])
        self.assertIsNotNone(bellek.save("şu an acıktım", strict=False)[0])   # kullanici acikca isterse olur

    def test_kisa_metin_reddedilir(self):
        self.assertIsNone(bellek.save("a")[0])

    def test_turkce_ek_ile_arama(self):
        bellek.save("Fenerbahçeli ve maçları kaçırmaz", "preference")
        bellek.save("Python ile JARVIS projesi geliştiriyor", "project", 4)
        bellek.save("Kedisinin adı Pamuk", "fact")
        self.assertEqual(bellek.search("fenerbahçe takımı")[0]["kind"], "preference")
        self.assertIn("Pamuk", bellek.search("kedisi")[0]["text"])
        self.assertIn("JARVIS", bellek.search("jarvis projesi")[0]["text"])
        self.assertEqual(bellek.search("tamamen alakasız uzay gemisi"), [])

    def test_duzelt_sil_geri_al(self):
        mid, _ = bellek.save("Kedisinin adı Pamuk")
        self.assertIn("Güncelledim", bellek.update(mid, text="Kedisinin adı Boncuk"))
        self.assertIn("Boncuk", bellek.search("kedi")[0]["text"])
        self.assertEqual(bellek.search("Pamuk"), [])                     # eski metin aramadan da kalkti (FTS senkron)
        self.assertIn("sildim", bellek.delete(mid))
        self.assertEqual(bellek.search("kedi"), [])
        self.assertIn("Geri aldım", bellek.restore_last())
        self.assertIn("Boncuk", bellek.search("kedi")[0]["text"])

    def test_gorevler(self):
        bellek.task_add("Pazartesiye kadar sunumu hazırla", "pazartesi")
        bellek.task_add("Faturayı öde")
        self.assertEqual(len(bellek.list_items("task")), 2)
        self.assertIn("tamamlandı", bellek.task_done("sunum"))
        self.assertEqual(len(bellek.list_items("task")), 1)
        self.assertEqual(len(bellek.list_items("task", status="done")), 1)

    def test_proje_guncelleme_tek_kayit(self):
        bellek.project_update("Studio", "analiz hattı bitti")
        bellek.project_update("Studio", "arayüz yazılıyor")
        items = bellek.list_items("project")
        self.assertEqual(len(items), 1)
        self.assertIn("arayüz", items[0]["text"])

    def test_profil_metni(self):
        bellek.save("Kaan'a kanka diye hitap et", "preference", 5)
        bellek.save("Fenerbahçeli", "fact")
        bellek.project_update("JARVIS", "hafıza modülü yazılıyor")
        bellek.task_add("Hafıza testlerini bitir")
        bellek.save("Hafıza ve bilgisayar kontrolü konuşuldu; bilgisayar kontrolü yarım kaldı", "episode", 2, "auto")
        p = bellek.profile_text()
        for s in ("kanka", "Fenerbahçeli", "JARVIS: hafıza", "Hafıza testlerini bitir", "yarım kaldı", "memory_search"):
            self.assertIn(s, p)
        self.assertLessEqual(len(p), 1900)

    def test_bos_hafiza_profili_bos(self):
        self.assertEqual(bellek.profile_text(), "")

    def test_ust_sinir_ve_dusuk_onem_temizligi(self):
        old = bellek.MAX_ACTIVE
        bellek.MAX_ACTIVE = 20
        try:
            vip, _ = bellek.save("Çok önemli bir bilgi", "fact", 5)
            for i in range(40):
                bellek.save(f"Önemsiz rastgele kayıt numara {i} qwerty{i}", "fact", 1)
            facts = bellek.list_items("fact", limit=100)
            self.assertLessEqual(len(facts), 20)
            self.assertIn(vip, [f["id"] for f in facts])                  # onemli kayit korunur
        finally:
            bellek.MAX_ACTIVE = old


class Araclar(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_arac_akisi(self):
        self.assertIn("kaydettim", bellek.memory_save("Gece kodlamayı sever", "preference"))
        self.assertIn("zaten", bellek.memory_save("Gece kodlamayı sever", "preference"))
        out = bellek.memory_search("kodlama")
        self.assertIn("Gece", out)
        rid = bellek.search("kodlama")[0]["id"]
        self.assertIn("Güncelledim", bellek.memory_manage("update", rid, "Gece kodlamayı çok sever"))
        self.assertIn("çok", bellek.memory_manage("list"))
        self.assertIn("sildim", bellek.memory_manage("forget", rid))
        self.assertIn("boş", bellek.memory_manage("list"))
        self.assertIn("Geri aldım", bellek.memory_manage("restore"))
        self.assertIn("ekledim", bellek.task_manage("add", "Raporu gönder"))
        self.assertIn("Raporu", bellek.task_manage("list"))
        self.assertIn("tamamlandı", bellek.task_manage("done", "rapor"))
        self.assertIn("kaydettim", bellek.project_tool("Xproje", "başladı"))

    def test_bos_arama_cokmez(self):
        self.assertIn("bulamadım", bellek.memory_search(""))
        self.assertIn("bulamadım", bellek.memory_search("ve ile bir"))

    def test_sql_enjeksiyonu_ve_garip_girdi(self):
        bellek.save("Normal kayıt burada")
        for q in ('"; DROP TABLE mem; --', "' OR 1=1 --", "AND OR NOT *", "(((", '""', "kayıt" * 200):
            bellek.memory_search(q)                                     # hata vermemeli
        self.assertEqual(len(bellek.list_items()), 1)


class Cikarim(unittest.TestCase):
    def setUp(self):
        fresh()
        self._orig = None

    def _mock(self, payload):
        from studio import llm
        self._orig = llm.ask_json
        llm.ask_json = lambda *a, **k: (payload, "test")

    def tearDown(self):
        if self._orig:
            from studio import llm
            llm.ask_json = self._orig

    def test_otomatik_cikarim_filtreler(self):
        self._mock({"maddeler": [
            {"tur": "preference", "metin": "Kaan kahveyi şekersiz içer", "onem": 4},
            {"tur": "fact", "metin": "Şifresi 12345", "onem": 5},                  # gizli: reddedilmeli
            {"tur": "fact", "metin": "şu an çok yorgun", "onem": 4},               # gecici: reddedilmeli
            {"tur": "fact", "metin": "Önemsiz bir şey", "onem": 1},               # dusuk onem
            {"tur": "task", "metin": "Cuma gününe kadar raporu bitir", "onem": 4}],
            "ozet": "Kaan kahve tercihini ve rapor görevini anlattı; rapor yarım kaldı."})
        turns = [{"r": "user", "t": "x", "at": 0}, {"r": "jarvis", "t": "y", "at": 0}]
        r = bellek.extract(turns)
        self.assertEqual(r["saved"], 2)
        self.assertTrue(r["summary"])
        kinds = sorted(i["kind"] for i in bellek.list_items())
        self.assertEqual(kinds, ["episode", "preference", "task"])

    def test_llm_yoksa_cokmez(self):
        self._mock(None)
        self.assertEqual(bellek.extract([{"r": "user", "t": "a", "at": 0}, {"r": "jarvis", "t": "b", "at": 0}])["saved"], 0)

    def test_kayit_hatasiz_ve_gizli_konusma_alinmaz(self):
        bellek._turns.clear()
        bellek._cur.update(role="", text="")
        bellek.note("user", "Benim şifrem hunter2 olsun")
        bellek.note("jarvis", "Tamam")
        bellek.note("user", "Merhaba")
        bellek.turn_end()
        texts = [t["t"] for t in bellek._turns]
        self.assertNotIn("Benim şifrem hunter2 olsun", texts)                     # gizli tur saklanmaz
        self.assertIn("Tamam", texts)
        bellek.note("kimse", "x")                                                  # gecersiz rol: sessizce yok sayilir
        bellek.note("user", None)                                                  # type: ignore[arg-type]


class Performans(unittest.TestCase):
    def test_olcum(self):
        fresh()
        t0 = time.perf_counter()
        for i in range(1500):
            bellek.save(f"Rastgele bilgi {i} konu{i % 50} kelime{i % 97} proje{i % 13}", "fact", 1 + i % 5)
        ins = (time.perf_counter() - t0) / 1500 * 1000
        t0 = time.perf_counter()
        for q in ("konu7 kelime3", "proje5", "bilgi 100", "kelime50 konu2"):
            for _ in range(25):
                bellek.search(q, limit=5)
        srch = (time.perf_counter() - t0) / 100 * 1000
        t0 = time.perf_counter()
        for _ in range(20):
            bellek.profile_text()
        prof = (time.perf_counter() - t0) / 20 * 1000
        res = {"kayit_ms": round(ins, 2), "arama_ms": round(srch, 2), "profil_ms": round(prof, 2), "kayit_sayisi": 1500}
        print("\nHAFIZA PERFORMANS:", res)
        with open(os.path.join(_TMP, "perf.json"), "w") as f:
            json.dump(res, f)
        self.assertLess(srch, 50)       # konusma gecikmesine etkisi yok sayilabilir
        self.assertLess(prof, 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
