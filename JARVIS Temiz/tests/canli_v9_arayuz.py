"""ELLE ÇALIŞTIRILIR — Sistem ekranını (Neural web arayüzü) GEÇİCİ verilerle gerçek görevlerle açar (gözle/tarayıcıyla kontrol).

    python tests/canli_v9_arayuz.py [saniye]

Ağsız: API ağı çevrimdışı, Gemini çağrılmaz (araştırma görevi sahte kaynakla); amaç arayüzde V9 modu, Sağlık sekmesindeki
16 bileşen / API ağı / denetim zinciri / proaktif uyarıların göründüğünü doğrulamak. Adres stdout'a yazılır (yalnız 127.0.0.1).
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_v9_ui_"))
os.environ["JARVIS_NEURAL_DIR"] = str(TMP / "neural")
os.environ["JARVIS_SETTINGS_FILE"] = str(TMP / "ayarlar.json")
os.environ["JARVIS_API_AG_OFFLINE"] = "1"
os.environ["JARVIS_STUDYO_HAFIZA"] = str(TMP / "h.json")
os.environ["JARVIS_NEURAL_NO_BROWSER"] = "1"

from neural import motor, sunucu  # noqa: E402


def fake_gather(q, cancel, progress, k=4):
    return [{"title": f"{q} A", "uri": "https://a.example.com/1", "text": "Ses asistanlarında gecikme %40 azaldı. " * 5},
            {"title": f"{q} B", "uri": "https://b.example.org/2", "text": "Gecikme %40 azaldı, akış (streaming) kullanılıyor. " * 5}]


def main() -> None:
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 300
    (TMP / "neural").mkdir(parents=True, exist_ok=True)
    with mock.patch("arastirma.gather", side_effect=fake_gather), \
            mock.patch("haber.get_news", return_value="- Başlık bir\n- Başlık iki"), \
            mock.patch("studio.llm.gemini", side_effect=RuntimeError("çevrimdışı arayüz denemesi")):
        e = motor.Engine(TMP / "neural" / "neural.db", repo_root=ROOT)
        srv = sunucu.ensure(e)
        print("ADRES", srv.url, flush=True)
        e.submit("ses asistanlarında gecikme hakkında araştırma raporu hazırla", origin="arayuz")
        e.submit("kendini analiz et ve geliştirebileceğin yerleri bul", origin="arayuz")
        t0 = time.time()
        while time.time() - t0 < secs:
            time.sleep(0.5)
        sunucu.stop()
        e.shutdown()


if __name__ == "__main__":
    main()
