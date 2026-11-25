"""Restorasyon / ASMR Shorts modu (studio/sahne, kurgu, sesmix, montaj, kontrol, anlatim, gozlem, restorasyon, arayuz).

Sentetik kaynak (tests/sentetik_restorasyon.py: pasli plaka + firca/el + sarsinti + kamera acisi degisimi + bekleme + sonuc)
YAPIYI sinar; gercek restorasyon goruntusunde kurgu KALITESININ kaniti degildir. Gercek ffmpeg/OpenCV kullanilir, ag ve gercek
%APPDATA% kullanilmaz (onbellek ve cikti klasoru gecici dizine alinir). Gemini cagrisi yapilmaz (sahte).
"""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
_TD = Path(tempfile.mkdtemp(prefix="jarvis_restore_"))
os.environ.setdefault("JARVIS_LOG_FILE", str(_TD / "j.log"))
os.environ["JARVIS_NO_ANIM"] = "1"

from studio import anlatim, common, dislama, gozlem, kontrol, kurgu, montaj, restorasyon, sahne, sesmix  # noqa: E402

try:
    FF = common.find_ffmpeg()
except Exception:  # noqa: BLE001
    FF = None

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SRC = {}


def setUpModule():
    if not FF:
        return
    common.CACHE_DIR = _TD / "cache"            # gercek %APPDATA% onbellegine dokunma
    import sentetik_restorasyon as sr
    SRC["path"] = _TD / "kaynak.mp4"
    SRC["truth"] = sr.make_source(SRC["path"], w=640, h=360, fps=15)
    SRC["info"] = common.probe(FF, SRC["path"])
    SRC["key"] = common.video_key(SRC["path"])
    SRC["scene"] = sahne.analyze(SRC["path"], SRC["key"], SRC["info"])
    SRC["data"] = sahne.Data.load(SRC["key"])
    SRC["plan"] = kurgu.plan(SRC["scene"], SRC["data"])


def mk_wav(path, dur=2.2, freq=300):
    cmd = [FF, "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur}", "-ar", "44100", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, creationflags=NOWIN)
    return path


@unittest.skipUnless(FF, "ffmpeg yok")
class SahneAnalizi(unittest.TestCase):
    def test_sert_kesim_bulunur(self):
        cuts = SRC["scene"]["cuts"]
        self.assertTrue(any(abs(c - 30.0) < 0.7 for c in cuts), cuts)

    def test_sarsinti_eylem_sayilmaz(self):
        lo, hi = SRC["truth"]["shake"]
        for c in SRC["scene"]["candidates"]:
            if c["kind"] == "eylem":
                self.assertFalse(c["s"] < hi - 0.3 and c["e"] > lo + 0.3, f"sarsinti eylem sayildi: {c['s']}-{c['e']}")
        bad = [c for c in SRC["scene"]["candidates"] if c["kind"] == "bozuk"]
        self.assertTrue(any(c["s"] <= lo + 0.6 and c["e"] >= hi - 0.8 for c in bad), bad)

    def test_hazirlik_beklemesi_ve_eylem_ayrilir(self):
        c = SRC["scene"]["candidates"]
        first_act = next(x for x in c if x["kind"] == "eylem")
        self.assertAlmostEqual(first_act["s"], 7.0, delta=1.2)        # alet 7-8 sn arasi girer
        self.assertTrue(any(x["kind"] == "bekleme" and x["s"] < 1.0 for x in c))
        self.assertTrue(any(x["kind"] == "bekleme" and x["e"] > 58 for x in c))     # sonuc: eylemsiz

    def test_ani_ses_olculur(self):
        d = SRC["data"]
        a = d.audio(17.5, 18.8)                                       # 18.0'da metal "tak"
        self.assertGreaterEqual(a["spikes"], 1, a)
        self.assertEqual(d.audio(10.0, 12.0)["spikes"], 0)


@unittest.skipUnless(FF, "ffmpeg yok")
class KurguPlani(unittest.TestCase):
    def test_iskelet_ve_sure(self):
        p = SRC["plan"]
        roles = [c["role"] for c in p["clips"]]
        self.assertEqual(roles[0], "acilis")
        self.assertEqual(roles[-1], "sonuc")
        self.assertTrue(all(r == "surec" for r in roles[1:-1]))
        self.assertGreaterEqual(len(roles), 4)
        self.assertTrue(20 <= p["total"] <= 35, p["total"])

    def test_kaynak_cakismasi_ve_tekrar_yok(self):
        cl = SRC["plan"]["clips"]
        for i, a in enumerate(cl):
            for b in cl[i + 1:]:
                self.assertLessEqual(min(a["e"], b["e"]) - max(a["s"], b["s"]), 0.05, (a["id"], b["id"]))

    def test_sarsinti_ve_beklemeler_kesite_girmez(self):
        lo, hi = SRC["truth"]["shake"]
        for c in SRC["plan"]["clips"]:
            self.assertFalse(c["s"] < hi and c["e"] > lo, "sarsintili aralik kesitte")

    def test_acilis_hasari_gosterip_ilk_temasa_gecer(self):
        o = SRC["plan"]["clips"][0]
        self.assertLess(o["s"], 7.0 - 0.8)            # ilk temastan (>=7 sn) once hasar gorunur
        self.assertGreater(o["e"], 7.5)

    def test_sonuc_kaynagin_sonunda_ve_net(self):
        r = SRC["plan"]["clips"][-1]
        self.assertGreater(r["s"], 50)
        self.assertGreaterEqual(r["dur"], 3.0)

    def test_kesitler_hareketin_dip_noktasina_oturur_ya_da_uzun(self):
        for c in SRC["plan"]["clips"][1:-1]:
            self.assertGreaterEqual(c["dur"], 1.8)
            self.assertLessEqual(c["dur"], 4.9)

    def test_kadraj_secimi(self):
        mk = lambda x0, x1, kind="eylem": {"box": [x0, .2, x1, .8], "cx_path": [(x0 + x1) / 2] * 2, "center": [(x0 + x1) / 2, .5], "kind": kind}  # noqa: E731
        self.assertEqual(kurgu.choose_layout(mk(.45, .6), 1920, 1080)["layout"], "fill")
        self.assertEqual(kurgu.choose_layout(mk(.3, .7), 1920, 1080)["layout"], "wide")        # 0.4 genis -> 4:5 pencere
        self.assertEqual(kurgu.choose_layout(mk(.05, .95), 1920, 1080)["layout"], "fit")
        self.assertEqual(kurgu.choose_layout(mk(.3, .7), 1080, 1920)["layout"], "fill")         # dikey kaynak
        lay = kurgu.choose_layout(mk(.7, .8), 1920, 1080)
        self.assertTrue(lay["cx0"] - lay["win"] / 2 <= .7 - .02 and lay["cx0"] + lay["win"] / 2 >= .8 + .02, lay)   # kutu icerde

    def test_eylem_yoksa_doldurma_yok_eksik_cekim_tarifi(self):
        p = kurgu.plan({"width": 1920, "height": 1080, "duration": 30, "candidates": [], "audio_summary": {"silent": True}},
                       SRC["data"], kurgu.StoryOptions(topic="paslı anahtar"))
        self.assertEqual(p["clips"], [])
        self.assertTrue(any("Hasar" in m for m in p["missing"]))
        self.assertTrue(any("paslı anahtar" in m for m in p["missing"]))

    def test_kisa_malzeme_tekrarlanip_doldurulmaz(self):
        sc = dict(SRC["scene"])
        sc["candidates"] = [dict(c, e=13.0, dur=round(13.0 - c["s"], 2)) if (c["kind"] == "eylem" and c["s"] < 20) else c
                            for c in sc["candidates"] if c["kind"] != "eylem" or c["s"] < 20]     # eylemi 7-13 sn'ye kisalt
        p = kurgu.plan(sc, SRC["data"])
        iv = [(c["s"], c["e"]) for c in p["clips"]]
        self.assertEqual(len(iv), len(set(iv)))
        self.assertLess(p["total"], 20)
        self.assertTrue(p["notes"], "kisa malzeme notu yok")

    def test_yalniz_fotograf_kisa_once_sonra(self):
        p = kurgu.plan_photos(["a.jpg", "b.jpg"], "ayna")
        self.assertEqual([c["role"] for c in p["clips"]], ["acilis", "sonuc"])
        self.assertLess(p["total"], 10)
        self.assertTrue(any("uydurulmadı" in n for n in p["notes"]))
        self.assertEqual({c["text"] for c in p["clips"]}, {"BEFORE", "AFTER"})
        self.assertTrue(kurgu.plan_photos(["a.jpg"])["missing"])

    def test_plan_json_serilestirilebilir(self):
        json.dumps(SRC["plan"], ensure_ascii=False)


class SesIsleme(unittest.TestCase):
    def test_ani_ses_bastirilir_doku_korunur(self):
        sr = sesmix.SR
        rng = np.random.default_rng(1)
        x = (rng.normal(0, 0.02, (sr * 3, 2))).astype(np.float32)
        t = np.arange(int(0.3 * sr)) / sr
        x[sr:sr + len(t), :] += (0.9 * np.sin(2 * np.pi * 2000 * t) * np.exp(-t * 20))[:, None]
        y, rep = sesmix.tame_spikes(x)
        pk = lambda a: float(np.abs(a[sr:sr + len(t)]).max())  # noqa: E731
        self.assertLess(pk(y), 0.6 * pk(x))
        self.assertGreater(rep["events"], 0)
        a, b = x[:sr // 2], y[:sr // 2]                                  # sicrama disindaki doku ayni
        self.assertLess(abs(20 * np.log10(np.sqrt((b ** 2).mean()) / np.sqrt((a ** 2).mean()))), 0.5)

    def test_surekli_doku_degismez(self):
        rng = np.random.default_rng(2)
        x = rng.normal(0, 0.05, (sesmix.SR * 3, 2)).astype(np.float32)
        y, rep = sesmix.tame_spikes(x)
        self.assertLess(rep["reduced_db"], 4.0)

    def test_anlatim_altinda_kaynak_kisilir_sonra_geri_gelir(self):
        sr = sesmix.SR
        bed = np.full((sr * 6, 2), 0.1, np.float32)
        voice = (0.3 * np.sin(2 * np.pi * 220 * np.arange(int(2 * sr)) / sr)).astype(np.float32)
        out, rep = sesmix.add_voice(bed, voice, start=0.3, duck_db=-11.0)
        rms = lambda a: float(np.sqrt((a ** 2).mean()))  # noqa: E731
        during = out[int(0.8 * sr):int(1.8 * sr)]
        after = out[int(5 * sr):int(5.8 * sr)]
        self.assertGreater(rms(after), 0.095)                            # kaynak sesi geri geldi
        self.assertGreater(rms(during), rms(bed[:sr]))                   # anlatim duyulur
        self.assertLess(rms(out[int(0.35 * sr):int(0.45 * sr)] - 0), 10)

    def test_anlatim_cumle_denetimi(self):
        self.assertTrue(anlatim.check_line(""))
        self.assertTrue(anlatim.check_line("one two three four five six seven eight nine ten eleven twelve thirteen"))
        self.assertEqual(anlatim.check_line("Can this rusted wrench still turn?"), [])
        self.assertEqual(anlatim.suggest_line("rusted wrench"), "Can we save this rusted wrench?")


@unittest.skipUnless(FF, "ffmpeg yok")
class RenderVeKontrol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _TD / "cikti"
        cls.plan = json.loads(json.dumps(SRC["plan"]))
        cls.r = montaj.render(SRC["path"], SRC["info"], cls.plan, cls.out, SRC["key"])
        cls.q = kontrol.check(Path(cls.r["file"]), cls.plan, folder=cls.out)

    def test_cikti_ozellikleri(self):
        o = self.q["olcumler"]
        self.assertEqual(o["cozunurluk"], "1080x1920")
        self.assertEqual(o["kodek"], "h264")
        self.assertTrue(o["ses_var"])
        self.assertAlmostEqual(o["sure"], self.plan["total"], delta=0.25)
        self.assertEqual(o["cozme_hatasi"], "")
        out = subprocess.run([FF, "-hide_banner", "-i", self.r["file"]], capture_output=True, text=True, creationflags=NOWIN).stderr
        self.assertIn("Audio: aac", out)

    def test_kontrol_gecer(self):
        self.assertTrue(self.q["ok"], self.q["sorunlar"])
        self.assertEqual(self.q["olcumler"]["siyah"], [])

    def test_ses_seviyesi_ve_ani_sesler(self):
        o = self.q["olcumler"]
        self.assertTrue(-19 < o["lufs"] < -13, o["lufs"])
        self.assertLess(o["tepe_dbfs"], -0.9)

    def test_kontrol_kareleri_yazilir(self):
        for k in ("acilis_0.4s", "acilis_1.5s", "orta", "final_son", "sayfa"):
            self.assertTrue(Path(self.q["kareler"][k]).is_file(), k)
        self.assertEqual(len(self.q["sorular"]), 4)

    def test_kesitler_arasi_ilerleme_olculur(self):
        self.assertEqual(len(self.q["olcumler"]["kesit_farklari"]), len([c for c in self.plan["clips"]]) - 1)

    def test_tek_kesit_duzeltilince_yalniz_o_parca_yeniden_uretilir(self):
        plan = json.loads(json.dumps(self.plan))
        cid = plan["clips"][2]["id"]
        restorasyon.apply_clip_edit(plan, cid, layout="fill", text="")
        r2 = montaj.render(SRC["path"], SRC["info"], plan, self.out, SRC["key"], name="short_duzeltme")
        reused = [s["reused"] for s in r2["segments"]]
        self.assertEqual(reused.count(False), 1, reused)
        self.assertFalse(reused[2])

    def test_ekran_yazisi_eylem_alanini_kapatmaz(self):
        from studio import altyazi
        self.assertEqual(altyazi.bands({"box": [0.1, 0.1, 0.9, 0.9], "layout": "fill"}, 1080, 1920), [])   # her yer eylem: yazi atlanir
        b = altyazi.bands({"box": [0.1, 0.1, 0.9, 0.35], "layout": "fill"}, 1080, 1920)
        self.assertEqual([y for y, _ in b], [1380])                   # eylem ustte: yazi altta
        self.assertEqual(altyazi.bands({"box": [0.1, 0.1, 0.9, 0.9], "layout": "wide"}, 1080, 1920)[0][0], 60)   # bulanik serit

    def test_zoom_yok_kadraj_sabit(self):
        import cv2
        fr = np.zeros((1080, 1920, 3), np.uint8)
        a = montaj.compose(cv2, fr, "fill", 0.5)
        self.assertEqual(a.shape, (1920, 1080, 3))
        self.assertEqual(montaj.compose(cv2, fr, "wide", 0.5).shape, (1920, 1080, 3))
        self.assertEqual(montaj.compose(cv2, fr, "fit", 0.5).shape, (1920, 1080, 3))

    def test_kontrol_siyah_tekrar_ve_sessizligi_yakalar(self):
        black = _TD / "siyah.mp4"
        subprocess.run([FF, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30:d=4", "-f", "lavfi", "-i",
                        "anullsrc=r=44100:cl=mono:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", "1500k", "-minrate",
                        "1500k", "-maxrate", "1500k", "-bufsize", "3000k", "-x264-params", "nal-hrd=cbr:force-cfr=1",
                        "-c:a", "aac", "-shortest", str(black)], check=True, capture_output=True, creationflags=NOWIN)
        plan = {"clips": [{"id": 1, "s": 0, "e": 2, "out_t0": 0, "out_t1": 2, "audio": {"silent": False}},
                          {"id": 2, "s": 1, "e": 3, "out_t0": 2, "out_t1": 4, "audio": {"silent": False}}]}
        q = kontrol.check(black, plan, folder=_TD / "kb")
        txt = " | ".join(q["sorunlar"])
        self.assertFalse(q["ok"])
        self.assertIn("Siyah", txt)
        self.assertIn("çakışıyor", txt)
        self.assertIn("sessizlik", txt)


@unittest.skipUnless(FF, "ffmpeg yok")
class AnlatimliSurum(unittest.TestCase):
    def _analysis(self):
        return {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "kaynak", "key": SRC["key"], "info": SRC["info"],
                "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])), "gemini": "kapalı"}

    def test_kendi_kaydi_ile_iki_surum(self):
        wav = mk_wav(_TD / "ses.wav")
        rs = restorasyon.RestoreSettings(make_narrated=True, narration_engine="dosya", narration_file=str(wav))
        res = restorasyon.render(self._analysis(), rs, folder=_TD / "iki")
        self.assertEqual([r["version"] for r in res["results"]], ["asmr", "anlatim"])
        a, n = res["results"]
        self.assertTrue(a["qc"]["ok"], a["qc"]["sorunlar"])
        self.assertTrue(n["qc"]["ok"], n["qc"]["sorunlar"])
        self.assertIn("narration", n["audio"])
        self.assertNotIn("narration", a["audio"])
        self.assertTrue((_TD / "iki" / "plan.json").is_file())
        self.assertTrue((_TD / "iki" / "restorasyon_ozeti.txt").is_file())

    def test_anlatim_olmazsa_asmr_yine_calisir(self):
        rs = restorasyon.RestoreSettings(make_narrated=True, narration_engine="dosya", narration_file=str(_TD / "yok.wav"))
        res = restorasyon.render(self._analysis(), rs, folder=_TD / "yedek")
        self.assertEqual([r["version"] for r in res["results"]], ["asmr"])
        self.assertTrue(any("Anlatımlı sürüm yapılamadı" in n for n in res["notes"]), res["notes"])


@unittest.skipUnless(FF, "ffmpeg yok")
class YerelAkisVeGemini(unittest.TestCase):
    def test_yerel_akis_gemini_kapaliyken_baştan_sona(self):
        rs = restorasyon.RestoreSettings()
        self.assertFalse(rs.gemini_vision)
        with mock.patch.object(gozlem, "annotate", side_effect=AssertionError("Gemini cagrilmamali")):
            a = restorasyon.analyze(str(SRC["path"]), rs)
            self.assertEqual(a["gemini"], "kapalı")
            res = restorasyon.render(a, rs, folder=_TD / "yerel")
        self.assertTrue(res["results"][0]["qc"]["ok"])

    def test_gemini_acik_ama_hata_verirse_yerel_analiz_surer(self):
        rs = restorasyon.RestoreSettings(gemini_vision=True)
        with mock.patch.object(gozlem, "annotate", side_effect=RuntimeError("429 quota")):
            a = restorasyon.analyze(str(SRC["path"]), rs)
        self.assertIn("kullanılamadı", a["gemini"])
        self.assertGreaterEqual(len(a["plan"]["clips"]), 4)

    def test_gemini_notlari_plana_islenir_secimi_degistirmez(self):
        plan = json.loads(json.dumps(SRC["plan"]))
        ids = [(c["s"], c["e"]) for c in plan["clips"]]
        gozlem._merge(plan, [{"id": 2, "eylem": "brushing rust", "asama": "surec", "netlik": 8,
                              "el_alet_yuzey_kadrajda": False, "onceki_ile_ayni": True, "not": ""}, "x"])
        self.assertEqual(ids, [(c["s"], c["e"]) for c in plan["clips"]])
        self.assertTrue(any("Gemini" in u for u in plan["clips"][1]["uncertain"]))

    def test_gemini_anahtarsiz_istisna(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}), mock.patch("studio.llm._KEY", ""):
            with self.assertRaises(RuntimeError):
                gozlem.annotate(SRC["path"], json.loads(json.dumps(SRC["plan"])))

    def test_plan_duzenleme(self):
        plan = json.loads(json.dumps(SRC["plan"]))
        c = restorasyon.apply_clip_edit(plan, 2, s=12.0, e=15.0, layout="fit", enabled=False, text="  Önce  ")
        self.assertEqual((c["s"], c["e"], c["dur"], c["layout"], c["enabled"], c["text"]), (12.0, 15.0, 3.0, "fit", False, "Önce"))
        with self.assertRaises(RuntimeError):
            restorasyon.apply_clip_edit(plan, 2, s=12.0, e=12.3)
        with self.assertRaises(RuntimeError):
            restorasyon.apply_clip_edit(plan, 99)
        self.assertLess(plan["total"], SRC["plan"]["total"])


@unittest.skipUnless(FF, "ffmpeg yok")
class FotografModu(unittest.TestCase):
    def test_once_sonra_render(self):
        import cv2
        a, b = _TD / "once.jpg", _TD / "sonra.jpg"
        cv2.imwrite(str(a), np.full((800, 600, 3), (40, 70, 120), np.uint8))
        cv2.imwrite(str(b), np.full((800, 600, 3), (220, 220, 210), np.uint8))
        rs = restorasyon.RestoreSettings()
        an = restorasyon.analyze(f"{a};{b}", rs)
        self.assertTrue(an["photo_only"])
        res = restorasyon.render(an, rs, folder=_TD / "foto")
        q = res["results"][0]["qc"]
        self.assertEqual(q["olcumler"]["cozunurluk"], "1080x1920")
        self.assertTrue(q["ok"], q["sorunlar"])
        self.assertLess(res["results"][0]["duration"], 10)


class StudioYoneticisi(unittest.TestCase):
    def test_restore_ayarlari_ve_varsayilan_zoom_kapali(self):
        from studio import pipeline
        st = pipeline.Studio()
        self.assertFalse(st.settings.zoom)
        st._rs(target=24, gemini_vision=None, bilinmeyen=5)
        self.assertEqual(st.rsettings.target, 24)
        self.assertFalse(st.rsettings.gemini_vision)
        self.assertIn("analiz", st.restore_edit_clip(1, s=1.0))
        self.assertIn("Önce", st.restore_render_async())

    def test_sesli_arac_kayitli(self):
        from studio import voice
        names = {d["name"] for d in voice.DECLARATIONS}
        self.assertIn("studio_restore", names)
        self.assertIn("studio_restore", voice.HANDLERS)

    def test_yeni_modullerde_yerel_llm_yok(self):
        for m in ("sahne", "kurgu", "sesmix", "montaj", "kontrol", "anlatim", "restorasyon", "gozlem", "ui_restore"):
            src = (Path(ROOT) / "studio" / f"{m}.py").read_text(encoding="utf-8").lower()
            for bad in ("ollama", "localhost:11434", "qwen"):
                self.assertNotIn(bad, src, (m, bad))


@unittest.skipUnless(FF, "ffmpeg yok")
@unittest.skipIf(os.environ.get("JARVIS_TEST_GUI") == "0", "arayuz testleri kapali")
class Arayuz(unittest.TestCase):
    def test_restore_modu_kartlari_ve_mod_gecisi(self):
        import tkinter as tk
        from studio import pipeline, ui
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.geometry("+6000+0")
        st = pipeline.Studio()
        try:
            w = ui.StudioWindow(root, st)
            w.win.geometry("1320x900+6000+0")
            w.win.update()
            self.assertEqual(w._mode(), "restore")
            st.ranalysis = {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "k", "key": SRC["key"],
                            "info": SRC["info"], "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])),
                            "gemini": "kapalı"}
            st.video = str(SRC["path"])
            for _ in range(8):
                w.win.update()
                w._poll_once = True
            w._rebuild_restore()
            w.win.update()
            n = len(SRC["plan"]["clips"])
            self.assertEqual(len(w.cards), n)
            w._rselect(2)
            self.assertIsNotNone(w.player.crop)
            w.rvars[2]["text"].set("Önce")
            w._r_apply(2)
            self.assertEqual(st.ranalysis["plan"]["clips"][1]["text"], "Önce")
            o = w._ropts()
            self.assertFalse(o["gemini_vision"])
            self.assertFalse(o["make_narrated"])
            w.v_mode.set(next(k for k, v in ui.MODES.items() if v == "talk"))
            w._apply_mode()
            w.win.update()
            self.assertEqual(w._mode(), "talk")
            w.close()
        finally:
            root.destroy()


class UcretsizKlipBulma(unittest.TestCase):
    CAND = {"id": "pixabay-1", "source": "Pixabay", "title": "rust restoration", "url": "https://cdn.pixabay.com/video/x.mp4",
            "page": "https://pixabay.com/videos/id-1/", "duration": 20.0, "width": 1280, "size": 1000,
            "license": "Pixabay Lisansı", "author": "u", "attribution_needed": False, "score": 6}

    def test_arama_indirmez_ve_siralar(self):
        from studio import bul
        hits = {"hits": [
            {"id": 1, "tags": "rust, restoration, tool", "duration": 40, "user": "a", "pageURL": "https://pixabay.com/videos/id-1/",
             "videos": {"large": {"url": "https://cdn.pixabay.com/v/1.mp4", "width": 1920, "size": 5_000_000}}},
            {"id": 2, "tags": "sunset, beach", "duration": 30, "user": "b", "pageURL": "p2",
             "videos": {"large": {"url": "https://cdn.pixabay.com/v/2.mp4", "width": 1920, "size": 5_000_000}}},
            {"id": 3, "tags": "rust, clean", "duration": 12, "user": "c", "pageURL": "p3",
             "videos": {"large": {"url": "https://evil.example.com/3.mp4", "width": 1920, "size": 5_000_000}}}]}
        import reels_foto
        with mock.patch.object(reels_foto, "http_json", return_value=hits), mock.patch("anahtarlar.get", return_value="k"), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("arama indirme yapmamali")):
            c, notes = bul.search("rust", 5, youtube=False)
        self.assertEqual([x["id"] for x in c], ["pixabay-1"])           # alakasiz (plaj) ve izinsiz sunucu elendi
        self.assertFalse(c[0]["attribution_needed"])

    def test_youtube_cc_atif_gerekir(self):
        from studio import bul
        a = dict(self.CAND, source="YouTube (CC BY)", license="Creative Commons Attribution license", attribution_needed=True)
        self.assertIn("ATIF GEREKLİ", bul.attribution(a))
        self.assertNotIn("ATIF", bul.attribution(self.CAND))

    def test_anahtarsiz_ve_aksayan_kaynak_nazik(self):
        from studio import bul
        with mock.patch("anahtarlar.get", return_value=""), mock.patch.object(bul, "_youtube_cc", side_effect=RuntimeError("ag")):
            c, notes = bul.search("", 5)
        self.assertEqual(c, [])
        self.assertTrue(any("anahtar" in n.lower() for n in notes) and any("YouTube" in n for n in notes), notes)

    def test_indirme_izinli_sunucu_ve_dogrulama(self):
        from studio import bul

        class R:
            def __init__(s, data):
                s.d, s.i = data, 0
            def read(s, n):
                b = s.d[s.i:s.i + n]
                s.i += n
                return b
            def __enter__(s):
                return s
            def __exit__(s, *a):
                return False
        data = SRC["path"].read_bytes()
        p = bul.download(self.CAND, _TD / "indirilen", opener=lambda req, timeout=30: R(data))
        self.assertTrue(p.is_file())
        self.assertGreater(common.probe(FF, p)["duration"], 30)
        with self.assertRaises(RuntimeError):
            bul.download(dict(self.CAND, url="https://evil.example.com/x.mp4"), _TD / "indirilen")
        with self.assertRaises(RuntimeError):                            # video olmayan dosya reddedilir
            bul.download(dict(self.CAND, id="bozuk"), _TD / "indirilen", opener=lambda req, timeout=30: R(b"bu video degil" * 100))

    def test_onay_olmadan_indirme_baslamaz_onayla_baslar(self):
        import time
        from studio import bul, pipeline
        st = pipeline.Studio()
        with mock.patch.object(bul, "search", return_value=([dict(self.CAND)], [])), \
                mock.patch.object(bul, "download", side_effect=AssertionError("onaysiz indirme")) as dl:
            st.restore_find_async("rust")
            for _ in range(100):
                time.sleep(0.1)
                if not st.busy and st.rfound:
                    break
            self.assertEqual(len(st.rfound), 1)
            dl.assert_not_called()
        self.assertIn("Önce", st.restore_fetch_async([]))                  # secim yoksa hicbir sey indirilmez
        self.assertIn("Önce", st.restore_fetch_async([5]))

    def test_sesli_arac_yonlendirme(self):
        from studio import voice
        with mock.patch.object(voice.STUDIO, "restore_find_async", return_value="aranıyor") as f, \
                mock.patch.object(voice.STUDIO, "restore_fetch_async", return_value="indiriliyor") as g, \
                mock.patch.object(voice, "_open_ui"), mock.patch.object(voice, "_clipboard_is_video", return_value=False), \
                mock.patch.object(voice.STUDIO, "video", None):
            self.assertEqual(voice.studio_restore(topic="pas"), "aranıyor")      # video yok -> kendisi arar
            f.assert_called_once()
            self.assertEqual(voice.studio_restore(get="1, 2"), "indiriliyor")
            g.assert_called_once_with([1, 2])
            self.assertEqual(voice.studio_restore(find=True), "aranıyor")

    def test_kaynak_lisans_dosyasi(self):
        rs = restorasyon.RestoreSettings()
        a = {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "k", "key": SRC["key"], "info": SRC["info"],
             "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])), "gemini": "kapalı"}
        res = restorasyon.render(a, rs, folder=_TD / "lisansli", credit="baslik — yazar — Pixabay — lisans — url")
        self.assertIn("lisans", (_TD / "lisansli" / "kaynaklar.txt").read_text(encoding="utf-8"))
        self.assertTrue(any("Kaynak/lisans" in n for n in res["notes"]))



class VideoyaUyumluAltyazi(unittest.TestCase):
    def test_renk_zemine_gore(self):
        from studio import altyazi
        bright = altyazi.pick_colors({"luma": 215.0, "sat": 0.0, "hue": None})
        dark = altyazi.pick_colors({"luma": 40.0, "sat": 0.0, "hue": None})
        mid = altyazi.pick_colors({"luma": 135.0, "sat": 0.0, "hue": None})
        self.assertEqual(bright["fill"], (24, 24, 24))                  # acik zemin: koyu yazi
        self.assertEqual(dark["fill"], (255, 255, 255))                 # koyu zemin: beyaz yazi
        self.assertIsNotNone(mid["pill"])                               # orta ton: yari saydam zemin
        for st in ({"luma": 215.0, "sat": 0.6, "hue": 0.08}, {"luma": 40.0, "sat": 0.6, "hue": 0.08},
                   {"luma": 40.0, "sat": 0.6, "hue": 0.6}, {"luma": 215.0, "sat": 0.6, "hue": 0.6}):
            c = altyazi.pick_colors(st)
            ref = 60.0 if c["pill"] else st["luma"]
            self.assertGreaterEqual(altyazi.contrast(c["accent"], ref), 3.0, st)     # vurgu rengi okunur
            self.assertGreaterEqual(altyazi.contrast(c["fill"], ref), 4.5, st)

    def test_vurgu_sahnenin_tamamlayici_tonundan(self):
        from studio import altyazi
        warm = altyazi.pick_colors({"luma": 60.0, "sat": 0.6, "hue": 0.07})["accent"]       # pas/turuncu sahne
        r, g, b = warm
        self.assertGreater(b, r)                                                              # camgobegi/mavi yone kayar
        gray = altyazi.pick_colors({"luma": 60.0, "sat": 0.02, "hue": None})["accent"]
        self.assertEqual(gray, (255, 214, 0))                                                 # renksiz sahne: altin

    def test_olcum_gercek_pikseller(self):
        from studio import altyazi
        img = np.full((1920, 1080, 3), 235, np.uint8)
        img[400:700] = (20, 60, 200)                                                          # BGR kirmizi/turuncu bant
        a = altyazi.region_stats(img, 100, 200)
        b = altyazi.region_stats(img, 450, 200)
        self.assertGreater(a["luma"], 200)
        self.assertLess(b["luma"], 110)
        self.assertIsNone(a["hue"])
        self.assertIsNotNone(b["hue"])

    def test_boyut_sabit_yalniz_genislige_sigmak_icin_kuculur(self):
        from studio import altyazi
        col = altyazi.pick_colors({"luma": 30.0, "sat": 0, "hue": None})
        short = altyazi.render_text(["Wow"], col, 400)
        mid = altyazi.render_text("Can we save this".split(), col, 150)          # banda gore degismez
        long = altyazi.render_text("Can we save this rusted wrench today and tomorrow".split(), col, 400)
        self.assertEqual(short[2], altyazi.BASE_SIZE)
        self.assertEqual(mid[2], altyazi.BASE_SIZE)
        self.assertLessEqual(long[1].shape[1], 1080)                             # ekrana sigar
        self.assertLessEqual(long[2], altyazi.BASE_SIZE)

    def test_konum_en_sade_bolgeyi_secer(self):
        from studio import altyazi
        clip = {"box": [0.3, 0.45, 0.7, 0.55], "layout": "fill"}                 # eylem ortada: ust (200) ve alt (1380) bant bos
        img = np.full((1920, 1080, 3), 90, np.uint8)
        rng = np.random.default_rng(0)
        img[150:500] = rng.integers(0, 255, (350, 1080, 3), dtype=np.uint8)       # ust bant cok karisik
        lay = altyazi.layer_for(["Hello", "there"], clip, img, 1920, 1080)
        self.assertEqual(lay[2], 1380)                                           # sade alt bant secildi
        img2 = np.full((1920, 1080, 3), 90, np.uint8)
        img2[1350:1700] = rng.integers(0, 255, (350, 1080, 3), dtype=np.uint8)    # simdi alt bant karisik
        self.assertEqual(altyazi.layer_for(["Hello", "there"], clip, img2, 1920, 1080)[2], 200)

    def test_yazi_isleme_alanini_kapatmaz(self):
        from studio import altyazi
        clip = {"box": [0.05, 0.05, 0.95, 0.95], "layout": "fill"}
        self.assertIsNone(altyazi.layer_for(["Hello"], clip, np.zeros((1920, 1080, 3), np.uint8), 1920, 1080))
        wide = {"box": [0.3, 0.3, 0.7, 0.7], "layout": "wide"}
        lay = altyazi.layer_for(["Hello", "there"], wide, np.zeros((1920, 1080, 3), np.uint8), 1920, 1080)
        self.assertIsNotNone(lay)
        self.assertLess(lay[2] + lay[1].shape[0], 285)                          # bulanik seridin icinde

    def test_kelime_zamanlari(self):
        from studio import altyazi
        w = altyazi.words_from_text("Can this rusted wrench still turn?", 0.3, 2.4)
        self.assertEqual(len(w), 6)
        self.assertAlmostEqual(w[0]["s"], 0.3, places=2)
        self.assertAlmostEqual(w[-1]["e"], 2.7, places=2)
        self.assertTrue(all(a["e"] <= b["s"] + 1e-6 for a, b in zip(w, w[1:])))
        self.assertEqual(altyazi.words_from_text("", 0, 1), [])

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_anlatimli_surumde_altyazi_basilir_sure_ayni_kalir(self):
        wav = mk_wav(_TD / "ses2.wav")
        an = {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "k", "key": SRC["key"], "info": SRC["info"],
              "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])), "gemini": "kapalı"}
        rs_c = restorasyon.RestoreSettings(make_narrated=True, narration_engine="dosya", narration_file=str(wav),
                                           narration_text="Can this rusted plate still shine?")
        rs_n = restorasyon.RestoreSettings(make_narrated=True, narration_engine="dosya", narration_file=str(wav),
                                           narration_text="Can this rusted plate still shine?", narration_captions=False)
        a = restorasyon.render(json.loads(json.dumps(an)), rs_c, folder=_TD / "alt_a")
        b = restorasyon.render(json.loads(json.dumps(an)), rs_n, folder=_TD / "alt_b")
        ra = next(r for r in a["results"] if r["version"] == "anlatim")
        rb = next(r for r in b["results"] if r["version"] == "anlatim")
        self.assertTrue(ra["qc"]["ok"], ra["qc"]["sorunlar"])
        self.assertGreater(ra["captions"]["chunks"], 0)
        self.assertEqual(rb["captions"], {})
        self.assertAlmostEqual(ra["duration"], rb["duration"], delta=0.05)
        import cv2
        fa, fb = cv2.VideoCapture(ra["file"]), cv2.VideoCapture(rb["file"])
        for cap in (fa, fb):
            cap.set(cv2.CAP_PROP_POS_MSEC, 1500)
        _, xa = fa.read()
        _, xb = fb.read()
        diff = np.abs(xa.astype(np.int16) - xb.astype(np.int16)).mean(axis=2)
        self.assertGreater(float((diff > 60).sum()), 800)                        # altyazi pikselleri var (1,5 sn'de konusuluyor)
        self.assertLess(float(diff[600:1500].mean()), 3.0)                       # eylem alani (orta) degismedi
        self.assertEqual(int(fa.get(cv2.CAP_PROP_FRAME_COUNT)), int(fb.get(cv2.CAP_PROP_FRAME_COUNT)))
        fa.release()
        fb.release()


class YanikYaziNotu(unittest.TestCase):
    def test_not_bir_kez_eklenir_kurguyu_degistirmez(self):
        plan = {"clips": [{"id": 1}], "notes": []}
        before = json.dumps(plan["clips"])
        restorasyon._note_burned(plan, False)
        self.assertEqual(plan["notes"], [])
        restorasyon._note_burned(plan, True)
        restorasyon._note_burned(plan, True)
        self.assertEqual(plan["notes"], [restorasyon.BURNED_NOTE])
        self.assertEqual(json.dumps(plan["clips"]), before)

    def test_olcum_yazili_ve_yazisiz_kare(self):
        import cv2
        from studio import bes
        plain = np.full((720, 1280, 3), 70, np.uint8)
        txt = plain.copy()
        cv2.putText(txt, "RUSTY PLIERS RESTORATION AND CLEANING", (140, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (255, 255, 255), 5)
        self.assertEqual(bes.text_lines(plain), 0)
        self.assertGreater(bes.text_lines(txt), 0)

    def test_sentetik_kaynakta_yanik_yazi_yok(self):
        self.assertFalse(restorasyon._burned(SRC["path"]))
        self.assertFalse(restorasyon._burned(_TD / "yok.mp4"))                  # okunamayan dosya: hata vermez



class KokoroYerelSes(unittest.TestCase):
    """Kokoro-82M ONNX (yerel, internetsiz). Paket/model yoksa atlanir; varsa gercek ses uretilir ve whisper ile anlasilirligi olculur."""
    REAL = Path(os.environ.get("APPDATA", "")) / "JARVIS Temiz" / "models" / "kokoro"

    def setUp(self):
        self._old = os.environ.get("JARVIS_KOKORO_DIR")
        os.environ["JARVIS_KOKORO_DIR"] = str(self.REAL)
        if not anlatim.kokoro_ready():
            self.skipTest("kokoro-onnx ya da model dosyalari yok")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("JARVIS_KOKORO_DIR", None)
        else:
            os.environ["JARVIS_KOKORO_DIR"] = self._old

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_ses_uretilir_ve_anlasilir(self):
        out = anlatim.make_voice("Can we save this rusted pair of pliers?", "kokoro", _TD / "kk" / "a.wav")
        info = common.probe(common.find_ffmpeg(), out)
        self.assertGreater(info["duration"], 1.2)
        self.assertLess(info["duration"], anlatim.MAX_SEC)
        try:
            from faster_whisper import WhisperModel
            import cv2  # noqa: F401
        except Exception:
            self.skipTest("faster-whisper yok")
        m = WhisperModel("base", device="cpu", compute_type="int8")
        raw = _TD / "kk" / "a16.wav"                                              # PyAV bu ortamda uyumsuz: sesi kendimiz 16 kHz okuruz
        subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "16000", str(raw)], check=True)
        import wave
        with wave.open(str(raw), "rb") as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        segs, _ = m.transcribe(pcm, language="en")
        text = " ".join(x.text for x in segs).lower()
        for w in ("save", "rusted", "pliers"):
            self.assertIn(w, text, text)

    def test_bilinmeyen_ses_varsayilana_duser_ve_hazir_degilse_acik_hata(self):
        out = anlatim.make_voice("Wow.", "kokoro", _TD / "kk" / "b.wav", voice_hint="yok_boyle_ses")
        self.assertTrue(out.is_file())
        os.environ["JARVIS_KOKORO_DIR"] = str(_TD / "bos")
        with self.assertRaises(RuntimeError):
            anlatim.make_voice("Wow.", "kokoro", _TD / "kk" / "c.wav")

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_anlatimli_surum_kokoro_ile_cikar(self):
        an = {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "k", "key": SRC["key"], "info": SRC["info"],
              "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])), "gemini": "kapalı"}
        rs = restorasyon.RestoreSettings(make_narrated=True, narration_engine="kokoro", narration_text="Can this rusted plate still shine?")
        r = restorasyon.render(an, rs, folder=_TD / "kk_render")
        res = next(x for x in r["results"] if x["version"] == "anlatim")
        self.assertTrue(res["qc"]["ok"], res["qc"]["sorunlar"])

    def test_motor_arayuzde_ve_listede(self):
        from studio import ui_restore
        self.assertIn("kokoro", anlatim.ENGINES)
        self.assertIn("kokoro", ui_restore.ENGINE_NAMES.values())



class YuzVeKartDislama(unittest.TestCase):
    """Konusan sunucu ve baslik/bitis karti kurgudan cikarilir (gercek CC BY denemelerinde bitis karti SONUC secilmisti)."""

    class _Det:
        def __init__(self, big):
            self.big = big

        def detect(self, f):
            h, w = f.shape[:2]
            return [{"x": 10, "y": 10, "w": w * 0.3, "h": h * 0.4, "s": 0.9}] if self.big else []

    def test_palet_kart_ile_dogal_goruntu(self):
        card = np.zeros((720, 1280, 3), np.uint8)
        card[:] = (20, 90, 20)
        card[300:420, 200:1000] = (40, 220, 40)                                  # duz zemin + tek renk yazi
        rng = np.random.default_rng(1)
        nat = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        self.assertLessEqual(dislama.palette_bins(card), dislama.CARD_BINS)
        self.assertGreater(dislama.palette_bins(nat), dislama.CARD_BINS)

    def test_iri_yazi_satirlari(self):
        import cv2
        im = np.random.default_rng(3).integers(60, 90, (720, 1280, 3), dtype=np.uint8)
        cv2.putText(im, "FULL VIDEOS VISIT", (120, 250), cv2.FONT_HERSHEY_SIMPLEX, 2.8, (40, 255, 40), 12)
        cv2.putText(im, "WWW.EXAMPLE.COM", (160, 480), cv2.FONT_HERSHEY_SIMPLEX, 2.8, (40, 255, 40), 12)
        nat = np.random.default_rng(4).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        self.assertGreaterEqual(dislama.big_text_rows(im), 2)
        self.assertEqual(dislama.big_text_rows(nat), 0)
        self.assertEqual(dislama.judge(im, 99, 100, self._Det(False)), "kart")
        self.assertIsNone(dislama.judge(im, 50, 100, self._Det(False)))            # ortada yazi: kart sayilmaz

    def test_karar_yuz_kart_ve_orta_kisim(self):
        card = np.full((720, 1280, 3), (20, 90, 20), np.uint8)
        nat = np.random.default_rng(2).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        no = self._Det(False)
        self.assertEqual(dislama.judge(nat, 50, 100, self._Det(True)), "yuz")
        self.assertEqual(dislama.judge(card, 98, 100, no), "kart")              # sonda duz kart
        self.assertEqual(dislama.judge(card, 2, 100, no), "kart")               # basta
        self.assertIsNone(dislama.judge(card, 50, 100, no))                     # ortada duz koyu yuzey (islem goruntusu olabilir) atlanmaz
        self.assertIsNone(dislama.judge(nat, 50, 100, no))

    def test_bosluk_birlestirme_ve_sona_uzatma(self):
        iv = [[134.7, 136.8, "kart"], [139.2, 141.3, "kart"], [20.0, 22.0, "yuz"], [60.0, 62.0, "yuz"]]
        r = dislama.bridge(iv, 142.4)
        self.assertEqual(r, [[20.0, 22.0, "yuz"], [60.0, 62.0, "yuz"], [134.7, 142.4, "kart"]])   # bosluk kapandi, kart sona uzadi
        self.assertEqual(dislama.bridge([[10, 12, "kart"]], 100), [[10.0, 12.0, "kart"]])         # ortadaki kart uzamaz
        self.assertEqual(dislama.bridge([[10, 12, "yuz"], [14, 16, "kart"]], 100), [[10.0, 12.0, "yuz"], [14.0, 16.0, "kart"]])  # farkli neden birlesmez
        self.assertEqual(dislama.bridge([], 10), [])

    def test_adaylardan_cikarma(self):
        c = [{"s": 0.0, "e": 20.0, "dur": 20.0, "kind": "eylem", "sharp": 0.8}]
        r = dislama.cut_candidates(c, [[5.0, 8.0, "yuz"]])
        self.assertEqual([(x["s"], x["e"]) for x in r], [(0.0, 5.0), (8.0, 20.0)])
        self.assertEqual(dislama.cut_candidates(c, [[30, 40, "kart"]]), c)
        self.assertEqual(dislama.cut_candidates(c, [[0, 19.5, "yuz"]]), [])          # kalan 0,5 sn: parca olmaz
        self.assertEqual(dislama.cut_candidates(c, []), c)

    def test_plan_dislanan_araligi_kullanmaz(self):
        D = SRC["data"] if "data" in SRC else sahne.Data.load(SRC["key"])
        base = kurgu.plan(SRC["scene"], D, kurgu.StoryOptions())
        self.assertTrue(base["clips"])
        mid = base["clips"][len(base["clips"]) // 2]
        ex = [[mid["s"] - 0.2, mid["e"] + 0.2, "yuz"]]
        p2 = kurgu.plan(SRC["scene"], D, kurgu.StoryOptions(exclude=ex))
        for c in p2["clips"]:
            self.assertFalse(min(c["e"], ex[0][1]) - max(c["s"], ex[0][0]) > 0.05, c)

    def test_aciklama_ve_ayar(self):
        self.assertEqual(dislama.describe({"face_s": 0.0, "card_s": 0.0}), "")
        self.assertIn("konuşan yüz", dislama.describe({"face_s": 12.0, "card_s": 0.0}))
        self.assertTrue(restorasyon.RestoreSettings().skip_faces)
        self.assertEqual(restorasyon.story_options(restorasyon.RestoreSettings(skip_faces=False), [[1, 2, "yuz"]]).exclude, [])
        self.assertEqual(restorasyon.story_options(restorasyon.RestoreSettings(), [[1, 2, "yuz"]]).exclude, [[1, 2, "yuz"]])

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_sentetik_kaynakta_hicbir_sey_dislanmaz(self):
        r = dislama.scan(SRC["path"], SRC["info"], SRC["key"])
        self.assertEqual(r["intervals"], [])
        self.assertGreater(r["samples"], 3)



class KesitCiktiOnizleme(unittest.TestCase):
    def test_kesit_araligi_cikti_suresiyle_ayni(self):
        plan = {"clips": [{"id": 1, "dur": 3.0}, {"id": 2, "dur": 2.0, "enabled": False}, {"id": 3, "dur": 2.5, "tail_hold": 1.0},
                          {"id": 4, "dur": 4.0}]}
        self.assertEqual(montaj.clip_span(plan, 1), (0.0, 3.0))
        self.assertIsNone(montaj.clip_span(plan, 2))                              # kapali kesit ciktida yok
        self.assertEqual(montaj.clip_span(plan, 3), (3.0, 6.5))
        self.assertEqual(montaj.clip_span(plan, 4), (6.5, 10.5))
        self.assertIsNone(montaj.clip_span(plan, 9))

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_gercek_renderda_sure_toplami_eslesir(self):
        an = {"v": 1, "mode": "restore", "video": str(SRC["path"]), "name": "k", "key": SRC["key"], "info": SRC["info"],
              "scene": SRC["scene"], "plan": json.loads(json.dumps(SRC["plan"])), "gemini": "kapalı"}
        r = restorasyon.render(an, restorasyon.RestoreSettings(), folder=_TD / "kesit_onizleme")
        res = next(x for x in r["results"] if x["version"] == "asmr")
        last = max(c["id"] for c in an["plan"]["clips"] if c.get("enabled", True))
        a, b = montaj.clip_span(an["plan"], last)
        self.assertAlmostEqual(b, res["duration"], delta=0.35)                    # son kesit ciktinin sonunda biter



if __name__ == "__main__":
    unittest.main()
