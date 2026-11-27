"""AI Film Stüdyosu (dizi/) testleri: gerçek %APPDATA%/Videolar, ses ve ağ KULLANILMAZ.

Sahte Gemini (`hikaye.LLM`) ve sessiz TTS (Kokoro devre dışı) ile: Bible doğrulama/kilitler, tutarlılık denetimi, senaryo normalleştirme,
hikâye psikolojisi ölçümleri, prompt kütüphanesi öğrenmesi, kukla/mekân determinizmi (karakter bölümler arası birebir aynı),
uçtan uca mini render + kalite raporu + önbellek, pilot kapısı, yayın kapısı, sesli araçlar, öğrenme (veri yoksa uydurmaz), Neural eşlemesi.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_dizi_"))
os.environ["JARVIS_DIZI_DIR"] = str(TMP)
os.environ["JARVIS_DIZI_NO_OPEN"] = "1"
os.environ.setdefault("JARVIS_NO_VIRAL_WEB", "1")
os.environ["JARVIS_API_AG_OFFLINE"] = "1"
os.environ.setdefault("JARVIS_NO_STUDIO_GATE", "1")      # üretim sonrası kalite kapısı yalnız kendi testinde çalışır
os.environ.setdefault("JARVIS_STUDYO_HAFIZA", os.path.join(tempfile.gettempdir(), "jarvis_test_studyo_hafiza.json"))

import numpy as np  # noqa: E402

from dizi import bible as B  # noqa: E402
from dizi import dikkat, hikaye, kukla, mekan, ogren, promptlar, render, sesler, voice, yapim, yol  # noqa: E402


def fallback_bible(fmt="mini"):
    b = B.normalize(copy.deepcopy(hikaye.FALLBACK_BIBLE), "test", fmt)
    b["seconds"] = 45
    return b


def fallback_script(b):
    return hikaye.normalize_script(b, copy.deepcopy(hikaye.FALLBACK_PILOT), 1)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class BibleTutarlilik(unittest.TestCase):
    def test_gecersiz_gorunus_ve_ses_duzeltilir_kilitlenir(self):
        raw = {"title": "X", "characters": [
            {"name": "Ann Lee", "role": "she is the lead", "look": {"skin": "green", "hair_style": "mohawk", "height": 5,
                                                                    "top_color": "red"}, "voice": {"id": "nope"}},
            {"name": "Bo", "voice": {"id": "am_onyx"}}, {"name": "Cy", "voice": {"id": "am_onyx"}}],
               "locations": [{"name": "Lab", "type": "spaceship"}]}
        b = B.normalize(raw, "r", "shorts")
        a = b["characters"][0]
        self.assertEqual(a["look"]["skin"], "light")
        self.assertEqual(a["look"]["hair_style"], "short")
        self.assertLessEqual(a["look"]["height"], 1.12)
        self.assertTrue(a["look"]["top_color"].startswith("#"))
        voices = [c["voice"]["id"] for c in b["characters"]]
        self.assertEqual(len(voices), len(set(voices)), "iki karakter aynı sesi paylaşmamalı")
        self.assertTrue(all(v in B.VOICES for v in voices))
        self.assertEqual(b["locations"][0]["type"], "city_night")
        self.assertEqual(B.check_locks(b), [])

    def test_gerekcesiz_degisiklik_yakalanir_gerekceli_kaydedilir(self):
        b = fallback_bible()
        cid = b["characters"][0]["id"]
        b["characters"][0]["look"]["hair_color"] = "blue"
        self.assertTrue(B.check_locks(b))
        b = fallback_bible()
        self.assertFalse(B.change_look(b, cid, {"top": "hoodie"}, "", 2))
        self.assertTrue(B.change_look(b, cid, {"top": "hoodie"}, "yağmurdan sonra kıyafet değişti", 2))
        self.assertEqual(B.check_locks(b), [])
        self.assertEqual(b["look_changes"][-1]["reason"], "yağmurdan sonra kıyafet değişti")

    def test_senaryo_tutarsizliklari(self):
        b = fallback_bible()
        sc = fallback_script(b)
        self.assertEqual(B.check_script(b, sc, 1), [])
        bad = copy.deepcopy(sc)
        bad["scenes"][0]["cast"].append("ghost")
        bad["scenes"][0]["location"] = "mars"
        bad["reveals"] = ["s1"]           # s1 planı 5. bölüm → erken
        kinds = {i["tur"] for i in B.check_script(b, bad, 1)}
        self.assertTrue({"karakter", "mekan", "sir"} <= kinds)
        b["characters"][1]["status"] = "dead"
        self.assertTrue(any("öldü" in i["mesaj"] for i in B.check_script(b, sc, 2)))

    def test_bolum_kaydi_ipucu_sir_hafizasi(self):
        b = fallback_bible()
        sc = fallback_script(b)
        sc["reveals"] = ["s2"]
        B.record_episode(b, sc, 1)
        self.assertEqual(len(b["plants"]), 2)
        self.assertEqual(next(s for s in b["secrets"] if s["id"] == "s2")["revealed_in"], 1)
        self.assertIn("PREVIOUSLY", B.writer_brief(b, 2))
        self.assertIn("OPEN CLUES", B.writer_brief(b, 2))


class SenaryoMotoru(unittest.TestCase):
    def setUp(self):
        hikaye.LLM = None

    def tearDown(self):
        hikaye.LLM = None

    def test_gemini_yoksa_yedek_acikca_etiketlenir(self):
        def boom(p, t):
            raise RuntimeError("kota")
        hikaye.LLM = boom
        ideas, src = hikaye.ideas("x", "US", 3)
        self.assertEqual(src, "yedek")
        b, src = hikaye.build_bible(ideas[0], "x", 9, "mini")
        self.assertEqual(src, "yedek")
        self.assertEqual(len(b["season"]["episodes"]), 9)
        sc, src = hikaye.write_episode(b, 1)
        self.assertEqual(src, "yedek")
        self.assertTrue(sc["scenes"])
        sc2, src2 = hikaye.write_episode(b, 2)
        self.assertEqual((sc2, src2), ({}, "yok"), "2. bölüm için uydurma yedek senaryo yazılmamalı")

    def test_model_ciktisi_dogrulanir(self):
        b = fallback_bible()
        raw = {"title": "T", "scenes": [{"location": "Lighthouse", "cast": ["Mara Vance", "Nobody"], "purpose": "weird",
                                         "lighting": "laser", "music": "dubstep", "sfx": ["rain", "explosion"], "tension": "99",
                                         "shots": [{"type": "drone", "camera": "spin", "focus": "Eli", "prop": "brass_key"}],
                                         "lines": [{"speaker": "Ruth", "text": "  \"Who's there?\" ", "emotion": "furious",
                                                    "action": "dance", "shot": 7}]}]}
        sc = hikaye.normalize_script(b, raw, 1)
        s = sc["scenes"][0]
        self.assertEqual(s["location"], "lighthouse")
        self.assertNotIn("Nobody", s["cast"])
        self.assertIn("ruth_calder", s["cast"], "konuşan karakter sahneye eklenir")
        self.assertEqual((s["purpose"], s["lighting"], s["music"], s["tension"]), ("setup", "normal", "uneasy", 10))
        self.assertEqual(s["sfx"], ["rain"])
        self.assertEqual((s["shots"][0]["type"], s["shots"][0]["camera"], s["shots"][0]["prop"]), ("medium", "push_in", "brass_key"))
        ln = s["lines"][0]
        self.assertEqual((ln["text"], ln["emotion"], ln["action"], ln["shot"]), ("Who's there?", "neutral", "talk", 0))

    def test_sahte_gemini_ile_tam_akis_ve_istatistik(self):
        bible_json = copy.deepcopy(hikaye.FALLBACK_BIBLE)
        bible_json["title"] = "Neon Debt"
        pilot = copy.deepcopy(hikaye.FALLBACK_PILOT)

        def fake(prompt, t):
            if "Invent" in prompt:
                return json.dumps({"ideas": [{"title": "Neon Debt", "genre": "thriller", "scores": {"hook": 9, "originality": 8,
                                                                                                   "bingeability": 9, "producibility": 9}},
                                             {"title": "Weak", "scores": {"hook": 2}}]})
            if "series bible" in prompt:
                return json.dumps(bible_json)
            if "Write episode" in prompt:
                return "```json\n" + json.dumps(pilot) + "\n```"
            if "Story psychologist" in prompt:
                return json.dumps({"scores": {"hook": 8, "pacing": 7}, "weak": [{"scene": 2, "problem": "slow", "fix": "cut"}],
                                   "verdict": "ok"})
            return "{}"
        hikaye.LLM = fake
        ideas, src = hikaye.ideas("r", "US")
        best, why = hikaye.choose(ideas)
        self.assertEqual(best["title"], "Neon Debt")
        self.assertIn("ağırlıklı puan", why)
        b, src = hikaye.build_bible(best, "r", 3, "mini")
        self.assertEqual((src, b["title"]), ("gemini", "Neon Debt"))
        sc, src = hikaye.write_episode(b, 1)
        self.assertEqual(src, "gemini")
        rep = hikaye.review(b, sc)
        self.assertEqual(rep["model"]["scores"]["hook"], 8.0)
        self.assertTrue(any(w["kaynak"] == "model" for w in rep["weak"]))
        st = promptlar.stats()
        self.assertGreaterEqual(st["senaryo"]["ok"], 1)

    def test_bozuk_json_iki_kez_gorulunce_sablona_kalici_not(self):
        hikaye.LLM = lambda p, t: "bu json degil"
        for _ in range(2):
            hikaye.ask("fikir", "x")
        e = promptlar.stats()["fikir"]
        self.assertGreaterEqual(e["reasons"]["json"], 2)
        self.assertIn(promptlar.FIX_NOTES["json"], e["notes"])
        self.assertIn("LEARNED FIXES", promptlar.render("fikir", request="r", audience="a", n=2, trends="", genres="g"))

    def test_tekrar_eden_replik_silinir(self):
        b = fallback_bible()
        sc = fallback_script(b)
        sc["scenes"][1]["lines"].append(dict(sc["scenes"][0]["lines"][0]))
        self.assertEqual(hikaye.dedupe_lines(sc), 1)


class DikkatAnalizi(unittest.TestCase):
    def test_pilot_kanca_ve_son_guclu(self):
        b = fallback_bible()
        r = dikkat.script_scores(b, fallback_script(b))
        self.assertGreaterEqual(r["puanlar"]["ilk_3_saniye"], 8)
        self.assertGreaterEqual(r["puanlar"]["son"], 7)
        self.assertEqual(r["puanlar"]["tutarlilik"], 10)
        self.assertIn("TAHMİNİ", r["uyari"])

    def test_zayif_sahneler_bulunur(self):
        b = fallback_bible()
        sc = fallback_script(b)
        sc["scenes"][1]["purpose"] = sc["scenes"][2]["purpose"] = "setup"
        sc["scenes"][1]["tension"], sc["scenes"][2]["tension"] = 9, 3
        sc["scenes"][2]["lines"][0]["text"] = "Well, as you know, let me explain the whole entire long history of this little town to you now"
        probs = {w["problem"] for w in dikkat.weak_scenes(sc) if w["scene"] == 2}
        self.assertTrue(any("aynı işlev" in p for p in probs))
        self.assertTrue(any("Gerilim" in p for p in probs))
        self.assertTrue(any("uzun replik" in p for p in probs))
        self.assertTrue(any("dolgu" in p for p in probs))

    def test_duzeltme_puani_artmazsa_eski_kalir(self):
        b = fallback_bible()
        sc = fallback_script(b)
        worse = copy.deepcopy(sc)
        worse["scenes"][0]["lines"][0]["text"] = "Hello everyone and welcome to a very normal and calm evening in town"
        hikaye.LLM = lambda p, t: json.dumps({"scenes": worse["scenes"]})
        try:
            new, changed = hikaye.revise(b, sc, [{"scene": 0, "problem": "x", "fix": "y"}])
        finally:
            hikaye.LLM = None
        self.assertFalse(changed)
        self.assertEqual(new, sc)


class CizimTutarliligi(unittest.TestCase):
    def test_ayni_karakter_her_seferinde_birebir_ayni(self):
        b = fallback_bible()
        look = b["characters"][0]["look"]
        p = kukla.Pose(expression="scared", mouth_open=0.5, arm_r=(80, 85))
        h1 = hashlib.md5(kukla.draw(look, p, 60)[0].tobytes()).hexdigest()
        h2 = hashlib.md5(kukla.draw(copy.deepcopy(look), p, 60)[0].tobytes()).hexdigest()
        self.assertEqual(h1, h2)
        other = hashlib.md5(kukla.draw(b["characters"][1]["look"], p, 60)[0].tobytes()).hexdigest()
        self.assertNotEqual(h1, other)

    def test_ifade_ve_agiz_goruntuyu_degistirir(self):
        look = fallback_bible()["characters"][0]["look"]
        a = np.asarray(kukla.draw(look, kukla.Pose(), 60)[0])
        b2 = np.asarray(kukla.draw(look, kukla.Pose(mouth_open=0.9), 60)[0])
        c = np.asarray(kukla.draw(look, kukla.Pose(expression="angry"), 60)[0])
        self.assertGreater(np.abs(a.astype(int) - b2).sum(), 0)
        self.assertGreater(np.abs(a.astype(int) - c).sum(), 0)

    def test_tum_secenekler_cizilir(self):
        for top in B.TOP:
            for hs in B.HAIR_STYLE:
                look = B.clean_look({"top": top, "hair_style": hs, "accessory": B.ACCESSORY[len(top) % len(B.ACCESSORY)],
                                     "mark": B.MARK[len(hs) % len(B.MARK)]})
                img, foot = kukla.draw(look, kukla.Pose(prop="key"), 30)
                self.assertGreater(img.width, 10)

    def test_mekan_deterministik_ve_ic_mekan_penceresi_saydam(self):
        L = {"id": "r", "name": "R", "type": "office", "time": "night", "weather": "rain", "accent": "#e3a43a", "seed": 11}
        a = mekan.build(L, (180, 320))
        b2 = mekan.build(L, (180, 320))
        self.assertEqual(hashlib.md5(a["mid"].tobytes()).hexdigest(), hashlib.md5(b2["mid"].tobytes()).hexdigest())
        alpha = np.asarray(a["mid"])[..., 3]
        self.assertTrue((alpha == 0).any(), "pencere saydam olmalı (arka şehir görünür)")
        for t in B.LOCATION_TYPES:
            ims = mekan.build({**L, "type": t, "weather": "fog"}, (90, 160))
            self.assertEqual(set(ims), set(mekan.DEPTHS))


class SesMotoru(unittest.TestCase):
    def test_agiz_zarfi_sessizlikte_kapali(self):
        sil = np.zeros(sesler.SR, np.float32)
        t = np.arange(sesler.SR) / sesler.SR
        tone = (np.sin(2 * np.pi * 220 * t) * 0.5).astype(np.float32)
        m0, _ = sesler.envelope(sil, 24)
        m1, _ = sesler.envelope(tone, 24)
        self.assertEqual(float(m0.max()), 0.0)
        self.assertGreater(float(m1.mean()), 0.3)

    def test_efektler(self):
        from dizi import sozluk
        for k in sozluk.SFX:
            x = sesler.sfx(k, 1.2, 1)
            self.assertEqual(len(x), int(1.2 * sesler.SR))
            self.assertTrue(np.isfinite(x).all(), k)
        m = sesler.music([(0, 2, "tense", 7), (2, 4, "sad", 3)], 4.0)
        self.assertEqual(len(m), 4 * sesler.SR)
        self.assertTrue(np.isfinite(m).all())
        r = sesler.radio(np.ones(4800, np.float32) * 0.1)
        self.assertEqual(len(r), 4800)


class KonusmaAkiciligi(unittest.TestCase):
    """Kullanıcı geri bildirimi (2026-11-27): "konuşma biraz daha akıcı olsun"."""

    def test_replik_arasi_bosluk_dogal(self):
        a = {"speaker": "x", "text": "Where were you?", "emotion": "neutral"}
        self.assertLess(render.turn_gap(a, {"speaker": "y", "text": "Out."}), 0.25)          # soruya hızlı cevap
        same = render.turn_gap({"speaker": "x", "text": "Wait.", "emotion": "neutral"}, {"speaker": "x", "text": "Listen."})
        self.assertLess(same, 0.22)                                                            # aynı kişi: nefes
        cut = render.turn_gap({"speaker": "x", "text": "I never—"}, {"speaker": "y", "text": "Stop."})
        self.assertLess(cut, 0.1)                                                              # sözü kesildi
        sad = render.turn_gap({"speaker": "x", "text": "He is gone.", "emotion": "sad"}, {"speaker": "y", "text": "No."})
        self.assertGreater(sad, 0.3)                                                           # hüzünden sonra sus
        for g in (same, cut, sad):
            self.assertLess(g, 0.6)

    def test_konusma_ortasinda_olu_saniye_yok(self):
        script = {"scenes": [{"location": "l", "purpose": "hook", "tension": 6, "music": "uneasy", "sfx": [],
                              "shots": [{"type": "wide"}, {"type": "close_up"}, {"type": "close_up"}],
                              "lines": [{"speaker": "narrator", "text": "one two three four", "shot": 1},
                                        {"speaker": "narrator", "text": "five six seven eight", "shot": 2}]}]}
        with mock.patch.object(sesler, "tts_ready", return_value=False):
            beats, _t, _s = render.build_timeline({"characters": []}, script, Path(tempfile.gettempdir()))
        lines = [ln for bt in beats for ln in bt.lines]
        self.assertLess(lines[1].start - lines[0].end, 0.3)
        # atlanan geniş çekim sessiz ara olmaz; ikinci replik onun üzerinde söylenir (görüntü değişir, ses durmaz)
        holder = [bt for bt in beats if lines[1] in bt.lines][0]
        self.assertEqual(holder.shot, 0)
        self.assertLess(holder.start, 4.0)

    def test_replik_seviyesi_esit_ve_yumusak_kenar(self):
        t = np.arange(sesler.SR) / sesler.SR
        quiet = (0.05 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        loud = (0.6 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        rq = float(np.sqrt(np.mean(sesler.level(quiet) ** 2)))
        rl = float(np.sqrt(np.mean(sesler.level(loud) ** 2)))
        self.assertAlmostEqual(rq, rl, delta=0.01)
        f = sesler.fade(loud)
        self.assertLess(abs(float(f[0])), 1e-3)
        self.assertLess(abs(float(f[-1])), 1e-3)


class UctanUcaRender(unittest.TestCase):
    """Mini çözünürlükte (360x640) yedek pilotun gerçek render'ı: sessiz TTS, FFmpeg, kalite raporu, önbellek."""

    @classmethod
    def setUpClass(cls):
        cls.b = fallback_bible("mini")
        cls.sc = fallback_script(cls.b)
        cls.out = TMP / "render"
        cls.p = mock.patch.object(sesler, "tts_ready", return_value=False)
        cls.p.start()
        cls.r = render.EpisodeRenderer(cls.b, cls.sc, cls.out, cls.out / "cache")
        cls.info = cls.r.render()

    @classmethod
    def tearDownClass(cls):
        cls.p.stop()

    def test_video_ve_zaman_cizelgesi(self):
        f = Path(self.info["file"])
        self.assertTrue(f.exists() and f.stat().st_size > 10_000)
        self.assertEqual(self.info["size"], [360, 640])
        self.assertFalse(self.info["tts"])
        tl = self.info["timeline"]
        self.assertEqual({bt["scene"] for bt in tl}, set(range(len(self.sc["scenes"]))))
        self.assertLessEqual(tl[0]["lines"][0]["start"], 0.5, "ilk söz hemen başlamalı (kanca)")

    def test_kalite_raporu_tahmini_ve_dürüst(self):
        q = dikkat.report(self.b, self.sc, self.info, Path(self.info["file"]))
        self.assertIn("TAHMİNİ", q["uyari"])
        self.assertIsNotNone(q["puanlar"]["gorsel"])
        self.assertLessEqual(q["puanlar"]["ses"], 2.0, "Kokoro yoksa ses puanı düşük olmalı (sessiz diyalog gizlenmez)")
        self.assertTrue(any("Kokoro" in x for x in q["bulgular"]))

    def test_ikinci_render_onbellekten(self):
        info2 = render.EpisodeRenderer(self.b, self.sc, self.out, self.out / "cache").render()
        self.assertEqual(info2["rendered"], 0)
        self.assertEqual(info2["cached"], info2["beats"])

    def test_tek_sahne_degisince_yalniz_o_cizilir(self):
        sc = copy.deepcopy(self.sc)
        sc["scenes"][2]["lighting"] = "candle"
        info3 = render.EpisodeRenderer(self.b, sc, self.out, self.out / "cache").render()
        changed = len([bt for bt in info3["timeline"] if bt["scene"] == 2])
        self.assertEqual(info3["rendered"], changed)

    def test_storyboard(self):
        p = self.r.storyboard(self.out / "sb.png", thumb_w=90)
        self.assertTrue(p.exists())


class YapimKapilari(unittest.TestCase):
    def test_pilot_gecmeden_ikinci_bolum_yok(self):
        b = fallback_bible()
        sid = "test-dizi"
        B.save(sid, b)
        msg = yapim.STUDIO._check({"kind": "bolum", "series": sid, "ep": 2})
        self.assertIn("pilot", msg.lower())
        d = yol.episode_dir(sid, 1)
        yol.write(d / "kalite.json", {"gecti": True})
        with mock.patch.object(yapim, "resources_ok", return_value=""):
            self.assertEqual(yapim.STUDIO._check({"kind": "bolum", "series": sid, "ep": 2}), "")

    def test_kaynak_yetersizse_baslamaz(self):
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1 * 2 ** 30)):
            self.assertIn("Diskte yer az", yapim.resources_ok())

    def test_yayin_kalite_gecmeden_baslamaz(self):
        sid = "test-yayin"
        B.save(sid, fallback_bible())
        d = yol.episode_dir(sid, 1)
        f = d / "bolum.mp4"
        f.write_bytes(b"0")
        yol.write(d / "yayin.json", {"file": str(f), "title": "t", "description": "d"})
        yol.write(d / "kalite.json", {"gecti": False})
        self.assertIn("geçmedi", yapim.STUDIO.publish(sid, 1))

    def test_mesgulken_kuyruga_girer(self):
        with mock.patch.object(yapim.STUDIO, "busy", return_value=True), mock.patch.object(yapim, "resources_ok", return_value=""):
            msg = yapim.STUDIO.submit({"kind": "yeni_dizi", "request": "x"})
        self.assertIn("sıraya", msg)
        yapim.STUDIO._save_queue([])

    def test_sonuc_metni_tahmini_ve_onaysiz_yukleme_yok(self):
        B.save("test-sonuc", fallback_bible())
        txt = yapim.Studio.result_text({"series": "test-sonuc", "ep": 1, "duration": 41.2, "source": "yedek", "tts": True,
                                        "qc": {"toplam": 7.4, "gecti": True, "puanlar": {"ses": 4.0}, "adlar": dikkat.CRITERIA}})
        self.assertIn("Tahmini", txt)
        self.assertIn("onayın olmadan", txt)
        self.assertIn("yedek", txt)


class SesliAraclar(unittest.TestCase):
    def test_tanim_ve_isleyici_eslesir(self):
        self.assertEqual({d["name"] for d in voice.DECLARATIONS}, set(voice.HANDLERS))

    def test_araclar_modulunde_kayitli(self):
        import araclar
        names = {d["name"] for d in araclar.DECLARATIONS}
        self.assertTrue({"dizi_olustur", "dizi_bolum", "dizi_yayinla"} <= names)

    def test_dizi_olustur_turkce_sayi(self):
        with mock.patch.object(yapim, "new_series", return_value="tamam") as ns:
            voice.dizi_olustur("Amerika'da viral dizi", "dokuz")
        self.assertEqual(ns.call_args[0][1], 9)

    def test_neural_esleme(self):
        from neural import kopru
        self.assertEqual(kopru.agent_for_tool("dizi_olustur"), "a05")
        self.assertEqual(kopru.agent_for_tool("dizi_yayinla"), "a05")          # YouTube Yönetim (Stüdyo)

    def test_reels_kurali_dizi_istisnasi(self):
        src = (ROOT / "jarvis.py").read_text(encoding="utf-8")
        self.assertIn("dizi_olustur", src)


@unittest.skipIf(os.environ.get("JARVIS_TEST_GUI") == "0", "GUI testleri kapalı")
class Arayuz(unittest.TestCase):
    def test_pencere_tum_sekmeler_acilir(self):
        import tkinter as tk

        from dizi import ui
        B.save("test-ui", fallback_bible())
        root = tk.Tk()
        root.withdraw()
        try:
            w = ui.DiziWindow(root)
            w.win.geometry("+6000+0")
            w.sid = "test-ui"
            for i in range(len(w.tabs)):
                w.nb.select(i)
                w.refresh_tab()
                root.update()
            self.assertGreater(len(w.tabs["karakter"].winfo_children()), 0)
            w.win.destroy()
        finally:
            root.destroy()
            import gc
            gc.collect()


class Ogrenme(unittest.TestCase):
    def test_kanal_bagli_degilse_uydurmaz(self):
        B.save("test-ogren", fallback_bible())
        d = yol.episode_dir("test-ogren", 1)
        yol.write(d / "render.json", {"file": str(d / "bolum.mp4"), "timeline": []})
        import yt_kanal
        with mock.patch.object(yt_kanal, "active_id", return_value=""):
            a = ogren.analyze_episode("test-ogren", 1)
        self.assertFalse(a["veri"])
        self.assertIn("gerçek veri yok", a["mesaj"])
        self.assertIn("Henüz", ogren.summary("test-ogren"))

    def test_ayrilma_noktasi_repligi_bulunur_ve_ders_yazilir(self):
        curve = [(0.0, 1.0), (0.1, 0.95), (0.2, 0.6), (0.3, 0.58), (1.0, 0.4)]
        tl = [{"scene": 0, "shot": 0, "start": 0.0, "end": 5.0, "lines": [{"text": "Don't open the door.", "start": 3.0, "end": 5.0}]}]
        dr = ogren.drops(curve, 30.0)
        self.assertEqual(dr[0]["sn"], 3.0)
        loc = ogren.locate(tl, dr[0]["sn"])
        self.assertEqual(loc["replik"], "Don't open the door.")
        B.save("test-ders", fallback_bible())
        new = ogren.learn("test-ders", 1, {"veri": True, "metrikler": {"avg_pct": 45.0}, "ayrilma": [{**dr[0], **loc, "sahne": 1}]})
        self.assertEqual(len(new), 2)
        self.assertEqual(B.load("test-ders")["lessons"][0]["kaynak"], "youtube")
        self.assertIn("LESSONS FROM REAL VIEWER DATA", B.writer_brief(B.load("test-ders"), 2))


if __name__ == "__main__":
    unittest.main()
