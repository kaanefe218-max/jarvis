"""Shorts cikti dogrulamasi (studio/dogrula.py): sentetik kliplerle iyi/kotu durumlar; render_one entegrasyonu.
Gercek ffmpeg kullanir (imageio-ffmpeg); kliplar ~1-2 sn'lik sentetik videolardir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = Path(tempfile.mkdtemp(prefix="jarvis_dogrula_"))
os.environ.setdefault("JARVIS_LOG_FILE", str(_TD / "j.log"))

from studio import common, dogrula  # noqa: E402

try:
    FF = common.find_ffmpeg()
except Exception:  # noqa: BLE001
    FF = None


def make_clip(name, w=1080, h=1920, dur=4.0, audio="sine", video="testsrc2", fps=30):
    out = _TD / name
    src = {"testsrc2": f"testsrc2=s={w}x{h}:r={fps}:d={dur}", "black": f"color=c=black:s={w}x{h}:r={fps}:d={dur}"}[video]
    cmd = [FF, "-y", "-v", "error", "-f", "lavfi", "-i", src]
    if audio == "sine":
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}"]
    elif audio == "silent":
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={dur}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(out)]
    r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-300:]
    return out


@unittest.skipUnless(FF, "ffmpeg yok")
class Dogrulama(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = make_clip("iyi.mp4")

    def test_gecerli_shorts(self):
        r = dogrula.verify_output(self.good, FF)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["sorunlar"], [], r)
        self.assertEqual((r["bilgi"]["width"], r["bilgi"]["height"]), (1080, 1920))
        self.assertEqual(r["bilgi"]["kodek"], "h264")
        self.assertTrue(r["bilgi"]["has_audio"])

    def test_yanlis_cozunurluk(self):
        r = dogrula.verify_output(make_clip("kucuk.mp4", 720, 1280), FF)
        self.assertFalse(r["ok"])
        self.assertTrue(any("9:16" in s for s in r["sorunlar"]), r)

    def test_yatay_video(self):
        r = dogrula.verify_output(make_clip("yatay.mp4", 1920, 1080), FF)
        self.assertFalse(r["ok"])

    def test_ses_yok(self):
        r = dogrula.verify_output(make_clip("sessizkanal.mp4", audio=None), FF)
        self.assertFalse(r["ok"])
        self.assertIn("Ses kanalı yok.", r["sorunlar"])

    def test_tamamen_sessiz_ses(self):
        r = dogrula.verify_output(make_clip("sessiz.mp4", audio="silent"), FF)
        self.assertFalse(r["ok"])
        self.assertIn("Ses tamamen sessiz.", r["sorunlar"])

    def test_siyah_acilis_uyarisi(self):
        r = dogrula.verify_output(make_clip("siyah.mp4", video="black"), FF)
        self.assertIn("Açılış karelerinin çoğu siyah.", r["sorunlar"])
        self.assertTrue(r["ok"])                                          # uyari: kritik degil

    def test_cok_kisa_ve_cok_uzun(self):
        short = dogrula.verify_output(make_clip("kisa.mp4", dur=1.0), FF)
        self.assertFalse(short["ok"])
        long_ = dogrula.verify_output(self.good, FF, max_len=2.0)
        self.assertTrue(any("en fazla süre" in s for s in long_["sorunlar"]), long_)
        self.assertTrue(long_["ok"])                                       # sure asimi kritik degil, uyari

    def test_olmayan_ve_bozuk_dosya(self):
        self.assertFalse(dogrula.verify_output(_TD / "yok.mp4", FF)["ok"])
        bad = _TD / "bozuk.mp4"
        bad.write_bytes(b"x" * 50_000)
        r = dogrula.verify_output(bad, FF)
        self.assertFalse(r["ok"])
        tiny = _TD / "ufak.mp4"
        tiny.write_bytes(b"x" * 100)
        self.assertIn("çok küçük", dogrula.verify_output(tiny, FF)["sorunlar"][0])


@unittest.skipUnless(FF, "ffmpeg yok")
class RenderEntegrasyonu(unittest.TestCase):
    def _analysis(self):
        return {"video": "v.mp4", "info": {"duration": 100.0}, "language": "tr", "name": "v"}

    def _moment(self):
        return {"id": 1, "s": 10.0, "e": 25.0, "title": "Deneme", "desc": "d", "hashtags": ["#a"], "score": 80,
                "comps": {}, "words": [], "issues": []}

    def test_render_one_dogrulamayi_sonuca_ekler(self):
        from studio import pipeline
        good = make_clip("r_iyi.mp4")
        with mock.patch.object(pipeline.edit, "render_moment", return_value={"duration": 4.0, "layout": "face", "out_words": [],
                                                                            "removed_silence": 0.0}):
            r = pipeline.render_one(self._analysis(), self._moment(), good, pipeline.Settings())
        self.assertTrue(r["dogrulama"]["ok"])
        self.assertEqual(r["dogrulama"]["sorunlar"], [])                    # (ses seviyesi uyarisi ayri: meta.quality_report)

    def test_kotu_cikti_sorunlara_yazilir_ama_render_bozulmaz(self):
        from studio import pipeline
        bad = make_clip("r_kotu.mp4", 720, 1280)
        with mock.patch.object(pipeline.edit, "render_moment", return_value={"duration": 4.0, "layout": "face", "out_words": [],
                                                                            "removed_silence": 0.0}):
            r = pipeline.render_one(self._analysis(), self._moment(), bad, pipeline.Settings())
        self.assertFalse(r["dogrulama"]["ok"])
        self.assertTrue(any("9:16" in s for s in r["quality"]["sorunlar"]))
        self.assertEqual(r["file"], str(bad))

    def test_dogrulama_coksede_render_sonucu_korunur(self):
        from studio import pipeline
        good = make_clip("r_iyi2.mp4")
        with mock.patch.object(pipeline.edit, "render_moment", return_value={"duration": 4.0, "layout": "face", "out_words": [],
                                                                            "removed_silence": 0.0}), \
                mock.patch("studio.dogrula.verify_output", side_effect=RuntimeError("ffmpeg patladi")):
            r = pipeline.render_one(self._analysis(), self._moment(), good, pipeline.Settings())
        self.assertEqual(r["id"], 1)
        self.assertTrue(r["dogrulama"]["ok"])                              # varsayilan: sonuc korunur


if __name__ == "__main__":
    unittest.main(verbosity=2)
