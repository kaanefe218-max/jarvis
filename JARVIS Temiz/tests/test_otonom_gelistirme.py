"""Otonom gelistirme oturumu (2026-11-28) duzeltmelerinin testleri."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_otonom_"), "j.log"))

import jarvis  # noqa: E402


class OturumDevamAnahtari(unittest.TestCase):
    """1008 'session not found or expired' model hatasi DEGILDIR: ayni modelle yeni oturum acilmali."""

    def test_suresi_dolmus_oturum_taninir(self):
        self.assertTrue(jarvis.stale_resume("1008 None. BidiGenerateContent session not found or expired"))
        self.assertTrue(jarvis.stale_resume("received 1008 (policy violation) Requested entity was not found."))

    def test_model_bulunamadi_karistirilmaz(self):
        self.assertFalse(jarvis.stale_resume("404 NOT_FOUND. models/gemini-x is not found for API version v1alpha"))
        self.assertFalse(jarvis.stale_resume("1011 Internal error encountered."))
        self.assertFalse(jarvis.stale_resume(""))

    def test_ana_dongu_model_degistirmeden_once_bakar(self):
        src = (ROOT / "jarvis.py").read_text(encoding="utf-8")
        i = src.index("if self.resume_handle and stale_resume(msg):")
        j = src.index('if "not found" in msg or "not supported" in msg')
        self.assertLess(i, j)


if __name__ == "__main__":
    unittest.main()
