"""Gorev yurutucu: sahte claude CLI ile limit -> bekle -> yeniden dene -> kaldigi yerden devam; yeniden baslatma; kilit; durdurma."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAKE = r'''
import json, sys, pathlib
st = pathlib.Path(sys.argv[1]); calls = json.loads(st.read_text()) if st.exists() else {"n": 0, "argv": []}
script = json.loads(pathlib.Path(sys.argv[2]).read_text())
args = sys.argv[3:]
calls["argv"].append(args); i = calls["n"]; calls["n"] += 1; st.write_text(json.dumps(calls))
r = script[min(i, len(script) - 1)]
sid = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
print(json.dumps({"type": "result", "is_error": r.get("err", False), "result": r["text"], "session_id": sid,
                  "api_error_status": r.get("status")}))
sys.exit(1 if r.get("err") else 0)
'''

OK_DEVAM = "Bir adim yaptim.\nDURUM: DEVAM\nSON_ADIM: hata yeniden uretildi\nTEST: test_x kirmizi\nSIRADAKI: duzelt"
OK_TAMAM = "Bitti.\nDURUM: TAMAM\nSON_ADIM: duzeltme commit\nTEST: test_x yesil\nSIRADAKI: -"


class Saat:
    def __init__(self):
        self.t = 1_800_000_000.0
        self.slept = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        self.slept += s


class Yurutucu(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="gorev_"))
        os.environ["JARVIS_GOREV_DIR"] = str(self.d / "durum")
        import importlib
        import gorev_yurutucu
        self.g = importlib.reload(gorev_yurutucu)
        (self.d / "fake.py").write_text(FAKE, encoding="utf-8")
        self.state = self.d / "calls.json"
        self.script = self.d / "script.json"
        os.environ["JARVIS_CLAUDE_CMD"] = "|".join([sys.executable, str(self.d / "fake.py"), str(self.state), str(self.script)])
        self.clock = Saat()
        self.g._now = self.clock.now

    def tearDown(self):
        os.environ.pop("JARVIS_CLAUDE_CMD", None)
        os.environ.pop("JARVIS_GOREV_DIR", None)

    def plan(self, *items):
        self.script.write_text(json.dumps(list(items)), encoding="utf-8")

    def calls(self):
        return json.loads(self.state.read_text())["argv"]

    def test_limit_bekler_yeniden_dener_ve_kaldigi_yerden_devam_eder(self):
        reset = self.clock.t + 1800
        self.plan({"err": True, "text": f"Claude AI usage limit reached|{int(reset)}"},
                  {"text": OK_DEVAM}, {"text": OK_TAMAM})
        t = self.g.add("hata duzelt", "test_x'i duzelt", str(self.d))
        self.assertEqual(self.g.loop(max_runs=1, sleep=self.clock.sleep), "en fazla calistirma sayisina ulasildi")
        q = self.g.load()
        self.assertEqual(q["gorevler"][0]["durum"], "limit_bekliyor")          # limitte kesilen is TAMAMLANDI sayilmaz
        self.assertAlmostEqual(q["bekle_ta"], reset + 60)
        self.assertIn("LIMIT", self.g.PROGRESS.read_text(encoding="utf-8"))
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        self.assertGreaterEqual(self.clock.slept, 1800)                        # yenilenme zamanina kadar bekledi
        a = self.calls()
        self.assertEqual(len(a), 3)
        sid = a[0][a[0].index("--session-id") + 1]
        self.assertEqual(a[1][a[1].index("--resume") + 1], sid)               # ayni konusma: kaldigi yerden
        self.assertIn("kesildi", a[1][a[1].index("-p") + 1])                   # yarim adimi kontrol et talimati
        g = self.g.load()["gorevler"][0]
        self.assertEqual((g["durum"], g["test"], g["id"]), ("tamamlandi", "test_x yesil", t["id"]))

    def test_yenilenme_zamani_yoksa_artan_aralikla_dener(self):
        self.plan({"err": True, "text": "You've hit your usage limit."}, {"err": True, "text": "rate limit"}, {"text": OK_TAMAM})
        self.g.add("x", "y", str(self.d))
        t0 = self.clock.t
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        self.assertAlmostEqual(self.g.load()["bekle_ta"] - t0, 600, delta=5)
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        q = self.g.load()
        self.assertAlmostEqual(q["bekle_ta"] - self.clock.t, 1200, delta=5)    # 10 dk -> 20 dk
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        self.assertEqual(self.g.load()["gorevler"][0]["durum"], "tamamlandi")

    def test_yeniden_baslatmada_yarim_gorev_iki_kez_baslamaz_resume_ile_surer(self):
        self.plan({"text": OK_TAMAM})
        self.g.add("x", "y", str(self.d))
        q = self.g.load()
        q["gorevler"][0].update(durum="calisiyor", oturum="11111111-2222-3333-4444-555555555555", pid=999999, deneme=1)
        self.g.save(q)                                                         # surec/bilgisayar coktu
        self.g.loop(sleep=self.clock.sleep)
        a = self.calls()
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0][a[0].index("--resume") + 1], "11111111-2222-3333-4444-555555555555")
        self.assertIn("yarida kaldi", self.g.PROGRESS.read_text(encoding="utf-8"))

    def test_kilit_ikinci_kopyayi_engeller(self):
        self.g.DIR.mkdir(parents=True, exist_ok=True)
        self.g.LOCK.write_text(json.dumps({"pid": os.getppid()}), encoding="utf-8")   # canli baska surec
        self.assertIn("zaten", self.g.loop(sleep=self.clock.sleep))

    def test_ayni_hata_tekrar_ederse_beklemeye_alir_siradakine_gecer(self):
        self.plan({"err": True, "text": "SyntaxError: bozuk"}, {"err": True, "text": "SyntaxError: bozuk"},
                  {"err": True, "text": "SyntaxError: bozuk"}, {"text": OK_TAMAM})
        self.g.add("bozuk", "y", str(self.d), priority=9)
        self.g.add("ikinci", "z", str(self.d), priority=1)
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        g = {t["baslik"]: t for t in self.g.load()["gorevler"]}
        self.assertEqual(g["bozuk"]["durum"], "beklemede")
        self.assertIn("ust uste", g["bozuk"]["neden"])
        self.assertEqual(g["ikinci"]["durum"], "tamamlandi")

    def test_durdur_komutu(self):
        self.plan({"text": OK_DEVAM})
        self.g.add("x", "y", str(self.d))
        self.g.DIR.mkdir(parents=True, exist_ok=True)

        def sleep_then_stop(s):
            self.g.STOP.write_text("1")
        q = self.g.load()
        q["bekle_ta"] = self.clock.t + 100
        self.g.save(q)
        self.assertEqual(self.g.loop(sleep=sleep_then_stop), "durduruldu")
        self.assertFalse(self.state.exists())                                  # claude hic cagrilmadi

    def test_oturum_acilmamis_cli(self):
        real = ('{"type":"result","is_error":true,"result":"Not logged in · Please run /login","session_id":"x",'
                '"terminal_reason":"api_error","api_error_status":null}')          # 2026-11-27 bu bilgisayarda gercek cikti
        self.assertEqual(self.g.classify(real, 1)["tur"], "giris")

    def test_yenilenme_zamani_ayristirma(self):
        now = 1_800_000_000.0
        self.assertEqual(self.g.parse_reset("limit reached|1800003600", now), 1800003600.0)
        r = self.g.parse_reset("You've hit your limit · resets 3pm (Europe/Istanbul)", now)
        self.assertEqual(time.localtime(r).tm_hour, 15)
        self.assertGreater(r, now)
        self.assertAlmostEqual(self.g.parse_reset("try again in 30 minutes", now), now + 1800)
        self.assertIsNone(self.g.parse_reset("usage limit reached", now))


if __name__ == "__main__":
    unittest.main()
