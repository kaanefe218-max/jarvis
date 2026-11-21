"""API Anahtarlari: sifreli saklama (anahtarlar.py) ve panel sekmesi (panel/m_api.py). Gercek AppData'ya DOKUNMAZ."""
import os
import sys
import tempfile
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (env yalitimi + GUI temeli)
from test_panel import PanelTestBase  # noqa: E402

import anahtarlar  # noqa: E402

SECRET = "sk-test-ABCDEF1234567890xyz"
ENV_NAMES = [c["env"] for c in anahtarlar.CATALOG]


class Temel(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="jarvis_api_test_"))
        env = {k: "" for k in ENV_NAMES}
        self.patches = [mock.patch.dict(os.environ, env),
                        mock.patch.object(anahtarlar, "STORE", self.td / "anahtarlar.dpapi"),
                        mock.patch.object(anahtarlar, "GEMINI_FILE", self.td / "anahtar.dpapi")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()


class Depo(Temel):
    def test_katalog_gemini_zorunlu_digerleri_istege_bagli(self):
        ids = [c["id"] for c in anahtarlar.services()]
        self.assertEqual(ids[0], "gemini")
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([c["id"] for c in anahtarlar.services() if c["required"]], ["gemini"])
        for c in anahtarlar.services():
            for k in ("name", "env", "url", "use", "free"):
                self.assertTrue(c[k], (c["id"], k))
            self.assertTrue(c["url"].startswith("https://"))

    def test_kaydet_oku_sil(self):
        self.assertEqual(anahtarlar.source("finnhub"), "yok")
        anahtarlar.set_key("finnhub", "  " + SECRET + "\n")
        self.assertEqual(anahtarlar.source("finnhub"), "kayit")
        self.assertEqual(anahtarlar.get("finnhub"), SECRET)
        self.assertTrue(anahtarlar.delete_key("finnhub"))
        self.assertEqual(anahtarlar.get("finnhub"), "")
        self.assertFalse(anahtarlar.delete_key("finnhub"))

    def test_dosyada_acik_metin_yok(self):
        anahtarlar.set_key("pexels", SECRET)
        raw = anahtarlar.STORE.read_bytes()
        self.assertNotIn(SECRET.encode(), raw)
        self.assertNotIn(b"pexels", raw)

    def test_birden_cok_servis_birbirini_bozmaz(self):
        anahtarlar.set_key("finnhub", SECRET + "1")
        anahtarlar.set_key("pexels", SECRET + "2")
        anahtarlar.delete_key("finnhub")
        self.assertEqual(anahtarlar.get("pexels"), SECRET + "2")

    def test_ortam_degiskeni_onceliklidir(self):
        anahtarlar.set_key("finnhub", SECRET)
        with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": "env-key-123456"}):
            self.assertEqual(anahtarlar.source("finnhub"), "env")
            self.assertEqual(anahtarlar.get("finnhub"), "env-key-123456")
        self.assertEqual(anahtarlar.get("finnhub"), SECRET)

    def test_gemini_durumu_dosya_ve_ortamdan_okunur(self):
        self.assertEqual(anahtarlar.source("gemini"), "yok")
        self.assertEqual(anahtarlar.summary()["missing_required"], ["gemini"])
        anahtarlar.GEMINI_FILE.write_bytes(anahtarlar._dpapi(b"gemini-key-abcdef", decrypt=False))
        self.assertEqual(anahtarlar.source("gemini"), "kayit")
        self.assertEqual(anahtarlar.get("gemini"), "gemini-key-abcdef")
        self.assertEqual(anahtarlar.summary()["missing_required"], [])
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "from-env-123456"}):
            self.assertEqual(anahtarlar.source("gemini"), "env")

    def test_gemini_buradan_yazilmaz_silinmez(self):
        with self.assertRaises(anahtarlar.KeyError_):
            anahtarlar.set_key("gemini", SECRET)
        with self.assertRaises(anahtarlar.KeyError_):
            anahtarlar.delete_key("gemini")

    def test_gecersiz_girdiler_reddedilir(self):
        for bad in ("", "   ", "kisa", "iki kelime burada", "a" * 401, "anahtar-ğüşiö-123456"):
            with self.assertRaises(anahtarlar.KeyError_, msg=repr(bad)):
                anahtarlar.set_key("finnhub", bad)
        with self.assertRaises(anahtarlar.KeyError_):
            anahtarlar.set_key("yok-boyle-servis", SECRET)
        self.assertEqual(anahtarlar.source("finnhub"), "yok")
        self.assertEqual(anahtarlar.clean('"quoted-key-123456"'), "quoted-key-123456")

    def test_bozuk_dosya_cokmez_ve_ustune_yazilir(self):
        anahtarlar.STORE.write_bytes(b"bu sifreli degil, bozuk")
        self.assertEqual(anahtarlar.get("finnhub"), "")
        anahtarlar.set_key("finnhub", SECRET)
        self.assertEqual(anahtarlar.get("finnhub"), SECRET)

    def test_maske_son_dort_karakteri_gosterir(self):
        m = anahtarlar.mask(SECRET)
        self.assertTrue(m.endswith(SECRET[-4:]))
        self.assertNotIn(SECRET[:-4], m)
        self.assertNotIn("1234", anahtarlar.mask("kisa12345678"))
        self.assertEqual(anahtarlar.mask(""), "")


class Sekme(Temel, PanelTestBase):
    """Panel sekmesi. (Temel.setUp ile PanelTestBase.setUp birlikte calisir.)"""

    def setUp(self):
        Temel.setUp(self)
        PanelTestBase.setUp(self)
        self.m = self.mod("apis")

    def tearDown(self):
        PanelTestBase.tearDown(self)
        Temel.tearDown(self)

    def test_her_servis_icin_kart_ve_durum(self):
        self.assertEqual(set(self.m.state_lbl), {c["id"] for c in anahtarlar.CATALOG})
        self.assertIn("EKSİK", self.m.state_lbl["gemini"].cget("text"))
        self.assertIn("eklenmedi", self.m.state_lbl["finnhub"].cget("text"))
        self.assertEqual(self.panel.statuses["apis"][0], "warn")                 # zorunlu anahtar eksik

    def test_kaydet_alani_temizler_ve_maskeli_gosterir(self):
        self.m.vars["finnhub"].set(SECRET)
        self.m.invoke("save_finnhub")
        self.assertEqual(anahtarlar.get("finnhub"), SECRET)
        self.assertEqual(self.m.vars["finnhub"].get(), "")                          # ekranda kalmaz
        shown = self.m.state_lbl["finnhub"].cget("text")
        self.assertIn("Kayıtlı", shown)
        self.assertNotIn(SECRET, shown)
        msg = self.panel.last_msg["apis"][0]
        self.assertNotIn(SECRET, msg)
        self.assertEqual(self.panel.last_msg["apis"][1], "ok")
        self.assertIn("1 / 6", self.m.sum_lbl.cget("text"))

    def test_giris_alani_maskeli(self):
        found = []

        def walk(w):
            for ch in w.winfo_children():
                if ch.winfo_class() == "Entry":
                    found.append(ch.cget("show"))
                walk(ch)
        walk(self.m.frame)
        self.assertEqual(len(found), len(anahtarlar.CATALOG) - 1)                  # gemini'nin giris alani yok
        self.assertTrue(all(s == "•" for s in found), found)

    def test_gecersiz_anahtar_uyari_verir_kaydetmez(self):
        self.m.vars["pexels"].set("iki kelime ama uzun")
        self.m.invoke("save_pexels")
        self.assertEqual(self.panel.last_msg["apis"][1], "warn")
        self.assertEqual(anahtarlar.source("pexels"), "yok")

    def test_sil_onayla_calisir_onaysiz_silmez(self):
        anahtarlar.set_key("pexels", SECRET)
        self.m._paint_all()
        self.confirm_mock.return_value = False
        self.m.invoke("del_pexels")
        self.assertEqual(anahtarlar.source("pexels"), "kayit")
        self.confirm_mock.return_value = True
        self.m.invoke("del_pexels")
        self.assertEqual(anahtarlar.source("pexels"), "yok")
        self.m.invoke("del_pexels")                                                # kayit yok: uyari
        self.assertEqual(self.panel.last_msg["apis"][1], "warn")

    def test_ortam_degiskeninden_gelen_silinmez(self):
        with mock.patch.dict(os.environ, {"PEXELS_API_KEY": "env-key-123456"}):
            self.m._paint_all()
            self.assertIn("Ortam", self.m.state_lbl["pexels"].cget("text"))
            self.m.invoke("del_pexels")
            self.assertIn("ortam", self.panel.last_msg["apis"][0])

    def test_gemini_degistir_mevcut_diyalogu_acar(self):
        self.m.invoke("change_gemini")
        self.assertIn("key", self.app.calls)

    def test_anahtari_al_dogru_adresi_acar(self):
        with mock.patch.object(webbrowser, "open") as op:
            for c in anahtarlar.CATALOG:
                self.m.invoke(f"get_{c['id']}")
            self.assertEqual([a.args[0] for a in op.call_args_list], [c["url"] for c in anahtarlar.CATALOG])

    def test_eksikleri_kopyala_anahtar_icermez(self):
        anahtarlar.set_key("finnhub", SECRET)
        self.m.invoke("copy_missing")
        clip = self.root.clipboard_get()
        self.assertIn("Gemini", clip)
        self.assertIn("GEREKLİ", clip)
        self.assertIn("https://", clip)
        self.assertNotIn("Finnhub", clip)                                          # kayitli olan listede yok
        self.assertNotIn(SECRET, clip)

    def test_hepsi_tamamsa_durum_ok(self):
        anahtarlar.GEMINI_FILE.write_bytes(anahtarlar._dpapi(b"gemini-key-abcdef", decrypt=False))
        self.m._paint_all()
        self.assertEqual(self.panel.statuses["apis"][0], "ok")

    def test_menude_ve_sesli_ac_listesinde(self):
        self.assertIn("apis", self.panel.rows)
        self.assertIs(self.panel.by_id["apis"], self.m)


if __name__ == "__main__":
    unittest.main(verbosity=2)
