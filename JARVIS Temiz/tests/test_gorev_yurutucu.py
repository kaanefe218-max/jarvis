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
        os.environ["JARVIS_GOREV_EVREN"] = "0"           # eski davranis: EVREN gecisi kapali (gercek EVREN'e asla gidilmez)
        os.environ["JARVIS_EVREN_DIR"] = str(self.d / "evren_yok")   # gercek EVREN klasoru/anahtari hic okunmaz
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
        os.environ.pop("JARVIS_GOREV_EVREN", None)
        os.environ.pop("JARVIS_EVREN_DIR", None)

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


FAKE2 = r'''
import json, os, sys, pathlib, subprocess
st = pathlib.Path(sys.argv[1]); calls = json.loads(st.read_text()) if st.exists() else {"n": {}, "argv": []}
script = json.loads(pathlib.Path(sys.argv[2]).read_text())
args = sys.argv[3:]
prov = "evren" if os.environ.get("ANTHROPIC_BASE_URL") == "https://evren.test" else "claude"
assert prov == "evren" or not any(k.startswith("ANTHROPIC_") for k in os.environ), "claude ortamina saglayici degiskeni sizdi"
i = calls["n"].get(prov, 0); calls["n"][prov] = i + 1
calls["argv"].append({"prov": prov, "args": args, "cwd": os.getcwd()}); st.write_text(json.dumps(calls))
seq = script.get(prov) or [{"err": True, "text": "script yok"}]
r = seq[min(i, len(seq) - 1)]
for name, content in (r.get("write") or {}).items():
    pathlib.Path(name).write_text(content, encoding="utf-8")
if r.get("commit"):
    subprocess.run(["git", "add", "-A"], check=True); subprocess.run(["git", "commit", "-qm", "ajan"], check=True)
sid = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
print(json.dumps({"type": "result", "is_error": r.get("err", False), "result": r["text"], "session_id": sid,
                  "api_error_status": r.get("status"), "usage": {"input_tokens": 10, "output_tokens": 5}}))
sys.exit(1 if r.get("err") else 0)
'''


def _git(cwd, *a):
    import subprocess
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout


class HibritSaglayici(unittest.TestCase):
    """Claude limiti -> EVREN devralir -> Claude yenilenince geri doner; izolasyon; dogrulama/performans kapisi; birlestirme."""

    def tearDown(self):
        Yurutucu.tearDown(self)

    def setUp(self):
        Yurutucu.setUp(self)
        os.environ.pop("JARVIS_GOREV_EVREN", None)
        (self.d / "fake2.py").write_text(FAKE2, encoding="utf-8")
        os.environ["JARVIS_CLAUDE_CMD"] = "|".join([sys.executable, str(self.d / "fake2.py"), str(self.state), str(self.script)])
        self.evren_ok = (True, "test: ucretsiz")
        self.g.evren_ready = lambda: self.evren_ok
        real = self.g.provider_env
        self.g.provider_env = lambda prov: ({**real("claude"), "ANTHROPIC_BASE_URL": "https://evren.test",
                                             "ANTHROPIC_AUTH_TOKEN": "x"} if prov == "evren" else real("claude"))

    def plan2(self, **seq):
        self.script.write_text(json.dumps(seq), encoding="utf-8")

    def calls2(self):
        return json.loads(self.state.read_text())["argv"]

    @staticmethod
    def prompt(c):
        return c["args"][c["args"].index("-p") + 1]

    def test_claude_limiti_evren_devralir_claude_yenilenince_geri_doner(self):
        reset = self.clock.t + 1800
        self.plan2(claude=[{"err": True, "text": f"Claude AI usage limit reached|{int(reset)}"},
                           {"text": OK_TAMAM}],
                   evren=[{"text": OK_DEVAM + "\nKARAR: cache katmani eklenmedi, gereksiz"}])
        self.g.add("hibrit", "isi yap", str(self.d))
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        q = self.g.load()
        self.assertEqual(q["saglayici"], "evren")
        self.assertEqual(q["gorevler"][0]["durum"], "limit_bekliyor")          # TAMAMLANDI degil
        self.assertLessEqual(q.get("bekle_ta", 0), self.clock.t)               # beklemeden EVREN ile surer
        self.g.loop(max_runs=1, sleep=self.clock.sleep)                        # EVREN turu
        a = self.calls2()
        self.assertEqual([c["prov"] for c in a], ["claude", "evren"])
        self.assertIn("--session-id", a[1]["args"])                            # EVREN kendi oturumunu acar
        self.assertIn("GOREV DEVRI", self.prompt(a[1]))
        self.assertIn("Claude (ana yonetici)", self.prompt(a[1]))
        self.clock.t = reset + 120                                             # Claude kotasi yenilendi
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        a = self.calls2()
        self.assertEqual([c["prov"] for c in a], ["claude", "evren", "claude"])
        sid = a[0]["args"][a[0]["args"].index("--session-id") + 1]
        self.assertEqual(a[2]["args"][a[2]["args"].index("--resume") + 1], sid)   # Claude kendi konusmasina doner
        self.assertIn("EVREN yardimci modeli", self.prompt(a[2]))
        self.assertIn("cache katmani", self.prompt(a[2]))                      # EVREN'in karari Claude'a devredildi
        g = self.g.load()["gorevler"][0]
        self.assertEqual(g["durum"], "tamamlandi")
        self.assertEqual([h["saglayici"] for h in g["gecmis"]], ["claude", "evren", "claude"])
        log = self.g.PROGRESS.read_text(encoding="utf-8")
        self.assertIn("EVREN ile SURUYOR", log)
        self.assertIn("yeniden Claude", log)
        self.assertIn("KARAR [evren]", log)

    def test_rtk_kancasi_icin_onekli_izinler_ve_evren_yedek_model(self):
        tools = self.g.DEFAULT_TOOLS
        self.assertIn("Bash(rtk git status:*)", tools)
        self.assertIn("Bash(git status:*)", tools)
        self.g.evren_fallback = lambda: "deepseek-v4.1-flash"
        self.plan2(claude=[{"err": True, "text": "Not logged in · Please run /login"}], evren=[{"text": OK_TAMAM}])
        self.g.add("x", "y", str(self.d))
        self.g.loop(sleep=self.clock.sleep)
        a = self.calls2()
        self.assertNotIn("--fallback-model", a[0]["args"])                       # Claude'da yok
        self.assertEqual(a[1]["args"][a[1]["args"].index("--fallback-model") + 1], "deepseek-v4.1-flash")

    def test_evren_ucretsiz_dogrulanamazsa_gecmez_bekler(self):
        self.evren_ok = (False, "glm-5.3 ucretli (fiyat > 0)")
        self.plan2(claude=[{"err": True, "text": "You've hit your usage limit."}], evren=[{"text": OK_TAMAM}])
        self.g.add("x", "y", str(self.d))
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        q = self.g.load()
        self.assertNotEqual(q.get("saglayici"), "evren")
        self.assertGreater(q["bekle_ta"], self.clock.t)
        self.assertEqual([c["prov"] for c in self.calls2()], ["claude"])
        self.assertIn("ucretli", self.g.PROGRESS.read_text(encoding="utf-8"))

    def test_evren_gecis_aninda_ucretli_olursa_cagri_yapmaz(self):
        self.plan2(claude=[{"err": True, "text": "usage limit reached|%d" % int(self.clock.t + 3600)}], evren=[{"text": OK_TAMAM}])
        self.g.add("x", "y", str(self.d))
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        self.evren_ok = (False, "ucretsiz donem bitti")                        # bu arada ucretsiz donem bitti
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        self.assertEqual([c["prov"] for c in self.calls2()], ["claude"])       # EVREN'e istek GITMEDI
        q = self.g.load()
        self.assertEqual(q["saglayici"], "claude")
        self.assertGreater(q["bekle_ta"], self.clock.t)

    def test_claude_girisi_yoksa_evren(self):
        self.plan2(claude=[{"err": True, "text": "Not logged in · Please run /login"}], evren=[{"text": OK_TAMAM}])
        self.g.add("x", "y", str(self.d))
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        self.assertEqual([c["prov"] for c in self.calls2()], ["claude", "evren"])
        self.assertEqual(self.g.load()["gorevler"][0]["durum"], "tamamlandi")

    def test_ikisi_de_limitte_erken_yenilenene_kadar_bekler(self):
        creset, ereset = self.clock.t + 7200, self.clock.t + 900
        self.plan2(claude=[{"err": True, "text": f"usage limit reached|{int(creset)}"}],
                   evren=[{"err": True, "status": 429, "text": "API Error: 429 daily_token_limit_exceeded resets_at "
                                                                + dt_iso(ereset)}, {"text": OK_TAMAM}])
        self.g.add("x", "y", str(self.d))
        self.g.loop(max_runs=2, sleep=self.clock.sleep)
        q = self.g.load()
        self.assertAlmostEqual(q["bekle_ta"], ereset + 30, delta=2)
        self.assertEqual(q["saglayici"], "evren")
        self.assertEqual(self.g.loop(sleep=self.clock.sleep), "kuyruk bos")
        self.assertEqual([c["prov"] for c in self.calls2()], ["claude", "evren", "evren"])

    def _repo(self):
        repo = self.d / "depo"
        (repo / "alt").mkdir(parents=True)
        _git(repo, "init", "-q", "-b", "ana")
        _git(repo, "config", "user.email", "t@t")
        _git(repo, "config", "user.name", "t")
        (repo / "alt" / "x.txt").write_text("eski", encoding="utf-8")
        (repo / "alt" / "olc.txt").write_text("10", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "ilk")
        return repo

    VERIFY = ('"%s" -c "import pathlib,sys; p=pathlib.Path; sys.exit(0 if p(\'x.txt\').read_text()==\'ok\' and not p(\'engel\').exists() '
              'else 1)"' % sys.executable)

    def test_izole_worktree_dogrulama_kapisi_ve_onayli_birlestirme(self):
        repo = self._repo()
        self.plan2(claude=[{"text": OK_TAMAM, "write": {"x.txt": "yanlis"}, "commit": True},
                           {"text": OK_TAMAM, "write": {"x.txt": "ok"}, "commit": True}])
        t = self.g.add("izole", "x.txt'yi duzelt", str(repo / "alt"), dogrulama=self.VERIFY)
        self.assertTrue(t["izole"])
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        g = self.g.load()["gorevler"][0]
        self.assertEqual(g["durum"], "bekliyor")                               # TAMAM dedi ama dogrulama gecmedi
        self.assertIn("SON DOGRULAMA BASARISIZ", self.g.build_prompt(g, True))
        self.assertEqual((repo / "alt" / "x.txt").read_text(), "eski")         # ana kopya degismedi
        a = self.calls2()
        self.assertTrue(a[0]["cwd"].lower().startswith(str(self.g.WT_ROOT).lower()))
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        g = self.g.load()["gorevler"][0]
        self.assertEqual(g["durum"], "dogrulandi")
        self.assertEqual((repo / "alt" / "x.txt").read_text(), "eski")         # birlestirme kullanici komutuyla
        self.assertIn("birlestirildi", self.g.merge(g["id"]))
        self.assertEqual((repo / "alt" / "x.txt").read_text(), "ok")
        self.assertIn("yedek/gorev-1-oncesi", _git(repo, "tag"))
        self.assertEqual(self.g.load()["gorevler"][0]["durum"], "birlesti")

    def test_birlesme_sonrasi_ana_dalda_basarisizsa_geri_alinir(self):
        repo = self._repo()
        self.plan2(claude=[{"text": OK_TAMAM, "write": {"x.txt": "ok"}, "commit": True}])
        self.g.add("izole", "y", str(repo / "alt"), dogrulama=self.VERIFY)
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        (repo / "alt" / "engel").write_text("1", encoding="utf-8")             # ana kopyada testi bozan (izlenmeyen) durum
        self.assertIn("geri alindi", self.g.merge(1))
        self.assertEqual((repo / "alt" / "x.txt").read_text(), "eski")         # git revert: degisiklik geri alindi
        self.assertEqual(self.g.load()["gorevler"][0]["durum"], "birlesme_geri_alindi")
        self.assertIn("Revert", _git(repo, "log", "--oneline", "-1"))

    def test_dogrulanmamis_gorev_birlestirilmez(self):
        repo = self._repo()
        self.plan2(claude=[{"text": OK_DEVAM}])
        self.g.add("izole", "y", str(repo / "alt"), dogrulama=self.VERIFY)
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        self.assertIn("birlestirilemez", self.g.merge(1))

    def test_performans_kotulesirse_reddedilir(self):
        repo = self._repo()
        olc = '"%s" -c "import pathlib; print(\'OLCUM:\', pathlib.Path(\'olc.txt\').read_text())"' % sys.executable
        self.plan2(claude=[{"text": OK_TAMAM, "write": {"x.txt": "ok", "olc.txt": "20"}, "commit": True}])
        self.g.add("yavas", "y", str(repo / "alt"), dogrulama=self.VERIFY, olcum=olc, tolerans=10)
        self.g.loop(max_runs=1, sleep=self.clock.sleep)
        g = self.g.load()["gorevler"][0]
        self.assertEqual(g["olcum_taban"], 10.0)
        self.assertEqual(g["durum"], "reddedildi")
        self.assertIn("performans", g["neden"])
        self.assertIn("birlestirilemez", self.g.merge(1))


def dt_iso(t):
    import datetime
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


if __name__ == "__main__":
    unittest.main()
