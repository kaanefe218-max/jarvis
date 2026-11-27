"""Regresyon testleri: mevcut JARVIS'in (Gemini konusma, ses akisi, araclar) bozulmadigini denetler.

Calistirma:  python -m unittest discover -s tests -v      (ya da TEST_CALISTIR.bat)
Gercek mikrofon, ekran, Gemini agi ya da masaustu etkilesimi GEREKTIRMEZ.
"""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import ast
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JARVIS_SHORTS_NO_OPEN", "1")
# Testler gercek kullanici verisine (hafiza, performans/eylem gunlugu) DOKUNMAZ: gecici dosyalar
import tempfile  # noqa: E402
_TD = tempfile.mkdtemp(prefix="jarvis_reg_test_")
os.environ.setdefault("JARVIS_BELLEK_DB", os.path.join(_TD, "b.db"))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
os.environ.setdefault("JARVIS_BELLEK_PENDING", os.path.join(_TD, "pending.json"))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ.setdefault("JARVIS_PERF_FILE", os.path.join(_TD, "perf.jsonl"))
os.environ.setdefault("JARVIS_PCLOG_FILE", os.path.join(_TD, "pc.jsonl"))

ALLOWED_TYPES = {"OBJECT", "STRING", "INTEGER", "NUMBER", "BOOLEAN", "ARRAY"}
# Core icinde ozel islenen (HANDLERS'ta olmayan) araclar
CORE_SPECIAL = {"where_am_i", "crypto_lookup", "center_map", "zoom_map", "camera_on", "camera_off", "screen_look"}


def src(name: str) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class GeminiKonusmaKorundu(unittest.TestCase):
    """Gemini Live konusma altyapisinin kritik parcalari yerinde mi?"""

    @classmethod
    def setUpClass(cls):
        cls.j = src("jarvis.py")

    def test_dosyalar_derlenir(self):
        for fn in os.listdir(ROOT):
            if fn.endswith(".py"):
                ast.parse(src(fn), fn)

    def test_canli_baglanti_ve_ses_kodu(self):
        for marker in ("client.aio.live.connect", "send_realtime_input", "LiveConnectConfig",
                       "input_audio_transcription", "output_audio_transcription",
                       "context_window_compression", "session_resumption", "send_tool_response",
                       "class Core", "class App", "class Speaker", "class BargeGate", "class BargeDetector",
                       "def reopen_mic", "class MicStall"):
            self.assertIn(marker, self.j, f"jarvis.py'de beklenen parca yok: {marker}")

    def test_varsayilan_ayarlar(self):
        import jarvis
        d = jarvis.DEFAULTS
        self.assertEqual(d["api_version"], "v1alpha")
        self.assertEqual(d["voice"], "Charon")
        self.assertTrue(d["local_barge"])           # 2026-11-27: akilli kural gercek cihazda olculdu (test_araya_girme); eski detector kendini kesiyordu
        self.assertEqual(d["barge_rule"], "akilli")
        self.assertTrue(d["aec"])

    def test_arac_sonucu_gemini_e_donuyor(self):
        # Tum arac cagrilari araclar.run uzerinden gider (hata yakalamali)
        self.assertIn("araclar.run, fc.name, args", self.j)
        a = src("araclar.py")
        self.assertRegex(a, r"def run\(name: str, args: dict\) -> str:")
        self.assertIn("except Exception", a)

    def test_kisilik_ve_ozel_araclar(self):
        import jarvis
        p = jarvis.SYSTEM_PROMPT
        for s in ("Sen JARVIS'sin", "MAKARA", "kanka", "where_am_i", "zoom_map", "crypto_lookup", "AI Shorts Studio"):
            self.assertIn(s, p)
        for name in CORE_SPECIAL:
            self.assertIn(f'fc.name == "{name}"', self.j, f"Core'da ozel arac kaybolmus: {name}")


class AraclarTutarli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import araclar
        cls.a = araclar

    def test_isimler_benzersiz(self):
        names = [d["name"] for d in self.a.DECLARATIONS]
        dup = {n for n in names if names.count(n) > 1}
        self.assertFalse(dup, f"Ayni isimli araclar: {dup}")

    def test_semalar_gecerli(self):
        def walk(node, path):
            self.assertIn(node.get("type"), ALLOWED_TYPES, f"{path}: gecersiz tip {node.get('type')}")
            for k, v in (node.get("properties") or {}).items():
                walk(v, f"{path}.{k}")
            if node.get("type") == "ARRAY":
                self.assertIn("items", node, f"{path}: ARRAY icin items gerekli")
                walk(node["items"], path + "[]")
        for d in self.a.DECLARATIONS:
            self.assertTrue(re.fullmatch(r"[a-z][a-z0-9_]*", d["name"]), d["name"])
            self.assertTrue(d.get("description"), f"{d['name']}: aciklama yok")
            walk(d["parameters"], d["name"])
            for r in d["parameters"].get("required", []):
                self.assertIn(r, d["parameters"].get("properties", {}), f"{d['name']}: required {r} tanimsiz")

    def test_her_arac_isleyici_var(self):
        eksik = [d["name"] for d in self.a.DECLARATIONS
                 if d["name"] not in self.a.HANDLERS and d["name"] not in CORE_SPECIAL]
        self.assertFalse(eksik, f"Isleyicisi olmayan araclar: {eksik}")

    def test_mevcut_araclar_duruyor(self):
        for n in ("open_app", "open_website", "open_map", "remember", "forget", "make_reels", "get_weather",
                  "add_note", "set_timer", "set_reminder", "sys_info", "control_media", "confirm_action",
                  "make_shorts", "studio_make", "studio_analyze", "panel_open", "research_start"):
            self.assertIn(n, self.a.HANDLERS, f"mevcut arac kaybolmus: {n}")

    def test_bilinmeyen_arac_cokertmez(self):
        self.assertIn("yok", self.a.run("olmayan_arac", {}).lower())

    def test_hatali_arac_cokertmez(self):
        orig = self.a.HANDLERS.get("sys_info")
        self.a.HANDLERS["__patlayan"] = lambda **k: 1 / 0
        try:
            self.assertIn("hata", self.a.run("__patlayan", {}).lower())
        finally:
            self.a.HANDLERS.pop("__patlayan", None)
            assert orig is not None


class HataYalitimi(unittest.TestCase):
    """Yeni modullerden biri bozulsa bile JARVIS acilmali, diger araclar calismali."""

    CODE = r"""
import sys, json
for m in sys.argv[1].split(","):
    if m: sys.modules[m] = None          # import edilirse ImportError verir (modul bozukmus gibi)
sys.path.insert(0, sys.argv[2])
import araclar
names = [d["name"] for d in araclar.DECLARATIONS]
out = {"n": len(names), "sys": araclar.run("sys_info", {})[:20], "bilinmeyen": araclar.run("yok_boyle", {})[:20]}
import jarvis
out["prompt"] = isinstance(jarvis.memory_prompt(), str)
print(json.dumps(out, ensure_ascii=False))
"""

    def _run(self, blocked):
        p = subprocess.run([sys.executable, "-c", self.CODE, blocked, ROOT], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120, env={**os.environ, "JARVIS_BELLEK_NO_WORKER": "1"})
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        import json
        return json.loads(p.stdout.strip().splitlines()[-1])

    def test_tek_tek_ve_hepsi_bozuk(self):
        full = self._run("")["n"]
        # bellek bozukken is defteri (job_history) de kapanir: o da bellek.db kullanir (CORE REBUILD 2026-11-27)
        for blocked, lost in (("bellek", 6), ("pc", 12), ("router", 12), ("studio.voice", 13)):
            r = self._run(blocked)
            self.assertEqual(r["n"], full - lost, f"{blocked} bozukken arac sayisi")
            self.assertIn("Sistem durumu", r["sys"], blocked)
            self.assertIn("yok", r["bilinmeyen"].lower(), blocked)
            self.assertTrue(r["prompt"])
        r = self._run("bellek,pc,router,studio.voice")
        self.assertEqual(r["n"], full - 31)
        self.assertIn("Sistem durumu", r["sys"])


class SemaGeminiyeUygun(unittest.TestCase):
    def test_sdk_tum_arac_tanimlarini_kabul_eder(self):
        from google.genai import types
        import araclar
        cfg = types.LiveConnectConfig(response_modalities=["AUDIO"],
                                      tools=[{"function_declarations": araclar.DECLARATIONS}, {"google_search": {}}])
        fds = cfg.tools[0].function_declarations
        self.assertEqual(len(fds), len(araclar.DECLARATIONS))
        self.assertTrue(all(f.name and f.description for f in fds))


class MevcutOzelliklerCalisir(unittest.TestCase):
    def test_eski_hafiza_json_calisir(self):
        import hafiza
        self.assertTrue(callable(hafiza.prompt_text))
        self.assertIsInstance(hafiza.prompt_text(), str)

    def test_hava_notlar_sistem_ice_aktarilir(self):
        import hava, notlar, sistem  # noqa: F401
        self.assertIn("Sistem durumu", sistem.sys_info())

    def test_studio_ice_aktarilir(self):
        from studio import pipeline, voice  # noqa: F401


class SesAkisiTesti(unittest.TestCase):
    """Sahte mikrofon + sahte Gemini oturumuyla soz kesme / kuyruk testi (mevcut davranis)."""

    def test_akis(self):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "akis_sesi_testi.py")], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300)
        self.assertIn("HEPSI GECTI", p.stdout, p.stdout[-800:] + p.stderr[-400:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
