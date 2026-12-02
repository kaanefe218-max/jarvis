"""Reels ses seviyesi (bilinen sorun #27): Gemini TTS sesi ~-22 LUFS cikiyordu, Shorts/Reels icin onerilen -14...-16 LUFS.

Gercek ffmpeg ile: dusuk seviyeli ses -> reels.encode_ffmpeg -> ebur128 ile olcum. Goruntu sahte (tek renkli kare).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="jarvis_reels_ses_")
for _k, _v in (("JARVIS_LOG_FILE", "j.log"), ("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_BELLEK_PENDING", "p.json"), ("JARVIS_PCLOG_FILE", "pc.jsonl"),
               ("JARVIS_PERF_FILE", "perf.jsonl"), ("JARVIS_SETTINGS_FILE", "a.json"), ("JARVIS_YT_FILE", "yt.dpapi"),
               ("JARVIS_PROJE_DIR", "kanallar"), ("JARVIS_GEMINI_KEY_FILE", "k.dpapi"), ("JARVIS_ANAHTAR_FILE", "an.dpapi"),
               ("JARVIS_ANAHTAR_DURUM_FILE", "ad.json"), ("JARVIS_SOHBET_API_FILE", "sohbet_api.json")):
    os.environ.setdefault(_k, os.path.join(_TMP, _v))     # gercek %APPDATA% verisine dokunma (VeriYalitimi)
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")

import reels  # noqa: E402

try:
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:  # noqa: BLE001
    FF = None


def lufs(ff: str, path: Path) -> float:
    r = subprocess.run([ff, "-hide_banner", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    vals = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(vals[-1])


class FakeRenderer:
    def __init__(self):
        from PIL import Image
        self.img = Image.new("RGB", (reels.W, reels.H), (20, 30, 50))

    def frame(self, t):
        return self.img


@unittest.skipUnless(FF, "ffmpeg yok")
class ReelsSesSeviyesi(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="rs_", dir=os.environ.get("TEMP")))
        self.audio = self.d / "ses.wav"
        subprocess.run([FF, "-y", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:a=0.4:r=48000", "-ac", "1", str(self.audio)],
                       check=True)
        self.before = lufs(FF, self.audio)

    def encode(self, **env):
        out = self.d / "video.mp4"
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            reels.encode_ffmpeg(FF, FakeRenderer(), 3.0, self.audio, out)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return out

    def test_kaynak_gercekten_sessiz(self):
        self.assertLess(self.before, -20.0, f"test sesi yeterince sessiz degil: {self.before}")

    def test_kodlama_sesi_oneri_araligina_getirir(self):
        out = self.encode()
        after = lufs(FF, out)
        self.assertGreater(after, -18.0, f"hala cok sessiz: {after:.1f} LUFS (kaynak {self.before:.1f})")
        self.assertLess(after, -14.0, f"cok yuksek: {after:.1f} LUFS")

    def test_kapatma_anahtari_eski_davranisi_verir(self):
        out = self.encode(JARVIS_REELS_NO_LOUDNORM="1")
        after = lufs(FF, out)
        self.assertLess(after, -20.0, f"anahtar kapaliyken ses degismemeli: {after:.1f}")


if __name__ == "__main__":
    unittest.main()
