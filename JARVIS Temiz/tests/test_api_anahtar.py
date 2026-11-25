"""API Anahtarlari: sifreli saklama (anahtarlar.py) ve panel sekmesi (panel/m_api.py). Gercek AppData'ya DOKUNMAZ."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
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

import anahtar_dogrula  # noqa: E402
import anahtarlar  # noqa: E402

SECRET = "sk-test-ABCDEF1234567890xyz"
ENV_NAMES = [c["env"] for c in anahtarlar.CATALOG]


class Temel(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="jarvis_api_test_"))
        env = {k: "" for k in ENV_NAMES}
        self.patches = [mock.patch.dict(os.environ, env),
                        mock.patch.object(anahtarlar, "STORE", self.td / "anahtarlar.dpapi"),
                        mock.patch.object(anahtarlar, "GEMINI_FILE", self.td / "anahtar.dpapi"),
                        mock.patch.object(anahtarlar, "DURUM_FILE", self.td / "durum.json"),
                        # varsayilan: ag YOK (testler gercek servislere gitmesin); dogrulama testleri kendi sahtesini koyar
                        mock.patch.object(anahtar_dogrula, "_http", side_effect=OSError("ag yok (test)"))]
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

    def test_katalog_tutarli_ve_yalniz_gemini_llm(self):
        envs = [c["env"] for c in anahtarlar.CATALOG]
        self.assertEqual(len(envs), len(set(envs)))                                 # ortam degiskenleri benzersiz
        self.assertGreaterEqual(len(anahtarlar.CATALOG), 20)
        for c in anahtarlar.CATALOG:
            self.assertIn(c["group"], anahtarlar.GROUPS, c["id"])
            self.assertTrue(c["name"] and c["use"] and c["free"], c["id"])
            self.assertTrue(c["url"].startswith("https://"), c["id"])
        for g in anahtarlar.GROUPS:                                                 # bos grup yok
            self.assertTrue([c for c in anahtarlar.CATALOG if c["group"] == g], g)
        blob = " ".join(envs + [c["name"].lower() for c in anahtarlar.CATALOG]).lower()
        for llm in ("openai", "groq", "anthropic", "ollama", "mistral", "deepseek"):  # karar: beyin yalnizca Gemini
            self.assertNotIn(llm, blob)

    def test_her_servis_kaydedilip_okunur(self):
        for c in anahtarlar.CATALOG:
            if c["id"] == "gemini":
                continue
            val = f"{c['id']}-ABCDEF123456:xyz"
            anahtarlar.set_key(c["id"], val)
            self.assertEqual(anahtarlar.get(c["id"]), val, c["id"])
        self.assertEqual(anahtarlar.summary()["have"], len(anahtarlar.CATALOG) - 1)
        for c in anahtarlar.CATALOG:
            if c["id"] != "gemini":
                self.assertTrue(anahtarlar.delete_key(c["id"]))
        self.assertEqual(anahtarlar.summary()["have"], 0)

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
        from panel.m_api import ApiModule
        self.auto_patch = mock.patch.object(ApiModule, "AUTO_VERIFY", False)
        self.auto_patch.start()
        PanelTestBase.setUp(self)
        self.m = self.mod("apis")

    def tearDown(self):
        PanelTestBase.tearDown(self)
        self.auto_patch.stop()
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
        self.assertNotEqual(self.panel.last_msg["apis"][1], "ok")                   # kaydetmek 'tamam' demek DEGIL
        self.settle()                                                                # dogrulama (ag yok) bitti
        self.assertIn("doğrulanamadı", self.panel.last_msg["apis"][0])
        self.assertNotIn(SECRET, self.panel.last_msg["apis"][0])
        self.assertIn(f"1 / {len(anahtarlar.CATALOG)}", self.m.sum_lbl.cget("text"))

    def test_gruplar_baslik_olarak_gorunur(self):
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                if ch.winfo_class() == "Label":
                    texts.append(ch.cget("text"))
                walk(ch)
        walk(self.m.frame)
        for g in anahtarlar.GROUPS:
            self.assertIn(f"◢ {g.upper()}", texts, g)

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

    # ---- dogrulama: onaylamaz, gecersizse GEÇERSİZ / doğrulanamadı der
    def _kaydet(self, sid, status, body="{}", headers=None):
        with mock.patch.object(anahtar_dogrula, "_http", return_value=(status, headers or {}, body)):
            self.m.vars[sid].set(SECRET)
            self.m.invoke(f"save_{sid}")
            self.settle()

    def test_gecersiz_anahtar_GECERSIZ_der_ve_yesil_olmaz(self):
        from panel.theme import BAD
        self._kaydet("pexels", 401, "{}")
        lab = self.m.state_lbl["pexels"]
        self.assertIn("GEÇERSİZ", lab.cget("text"))
        self.assertEqual(str(lab.cget("fg")), BAD)
        self.assertNotIn("✔", lab.cget("text"))
        self.assertEqual(self.panel.last_msg["apis"][1], "err")
        self.assertIn("GEÇERSİZ", self.panel.last_msg["apis"][0])
        self.assertEqual(self.panel.statuses["apis"][0], "warn")                     # menu noktasi da uyarir
        self.assertIn("GEÇERSİZ: 1", self.m.sum_lbl.cget("text"))
        self.assertEqual(anahtarlar.source("pexels"), "kayit")                       # kaydedildi ama GECERLI sayilmaz
        self.assertEqual(anahtarlar.status("pexels")["state"], "gecersiz")

    def test_gecerli_anahtar_dogrulandi_yazar(self):
        from panel.theme import GOOD
        self._kaydet("pexels", 200, "{}")
        lab = self.m.state_lbl["pexels"]
        self.assertIn("✔ Doğrulandı", lab.cget("text"))
        self.assertEqual(str(lab.cget("fg")), GOOD)
        self.assertEqual(self.panel.last_msg["apis"][1], "ok")

    def test_dogrulanamayan_anahtar_dogrulanamadi_der(self):
        from panel.theme import WARN
        self._kaydet("pexels", 429, "{}")
        lab = self.m.state_lbl["pexels"]
        self.assertIn("Doğrulanamadı", lab.cget("text"))
        self.assertNotIn("✔", lab.cget("text"))
        self.assertEqual(str(lab.cget("fg")), WARN)
        self.assertEqual(self.panel.last_msg["apis"][1], "warn")

    def test_dogrulanmamis_kayitli_anahtar_yesil_degil(self):
        anahtarlar.set_key("pexels", SECRET)
        self.m._paint_all()
        self.assertIn("Henüz doğrulanmadı", self.m.state_lbl["pexels"].cget("text"))
        self.assertNotIn("✔", self.m.state_lbl["pexels"].cget("text"))

    def test_yeni_anahtar_eski_dogrulamayi_siler(self):
        self._kaydet("pexels", 401, "{}")
        self.assertEqual(anahtarlar.status("pexels")["state"], "gecersiz")
        anahtarlar.set_key("pexels", SECRET + "2")
        self.assertIsNone(anahtarlar.status("pexels"))

    def test_dogrula_dugmesi_ve_hepsini_dogrula(self):
        anahtarlar.set_key("pexels", SECRET)
        anahtarlar.set_key("finnhub", SECRET + "x")

        def fake(method, url, headers=None, data=None, timeout=12):
            return (401, {}, "{}") if "pexels" in url else (200, {}, "{}")
        with mock.patch.object(anahtar_dogrula, "_http", side_effect=fake):
            self.m.invoke("verify_all")
            self.settle()
        self.assertEqual(anahtarlar.status("pexels")["state"], "gecersiz")
        self.assertEqual(anahtarlar.status("finnhub")["state"], "gecerli")
        self.assertIn("Geçersiz: Pexels", self.panel.last_msg["apis"][0])
        self.assertEqual(self.panel.last_msg["apis"][1], "err")
        with mock.patch.object(anahtar_dogrula, "_http", return_value=(200, {}, "{}")):
            self.m.invoke("verify_pexels")
            self.settle()
        self.assertEqual(anahtarlar.status("pexels")["state"], "gecerli")

    def test_kayit_yokken_dogrula_uyarir(self):
        self.m.invoke("verify_pexels")
        self.assertEqual(self.panel.last_msg["apis"][1], "warn")
        self.m.invoke("verify_all")
        self.assertIn("yok", self.panel.last_msg["apis"][0])

    def test_sekme_acilinca_dogrulanmamislar_kendiliginden_dogrulanir(self):
        anahtarlar.set_key("pexels", SECRET)
        anahtarlar.set_key("finnhub", SECRET + "x")
        with mock.patch.object(anahtar_dogrula, "_http", return_value=(200, {}, "{}")):
            self.m.AUTO_VERIFY = True
            self.m._auto_done = False
            self.m.on_show()
            self.settle()
            self.assertEqual(anahtarlar.status("pexels")["state"], "gecerli")
            n = anahtar_dogrula._http.call_count
            self.m.on_show()                                                          # ikinci acilis: tekrar sormaz
            self.settle()
            self.assertEqual(anahtar_dogrula._http.call_count, n)


class Dogrulama(Temel):
    """anahtar_dogrula.check: her servis icin yanit yorumlama. Ag YOK (sahte _http)."""

    def run_check(self, sid, status=200, body="{}", headers=None, other=""):
        seen = {}

        def fake(method, url, headers_=None, data=None, timeout=12):
            seen.update(method=method, url=url, headers=headers_ or {}, data=data)
            return status, headers or {}, body
        with mock.patch.object(anahtar_dogrula, "_http", side_effect=fake):
            return anahtar_dogrula.check(sid, SECRET, other), seen

    def test_her_servisin_dogrulayicisi_var_ve_https(self):
        for c in anahtarlar.CATALOG:
            if c["id"].startswith("spotify"):
                continue
            self.assertIn(c["id"], anahtar_dogrula.BUILDERS, c["id"])
            method, url, headers, data, judge = anahtar_dogrula.BUILDERS[c["id"]](SECRET)
            self.assertTrue(url.startswith("https://"), c["id"])                      # anahtar acik metin gitmesin
            self.assertIn(method, ("GET", "POST"))
        self.assertFalse(set(anahtar_dogrula.BUILDERS) - {c["id"] for c in anahtarlar.CATALOG})

    def test_genel_kurallar(self):
        for sid in ("finnhub", "gnews", "tavily", "pexels", "elevenlabs", "openroute", "telegram", "tmdb", "nasa",
                    "footballdata", "coingecko", "pixabay"):
            self.assertEqual(self.run_check(sid, 200)[0][0], "gecerli", sid)
            self.assertEqual(self.run_check(sid, 401)[0][0], "gecersiz", sid)
            self.assertEqual(self.run_check(sid, 429)[0][0], "dogrulanamadi", sid)
            self.assertEqual(self.run_check(sid, 503)[0][0], "dogrulanamadi", sid)

    def test_ag_yoksa_dogrulanamadi_ve_anahtar_sizmaz(self):
        with mock.patch.object(anahtar_dogrula, "_http", side_effect=OSError(f"baglanti kurulamadi key={SECRET}")):
            state, detail = anahtar_dogrula.check("pexels", SECRET)
        self.assertEqual(state, "dogrulanamadi")
        self.assertNotIn(SECRET, detail)
        self.assertEqual(anahtar_dogrula.check("pexels", "")[0], "dogrulanamadi")           # kayit yok
        self.assertEqual(anahtar_dogrula.check("yok_servis", SECRET)[0], "dogrulanamadi")

    def test_beklenmeyen_hata_cokmez(self):
        with mock.patch.object(anahtar_dogrula, "_http", side_effect=RuntimeError(SECRET)):
            state, detail = anahtar_dogrula.check("pexels", SECRET)
        self.assertEqual(state, "dogrulanamadi")
        self.assertNotIn(SECRET, detail)

    def test_gemini_ve_google(self):
        self.assertEqual(self.run_check("gemini", 200)[0][0], "gecerli")
        bad = '{"error": {"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}'
        self.assertEqual(self.run_check("gemini", 400, bad)[0][0], "gecersiz")
        self.assertEqual(self.run_check("youtube", 400, '{"error":{"errors":[{"reason":"keyInvalid"}],'
                                        '"message":"API key not valid. Please pass a valid API key."}}')[0][0], "gecersiz")
        state, detail = self.run_check("youtube", 403, '{"error":{"status":"PERMISSION_DENIED","message":'
                                       '"YouTube Data API v3 has not been used in project 1 before or it is disabled."}}')[0]
        self.assertEqual(state, "dogrulanamadi")
        self.assertIn("etkin", detail)

    def test_alpha_vantage_govdeden_karar(self):
        self.assertEqual(self.run_check("alphavantage", 200, '{"Global Quote": {"01. symbol": "IBM"}}')[0][0], "gecerli")
        self.assertEqual(self.run_check("alphavantage", 200, '{"Error Message": "the parameter apikey is invalid or '
                                        'missing."}')[0][0], "gecersiz")
        self.assertEqual(self.run_check("alphavantage", 200, '{"Information": "Thank you... standard API rate limit is '
                                        '25 requests per day"}')[0][0], "dogrulanamadi")

    def test_openweather_yeni_anahtar_notu(self):
        state, detail = self.run_check("openweather", 401)[0]
        self.assertEqual(state, "gecersiz")
        self.assertIn("etkinleşmemiş", detail)

    def test_elevenlabs_izin_eksik_ama_anahtar_gecerli(self):
        self.assertEqual(self.run_check("elevenlabs", 401, '{"detail":{"status":"missing_permissions"}}')[0][0], "gecerli")
        self.assertEqual(self.run_check("elevenlabs", 401, '{"detail":{"status":"invalid_api_key"}}')[0][0], "gecersiz")

    def test_aviationstack_hata_kodlari(self):
        ok = '{"pagination": {}, "data": []}'
        self.assertEqual(self.run_check("aviationstack", 200, ok)[0][0], "gecerli")
        self.assertEqual(self.run_check("aviationstack", 200, '{"error":{"code":"invalid_access_key"}}')[0][0], "gecersiz")
        self.assertEqual(self.run_check("aviationstack", 200, '{"error":{"code":"https_access_restricted"}}')[0][0],
                         "dogrulanamadi")

    def test_github_yazma_yetkisi_uyarisi(self):
        (state, detail), _ = self.run_check("github", 200, "{}", {"x-oauth-scopes": "repo, read:user"})
        self.assertEqual(state, "gecerli")
        self.assertIn("yazma", detail)
        (state, detail), _ = self.run_check("github", 200, "{}", {"x-oauth-scopes": "read:user"})
        self.assertEqual((state, detail), ("gecerli", ""))
        self.assertEqual(self.run_check("github", 401)[0][0], "gecersiz")

    def test_tmdb_v4_jetonu_bearer_ile(self):
        jwt = "eyJhbGciOiJIUzI1NiJ9.abc.def"
        with mock.patch.object(anahtar_dogrula, "_http", return_value=(200, {}, "{}")) as h:
            self.assertEqual(anahtar_dogrula.check("tmdb", jwt)[0], "gecerli")
        self.assertEqual(h.call_args[0][2]["Authorization"], "Bearer " + jwt)
        self.assertNotIn(jwt, h.call_args[0][1])                                    # jeton adrese yazilmaz

    def test_spotify_cift_gerekir(self):
        self.assertEqual(self.run_check("spotify_id", 200, '{"access_token": "x"}', other="secret1234")[0][0], "gecerli")
        self.assertEqual(self.run_check("spotify_secret", 200, '{"access_token": "x"}', other="client1234")[0][0], "gecerli")
        self.assertEqual(self.run_check("spotify_id", 400, '{"error": "invalid_client"}', other="secret1234")[0][0], "gecersiz")
        state, detail = self.run_check("spotify_id", 200, "{}", other="")[0]
        self.assertEqual(state, "dogrulanamadi")
        self.assertIn("birlikte", detail)

    def test_track17_kodlari(self):
        self.assertEqual(self.run_check("track17", 200, '{"code": 0, "data": {}}')[0][0], "gecerli")
        self.assertEqual(self.run_check("track17", 401)[0][0], "gecersiz")
        self.assertEqual(self.run_check("track17", 200, '{"code": 1, "data": {}}')[0][0], "dogrulanamadi")


class DogrulamaDeposu(Temel):
    def setUp(self):
        super().setUp()
        self.http = mock.patch.object(anahtar_dogrula, "_http", return_value=(200, {}, "{}"))
        self.http.start()

    def tearDown(self):
        self.http.stop()
        super().tearDown()

    def test_sonuc_saklanir_anahtar_degil(self):
        anahtarlar.set_key("pexels", SECRET)
        self.assertIsNone(anahtarlar.status("pexels"))
        res = anahtarlar.verify("pexels")
        self.assertEqual(res["state"], "gecerli")
        self.assertEqual(anahtarlar.status("pexels")["state"], "gecerli")
        raw = anahtarlar.DURUM_FILE.read_text(encoding="utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("gecerli", raw)

    def test_anahtar_degisince_ve_silinince_sonuc_gider(self):
        anahtarlar.set_key("pexels", SECRET)
        anahtarlar.verify("pexels")
        anahtarlar.set_key("pexels", SECRET + "y")
        self.assertIsNone(anahtarlar.status("pexels"))
        anahtarlar.verify("pexels")
        anahtarlar.delete_key("pexels")
        self.assertIsNone(anahtarlar.status("pexels"))

    def test_kayit_yokken_durum_yazilmaz(self):
        self.assertEqual(anahtarlar.verify("pexels")["state"], "dogrulanamadi")
        self.assertFalse(anahtarlar.DURUM_FILE.exists())
        self.assertIsNone(anahtarlar.status("pexels"))

    def test_ortam_degiskeni_de_dogrulanir(self):
        with mock.patch.dict(os.environ, {"PEXELS_API_KEY": "env-key-123456"}):
            self.assertEqual(anahtarlar.verify("pexels")["state"], "gecerli")
            self.assertEqual(anahtarlar.status("pexels")["state"], "gecerli")

    def test_bozuk_durum_dosyasi_cokmez(self):
        anahtarlar.set_key("pexels", SECRET)
        anahtarlar.DURUM_FILE.write_text("{bozuk", encoding="utf-8")
        self.assertIsNone(anahtarlar.status("pexels"))
        anahtarlar.DURUM_FILE.write_text('{"pexels": {"state": "uydurma"}}', encoding="utf-8")
        self.assertIsNone(anahtarlar.status("pexels"))

    def test_spotify_biri_degisince_ikisinin_durumu_silinir(self):
        anahtarlar.set_key("spotify_id", "client-id-1234")
        anahtarlar.set_key("spotify_secret", "client-secret-1234")
        anahtarlar.verify_all()
        self.assertIsNotNone(anahtarlar.status("spotify_id"))
        anahtarlar.set_key("spotify_secret", "client-secret-5678")
        self.assertIsNone(anahtarlar.status("spotify_id"))
        self.assertIsNone(anahtarlar.status("spotify_secret"))

    def test_verify_all_yalniz_kayitlilari_ve_istenirse_dogrulanmamislari(self):
        anahtarlar.set_key("pexels", SECRET)
        anahtarlar.set_key("finnhub", SECRET + "z")
        self.assertEqual(set(anahtarlar.verify_all()), {"pexels", "finnhub"})
        self.assertEqual(anahtarlar.verify_all(only_missing=True), {})

    def test_reels_ve_katalogda_kullanim_isareti(self):
        used = {c["id"] for c in anahtarlar.CATALOG if c["used"]}
        self.assertTrue({"gemini", "pexels", "pixabay"} <= used)


if __name__ == "__main__":
    unittest.main(verbosity=2)
