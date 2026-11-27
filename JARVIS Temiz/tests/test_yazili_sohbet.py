"""Yazili sohbet: Core.send_user_text (ayni Gemini oturumu), yerel API guvenligi, 'o raporu ac' belirsizligi, onay ayrimi."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TD = tempfile.mkdtemp(prefix="jarvis_yazili_")
for _k, _f in (("JARVIS_ANAHTAR_FILE", "anahtarlar.dpapi"), ("JARVIS_GEMINI_KEY_FILE", "anahtar.dpapi"),
               ("JARVIS_ANAHTAR_DURUM_FILE", "anahtar_durum.json"), ("JARVIS_YT_FILE", "youtube_kanal.dpapi"),
               ("JARVIS_YT_ANALIZ_FILE", "yt_analitik.json"), ("JARVIS_AJAN_FILE", "ajan_gecmisi.json"),
               ("JARVIS_ZAMANLI_FILE", "zamanli.json"), ("JARVIS_PROJE_DIR", "kanallar"), ("JARVIS_BELLEK_DB", "b.db"),
               ("JARVIS_BELLEK_PENDING", "pending.json"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
               ("JARVIS_SETTINGS_FILE", "ayar.json"), ("JARVIS_LOG_FILE", "j.log"), ("JARVIS_SOHBET_API_FILE", "sohbet_api.json")):
    os.environ.setdefault(_k, os.path.join(_TD, _f))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ["JARVIS_COKLU"] = "1"

import jarvis  # noqa: E402
import niyet  # noqa: E402
import onay  # noqa: E402
import sohbet_api  # noqa: E402


class FakeCore:
    """Gemini yerine: mesaj gelince bir arac cagrisi + cevap + tur sonu olaylari uretir."""

    def __init__(self, reply="Merhaba kanka!", tools=()):
        self.listeners = []
        self.session, self.model, self.muted = object(), "sahte", True
        self.reply, self.tools, self.sent = reply, list(tools), []

    def emit(self, kind, value=None):
        for fn in list(self.listeners):
            fn(kind, value)

    def send_user_text(self, text, source="yazi"):
        self.sent.append((text, source))

        def later():
            time.sleep(0.05)
            for t in self.tools:
                self.emit("tool", t)
            self.emit("text", ("jarvis", self.reply))
            self.emit("turn_end", None)
        threading.Thread(target=later, daemon=True).start()
        return None

    def new_chat(self):
        pass


def _req(port, path, body=None, token=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token is not None:
        h["X-Jarvis-Token"] = token
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                               headers=h, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class YerelAPI(unittest.TestCase):
    def setUp(self):
        self.core = FakeCore("Hava güneşli.", [("get_weather", {"location": "İstanbul"}, "14 derece")])
        self.api = sohbet_api.SohbetAPI(self.core)
        self.port = self.api.start()

    def tearDown(self):
        self.api.stop()

    def test_varsayilan_kapali(self):
        old = os.environ.pop("JARVIS_SOHBET_API", None)
        try:
            self.assertFalse(sohbet_api.enabled({}))
            self.assertTrue(sohbet_api.enabled({"sohbet_api": True}))
        finally:
            if old is not None:
                os.environ["JARVIS_SOHBET_API"] = old

    def test_mesaj_cevap_arac_sonuc_doner_ve_api_kaynagi(self):
        code, r = _req(self.port, "/api/mesaj", {"metin": "Yarın hava nasıl?"}, self.api.token)
        self.assertEqual(code, 200)
        self.assertTrue(r["tamam"])
        self.assertEqual(r["cevap"], "Hava güneşli.")
        self.assertEqual(r["araclar"], [{"ad": "get_weather", "args": {"location": "İstanbul"}, "sonuc": "14 derece"}])
        self.assertEqual(self.core.sent, [("Yarın hava nasıl?", "api")])
        self.assertEqual(self.core.listeners, [])              # dinleyici temizlendi

    def test_jeton_host_origin_govde_denetimi(self):
        self.assertEqual(_req(self.port, "/api/durum")[0], 401)
        self.assertEqual(_req(self.port, "/api/durum", token="yanlis")[0], 401)
        self.assertEqual(_req(self.port, "/api/durum", token=self.api.token)[0], 200)
        self.assertEqual(_req(self.port, "/api/durum", token=self.api.token, headers={"Host": "kotu.example"})[0], 403)
        self.assertEqual(_req(self.port, "/api/mesaj", {"metin": "x"}, self.api.token, {"Origin": "http://evil"})[0], 403)
        self.assertEqual(_req(self.port, "/api/mesaj", {"metin": "x" * 9000}, self.api.token)[0], 413)
        self.assertEqual(_req(self.port, "/api/mesaj", {"metin": "  "}, self.api.token)[0], 400)

    def test_yalniz_yerel_adrese_baglanir_ve_bilgi_dosyasi(self):
        self.assertEqual(self.api.httpd.server_address[0], "127.0.0.1")
        info = json.loads(Path(os.environ["JARVIS_SOHBET_API_FILE"]).read_text(encoding="utf-8"))
        self.assertEqual((info["port"], info["token"]), (self.port, self.api.token))
        send, durum, _yeni = sohbet_api.client(Path(os.environ["JARVIS_SOHBET_API_FILE"]))
        self.assertEqual(durum()["model"], "sahte")
        self.assertEqual(send("selam")["cevap"], "Hava güneşli.")


class FakeSession:
    def __init__(self):
        self.got = []

    async def send_client_content(self, turns=None, turn_complete=False):
        self.got.append((turns, turn_complete))


class CoreYaziliMesaj(unittest.TestCase):
    def setUp(self):
        import queue
        self.core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.core.session, self.core._loop = FakeSession(), self.loop

    def tearDown(self):
        self.loop.call_soon_threadsafe(self.loop.stop)

    def test_ayni_oturuma_kullanici_metni_gider(self):
        seen = []
        self.core.listeners.append(lambda k, v: seen.append((k, v)))
        self.assertIsNone(self.core.send_user_text("Merhaba"))
        turns, done = self.core.session.got[0]
        self.assertTrue(done)
        self.assertEqual((turns.role, turns.parts[0].text), ("user", "Merhaba"))
        self.assertIn(("text", ("user", "Merhaba")), seen)

    def test_yazi_onay_sayilmaz_ama_niyet_gorur(self):
        self.core.send_user_text("evet onaylıyorum yayınla")
        self.assertNotIn("onaylıyorum", onay.recent(wait=0, seconds=30))   # yayin/silme onayi yaziyla verilemez
        self.assertIn("onaylıyorum", niyet.last_user_text())
        self.core.send_user_text("merhaba")
        self.assertEqual(niyet.classify(niyet.last_user_text()), "selam")  # selamda is araclari engellenir

    def test_baglanti_yoksa_neden_doner(self):
        self.core.session = None
        self.assertIn("bağlantı", self.core.send_user_text("selam"))


class RaporAcma(unittest.TestCase):
    def setUp(self):
        import isdefteri
        self.d = Path(tempfile.mkdtemp(prefix="rapor_"))
        self.isd = isdefteri
        import bellek
        bellek.close()                                       # her test kendi bos veritabaninda (tam pakette baska testler DB'yi degistirir)
        bellek.DB_PATH = Path(_TD) / f"rapor{time.time_ns()}.db"
        isdefteri._ready = False
        os.environ["JARVIS_NO_OPEN"] = "1"

    def tearDown(self):
        os.environ.pop("JARVIS_NO_OPEN", None)

    def _job(self, name, goal):
        f = self.d / name
        f.write_text("rapor içeriği " * 20, encoding="utf-8")
        j = self.isd.start("arastirma", goal)
        self.assertTrue(self.isd.finish(j, [str(f)], summary=goal)["ok"])
        return j, f

    def test_tek_rapor_varsa_acar(self):
        _j, f = self._job("ai.md", "yapay zeka raporu")
        self.assertEqual(self.isd.job_history("open"), f"Açtım: {f}")

    def test_birden_cok_rapor_varsa_tahmin_etmez_soru_sordurur(self):
        self._job("ai.md", "yapay zeka raporu")
        j2, f2 = self._job("kuantum.md", "kuantum raporu")
        r = self.isd.job_history("open")
        self.assertIn("HANGİSİ BELİRSİZ", r)
        self.assertNotIn("Açtım", r)
        self.assertIn("HANGİSİ BELİRSİZ", self.isd.job_history("open", query="rapor"))   # yalniz tur sozcugu: yine belirsiz
        self.assertEqual(self.isd.job_history("open", query="yapay zeka"), f"Açtım: {self.d / 'ai.md'}")  # eski is de bulunur
        self.assertEqual(self.isd.job_history("open", query="kuantum"), f"Açtım: {f2}")
        self.assertEqual(self.isd.job_history("open", id=j2), f"Açtım: {f2}")    # konusmada belirlenmisse id ile acar

    def test_dosya_yoksa_soyler(self):
        _j, f = self._job("ai.md", "yapay zeka raporu")
        f.unlink()
        self.assertIn("bulunamadı", self.isd.job_history("open"))


class YerelSaat(unittest.TestCase):
    def test_yerel_saat_ve_dilim(self):
        import araclar
        import zaman
        now = time.mktime((2026, 11, 28, 18, 24, 0, 0, 0, -1))
        r = zaman.get_time(now)
        self.assertIn("28 Kasım 2026 Cumartesi, saat 18:24", r)
        self.assertIn("UTC", r)                                   # dilim belirtilir ama "UTC'ye gore" saat soylenmez
        self.assertIn("get_time", araclar.HANDLERS)
        self.assertIn("get_time", niyet.GREET_OK)


if __name__ == "__main__":
    unittest.main()
