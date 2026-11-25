"""Planli otomasyonlar (zamanli.py): dogrulama, saat/gun mantigi, gunde bir kez, kacan zaman, mesgul durum, bildirim, kalicilik, panel."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402
from test_panel import PanelTestBase  # noqa: E402

import zamanli  # noqa: E402

_TD = Path(tempfile.mkdtemp(prefix="jarvis_zamanli_test_"))


class Temel(unittest.TestCase):
    def setUp(self):
        self.f = _TD / f"z{time.time_ns()}.json"
        self.p = mock.patch.object(zamanli, "FILE", self.f)
        self.p.start()

    def tearDown(self):
        self.p.stop()


class Ekleme(Temel):
    def test_ekle_listele_sil(self):
        it, msg = zamanli.add("İstanbul hava durumunu söyle", "08:30", "hafta içi")
        self.assertIsNotNone(it, msg)
        self.assertEqual(zamanli.list_items()[0]["hhmm"], "08:30")
        self.assertEqual(zamanli.remove(it["id"]), "Silindi.")
        self.assertEqual(zamanli.list_items(), [])
        self.assertEqual(zamanli.remove("yok"), "Kayıt bulunamadı.")

    def test_gecersiz_girdiler(self):
        for goal, t, d in (("kısa", "08:30", "her gün"), ("x" * 400, "08:30", "her gün"), ("geçerli hedef var", "25:00", "her gün"),
                           ("geçerli hedef var", "8.30", "her gün"), ("geçerli hedef var", "", "her gün"),
                           ("geçerli hedef var", "08:30", "yok gün"), ("geçerli hedef var", "08:61", "her gün")):
            it, msg = zamanli.add(goal, t, d)
            self.assertIsNone(it, (goal[:10], t, d))
            self.assertTrue(msg)
        self.assertEqual(zamanli.list_items(), [])

    def test_en_fazla_6_ve_tekrar_yok(self):
        for i in range(zamanli.MAX_ITEMS):
            self.assertIsNotNone(zamanli.add(f"hedef numara {i}", f"0{i}:00")[0])
        it, msg = zamanli.add("bir tane daha var", "09:00")
        self.assertIsNone(it)
        self.assertIn("En fazla", msg)
        zamanli.remove(zamanli.list_items()[0]["id"])
        self.assertIsNone(zamanli.add("hedef numara 3", "03:00")[0])         # ayni hedef + saat
        self.assertIsNotNone(zamanli.add("hedef numara 3", "03:05")[0])

    def test_ac_kapat(self):
        it, _ = zamanli.add("kapatilacak otomasyon", "10:00")
        self.assertEqual(zamanli.set_enabled(it["id"], False), "Kapatıldı.")
        self.assertFalse(zamanli.list_items()[0]["enabled"])
        self.assertEqual(zamanli.set_enabled(it["id"], True), "Açıldı.")
        self.assertEqual(zamanli.set_enabled("yok", True), "Kayıt bulunamadı.")

    def test_bozuk_dosya_cokertmez(self):
        self.f.write_text("{bozuk json", encoding="utf-8")
        self.assertEqual(zamanli.list_items(), [])
        it, _ = zamanli.add("bozuktan sonra ekle", "07:00")
        self.assertIsNotNone(it)
        self.f.write_text(json.dumps([{"id": "a", "goal": "x", "hhmm": "99:99"}, "metin", 5, {"x": 1}]), encoding="utf-8")
        self.assertEqual(len(zamanli.list_items()), 1)                       # kimlikli tek kayit
        self.assertEqual(zamanli.due_items(dt.datetime(2026, 11, 19, 12, 0)), [])


class Zamanlama(Temel):
    def _at(self, h, m, day=19):                 # 2026-11-19 = PERSEMBE
        return dt.datetime(2026, 11, day, h, m, 5)

    def test_saati_gelince_ve_gunde_bir_kez(self):
        it, _ = zamanli.add("sabah ozeti hazirla", "08:30")
        self.assertEqual(zamanli.due_items(self._at(8, 29)), [])
        self.assertEqual([i["id"] for i in zamanli.due_items(self._at(8, 30))], [it["id"]])
        zamanli._mark(it["id"], "2026-11-19", "done")
        self.assertEqual(zamanli.due_items(self._at(8, 31)), [])             # bugun calisti
        self.assertEqual(len(zamanli.due_items(self._at(8, 31, 20))), 1)     # ertesi gun yeniden

    def test_gun_secimi(self):
        zamanli.add("hafta ici hedefi var", "09:00", "hafta içi")
        zamanli.add("hafta sonu hedefi var", "09:00", "hafta sonu")
        weekday = zamanli.due_items(self._at(9, 1, 19))                      # persembe
        weekend = zamanli.due_items(self._at(9, 1, 21))                      # cumartesi
        self.assertEqual([i["days"] for i in weekday], ["hafta içi"])
        self.assertEqual([i["days"] for i in weekend], ["hafta sonu"])

    def test_kacan_zaman_telafi_siniri(self):
        zamanli.add("gec kalinan hedefler", "08:00")
        self.assertEqual(len(zamanli.due_items(self._at(10, 30))), 1)        # 2,5 saat gec: telafi
        self.assertEqual(zamanli.due_items(self._at(11, 30)), [])           # 3 saatten fazla: atla

    def test_kapali_otomasyon_calismaz(self):
        it, _ = zamanli.add("kapali olacak hedef", "08:00")
        zamanli.set_enabled(it["id"], False)
        self.assertEqual(zamanli.due_items(self._at(8, 1)), [])


class Zamanlayici(Temel):
    def setUp(self):
        super().setUp()
        self.s = zamanli.Scheduler()
        self.got = []
        self.s.notifier = self.got.append

    def _wait(self, n=1, t=3.0):
        end = time.monotonic() + t
        while len(self.got) < n and time.monotonic() < end:
            time.sleep(0.02)

    def test_calistirir_bildirir_ve_tekrar_etmez(self):
        zamanli.add("hava ve sistem ozeti", "08:30")
        calls = []
        self.s.runner = lambda goal: calls.append(goal) or types.SimpleNamespace(state="done", report="Hava güzel, sistem iyi", error="")
        now = dt.datetime(2026, 11, 19, 8, 31, 0)
        self.assertEqual(self.s.tick(now), 1)
        self._wait()
        self.assertEqual(calls, ["hava ve sistem ozeti"])
        self.assertIn("Hava güzel", self.got[0])
        self.assertIn("Planlı görev", self.got[0])
        time.sleep(0.1)
        self.assertEqual(self.s.tick(now), 0)                                # ayni gun ikinci kez yok
        self.assertEqual(zamanli.list_items()[0]["last_state"], "done")
        self.assertEqual(zamanli.list_items()[0]["last_run"], "2026-11-19")

    def test_hata_bildirilir_ve_tekrar_denenmez(self):
        zamanli.add("hata verecek hedef", "08:30")

        def kirik(goal):
            raise RuntimeError("Gemini kota")
        self.s.runner = kirik
        self.s.tick(dt.datetime(2026, 11, 19, 8, 31))
        self._wait()
        self.assertIn("çalışmadı", self.got[0])
        self.assertEqual(zamanli.list_items()[0]["last_state"], "error")
        time.sleep(0.1)
        self.assertEqual(self.s.tick(dt.datetime(2026, 11, 19, 8, 32)), 0)

    def test_ajan_mesgulse_beklenir(self):
        import ajan
        zamanli.add("mesgul iken ertelenir", "08:30")
        old = ajan.AJAN.current
        ajan.AJAN.current = ajan.Run(1, "baska is", state="running")
        try:
            self.assertEqual(self.s.tick(dt.datetime(2026, 11, 19, 8, 31)), 0)
            self.assertEqual(zamanli.list_items()[0]["last_run"], "")        # isaretlenmedi: sonraki turda denenir
        finally:
            ajan.AJAN.current = old

    def test_ayni_anda_tek_calisma(self):
        zamanli.add("uzun suren hedef", "08:30")
        zamanli.add("ikinci otomasyon var", "08:30")
        gate = threading.Event()
        self.s.runner = lambda goal: gate.wait(3) or types.SimpleNamespace(state="done", report="r", error="")
        now = dt.datetime(2026, 11, 19, 8, 31)
        self.assertEqual(self.s.tick(now), 1)
        self.assertEqual(self.s.tick(now), 0)                                # biri sürerken ikincisi başlamaz
        gate.set()
        self._wait()
        time.sleep(0.2)
        self.assertEqual(self.s.tick(now), 1)                                # sonra siradaki

    def test_bildirim_hatasi_yutulur(self):
        zamanli.add("bildirim patlar hedef", "08:30")
        self.s.runner = lambda g: types.SimpleNamespace(state="done", report="r", error="")
        self.s.notifier = lambda t: 1 / 0
        self.s.tick(dt.datetime(2026, 11, 19, 8, 31))
        time.sleep(0.4)
        self.assertEqual(zamanli.list_items()[0]["last_state"], "done")

    def test_thread_baslat_durdur(self):
        s = zamanli.Scheduler()
        with mock.patch.object(zamanli, "TICK_S", 0.05), mock.patch("zamanli.time.sleep"):
            s.start(lambda t: None)
            self.assertTrue(s._thread.is_alive())
            s.stop()
            s._thread.join(2)
            self.assertFalse(s._thread.is_alive())


class PanelEntegrasyonu(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.f = _TD / f"p{time.time_ns()}.json"
        self.p = mock.patch.object(zamanli, "FILE", self.f)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        super().tearDown()

    def test_ekle_ac_kapat_sil(self):
        m = self.mod("tasks")
        m.s_goal.set("kısa")
        m.invoke("sched_add")
        self.assertIn("en az 6", self.panel.last_msg["tasks"][0])
        m.s_goal.set("Hava durumunu ve sistemi özetle")
        m.s_time.set("07:45")
        m.s_days.set("hafta içi")
        m.invoke("sched_add")
        self.assertIn("Eklendi", self.panel.last_msg["tasks"][0])
        rows = [m.tv_sched.item(i, "values") for i in m.tv_sched.get_children()]
        self.assertEqual(rows[0][:2], ("07:45", "hafta içi"))
        m.invoke("sched_toggle")                                            # secim yok
        self.assertIn("listeden", self.panel.last_msg["tasks"][0])
        m.tv_sched.selection_set(m.tv_sched.get_children()[0])
        m.invoke("sched_toggle")
        self.assertFalse(zamanli.list_items()[0]["enabled"])
        m.refresh_sched()
        self.assertIn("[KAPALI]", m.tv_sched.item(m.tv_sched.get_children()[0], "values")[2])
        m.tv_sched.selection_set(m.tv_sched.get_children()[0])
        m.invoke("sched_del")
        self.assertEqual(zamanli.list_items(), [])

    def test_simdi_calistir_otonom_gorevi_baslatir(self):
        m = self.mod("tasks")
        zamanli.add("Hava durumunu ve sistemi özetle", "07:45")
        m.refresh_sched()
        m.tv_sched.selection_set(m.tv_sched.get_children()[0])
        with mock.patch.object(m, "agent_run") as ar:
            m.invoke("sched_now")
        ar.assert_called_once()
        self.assertEqual(m.goal.get(), "Hava durumunu ve sistemi özetle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
