"""Gerçek çökme döngüsü → baslat.py → bağımsız kurtarıcı → sağlam sürüme dönüş (uçtan uca, gerçek alt süreçler, ~45 sn).

Geçici proje kopyası: gerçek baslat.py + otonom/ paketi. Hedef program bozuk bir modülü içe aktarıp çöker; baslat 5 kez çöküşte
bırakmadan önce kurtarıcıyı çağırır, kurtarıcı bozuk dosyayı ve sapmış korunan dosyayı geri yükler, program ikinci denemede normal kapanır.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class KurtarmaUcAUca(unittest.TestCase):
    def test_cokme_dongusu_kurtariciyla_biter(self):
        tmp = Path(tempfile.mkdtemp(prefix="jkurtar_"))
        try:
            proje = tmp / "proje"
            (proje / "otonom").mkdir(parents=True)
            shutil.copy2(ROOT / "baslat.py", proje / "baslat.py")
            for p in (ROOT / "otonom").glob("*.py"):
                shutil.copy2(p, proje / "otonom" / p.name)
            (proje / "modul.py").write_text("DEGER = 1\n", encoding="utf-8")
            (proje / "app.py").write_text("import modul\nraise SystemExit(0)\n", encoding="utf-8")
            orijinal_maliyet = (proje / "otonom" / "maliyet.py").read_text(encoding="utf-8")
            env = {**os.environ, "JARVIS_OTONOM_DIR": str(tmp / "veri"), "JARVIS_SETTINGS_FILE": str(tmp / "ayarlar.json"),
                   "JARVIS_BASLATICI_LOG": str(tmp / "baslatici.log"), "JARVIS_BASLAT_HEDEF": str(proje / "app.py"),
                   "JARVIS_KURTARICI_TEST": "1", "PYTHONPATH": str(proje), "PYTHONIOENCODING": "utf-8"}
            kod = ("import sys\nsys.path.insert(0, r'%s')\nfrom otonom import guardian\nfrom pathlib import Path\n"
                   "r = Path(r'%s')\nassert guardian.taban_yenile(True, r)['ok']\nassert guardian.anlik_al('t', True, r)\n" % (proje, proje))
            hazir = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True)
            self.assertEqual(hazir.returncode, 0, hazir.stderr)
            # bozulma: hem sıradan modül hem korunan dosya
            (proje / "modul.py").write_text("def kirik(:\n", encoding="utf-8")
            (proje / "otonom" / "maliyet.py").write_text("# sapma\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(proje / "baslat.py")], cwd=str(proje), env=env, capture_output=True, text=True, timeout=240)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual((proje / "modul.py").read_text(encoding="utf-8"), "DEGER = 1\n")
            self.assertEqual((proje / "otonom" / "maliyet.py").read_text(encoding="utf-8"), orijinal_maliyet)
            log = (tmp / "baslatici.log").read_text(encoding="utf-8")
            self.assertIn("cok sik coktu", log)
            self.assertIn("kurtarici:", log)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
