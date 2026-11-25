"""Kanal komutlari GERCEK jarvis.Core ile (elle): python tests\\canli_kanal_senaryo.py "komut 1" "komut 2" ...
Gercek Gemini Live oturumu + gercek araclar + bagli GERCEK kanal; yalniz mikrofon (sentetik Turkce ses) ve hoparlor taklit.
Sonuc: zaman damgali arac cagrilari ve JARVIS'in sozleri."""
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_sohbet_senaryo as cs  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
import jarvis  # noqa: E402
import numpy as np  # noqa: E402
import pyaudio  # noqa: E402


class Mic:
    def __init__(self):
        self.b, self.t, self.n, self.rng = bytearray(), time.monotonic(), 0, np.random.default_rng(1)

    def say(self, text):
        self.b += cs.tts_pcm(text)

    def read(self, n, _ex=False):
        self.n += n
        d = self.t + self.n / 16000 - time.monotonic()
        if d > 0:
            time.sleep(d)
        x = self.rng.normal(0, 60, n)
        c = bytes(self.b[:n * 2])
        del self.b[:n * 2]
        if c:
            v = np.frombuffer(c, "<i2")
            x[:len(v)] += v
        return np.clip(x, -32768, 32767).astype("<i2").tobytes()

    def get_input_latency(self):
        return 0.1

    def stop_stream(self):
        pass

    close = stop_stream


class Out:
    def write(self, d, *_a):
        time.sleep(len(d) / 48000)

    def get_output_latency(self):
        return 0.1

    def stop_stream(self):
        pass

    close = stop_stream


def main(says):
    mic, out = Mic(), Out()
    pyaudio.PyAudio.open = lambda self, *a, **k: mic if k.get("input") else out
    q = queue.Queue()
    c = jarvis.Core(q, dict(jarvis.DEFAULTS))
    t0 = time.time()
    real = jarvis.araclar.run

    def run(name, args):
        t = time.time()
        r = real(name, args)
        print(f"{time.time() - t0:6.1f} ARAC  {name} {args} ({time.time() - t:.1f} sn) -> {r[:700]}", flush=True)
        return r
    jarvis.araclar.run = run
    import bellek
    bellek._live = {}
    for s in says:
        cs.tts_pcm(s)
    threading.Thread(target=c.run, args=(jarvis.load_key(),), daemon=True).start()
    while c.session is None and time.time() - t0 < 30:
        time.sleep(0.1)
    time.sleep(2)
    for s in says:
        print(f"{time.time() - t0:6.1f} SOYLE {s}", flush=True)
        mic.say(s)
        said, end, last = "", time.time() + 75, None
        while time.time() < end:
            try:
                k, v = q.get(timeout=0.1)
            except queue.Empty:
                if last and time.time() - last > 4 and not c.speaker.busy():
                    break
                continue
            if k == "text" and v[0] == "user":
                print(f"{time.time() - t0:6.1f} DUYDU {v[1]}", flush=True)
            elif k == "text" and v[0] == "jarvis":
                said += v[1]
            elif k == "turn_end" and said:
                print(f"{time.time() - t0:6.1f} JARVIS {said}", flush=True)
                said, last = "", time.time()
    c.stop_flag.set()
    time.sleep(2)


if __name__ == "__main__":
    main(sys.argv[1:])
