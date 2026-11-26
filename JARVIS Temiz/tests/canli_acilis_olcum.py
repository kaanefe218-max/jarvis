"""JARVIS'in normal acilisini olcer (elle): python tests\\canli_acilis_olcum.py [tekrar]
Gercek pencere + gercek Gemini Live; mikrofon sessiz taklit, hoparlor taklit. Her asamanin zamani ve arayuz kare araligi yazilir; sonra pencere kapanir."""
import os
import sys
import threading
import time

T0 = time.perf_counter()
os.environ.setdefault("JARVIS_NO_SOUND", "1")
os.environ.setdefault("JARVIS_NO_SCHEDULER", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_kanal_senaryo as ck  # noqa: E402

import jarvis  # noqa: E402
import pyaudio  # noqa: E402

marks: list = []


def mark(name: str) -> None:
    marks.append((round(time.perf_counter() - T0, 3), name))


def wrap(obj, attr: str, name: str) -> None:
    real = getattr(obj, attr)

    def w(*a, **k):
        mark(name + " basladi")
        r = real(*a, **k)
        mark(name + " bitti")
        return r
    setattr(obj, attr, w)


def main() -> None:
    mark("import bitti")
    mic, out = ck.Mic(), ck.Out()
    pyaudio.PyAudio.open = lambda self, *a, **k: mic if k.get("input") else out
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    import kulak
    import modeller
    wrap(kulak, "watch", "kulak.watch")
    wrap(jarvis.araclar, "warm_up", "araclar.warm_up")
    wrap(modeller, "warm", "modeller.warm")
    wrap(jarvis.yanki, "create", "yanki.create")
    wrap(jarvis.App, "_request_map", "harita istegi")
    emit = jarvis.Core.emit
    seen = set()

    def spy(self, kind, value=None):
        if kind == "status" and value not in seen:
            seen.add(value)
            mark(f"durum {value}")
        if kind == "text" and value[0] == "jarvis" and "ilk ses" not in seen:
            seen.add("ilk ses")
            mark("ilk JARVIS sozu (karsilama)")
        return emit(self, kind, value)
    jarvis.Core.emit = spy
    if os.environ.get("ON_YUKLEME") != "0":
        threading.Thread(target=lambda: __import__("google.genai"), daemon=True).start()     # jarvis.main() ile ayni on yukleme
    mark("App() basladi")
    app = jarvis.App()
    mark("App() bitti")
    ticks = []
    real_tick = app.tick

    def tick():
        ticks.append(time.perf_counter())
        return real_tick()
    app.tick = tick

    def stop():
        time.sleep(22)
        gaps = sorted((b - a) * 1000 for a, b in zip(ticks, ticks[1:]))
        for t, n in marks:
            print(f"{t:7.3f}  {n}", flush=True)
        if gaps:
            print(f"arayuz kare araligi (ms): medyan {gaps[len(gaps) // 2]:.0f}, %95 {gaps[int(len(gaps) * 0.95)]:.0f}, en uzun {gaps[-1]:.0f} ({len(gaps)} kare)", flush=True)
        app.root.after(0, app.quit)
        time.sleep(5)
        os._exit(0)
    threading.Thread(target=stop, daemon=True).start()
    app.start()


if __name__ == "__main__":
    main()
