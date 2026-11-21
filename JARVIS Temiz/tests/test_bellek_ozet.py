"""Hafiza: eski konusma ozetlerini birlestirme (bellek.consolidate). Gecici veritabani, sahte Gemini; gercek hafizaya DOKUNMAZ."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_bellek  # noqa: E402  (gecici DB ortami)
from test_bellek import fresh  # noqa: E402

import bellek  # noqa: E402

DAY = 86400.0


def add_episodes(n: int, base_age_days: float = 30.0) -> list[int]:
    """n konusma ozeti ekler; en eskisi base_age_days gun once, her biri 1 gun arayla."""
    ids = []
    now = time.time()
    for i in range(n):
        mid, st = bellek.save(f"Kaan {i} numaralı konuşmada farklı bir proje üzerine çalıştı detay{i} konu{i}", "episode", 2, "auto")
        assert mid is not None, st
        with bellek._lock:
            c = bellek._db()
            c.execute("UPDATE mem SET updated=? WHERE id=?", (now - (base_age_days - i) * DAY, mid))
            c.commit()
        ids.append(mid)
    return ids


def episodes():
    with bellek._lock:
        return [dict(r) for r in bellek._db().execute("SELECT id, text FROM mem WHERE kind='episode' ORDER BY updated")]


class Birlestirme(unittest.TestCase):
    def setUp(self):
        fresh()
        self.prompts = []

    def ask(self, text="Kaan ağırlıklı olarak JARVIS projesi ve Shorts stüdyosu üzerinde çalışıyor; ses gecikmesini iyileştirmek istiyor."):
        def f(prompt):
            self.prompts.append(prompt)
            return {"ozet": text}
        return f

    def test_az_ozet_varsa_dokunmaz_ve_gemini_cagirmaz(self):
        add_episodes(bellek.KEEP_RECENT + bellek.MIN_MERGE - 1)
        r = bellek.consolidate(self.ask())
        self.assertEqual(r["merged"], 0)
        self.assertEqual(self.prompts, [])
        self.assertEqual(len(episodes()), bellek.KEEP_RECENT + bellek.MIN_MERGE - 1)

    def test_eskileri_birlestirir_yenileri_korur(self):
        ids = add_episodes(bellek.KEEP_RECENT + 8)
        r = bellek.consolidate(self.ask())
        self.assertEqual(r, {"merged": 8, "reason": "ok"})
        left = episodes()
        self.assertEqual(len(left), bellek.KEEP_RECENT + 1)                       # en yeni 8 + 1 donem ozeti
        self.assertEqual(sum(1 for e in left if e["text"].startswith(bellek.DIGEST)), 1)
        self.assertTrue(set(ids[8:]) <= {e["id"] for e in left})                  # en yeniler duruyor
        self.assertTrue(set(ids[:8]).isdisjoint({e["id"] for e in left}))
        self.assertEqual(len(self.prompts), 1)
        self.assertIn("konu0", self.prompts[0])
        self.assertNotIn(f"konu{bellek.KEEP_RECENT + 8 - 1}", self.prompts[0])    # yeniler istemde yok

    def test_birlestirilenler_cop_kutusuna_gider(self):
        add_episodes(bellek.KEEP_RECENT + 7)
        with bellek._lock:
            before = bellek._db().execute("SELECT COUNT(*) FROM trash").fetchone()[0]
        bellek.consolidate(self.ask())
        with bellek._lock:
            after = bellek._db().execute("SELECT COUNT(*) FROM trash").fetchone()[0]
        self.assertEqual(after - before, 7)

    def test_ikinci_tur_onceki_ozeti_de_katar_ve_tek_ozet_kalir(self):
        add_episodes(bellek.KEEP_RECENT + 7, 60)
        bellek.consolidate(self.ask("ILK_OZET_BILGISI: JARVIS projesi başladı ve ses sistemi kuruldu, gecikme ölçüldü."))
        add_episodes(7, 20)                                                        # yeni eski sayilacaklar
        self.prompts.clear()
        r = bellek.consolidate(self.ask("IKINCI_OZET: proje büyüdü; Shorts stüdyosu ve hafıza sistemi eklendi, testler yazıldı."))
        self.assertGreater(r["merged"], 0)
        self.assertIn("ILK_OZET_BILGISI", self.prompts[0])
        digests = [e for e in episodes() if e["text"].startswith(bellek.DIGEST)]
        self.assertEqual(len(digests), 1)
        self.assertIn("IKINCI_OZET", digests[0]["text"])

    def test_hata_ve_kotu_cevap_hicbir_seyi_degistirmez(self):
        add_episodes(bellek.KEEP_RECENT + 8)
        n = len(episodes())

        def boom(p):
            raise RuntimeError("Gemini kota")
        self.assertEqual(bellek.consolidate(boom)["merged"], 0)
        self.assertEqual(bellek.consolidate(lambda p: None)["merged"], 0)
        self.assertEqual(bellek.consolidate(lambda p: {"ozet": "kısa"})["merged"], 0)
        self.assertEqual(bellek.consolidate(lambda p: {"ozet": "parola: hunter2 ve şifre bilgisi bunun içinde duruyor işte"})["merged"], 0)
        self.assertEqual(len(episodes()), n)

    def test_profil_ozeti_ve_son_konusmayi_ayri_gosterir(self):
        add_episodes(bellek.KEEP_RECENT + 8)
        bellek.consolidate(self.ask("DONEM_OZETI_METNI: uzun süredir JARVIS ve Shorts üzerinde çalışıyor, ses gecikmesi iyileştirildi."))
        p = bellek.profile_text()
        self.assertIn("Eski konuşmaların özeti: DONEM_OZETI_METNI", p)
        self.assertIn("Önceki konuşmadan", p)
        self.assertNotIn(bellek.DIGEST, p)                                        # on ek sizmaz
        self.assertNotIn("Önceki konuşmadan (" + time.strftime("%d.%m") + "): " + bellek.DIGEST, p)

    def test_profil_ozet_yoksa_eskisi_gibi(self):
        add_episodes(3, 2)
        p = bellek.profile_text()
        self.assertIn("Önceki konuşmadan", p)
        self.assertNotIn("Eski konuşmaların özeti", p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
