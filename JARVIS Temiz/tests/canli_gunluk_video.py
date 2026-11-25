"""'Bu kanala bugün yeni bir video üret' -- GERCEK JARVIS penceresi + gercek Gemini Live + bagli GERCEK kanal (elle).
python tests\\canli_gunluk_video.py [komut] [ekran goruntusu klasoru]
Yalniz mikrofon (sentetik Turkce ses) ve hoparlor taklit. Hicbir sey yuklenmez."""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("JARVIS_NO_SOUND", "1")
os.environ.setdefault("JARVIS_NO_SCHEDULER", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_kanal_senaryo as ck  # noqa: E402
import canli_sohbet_senaryo as cs  # noqa: E402

import jarvis  # noqa: E402
import pyaudio  # noqa: E402


def main(cmd: str, shots: Path) -> None:
    mic, out = ck.Mic(), ck.Out()
    pyaudio.PyAudio.open = lambda self, *a, **k: mic if k.get("input") else out
    t0 = time.time()

    def p(*a):
        print(f"{time.time() - t0:6.1f}", *a, flush=True)
    real = jarvis.araclar.run

    def run(name, args):
        r = real(name, args)
        p("ARAC  ", name, args, "->", r[:500])
        return r
    jarvis.araclar.run = run
    import bellek
    bellek._live = {}
    cs.tts_pcm(cmd)
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)            # jarvis.main() ile ayni
    app = jarvis.App()
    emit = jarvis.Core.emit

    def spy(self, kind, value=None):
        if kind == "text" and value[0] in ("user", "sys"):
            p("DUYDU " if value[0] == "user" else "EKRAN ", value[1])
        elif kind == "text":
            said.append(value[1])
        elif kind == "turn_end" and said:
            p("JARVIS", "".join(said))
            said.clear()
        return emit(self, kind, value)
    said: list = []
    jarvis.Core.emit = spy

    def shot(name):
        def do():
            from PIL import ImageGrab
            from studio import ui
            w = ui._open.win if ui._open is not None and ui._open.win.winfo_exists() else app.root
            w.lift()
            w.attributes("-topmost", True)
            w.update()
            x, y = w.winfo_rootx(), w.winfo_rooty()
            ImageGrab.grab((x, y, x + w.winfo_width(), y + w.winfo_height())).save(shots / name)
            p("GORUNTU", name)
        app.root.after(0, do)

    def drive():
        from studio.pipeline import STUDIO
        while app.core.session is None and time.time() - t0 < 60:
            time.sleep(0.2)
        time.sleep(8)
        p("SOYLE ", cmd)
        mic.say(cmd)
        end = time.time() + 60
        while not STUDIO.busy and time.time() < end:
            time.sleep(0.2)
        p("IS    ", STUDIO.busy, STUDIO.stage)
        time.sleep(6)
        shot("basladi.png")
        last = ""
        while STUDIO.busy and time.time() - t0 < 1500:
            if STUDIO.stage.split(" (")[0] != last:
                last = STUDIO.stage.split(" (")[0]
                p("ASAMA ", f"%{STUDIO.pct:.0f}", STUDIO.stage)
            time.sleep(1)
        p("SONUC ", STUDIO.message)
        time.sleep(6)
        shot("bitti.png")
        time.sleep(22)
        shot("bitti2.png")
        time.sleep(2)
        app.root.after(0, app.quit)
    threading.Thread(target=drive, daemon=True).start()
    app.start()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Bu kanala bugün yeni bir video üret.", Path(sys.argv[2] if len(sys.argv) > 2 else "."))
