"""Reels motorunu JARVIS'in kayitli anahtariyla gercekten calistirir ve sonucu dosyaya yazar.

Cikti: %APPDATA%\\JARVIS Temiz\\reels_test.txt
"""
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jarvis  # noqa: E402  (anahtar okuma + kayit ayarlari)
import reels  # noqa: E402

out = jarvis.APP_DIR / "reels_test.txt"
lines = []


def say(msg):
    lines.append(f"{time.strftime('%H:%M:%S')} {msg}")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(msg, flush=True)


try:
    key = jarvis.load_key()
    say("anahtar: " + ("var" if key else "YOK"))
    reels.configure(key, notify=lambda m: say("BILDIRIM: " + m))
    say("destek: " + str(reels.video_support()))
    say("ffmpeg: " + str(reels.find_ffmpeg()))
    t = time.time()
    res = reels.run_job("kahve hakkında az bilinen ilginç bilgiler", "bilgi", 25, True, "tr-TR-AhmetNeural")
    say(f"SONUC ({time.time() - t:.0f} sn): baslik={res['title']!r} video={res['video']} notlar={res['notes']}")
    folder = Path(res["folder"])
    for f in sorted(folder.iterdir()):
        say(f"  {f.name}: {f.stat().st_size} bayt")
    say("METIN:\n" + (folder / "metin.txt").read_text(encoding="utf-8")[:1500])
    reels._open_path(folder)
except Exception:  # noqa: BLE001
    say("HATA:\n" + traceback.format_exc())
say("BITTI")
