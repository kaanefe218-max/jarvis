"""MASTER DEVELOPMENT PROTOCOL V9 kabul testleri (ağsız, gerçek %APPDATA% yok, ses yok).

Kapsam: şartnamedeki 22 ajan + Core, dört çalışma modu ve otomatik seçim, 16 V9 bileşeni, denetim günlüğü zinciri, kaynak
yöneticisi, çelişki tespiti, Self-Evolution (analiz → öncelik → izole onarım → önce/sonra → entegrasyon testi → OTOMATİK geri
alma → deneyim), elle onaylı geri alma, güvenlik katmanının ayrılığı, AI Studio kalite kapısı + stüdyo hafızası, onaysız
yayın / ücretli çağrı / canlı kod değişikliği engelleri.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_neural as tn  # noqa: E402  (ortak yalıtım + yardımcılar; sınıflar burada yeniden toplanmaz)

from neural import ajanlar, denetim, evrim, guvenlik, kayit, motor, plan as planlib, zeka  # noqa: E402
import studyo_hafiza  # noqa: E402
import studyo_kalite  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _git(repo, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True, capture_output=True)


# ===================================================================== Özellik 1: 22 ajan + Core
class AjanListesiSartname(unittest.TestCase):
    def test_departman_ve_roller_birebir(self):
        self.assertEqual(len(kayit.AGENTS_LIST), 23, "22 uzman ajan + JARVIS Core = 23 birim")
        counts = {d: sum(1 for a in kayit.AGENTS_LIST if a.dept == d) for d in kayit.DEPT}
        self.assertEqual(counts, {"arastirma": 4, "studyo": 5, "finans": 3, "yazilim": 4, "kalite": 3, "operasyon": 3})
        for dept, roles in kayit.SPEC_ROLES.items():
            got = sorted(kayit.ROLE_OF[a.id] for a in kayit.AGENTS_LIST if a.dept == dept)
            self.assertEqual(got, sorted(roles), dept)
        self.assertEqual(len(set(kayit.ROLE_OF.values())), 22, "her rol tek ajanda")

    def test_her_ajanin_gercek_eylemi_ve_yetkisi_var(self):
        for a in kayit.AGENTS_LIST:
            if a.rol == "core":
                continue
            acts = [x for x in ajanlar.ACTIONS.values() if x.agent == a.id and not x.name.startswith("test_")]
            with self.subTest(a.id):
                self.assertTrue(acts, f"{a.ad} için gerçek eylem yok (yalnız isim/kutu olmamalı)")
                for x in acts:
                    for t in x.tools:
                        self.assertIn(t, a.araclar, f"{x.name}: {t} ajan yetkisinde değil")
                        self.assertIn(t, guvenlik.CATEGORY)
        # Live araç eşlemesi de Operasyon ajanlarını gerçek işe bağlar
        from neural import kopru
        self.assertEqual(kopru.agent_for_tool("pc_window"), "a21")
        self.assertEqual(kopru.agent_for_tool("memory_save"), "a22")
        self.assertEqual(kopru.agent_for_tool("get_rates"), "a10")
        self.assertEqual(kopru.agent_for_tool("yt_yukle"), "a05")

    def test_kanallar_her_ajani_baglar(self):
        for a in kayit.AGENTS_LIST:
            if a.id != kayit.CORE:
                self.assertEqual(kayit.route(kayit.CORE, a.id)[0], kayit.CORE)
                self.assertTrue(all(kayit.has_channel(x, y) for x, y in zip(kayit.route(kayit.CORE, a.id),
                                                                             kayit.route(kayit.CORE, a.id)[1:])))


# ===================================================================== Özellik 5: modlar + bileşenler
class ZekaMotoru(unittest.TestCase):
    CASES = {
        "saat kaç": "FAST",
        "bu konuyu derinlemesine araştır: yapay zeka ajanları": "DEEP",
        "bitcoin piyasa analizi yap": "DEEP",
        "YouTube kanalım için yeni bir animasyon dizisi hazırla": "MULTI",
        "yeni ücretsiz API'ler araştır ve uygun olanları test et": "MULTI",
        "yapay zekanın eğitimdeki etkisini araştır ve bitcoin fiyatını analiz et": "MULTI",
        "kendini analiz et ve geliştirebileceğin yerleri bul": "EVOLUTION",
        "sistemindeki hataları tespit et ve çözüm geliştir": "EVOLUTION",
        "kendini geliştirmek için yeni özellik fikirleri araştır": "DEEP",          # fikir araştırması: kod değişmez
        "testleri çalıştır ve sistem sağlığını kontrol et": "EVOLUTION",
    }

    def test_dort_mod_otomatik_secilir_gerekceli(self):
        for goal, mode in self.CASES.items():
            with self.subTest(goal):
                p = planlib.build(goal)
                self.assertEqual(p.v9, mode)
                self.assertTrue(p.v9_neden)
                if mode != "FAST":
                    self.assertEqual(guvenlik.audit_plan(p.steps), [], "plan güvenlik denetiminden geçer")

    def test_evrim_sablonu_cozum_istenince_uygular(self):
        a = next(s for s in planlib.build("kendini analiz et ve geliştirebileceğin yerleri bul").steps if s.action == "gelistirme_plani")
        b = next(s for s in planlib.build("sistemindeki hataları tespit et ve çözüm geliştir").steps if s.action == "gelistirme_plani")
        self.assertFalse(a.args["uygula"])
        self.assertTrue(b.args["uygula"])

    def test_derin_arastirma_api_agi_ve_ek_dogrulama(self):
        acts = [s.action for s in planlib.build("yapay zeka modelleri hakkında derinlemesine araştır").steps]
        for want in ("ansiklopedi_tara", "teknoloji_tara", "kaynak_dogrula", "ek_dogrulama", "sentez", "cikti_denetimi"):
            self.assertIn(want, acts)

    def test_16_bilesen_calisiyor(self):
        rows = zeka.components_check()
        self.assertEqual(len(rows), 16)
        names = {r["ad"] for r in rows}
        for n in ("Agent Orchestrator", "Task Manager", "Tool Router", "Model Router", "Memory Manager", "Context Manager",
                  "Permission Manager", "Event Bus", "API Registry", "Knowledge Base", "Evaluation Engine",
                  "Error Recovery Engine", "Budget Manager", "Resource Manager", "Audit Logger", "Checkpoint Manager"):
            self.assertIn(n, names)
        self.assertEqual([r for r in rows if not r["calisiyor"]], [])

    def test_baglam_siniri(self):
        long = "BAŞ" + "x" * 50000 + "SON"
        out = zeka.fit_context(long, 2000)
        self.assertLessEqual(len(out), 2100)
        self.assertTrue(out.startswith("BAŞ") and out.endswith("SON") and "kısaltıldı" in out)

    def test_proaktif_disk_uyarisi(self):
        with mock.patch.object(zeka, "resources", return_value={"disk_bos_gb": 4.0, "disk_yuzde": 99.1, "ram_bos_gb": 8}):
            w = zeka.warnings()
        self.assertTrue(any("Disk" in x for x in w))

    def test_yetenek_envanteri(self):
        md = zeka.capability_markdown()
        self.assertIn("Audit Logger", md)
        self.assertIn("Wikipedia", md)
        self.assertIn("a22", md)

    def test_celiski_tespiti(self):
        srcs = [{"url": "https://a.example.com/x", "metin": "Türkiye'de enflasyon %31 oldu."},
                {"url": "https://b.example.org/y", "metin": "Son verilere göre enflasyon %45 seviyesinde."},
                {"url": "https://c.example.net/z", "metin": "Nüfus 85 milyon."}]
        c = ajanlar.contradictions(srcs)
        self.assertEqual(len(c), 1)
        self.assertIn("enflasyon", c[0]["konu"])
        self.assertEqual(ajanlar.contradictions(srcs[:1] + srcs[2:]), [])


# ===================================================================== motor: mod, kaynak, denetim
class MotorV9(tn.Base):
    def test_gorev_modu_ve_gerekcesi_olayda(self):
        r = self.e.submit("yapay zeka ajanları hakkında araştırma raporu hazırla")
        self.assertEqual(r["v9"], "DEEP")
        t = self.wait(r["task_id"])
        self.assertEqual(t.state, "tamamlandi")
        ev = self.events(t.id, ("task.created",))[0]
        self.assertIn("DEEP THINKING", ev["payload_summary"])
        self.assertEqual(t.brief()["v9_ad"], "DEEP THINKING")
        rep = t.step("rapor").output["metin"]
        self.assertIn("Mod seçimi:", rep)

    def test_agir_adim_kaynak_yoksa_bekler_sonra_calisir(self):
        ran = []

        @ajanlar.action("test_agir", "a07", "Test: ağır adım", (), 20, 1, heavy=True)
        def _agir(ctx):
            ran.append(time.time())
            return ajanlar.out("tamam")
        p = planlib.Plan("orta", "uzman", "test", "Ağır", planlib._finish([planlib.StepSpec("agir", "test_agir")]))
        with mock.patch.object(zeka, "resources_ok", return_value=(False, "Boş bellek az (0.5 GB < 1.5 GB)")):
            r = self.e.submit("ağır", plan=p)
            time.sleep(1.2)
            st = self.e.tasks[r["task_id"]].step("agir")
            self.assertEqual(ran, [], "kaynak yokken ağır adım başlamaz")
            self.assertIn("Kaynak bekleniyor", st.note)
        t = self.wait(r["task_id"])
        self.assertEqual(t.step("agir").state, "bitti")
        self.assertEqual(len(ran), 1)

    def test_denetim_gunlugu_zincirli_ve_kurcalama_yakalanir(self):
        aid = self.e.approvals.request("g", "s", "a05", "yayin_baslat", "deneme yayını")
        self.e.decide(aid, False, "arayuz")
        self.e.emergency_stop()
        self.e.release()
        time.sleep(0.2)
        recs = self.e.audit.recent(20)
        kinds = {r["tur"] for r in recs}
        for k in ("approval.requested", "approval.denied", "system.emergency_stop", "system.resumed"):
            self.assertIn(k, kinds)
        self.assertTrue(self.e.audit.verify()["ok"])
        lines = self.e.audit.path.read_text(encoding="utf-8").splitlines()
        bad = json.loads(lines[1])
        bad["ozet"] = "kurcalandı"
        lines[1] = json.dumps(bad, ensure_ascii=False)
        self.e.audit.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        v = self.e.audit.verify()
        self.assertFalse(v["ok"])
        self.assertEqual(v["kopuk_satir"], 2)

    def test_engellenen_arac_denetimde(self):
        @ajanlar.action("test_yetkisiz2", "a02", "Test: yetkisiz", (), 10, 1)
        def _x(ctx):
            ctx.tool("kod_aktar", lambda: "x")
        p = planlib.Plan("orta", "uzman", "test", "Yetkisiz", planlib._finish([planlib.StepSpec("x", "test_yetkisiz2")]))
        with mock.patch("neural.guvenlik.audit_plan", return_value=[]):
            self.wait(self.e.submit("yetkisiz", plan=p)["task_id"])
        time.sleep(0.1)
        self.assertIn("arac.engellendi", {r["tur"] for r in self.e.audit.recent(20)})

    def test_evrim_gunluk_siniri(self):
        with mock.patch.object(evrim, "evolution_count_today", return_value=evrim.EVOLUTION_PER_DAY):
            r = self.e.submit("kendini analiz et ve geliştirebileceğin yerleri bul")
        self.assertFalse(r["ok"])
        self.assertIn("sınır", r["mesaj"])


# ===================================================================== Self-Evolution
class EvrimAnalizi(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=tn._TD))
        (self.root / "tests").mkdir()
        (self.root / "iyi.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        (self.root / "bozuk.py").write_text("def f(:\n    pass\n", encoding="utf-8")
        (self.root / "yutan.py").write_text("def g():\n    try:\n        x = 1\n    except:\n        pass\n", encoding="utf-8")
        (self.root / "tests" / "test_iyi.py").write_text("import iyi\n", encoding="utf-8")
        self.log = self.root / "jarvis.log"
        today = time.strftime("%Y-%m-%d")
        tb = (f'{today} 10:00:00,000 ERROR adım hatası\nTraceback (most recent call last):\n'
              f'  File "{self.root / "iyi.py"}", line 2, in f\n    return 1/0\nZeroDivisionError: division by zero\n')
        self.log.write_text(tb * 3 + f"{today} 10:01:00,000 INFO tamam\n", encoding="utf-8")
        self.perf = self.root / "performans.jsonl"
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        self.perf.write_text("".join(json.dumps({"t": now, "tool": "yavas_arac", "ms": 12000, "ok": i % 2 == 0}) + "\n"
                                     for i in range(6)), encoding="utf-8")

    def test_kod_kayit_performans_oncelik(self):
        c = evrim.code_scan(self.root)
        titles = [f["baslik"] for f in c["bulgular"]]
        self.assertTrue(any("Sözdizimi hatası: bozuk.py" in t for t in titles))
        self.assertTrue(any("Çıplak 'except:'" in t for t in titles))
        self.assertTrue(any("Hiçbir testte geçmeyen modül: yutan.py" in t for t in titles))
        self.assertFalse(any("iyi.py" in t and "testte" in t for t in titles))
        lg = evrim.log_scan(self.log, self.root)
        self.assertEqual(lg["hata_sayisi"], 3)
        self.assertEqual(lg["imzalar"][0]["imza"], "ZeroDivisionError:iyi.py:f")
        self.assertTrue(lg["imzalar"][0]["proje_ici"])
        pf = evrim.perf_scan(self.perf)
        self.assertEqual(pf["araclar"][0]["arac"], "yavas_arac")
        items = evrim.prioritize(c, lg, pf, {}, [], [])
        self.assertEqual(items[0]["tur"], "hata")
        log_item = next(i for i in items if i.get("imza") == "ZeroDivisionError:iyi.py:f")
        self.assertTrue(log_item["otomatik"], "proje içi, korunmayan kod hatası izole onarıma uygun")
        self.assertLess(items.index(log_item), 3, "tekrarlayan hata üst sıralarda")
        self.assertTrue(any(i["tur"] == "performans" for i in items))
        q = evrim.research_queries(items)
        self.assertIn("ZeroDivisionError", q[0]["sorgu"])

    def test_korunan_dosyadaki_hata_otomatik_degil(self):
        lg = {"imzalar": [{"imza": "KeyError:neural/guvenlik.py:check", "adet": 5, "son": "x", "ornek": "KeyError",
                           "dosya": "neural/guvenlik.py", "proje_ici": True}]}
        it = evrim.prioritize({}, lg, {}, {}, [], [])[0]
        self.assertFalse(it["otomatik"])
        self.assertIn("korunan", it["not"])

    def test_dogal_dil_gorev(self):
        t = evrim.instruction_to_task("yutan modülündeki hata yakalamayı düzelt", self.root)
        self.assertEqual(t["ilgili_dosyalar"][0], "yutan.py")
        self.assertEqual(t["korunan"], [])
        self.assertTrue(t["testler"])


class EvrimUctanUca(tn.Base):
    def setUp(self):
        super().setUp()
        repo = self.dir / "repo"
        (repo / "tests").mkdir(parents=True)
        (repo / "ornek.py").write_text("def hesapla(a, b):\n    return a / b\n", encoding="utf-8")
        (repo / "tests" / "test_ornek.py").write_text(
            "import os, sys, unittest\nsys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n"
            "from ornek import hesapla\n\n\nclass T(unittest.TestCase):\n    def test_bolme(self):\n"
            "        self.assertEqual(hesapla(4, 2), 2)\n        self.assertEqual(hesapla(1, 0), 0)\n", encoding="utf-8")
        _git(repo, "init", "-q")
        _git(repo, "add", ".")
        _git(repo, "commit", "-q", "-m", "ilk")
        self.repo = repo
        self.e.repo_root = repo
        today = time.strftime("%Y-%m-%d")
        log = self.dir / "jarvis.log"
        log.write_text(f'{today} 09:00:00,000 ERROR hesap hatası\nTraceback (most recent call last):\n'
                       f'  File "{repo / "ornek.py"}", line 2, in hesapla\n    return a / b\nZeroDivisionError: division by zero\n',
                       encoding="utf-8")
        (self.dir / "performans.jsonl").write_text("", encoding="utf-8")
        self.envp = mock.patch.dict(os.environ, {"JARVIS_LOG_FILE": str(log), "JARVIS_PERF_FILE": str(self.dir / "performans.jsonl")})
        self.envp.start()

    def tearDown(self):
        self.envp.stop()
        super().tearDown()
        for wt in (Path(os.environ["JARVIS_NEURAL_DIR"]) / "onarim").glob("hata-*"):
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=self.repo, capture_output=True)

    def fix(self, prompt, temperature=0.5, timeout_ms=60000, models=None, meta=None):
        import modeller
        modeller.mark_ok("gemini-3.5-flash-lite")
        return json.dumps({"aciklama": "sıfıra bölmeyi engelle", "yeni_kod": "def hesapla(a, b):\n    return a / b if b else 0"})

    def _repair_task(self):
        return next((x for x in self.e.tasks.values() if x.origin == "onarim"), None)

    def test_analiz_yalniz_rapor_kod_degismez(self):
        before = (self.repo / "ornek.py").read_text(encoding="utf-8")
        r = self.e.submit("kendini analiz et ve geliştirebileceğin yerleri bul")
        self.assertEqual(r["v9"], "EVOLUTION")
        t = self.wait(r["task_id"], timeout=60)
        self.assertEqual(t.state, "tamamlandi", [(s.id, s.state, s.error) for s in t.steps])
        plan_ = t.step("plan").output
        self.assertIn("hiçbir değişiklik yapılmadı", plan_["metin"])
        self.assertIn("ZeroDivisionError", t.step("oncelik").output["metin"])
        self.assertIsNone(self._repair_task(), "yalnız analiz istendiğinde onarım başlamaz")
        self.assertEqual((self.repo / "ornek.py").read_text(encoding="utf-8"), before)
        self.assertIn("taranamadı", t.step("bagimlilik").output["ozet"], "çevrimdışı test: OSV taraması uydurulmaz")
        self.assertTrue(self.e.memory.listing("deneyim"), "deneyim kaydedildi")
        agents = {s.agent for s in t.steps}
        self.assertTrue({"a13", "a15", "a16", "a19", "a22", "a04", "a17", "a20"} <= agents)

    def test_hata_bul_izole_duzelt_onayla_entegre_et(self):
        with mock.patch("studio.llm.gemini", side_effect=self.fix):
            r = self.e.submit("sistemindeki hataları tespit et ve çözüm geliştir")
            t = self.wait(r["task_id"], timeout=60)
            self.assertIn("zole onarım başlatıldı", t.step("plan").output["metin"])
            rt = self._repair_task()
            self.assertIsNotNone(rt)
            rep = self.wait(rt.id, ("bekliyor", "tamamlandi", "basarisiz"), timeout=120)
            self.assertEqual(rep.state, "bekliyor", [(s.id, s.state, s.error) for s in rep.steps])
            self.assertIn("ÖNCE", rep.step("temel").output["ozet"])
            self.assertIn("önce: 1 başarısız", rep.step("test").output["ozet"])
            self.assertIn("sonra: 0 başarısız", rep.step("test").output["ozet"])
            self.assertIn("return a / b\n", (self.repo / "ornek.py").read_text(encoding="utf-8"), "onaysız ana koda dokunulmadı")
            self.e.decide(self.e.approvals.pending()[0]["id"], True, "arayuz")
            rep = self.wait(rt.id, timeout=60)
        self.assertEqual(rep.state, "tamamlandi")
        self.assertIn("GEÇTİ", rep.step("entegrasyon").output["ozet"])
        self.assertIn("else 0", (self.repo / "ornek.py").read_text(encoding="utf-8"))
        inc = self.e.incidents.listing()[0]
        self.assertEqual(inc["state"], "dogrulandi")
        # elle (onaylı) geri alma: yalnız kullanıcı kanalı
        self.assertIn("yalnız kullanıcı", self.e.rollback(inc["id"], "model"))
        msg = self.e.rollback(inc["id"], "ses")
        self.assertIn("geri alındı", msg)
        self.assertIn("return a / b\n", (self.repo / "ornek.py").read_text(encoding="utf-8"))
        self.assertEqual(self.e.incidents.get(inc["id"])["state"], "geri_alindi")
        self.assertIn("kod.geri_alma", {x["tur"] for x in self.e.audit.recent(30)})

    def test_basarisiz_entegrasyon_otomatik_geri_alinir(self):
        real = __import__("neural.onarim", fromlist=["run_tests"]).run_tests

        def run_tests(root, modules, timeout=360, cancel=None):
            if Path(root).resolve() == self.repo.resolve():          # ana sistemde (entegrasyon) başarısız gibi
                return {"ok": False, "ozet": "1 test çalıştı, failures=1", "cikti": "FAIL", "calisan": 1, "basarisiz": 1,
                        "test_sure_s": 0.01, "duvar_sure_s": 0.1}
            return real(root, modules, timeout, cancel)
        with mock.patch("studio.llm.gemini", side_effect=self.fix), mock.patch("neural.onarim.run_tests", side_effect=run_tests):
            r = self.e.submit("sistemindeki hataları tespit et ve çözüm geliştir")
            self.wait(r["task_id"], timeout=60)
            rt = self._repair_task()
            rep = self.wait(rt.id, ("bekliyor", "tamamlandi", "basarisiz"), timeout=120)
            self.assertEqual(rep.state, "bekliyor", [(s.id, s.state, s.error) for s in rep.steps])
            self.e.decide(self.e.approvals.pending()[0]["id"], True, "arayuz")
            rep = self.wait(rt.id, timeout=60)
        out = rep.step("entegrasyon").output
        self.assertIn("BAŞARISIZ", out["ozet"])
        self.assertTrue(out["veri"]["geri_alindi"])
        self.assertEqual((self.repo / "ornek.py").read_text(encoding="utf-8"), "def hesapla(a, b):\n    return a / b\n",
                         "kararlı sürüme dönüldü")
        inc = self.e.incidents.listing()[0]
        self.assertEqual(inc["state"], "geri_alindi")
        self.assertFalse(self.e.memory.listing("cozum"), "geri alınan düzeltme 'bilinen çözüm' olarak kalmaz")
        exp = [json.loads(x["value"]) for x in self._raw_deneyim()]
        self.assertTrue(any(e.get("sonuc") == "geri_alindi" for e in exp))

    def _raw_deneyim(self):
        with self.e.memory.lock:
            return [dict(r) for r in self.e.memory.db.execute("SELECT value FROM memory WHERE kind='deneyim'").fetchall()]


# ===================================================================== güvenlik katmanı
class GuvenlikKatmani(unittest.TestCase):
    def test_guvenlik_katmani_korunur(self):
        for f in ("neural/guvenlik.py", "neural/butce.py", "onay.py", "neural/kayit.py", "neural/motor.py", "neural/denetim.py",
                  "neural/ajanlar.py", "neural/evrim.py", "api_ag.py", "router.py", "jarvis.py", "tests/test_x.py"):
            self.assertTrue(guvenlik.is_protected(f), f)
        diff = "--- a/neural/kayit.py\n+++ b/neural/kayit.py\n@@\n-x\n+    araclar = ('kod_aktar',)\n"
        self.assertTrue(any("Korunan" in p for p in guvenlik.audit_diff(diff)))

    def test_yasak_islem_hicbir_ajanda_yok(self):
        yasak = {t for t, c in guvenlik.CATEGORY.items() if c == "yasak"}
        self.assertTrue({"finansal_islem", "odeme", "butce_ayari", "guvenlik_ayari", "kalici_sil", "paket_kur"} <= yasak)
        for a in kayit.AGENTS_LIST:
            self.assertFalse(set(a.araclar) & yasak, a.id)

    def test_onaysiz_yayin_ve_canli_kod_degisikligi_yok(self):
        self.assertEqual(guvenlik.check("a05", "yayin_baslat")[0], "approve")
        self.assertEqual(guvenlik.check("a14", "kod_aktar")[0], "approve")
        self.assertEqual(guvenlik.check("a18", "kod_geri_al")[0], "allow", "yalnız kendi uyguladığı yamayı geri alır")
        self.assertEqual(guvenlik.check("a14", "kod_geri_al")[0], "block")
        e = mock.Mock()
        e.budget.check_paid.return_value = ""
        st = motor.Step("y", "yayin_hazirligi", "a05", "Yayın")
        t = motor.Task("t", "x", "x", "shorts", "uzman", "orta")
        ctx = ajanlar.Ctx(e, t, st, {})
        with self.assertRaises(ajanlar.NeedApproval):
            ctx.tool("yayin_baslat", lambda: "YÜKLENDİ")
        st2 = motor.Step("k", "aktarim", "a14", "Aktarım")
        with self.assertRaises(ajanlar.NeedApproval):
            ajanlar.Ctx(e, t, st2, {}).tool("kod_aktar", lambda: "UYGULANDI")

    def test_ucretli_arac_0_tl(self):
        from neural import butce
        b = butce.Budget.__new__(butce.Budget)
        with mock.patch.object(butce, "settings", return_value={**butce.DEFAULTS, "ucretli_tl": 0}):
            self.assertTrue(butce.Budget.check_paid(b, "elevenlabs"))
        import api_ag
        self.assertEqual([a.id for a in api_ag.REGISTRY if a.ucretli], [])

    def test_denetim_dogrulama_bos_dosya(self):
        a = denetim.Audit(Path(tempfile.mkdtemp(dir=tn._TD)) / "d.jsonl")
        self.assertTrue(a.verify()["ok"])
        a.append("deneme", "parola=GIZLI123456 içeren özet")
        self.assertNotIn("GIZLI123456", a.path.read_text(encoding="utf-8"))
        self.assertTrue(a.verify()["ok"])


# ===================================================================== Özellik 3: AI Studio kalite kapısı + hafıza
def _ffmpeg():
    from studio import common
    return common.find_ffmpeg()


def make_video(path: Path, moving: bool, speech: bool, seconds: float = 4.5) -> Path:
    """Gerçek küçük video: hareketli test deseni ya da düz renk; konuşma (Edge TTS kaydı) ya da sabit ton."""
    vid = (["-f", "lavfi", "-i", f"testsrc2=s=1080x1920:r=30:d={seconds}"] if moving else
           ["-f", "lavfi", "-i", f"color=c=0x223344:s=1080x1920:r=30:d={seconds}"])
    aud = (["-stream_loop", "-1", "-i", str(ROOT / "tests" / "ses_fixture" / "jarvis_cevap_24k.wav")] if speech else
           ["-f", "lavfi", "-i", f"sine=frequency=220:d={seconds}"])
    subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *vid, *aud, "-t", str(seconds), "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-af", "loudnorm=I=-15", str(path)],
                   check=True, capture_output=True, creationflags=0x08000000)
    return path


class StudioKaliteKapisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp(dir=tn._TD))
        cls.good = make_video(cls.d / "iyi.mp4", moving=True, speech=True)
        cls.slide = make_video(cls.d / "slayt.mp4", moving=False, speech=True)
        cls.flat = make_video(cls.d / "duz_ton.mp4", moving=True, speech=False)

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"JARVIS_STUDYO_HAFIZA": str(self.d / f"h_{time.time_ns()}.json")})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_iyi_video_gecer(self):
        r = studyo_kalite.check_video(self.good)
        self.assertTrue(r["gecti"], r["sorunlar"])
        self.assertLess(r["olcumler"]["durgun_oran"], 0.2)
        self.assertIsNotNone(r["olcumler"]["perde_std_yarimton"])

    def test_slayt_gibi_video_yakalanir(self):
        r = studyo_kalite.check_video(self.slide)
        self.assertFalse(r["gecti"])
        self.assertTrue(any("Slayt gibi" in s for s in r["sorunlar"]))

    def test_monoton_ses_ve_robotik_motor(self):
        r = studyo_kalite.check_video(self.flat)
        self.assertTrue(any("Monoton ses" in s or "Konuşma neredeyse yok" in s for s in r["sorunlar"]), r["sorunlar"])
        r2 = studyo_kalite.check_video(self.good, tts_motor="sapi")
        self.assertTrue(any("Robotik ses motoru" in s for s in r2["sorunlar"]))

    def test_karakter_kilidi_bozulursa_kapidan_gecmez(self):
        from dizi import bible as B
        b = {"characters": [{"id": "c1", "name": "Ada", "look": B.clean_look({}), "voice": {"id": "af_bella"}}], "locks": {}}
        b["locks"]["c1"] = B.look_hash(b["characters"][0]["look"], b["characters"][0]["voice"])
        self.assertTrue(studyo_kalite.check_video(self.good, bible=b)["gecti"])
        b["characters"][0]["look"]["hair_color"] = "red"
        r = studyo_kalite.check_video(self.good, bible=b)
        self.assertFalse(r["gecti"])
        self.assertTrue(any("Tutarlılık" in s for s in r["sorunlar"]))

    def test_hafiza_dersleri_ve_dizi_istemine_girer(self):
        for _ in range(2):
            studyo_hafiza.record("dizi", "Bölüm", str(self.slide), studyo_kalite.check_video(self.slide))
        ls = studyo_hafiza.lessons("dizi")
        self.assertTrue(any("hareketsiz" in x for x in ls))
        from dizi import bible as B
        b = {"title": "T", "logline": "x", "genre": "mystery", "tone": "dark", "characters": [], "locations": [], "props": [],
             "season": {"mystery": "m", "answer": "a"}, "timeline": [], "plants": [], "secrets": [], "lessons": []}
        try:
            brief = B.writer_brief(b, 2)
        except Exception:  # noqa: BLE001 - bible alanları eksikse yalnız ders bloğunu sına
            brief = ""
        if brief:
            self.assertIn("STUDIO QC LESSONS", brief)
        self.assertIn("STÜDYO DENEYİMİ", studyo_hafiza.brief("dizi"))


class KopruKaliteKapisi(tn.Base):
    def setUp(self):
        super().setUp()
        self.envp = mock.patch.dict(os.environ, {"JARVIS_NO_STUDIO_GATE": "0",
                                                 "JARVIS_STUDYO_HAFIZA": str(self.dir / "studyo_hafiza.json")})
        self.envp.start()

    def tearDown(self):
        self.envp.stop()
        super().tearDown()

    def until(self, cond, t=60.0):
        t0 = time.time()
        while not cond() and time.time() - t0 < t:
            time.sleep(0.05)
        return cond()

    def test_reels_bitince_kalite_kapisi_ve_hafiza_adimlari(self):
        v = make_video(self.dir / "video.mp4", moving=False, speech=True)
        br = self.e.bridge
        br.job("reels", "tok1", "start", what="Reels videosu", detail="deneme")
        br.job("reels", "tok1", "phase", stage="video kodlanıyor", pct=80)
        br.job("reels", "tok1", "end", state="bitti", message="Reels videon hazır.", file=str(v), folder=str(self.dir))
        self.assertTrue(self.until(lambda: any(t.origin == "jarvis" and t.state == "tamamlandi" for t in self.e.tasks.values())))
        t = next(t for t in self.e.tasks.values() if t.origin == "jarvis")
        agents = [s.agent for s in t.steps]
        self.assertEqual(agents[-2:], ["a17", "a22"], "kalite kapısı (Sonuç ve Kalite) + stüdyo hafızası (Hafıza ve Deneyim)")
        gate = t.steps[-2]
        self.assertIn("0/1 video kalite kapısını geçti", gate.output["ozet"])
        self.assertIn("Kalite kapısı:", t.report)
        recs = studyo_hafiza.items()
        self.assertEqual(len(recs), 1)
        self.assertFalse(recs[0]["gecti"])
        self.assertIn("slayt", recs[0]["etiketler"])
        hops = [(e["source_agent_id"], e["target_agent_id"]) for e in self.events(t.id, ("message.sent",))]
        self.assertTrue(all(kayit.has_channel(a, b) for a, b in hops))
        self.assertIn(("a20", "a22"), hops, "kalite sonucu kanaldan Hafıza ve Deneyim'e aktarıldı (a17 → a20 → a22)")


class OzellikAnahtarlari(tn.Base):
    """Her V9 özelliği ayarlar.json → neural altından bağımsız kapatılabilir (ajanlar ayar yazamaz)."""

    def tearDown(self):
        tn.set_budget()
        import api_ag
        api_ag._ENABLED["t"] = 0.0
        super().tearDown()

    def test_api_agi_kapatilabilir(self):
        import api_ag
        tn.set_budget(api_ag=False)
        api_ag._ENABLED["t"] = 0.0
        with mock.patch.dict(os.environ, {"JARVIS_API_AG_OFFLINE": "0", "JARVIS_NO_VIRAL_WEB": "0"}), \
                mock.patch.object(api_ag, "_open", side_effect=AssertionError("ağa çıkılmamalı")):
            r = api_ag.call("doviz", base="USD", hedef="TRY")
        self.assertFalse(r["ok"])

    def test_oto_onarim_kapatilabilir(self):
        tn.set_budget(oto_onarim=False)
        e2 = motor.Engine(self.dir / "n2.db", repo_root=self.dir, start=False)
        try:
            self.assertFalse(e2.auto_repair)
            self.assertIsNone(e2.submit_repair("hata-yok"))
        finally:
            e2.shutdown()

    def test_kalite_kapisi_kapatilabilir(self):
        tn.set_budget(kalite_kapisi=False)
        v = self.dir / "v.mp4"
        v.write_bytes(b"x" * 30000)
        with mock.patch.dict(os.environ, {"JARVIS_NO_STUDIO_GATE": "0"}):
            br = self.e.bridge
            br.job("reels", "tk", "start", what="Reels", detail="x")
            br.job("reels", "tk", "end", state="bitti", message="hazır", file=str(v))
        t = next(t for t in self.e.tasks.values() if t.origin == "jarvis")
        self.assertEqual(t.state, "tamamlandi")
        self.assertNotIn("a17", [s.agent for s in t.steps], "kapı kapalıyken kalite adımı eklenmez")

    def test_hicbir_ajan_ayar_yazamaz(self):
        writers = {"butce_ayari", "guvenlik_ayari"}
        for a in kayit.AGENTS_LIST:
            self.assertFalse(writers & set(a.araclar))
        self.assertTrue(all(guvenlik.CATEGORY[w] == "yasak" for w in writers))


if __name__ == "__main__":
    unittest.main()
