"""Otonom gorev motoru (ajan.py): plan dogrulama (beyaz liste), calistirma, iptal, duraklatma, onay atlama, hata yalitimi,
gecmis, panel entegrasyonu. Gemini ve araclar sahtedir; gercek bilgisayara/ag'a dokunmaz."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import inspect
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402  (gecici ortam degiskenleri)
from test_panel import PanelTestBase  # noqa: E402

import ajan  # noqa: E402
from panel.tasks import Cancelled  # noqa: E402

_TD = Path(tempfile.mkdtemp(prefix="jarvis_ajan_test_"))


def fake_handlers(log=None, **over):
    log = log if log is not None else []

    def make(name):
        def fn(**kw):
            log.append((name, kw))
            return f"{name} sonucu {json.dumps(kw, ensure_ascii=False)}"
        return fn
    h = {n: make(n) for n in ajan.SAFE_STEPS}
    h.update(over)
    return h


def planner(steps, note=""):
    return lambda prompt: ({"adimlar": steps, "not": note}, "gemini")


class Temel(unittest.TestCase):
    def setUp(self):
        self.hist = _TD / f"gecmis{time.time_ns()}.json"
        self.p = mock.patch.object(ajan, "HISTORY_FILE", self.hist)
        self.p.start()
        self.a = ajan.Ajan()

    def tearDown(self):
        self.p.stop()


class PlanDogrulama(unittest.TestCase):
    def test_gecerli_plan(self):
        steps, note = ajan.validate_plan({"adimlar": [
            {"arac": "web_lookup", "arglar": {"query": "dolar kuru"}, "neden": "kur"},
            {"arac": "sys_info", "arglar": {}}], "not": "ok"})
        self.assertEqual([s.tool for s in steps], ["web_lookup", "sys_info"])
        self.assertEqual(steps[0].args, {"query": "dolar kuru"})
        self.assertEqual(note, "ok")

    def test_izinsiz_araclar_elenir(self):
        steps, note = ajan.validate_plan({"adimlar": [
            {"arac": "pc_files", "arglar": {"query": "x"}},
            {"arac": "delete_note", "arglar": {"id": 1}},
            {"arac": "pc_input", "arglar": {"text": "rm"}},
            {"arac": "open_app", "arglar": {"name": "chrome"}},
            {"arac": "confirm_action", "arglar": {"yes": True}},
            {"arac": "memory_manage", "arglar": {"action": "forget"}},
            {"arac": "web_lookup", "arglar": {"query": "hava"}}]})
        self.assertEqual([s.tool for s in steps], ["web_lookup"])
        for bad in ("pc_files", "delete_note", "pc_input", "open_app", "confirm_action", "memory_manage"):
            self.assertIn(bad, note)

    def test_bildirilmeyen_arguman_atilir_ve_sabit_arguman_zorlanir(self):
        steps, _ = ajan.validate_plan({"adimlar": [
            {"arac": "web_lookup", "arglar": {"query": "a", "shell": "calc.exe", "path": "C:\\"}},
            {"arac": "task_manage", "arglar": {"action": "done", "id": 3}}]})
        self.assertEqual(steps[0].args, {"query": "a"})
        self.assertEqual(steps[1].args, {"action": "list"})                 # gorevi bitirme/silme planlanamaz

    def test_adim_siniri_ve_tekrar(self):
        many = [{"arac": "web_lookup", "arglar": {"query": f"q{i}"}} for i in range(20)]
        steps, _ = ajan.validate_plan({"adimlar": many})
        self.assertEqual(len(steps), ajan.MAX_STEPS)
        steps, _ = ajan.validate_plan({"adimlar": [{"arac": "sys_info"}, {"arac": "sys_info"}, {"arac": "sys_info", "arglar": {}}]})
        self.assertEqual(len(steps), 1)

    def test_bozuk_cikti_cokertmez(self):
        for bad in (None, "metin", 5, [], {}, {"adimlar": "x"}, {"adimlar": [1, None, "a"]}, {"adimlar": [{"arac": 5}]},
                    {"adimlar": [{"arac": "web_lookup", "arglar": "x"}]}, [{"arac": "sys_info"}]):
            steps, note = ajan.validate_plan(bad)
            self.assertIsInstance(steps, list)
        self.assertEqual([s.tool for s in ajan.validate_plan([{"arac": "sys_info"}])[0]], ["sys_info"])   # duz liste de kabul

    def test_uzun_arguman_kisaltilir(self):
        steps, _ = ajan.validate_plan({"adimlar": [{"arac": "add_note", "arglar": {"text": "x" * 5000}}]})
        self.assertEqual(len(steps[0].args["text"]), 300)

    def test_beyaz_liste_butunlugu(self):
        import araclar
        forbidden = {"pc_files", "pc_input", "pc_app", "pc_window", "pc_command", "pc_do", "pc_browser", "pc_volume", "pc_screenshot",
                     "pc_spotify", "delete_note", "forget", "memory_manage", "confirm_action", "open_app", "open_website",
                     "control_media", "make_reels", "make_shorts", "studio_make", "studio_render", "set_reminder", "set_timer",
                     "add_event", "remember", "memory_save", "project_update"}
        self.assertEqual(set(ajan.SAFE_STEPS) & forbidden, set())
        for name, spec in ajan.SAFE_STEPS.items():
            self.assertIn(name, araclar.HANDLERS, name)
            sig = inspect.signature(araclar.HANDLERS[name])
            for a in spec["args"]:
                self.assertTrue(a in sig.parameters or any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()), f"{name}.{a}")

    def test_plan_istemi_katalog_ve_hedefi_icerir(self):
        p = ajan.plan_prompt("dolar kuru ne")
        self.assertIn("web_lookup", p)
        self.assertIn("dolar kuru ne", p)
        self.assertNotIn("pc_files", p)

    def test_gemini_plan_uretemezse_anlasilir_hata(self):
        with self.assertRaises(RuntimeError):
            ajan.make_plan("hedef var", ask=lambda p: (None, "yok"))


class Calistirma(Temel):
    def test_adimlar_sirayla_calisir_ve_rapor_yazilir(self):
        log = []
        h = fake_handlers(log)
        updates = []
        run = self.a.run("Hava ve sistem durumu", ask=planner([{"arac": "get_weather", "arglar": {"location": "Ankara"}},
                                                                {"arac": "sys_info"}]),
                         say=lambda p: "RAPOR: hava ve sistem tamam", handlers=h, on_update=lambda r: updates.append(r.state))
        self.assertEqual(run.state, "done")
        self.assertEqual([c[0] for c in log], ["get_weather", "sys_info"])
        self.assertEqual(log[0][1], {"location": "Ankara"})
        self.assertTrue(all(s.state == "done" for s in run.steps))
        self.assertEqual(run.report, "RAPOR: hava ve sistem tamam")
        self.assertIn("running", updates)
        self.assertEqual(updates[-1], "done")
        hist = json.loads(self.hist.read_text(encoding="utf-8"))
        self.assertEqual(hist[-1]["goal"], "Hava ve sistem durumu")
        self.assertEqual(hist[-1]["state"], "done")

    def test_rapor_istemi_yalniz_cikti_metinlerine_dayanir(self):
        prompts = []
        self.a.run("Dolar kuru nedir", ask=planner([{"arac": "web_lookup", "arglar": {"query": "dolar"}}]),
                   say=lambda p: prompts.append(p) or "ok", handlers=fake_handlers())
        self.assertIn("uydurma", prompts[0])
        self.assertIn("web_lookup sonucu", prompts[0])

    def test_adimsiz_plan(self):
        run = self.a.run("Merhaba nasılsın", ask=planner([]), say=lambda p: "Sohbet yeterli", handlers=fake_handlers())
        self.assertEqual(run.state, "done")
        self.assertEqual(run.steps, [])

    def test_arac_hatasi_adimi_hata_yapar_digerleri_surer(self):
        def kirik(**kw):
            raise RuntimeError("ag yok")
        h = fake_handlers(web_lookup=kirik)
        run = self.a.run("Araştır ve sistemi söyle", ask=planner([{"arac": "web_lookup", "arglar": {"query": "x"}}, {"arac": "sys_info"}]),
                         say=lambda p: "kismi rapor", handlers=h)
        self.assertEqual([s.state for s in run.steps], ["error", "done"])
        self.assertEqual(run.state, "done")

    def test_hepsi_basarisizsa_rapor_gemini_cagirmaz(self):
        def kirik(**kw):
            raise RuntimeError("yok")
        called = []
        run = self.a.run("sadece arama", ask=planner([{"arac": "web_lookup", "arglar": {"query": "x"}}]),
                         say=lambda p: called.append(1) or "x", handlers=fake_handlers(web_lookup=kirik))
        self.assertEqual(called, [])
        self.assertIn("başarıyla tamamlanamadı", run.report)

    def test_onay_isteyen_adim_atlanir_ve_bekleyen_onay_temizlenir(self):
        import onay
        h = fake_handlers(sys_info=lambda **kw: onay.request("sys_info", {}, "Emin misin?"))
        run = self.a.run("sistem", ask=planner([{"arac": "sys_info"}]), say=lambda p: "r", handlers=h)
        self.assertEqual(run.steps[0].state, "skipped")
        self.assertIsNone(onay._pending)                                     # onay bekleyen islem kalmadi

    def test_gemini_rapor_yazamazsa_ham_sonuc(self):
        def bozuk(p):
            raise RuntimeError("kota")
        run = self.a.run("hava", ask=planner([{"arac": "get_weather"}]), say=bozuk, handlers=fake_handlers())
        self.assertEqual(run.state, "done")
        self.assertIn("ham sonuçlar", run.report)
        self.assertIn("get_weather sonucu", run.report)

    def test_plan_hatasi_gorevi_hataya_alir(self):
        run = self.a.run("hedef var", ask=lambda p: (None, "yok"), handlers=fake_handlers())
        self.assertEqual(run.state, "error")
        self.assertIn("Gemini plan", run.error)
        self.assertIn("error", json.loads(self.hist.read_text(encoding="utf-8"))[-1]["state"])

    def test_kisa_hedef_reddedilir(self):
        with self.assertRaises(ValueError):
            self.a.run("a", ask=planner([]))

    def test_ayni_anda_tek_gorev(self):
        gate = threading.Event()
        started = threading.Event()

        def yavas(**kw):
            started.set()
            gate.wait(5)
            return "ok"
        h = fake_handlers(sys_info=yavas)
        res = []
        t = threading.Thread(target=lambda: res.append(self.a.run("uzun is", ask=planner([{"arac": "sys_info"}]), say=lambda p: "r",
                                                                   handlers=h)))
        t.start()
        self.assertTrue(started.wait(3))
        with self.assertRaises(RuntimeError):
            self.a.run("ikinci is", ask=planner([]), handlers=h)
        gate.set()
        t.join(5)
        self.assertEqual(res[0].state, "done")

    def test_sonuc_metni_sinirlanir(self):
        h = fake_handlers(web_lookup=lambda **kw: "x" * 50_000)
        run = self.a.run("uzun cikti", ask=planner([{"arac": "web_lookup", "arglar": {"query": "q"}}]), say=lambda p: "r", handlers=h)
        self.assertEqual(len(run.steps[0].result), ajan.MAX_RESULT)

    def test_gecmis_sinirli(self):
        for i in range(ajan.KEEP_RUNS + 5):
            self.a.run(f"hedef numara {i}", ask=planner([]), say=lambda p: "r", handlers=fake_handlers())
        hist = json.loads(self.hist.read_text(encoding="utf-8"))
        self.assertEqual(len(hist), ajan.KEEP_RUNS)
        self.assertEqual(hist[-1]["goal"], f"hedef numara {ajan.KEEP_RUNS + 4}")
        self.assertEqual(len(self.a.history()), ajan.KEEP_RUNS)


class IptalDuraklat(Temel):
    def test_iptal_kalan_adimlari_calistirmaz(self):
        log = []
        n = {"c": 0}

        def check():
            n["c"] += 1
            if n["c"] >= 3:                                                   # 2. adimdan once iptal
                raise Cancelled()
        with self.assertRaises(Cancelled):
            self.a.run("uc adimlik is", check=check, ask=planner([{"arac": "sys_info"}, {"arac": "list_notes"}, {"arac": "list_timers"}]),
                       say=lambda p: "r", handlers=fake_handlers(log))
        self.assertLess(len(log), 3)
        run = self.a.current
        self.assertEqual(run.state, "cancelled")
        self.assertTrue(all(s.state in ("done", "cancelled") for s in run.steps))
        self.assertEqual(json.loads(self.hist.read_text(encoding="utf-8"))[-1]["state"], "cancelled")
        # iptalden sonra yeni gorev baslatilabilir
        run2 = self.a.run("yeni gorev", ask=planner([]), say=lambda p: "r", handlers=fake_handlers())
        self.assertEqual(run2.state, "done")

    def test_duraklat_ve_devam(self):
        log = []
        states = []
        once = {"v": False}

        def upd(run):
            states.append(run.state)
            if run.state == "running" and not once["v"]:                      # plan bitti, ilk adimdan once kullanici duraklatir
                once["v"] = True
                self.assertTrue(self.a.pause())
        res = []
        h = fake_handlers(log)
        t = threading.Thread(target=lambda: res.append(self.a.run("duraklatilacak", on_update=upd, say=lambda p: "r", handlers=h,
                                                                   ask=planner([{"arac": "sys_info"}, {"arac": "list_notes"}]))))
        t.start()
        time.sleep(0.6)
        self.assertEqual(len(log), 0)                                          # duraklatilmisken adim calismaz
        self.assertTrue(self.a.paused)
        self.assertEqual(self.a.current.state, "paused")
        self.assertTrue(self.a.resume())
        t.join(5)
        self.assertEqual(res[0].state, "done")
        self.assertEqual(len(log), 2)
        self.assertIn("paused", states)

    def test_duraklatilmisken_iptal_edilebilir(self):
        flag = threading.Event()

        def check():
            if flag.is_set():
                raise Cancelled()
        once = {"v": False}

        def upd(run):
            if run.state == "running" and not once["v"]:
                once["v"] = True
                self.a.pause()
        err = []

        def go():
            try:
                self.a.run("iptal edilecek is", check=check, on_update=upd, ask=planner([{"arac": "sys_info"}]), say=lambda p: "r",
                           handlers=fake_handlers())
            except Cancelled:
                err.append("iptal")
        t = threading.Thread(target=go)
        t.start()
        time.sleep(0.5)
        self.assertTrue(self.a.paused)
        flag.set()
        t.join(5)
        self.assertEqual(err, ["iptal"])
        self.assertEqual(self.a.current.state, "cancelled")

    def test_pause_resume_durumlari(self):
        self.assertFalse(self.a.pause())                                       # calisan gorev yok
        self.assertFalse(self.a.resume())


class PanelEntegrasyonu(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.hist = _TD / f"panel{time.time_ns()}.json"
        self.hp = mock.patch.object(ajan, "HISTORY_FILE", self.hist)
        self.hp.start()
        ajan.AJAN.current = None
        ajan.AJAN._pause.clear()

    def tearDown(self):
        self.hp.stop()
        super().tearDown()

    def test_dugmeler_ve_bos_hedef(self):
        m = self.mod("tasks")
        self.assertEqual(set(m.na_buttons), set())
        m.invoke("agent_run")
        self.assertIn("hedefi yaz", self.panel.last_msg["tasks"][0])
        m.invoke("agent_pause")
        self.assertIn("Çalışan otonom görev yok", self.panel.last_msg["tasks"][0])
        m.invoke("agent_cancel")
        self.assertIn("Çalışan otonom görev yok", self.panel.last_msg["tasks"][0])

    def test_hedef_calistirilir_adimlar_ve_rapor_gorunur(self):
        m = self.mod("tasks")
        plan = {"adimlar": [{"arac": "sys_info", "neden": "durum"}, {"arac": "list_notes", "neden": "notlar"}]}
        with mock.patch("studio.llm.ask_json", return_value=(plan, "gemini")), \
                mock.patch("studio.llm.gemini", return_value="• Sistem sağlıklı\n• Not yok"), \
                mock.patch.dict("araclar.HANDLERS", {"sys_info": lambda **kw: "CPU %5", "list_notes": lambda **kw: "Not yok"}):
            m.goal.set("Sistemim sağlıklı mı ve notlarım neler?")
            m.invoke("agent_run")
            self.settle()
        txt = m.t_report.get("1.0", "end")
        self.assertIn("Sistem sağlıklı", txt)
        rows = [m.tv_steps.item(i, "values") for i in m.tv_steps.get_children()]
        self.assertEqual([r[1] for r in rows], ["sys_info", "list_notes"])
        self.assertTrue(all(r[2] == "tamam" for r in rows), rows)
        self.assertIn("tamamlandı", m.l_agent.cget("text"))
        self.assertIn("Görev tamamlandı", self.panel.last_msg["tasks"][0])
        self.assertEqual(json.loads(self.hist.read_text(encoding="utf-8"))[-1]["state"], "done")

    def test_gemini_yoksa_anlasilir_hata(self):
        m = self.mod("tasks")
        with mock.patch("studio.llm.ask_json", return_value=(None, "yok")):
            m.goal.set("Bir şey araştır bakalım")
            m.invoke("agent_run")
            self.settle()
        self.assertIn("Gemini plan", self.panel.last_msg["tasks"][0])

    def test_calisirken_duraklat_devam_ve_iptal(self):
        m = self.mod("tasks")
        gate = threading.Event()
        started = threading.Event()

        def yavas(**kw):
            started.set()
            gate.wait(5)
            return "geldi"
        plan = {"adimlar": [{"arac": "sys_info"}, {"arac": "list_notes"}]}
        with mock.patch("studio.llm.ask_json", return_value=(plan, "gemini")), \
                mock.patch("studio.llm.gemini", return_value="rapor"), \
                mock.patch.dict("araclar.HANDLERS", {"sys_info": yavas, "list_notes": lambda **kw: "x"}):
            m.goal.set("uzun otonom gorev deneme")
            m.invoke("agent_run")
            self.assertTrue(started.wait(3))
            m.invoke("agent_pause")
            self.assertTrue(ajan.AJAN.paused)
            self.root.update()
            m.tick()
            self.assertEqual(m.buttons["agent_pause"].cget("text"), "Devam")
            m.invoke("agent_cancel")                                          # duraklatilmisken iptal: duraklama kalkar
            gate.set()
            self.settle()
        self.assertFalse(ajan.AJAN.paused)
        self.assertEqual(ajan.AJAN.current.state, "cancelled")
        self.assertEqual(m.tasks["agent_run"].state, "cancelled")
        self.assertEqual(m.buttons["agent_pause"].cget("text"), "Duraklat")

    def test_gorev_akisi_adimlari_gosterir(self):
        m = self.mod("tasks")
        run = ajan.Run(99, "deneme hedefi", state="running", steps=[
            ajan.Step(1, "sys_info", {}, state="done", ms=12), ajan.Step(2, "web_lookup", {"query": "q"}, state="running"),
            ajan.Step(3, "list_notes", {}, state="pending")])
        ajan.AJAN.current = run
        m.refresh()
        labels = [m.flow.itemcget(i, "text") for i in m.flow.find_all() if m.flow.type(i) == "text"]
        self.assertTrue(any("1. sys_info" in t for t in labels))
        self.assertTrue(any("BEKLİYOR" in t for t in labels), labels)
        ajan.AJAN.current = None


if __name__ == "__main__":
    unittest.main(verbosity=2)
