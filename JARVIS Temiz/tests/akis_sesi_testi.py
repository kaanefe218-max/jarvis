"""Sahte mikrofon + sahte Gemini oturumu ile soz kesme ve kuyruk testleri."""
import asyncio
import queue
import sys
import time

import os
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempfile  # noqa: E402
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_akis_"), "j.log"))
import jarvis  # noqa: E402
from google.genai import types  # noqa: E402

OLD = b"\x01\x00" * 2400   # 0.1 sn "eski cevap"
NEW = b"\x02\x00" * 2400   # 0.1 sn "yeni cevap"


class FakeStream:
    def __init__(self):
        self.written = bytearray()
        self.times = []   # her yazimin zamani (bekleme bosluklarini olcmek icin)

    def write(self, part):
        self.written += part
        self.times.append(time.monotonic())
        time.sleep(len(part) / 2 / jarvis.OUT_RATE)   # gercek zamanli calma


class FakePA:
    def __init__(self):
        self.stream = FakeStream()

    def open(self, **kw):
        return self.stream


MIC = {"amp": 0}   # mikrofon sesinin genligi (test ayarlanir)


class FakeMic:
    def read(self, n, _overflow):
        time.sleep(n / jarvis.IN_RATE)
        import struct
        return struct.pack("<h", MIC["amp"]) * n


class TR:
    def __init__(self, text):
        self.text = text


class SC:
    def __init__(self, **kw):
        self.interrupted = kw.get("interrupted", False)
        self.turn_complete = kw.get("turn_complete", False)
        self.input_transcription = TR(kw["heard"]) if kw.get("heard") else None
        self.output_transcription = None


class Msg:
    def __init__(self, data=None, **kw):
        self.data = data
        self.server_content = SC(**kw) if kw else None
        self.session_resumption_update = None
        self.go_away = None
        self.tool_call = None


class FakeSession:
    def __init__(self, script):
        self.script = script          # [(saniye, Msg)]
        self.sent = []                # mikrofon parcalarinin gonderilme zamanlari
        self.sent_data = []           # (zaman, parca)
        self.t0 = time.monotonic()

    async def send_realtime_input(self, **kw):
        if "audio" in kw:
            self.sent.append(time.monotonic() - self.t0)
            self.sent_data.append((self.sent[-1], kw["audio"].data))

    async def receive(self):
        for at, msg in self.script:
            wait = at - (time.monotonic() - self.t0)
            if wait > 0:
                await asyncio.sleep(wait)
            yield msg
        await asyncio.sleep(1.5)   # oturum kapanmadan son ses calinsin
        raise StopAsyncIteration_()


class StopAsyncIteration_(Exception):
    pass


class FakeConnect:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        self.session.t0 = time.monotonic()
        return self.session

    async def __aexit__(self, *a):
        return False


class FakeClient:
    def __init__(self, session):
        s = session

        class Live:
            def connect(self, **kw):
                return FakeConnect(s)

        class Aio:
            live = Live()

        self.aio = Aio()


def run(script, cut_time, mic=None, lead=None):
    """cut_time: yerel soz kesmenin algilandigi an (sn); liste verilirse her biri bir kesme. lead: ilk kanit kac kare once."""
    core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS, aec=False, local_barge=True, barge_rule="detector"))
    core.aec = None
    pa = FakePA()
    speaker = jarvis.Speaker(pa)
    session = FakeSession(script)
    cuts = list(cut_time) if isinstance(cut_time, (list, tuple)) else [cut_time]
    fired = set()

    def inspect(self, clean, raw_level, lvl, ready, **_kw):
        t = time.monotonic() - session.t0
        for i, c in enumerate(cuts):
            if c <= t < c + 0.2 and i not in fired:
                fired.add(i)
                if lead is not None:
                    self.first_evidence_frames = lead
                return True, True
        return False, False

    jarvis.BargeDetector.inspect = inspect
    try:
        asyncio.run(core._session(FakeClient(session), types, "fake", False, mic or FakeMic(), speaker))
    except StopAsyncIteration_:
        pass
    time.sleep(0.5)
    w = bytes(pa.stream.written)
    run.session = session
    run.pa_written = w
    run.pa_times = list(pa.stream.times)
    return w.count(b"\x01\x00") / jarvis.OUT_RATE, w.count(b"\x02\x00") / jarvis.OUT_RATE, session.sent


fails = []


def check(name, ok, detail):
    print(("OK   " if ok else "HATA ") + name + " -> " + detail)
    if not ok:
        fails.append(name)


# --- E: yerel kesme kapaliyken (varsayilan) JARVIS kendi sesinde susmaz.
core_off = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS, aec=False, local_barge=False))
core_off.aec = None
pa_e = FakePA()
sp_e = jarvis.Speaker(pa_e)
sess_e = FakeSession([(0.0 + i * 0.02, Msg(OLD)) for i in range(100)] + [(2.2, Msg(turn_complete=True))])
cut_calls = {"n": 0}
orig_inspect = jarvis.BargeDetector.inspect


def counting_inspect(self, *a, **k):
    res = orig_inspect(self, *a, **k)
    cut_calls["n"] += 1
    return res


jarvis.BargeDetector.inspect = lambda self, clean, raw_level, lvl, ready, **kw: (True, True)  # her kare "kesme"
try:
    asyncio.run(core_off._session(FakeClient(sess_e), types, "fake", False, FakeMic(), sp_e))
except StopAsyncIteration_:
    pass
time.sleep(0.5)
jarvis.BargeDetector.inspect = orig_inspect
e_old = bytes(pa_e.stream.written).count(b"\x01\x00") / jarvis.OUT_RATE
check("E yerel kesme kapaliyken eski cevap kesilmedi", e_old > 2.0, f"eski ses {e_old:.2f} sn (2.2 sn'lik cevap)")


# --- F: tam cift yonlu. JARVIS konusurken (sunucu ses gonderiyor) mikrofon:
#   kalan yanki (amp 200) gonderilmemeli; gercek konusma (amp 3000) gonderilmeli.
def run_duplex(mic_amp, cut_at):
    core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS, aec=False, local_barge=False, full_duplex=True))
    core.aec = None
    pa = FakePA()
    speaker = jarvis.Speaker(pa)
    MIC["amp"] = mic_amp
    end = cut_at if cut_at is not None else 3.0
    script = [(i * 0.05, Msg(OLD)) for i in range(int(end / 0.05))]   # kesmeye kadar konusma
    if cut_at is not None:
        script.append((cut_at, Msg(interrupted=True)))   # sunucu kesmeyi onaylar; eski ses gelmez
    session = FakeSession(script)
    try:
        asyncio.run(core._session(FakeClient(session), types, "fake", False, FakeMic(), speaker))
    except StopAsyncIteration_:
        pass
    time.sleep(0.3)
    MIC["amp"] = 0
    return len(session.sent), bytes(pa.stream.written).count(b"\x01\x00") / jarvis.OUT_RATE


sent_echo, _ = run_duplex(200, None)
check("F yanki kalintisi gonderilmedi", sent_echo < 5, f"{sent_echo} parca gonderildi (konusma ~3 sn)")
sent_user, _ = run_duplex(3000, None)
check("F gercek konusma gonderildi", sent_user > 60, f"{sent_user} parca gonderildi (konusma ~3 sn, ~100 beklenir)")
_, played = run_duplex(3000, 1.0)
check("F sunucu kesmesi eski cevabi durdurdu", played < 1.5, f"eski ses {played:.2f} sn (kesme 1.0 sn'de)")

# --- G: mikrofon takilirsa (read 10 sn bloklanir) MicStall firlatilmali.
class StallMic(FakeMic):
    def read(self, n, overflow):
        time.sleep(10)
        return b"\x00\x00" * n


core_g = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS, aec=False))
core_g.aec = None
got = {"ex": None}
try:
    asyncio.run(core_g._session(FakeClient(FakeSession([(6.0, Msg(OLD))])), types, "fake", False, StallMic(), jarvis.Speaker(FakePA())))
except jarvis.MicStall as e:
    got["ex"] = e
except Exception as e:  # noqa: BLE001
    got["ex"] = e
check("G takili mikrofon MicStall tetikler", isinstance(got["ex"], jarvis.MicStall), f"yakalanan: {type(got['ex']).__name__}")

# --- H: V3 kurali. Konusma sirasinda ses 200 (esik alti): kesme yok, mikrofon gonderilmez.
#        Ses 3000 (esik ustu) 5 parca sonra: kesme olur, eski ses durur.
def run_v3(mic_amp, cut_speech_at=None):
    core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS, aec=False, local_barge=True, barge_rule="v3"))
    core.aec = None
    pa = FakePA()
    speaker = jarvis.Speaker(pa)
    MIC["amp"] = mic_amp
    script = [(i * 0.05, Msg(OLD)) for i in range(60)]   # 3 sn konusma
    session = FakeSession(script)
    try:
        asyncio.run(core._session(FakeClient(session), types, "fake", False, FakeMic(), speaker))
    except StopAsyncIteration_:
        pass
    time.sleep(0.3)
    MIC["amp"] = 0
    return len(session.sent), bytes(pa.stream.written).count(b"\x01\x00") / jarvis.OUT_RATE


sent_low, _ = run_v3(200)
check("H V3 esik alti ses: kesme yok, gonderim yok", sent_low < 5, f"{sent_low} parca gonderildi")
sent_hi, played_hi = run_v3(3000)
check("H V3 esik ustu ses: kesme oldu, eski ses durdu", sent_hi > 40 and played_hi < 1.0,
      f"{sent_hi} parca gonderildi, eski ses {played_hi:.2f} sn")

# --- A0: YANLIS KESME (gercek log 2026-11-28 02:42:18 / 03:38:19: JARVIS'in kendi yankisi). Yerel kesme 0.5 sn'de; sunucu onaylamiyor,
#         kullanicinin sozu yok, mikrofon sessiz. JARVIS BEKLEME (CONFIRM_WAIT) sonunda KALDIGI YERDEN surmeli, cevabin kalani atilmamali.
script = [(0.0 + i * 0.005, Msg(OLD)) for i in range(40)]           # 4 sn ses, cok hizli geliyor (cevap sunucuda 0.3'te biter)
script += [(0.3, Msg(turn_complete=True)), (6.5, Msg())]
old, new, sent = run(script, 0.5)
ts = run.pa_times
gaps = [b - a for a, b in zip(ts, ts[1:])]
check("A0 yanlis kesmede cevabin kalani atilmadi (kaldigi yerden surdu)", old > 3.8, f"eski ses {old:.2f} sn / 4.00")
check("A0 bekleme suresince hoparlor durdu", gaps and max(gaps) > jarvis.BargeGate.CONFIRM_WAIT_DONE - 0.6,
      f"en uzun bosluk {max(gaps) if gaps else 0:.2f} sn")
script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(40)] + [(1.9, Msg(OLD)), (2.0, Msg(turn_complete=True)), (6.5, Msg())]
old, new, sent = run(script, 0.5)
gaps = [b - a for a, b in zip(run.pa_times, run.pa_times[1:])]
check("A0 cevap sunucuda surerken yanlis kesme: CONFIRM_WAIT sonra devam", old > 4.0 and gaps and
      jarvis.BargeGate.CONFIRM_WAIT - 0.4 < max(gaps) < jarvis.BargeGate.CONFIRM_WAIT + 0.6,
      f"eski ses {old:.2f} sn / 4.10, en uzun bosluk {max(gaps) if gaps else 0:.2f} sn")

# --- A: uzun cevap suruyor, kullanici 0.5 sn'de kesiyor ve KONUSMAYI SURDURUYOR (yanki kuyrugundan sonra mikrofonda gercek ses);
#        sunucu ONAY VERMIYOR, eski ses 3 sn daha akiyor, sonra turn_complete ve yeni cevap geliyor.
script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(60)]            # 6 sn ses, 1.2 sn'de (hizli) geliyor
script += [(1.3 + i * 0.1, Msg(OLD)) for i in range(30)]            # kesmeden sonra 3 sn daha eski ses
script += [(4.4, Msg(turn_complete=True))]
script += [(4.6 + i * 0.02, Msg(NEW)) for i in range(10)]           # 1 sn yeni cevap
script += [(4.9, Msg(turn_complete=True))]
_orig_voice = jarvis.barge_voice
jarvis.barge_voice = lambda d, c, lvl: True
try:
    old, new, sent = run(script, 0.5)
finally:
    jarvis.barge_voice = _orig_voice
check("A eski cevap kesildikten sonra en fazla LIMIT kadar sustu", old < 0.5 + jarvis.BargeGate.LIMIT + 0.2,
      f"eski ses {old:.2f} sn calindi (0.5 sn kesmeden once, LIMIT {jarvis.BargeGate.LIMIT} sn susturma)")
check("A kullanici konusmayi surdurunce kesilen cevap geri gelmedi", old < 0.7, f"eski ses {old:.2f} sn")
check("A yeni cevap tam calindi", abs(new - 1.0) < 0.05, f"yeni ses {new:.2f} sn / 1.00")
after = [t for t in sent if 0.5 <= t <= 0.5 + jarvis.BargeGate.LIMIT]
check("A kesmeden sonra susturma suresince mikrofon kesintisiz gitti", len(after) > 70,
      f"{len(after)} parca (2.5 sn'de ~83 beklenir)")

# --- B: cevap sunucuda bitmis (turn_complete), kuyruk caliyor; kullanici 0.5 sn'de kesiyor,
#        yeni cevap kesmeden 0.3 sn sonra basliyor. Eski kodda bu yeni cevap yutuluyordu.
script = [(0.0 + i * 0.01, Msg(OLD)) for i in range(30)]            # 3 sn ses
script += [(0.35, Msg(turn_complete=True))]
script += [(0.8 + i * 0.02, Msg(NEW)) for i in range(10)]
script += [(1.1, Msg(turn_complete=True))]
old, new, sent = run(script, 0.5)
check("B eski kuyruk temizlendi", old < 0.9, f"eski ses {old:.2f} sn / 3 sn")
check("B hemen gelen yeni cevap yutulmadi", abs(new - 1.0) < 0.05, f"yeni ses {new:.2f} sn / 1.00")

# --- C: sunucu kesmeyi onayliyor (normal yol).
script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(60)]
script += [(0.9, Msg(interrupted=True)), (0.95, Msg(turn_complete=True))]
script += [(1.5 + i * 0.02, Msg(NEW)) for i in range(10)]
script += [(1.8, Msg(turn_complete=True))]
old, new, sent = run(script, 0.5)
check("C onayli kesme", old < 0.9 and abs(new - 1.0) < 0.05, f"eski {old:.2f} sn, yeni {new:.2f} sn")

# --- D: 10 saniyelik cevap 1 saniyede geliyor; hic ses atilmamali (eskiden 3 sn siniri vardi).
pa = FakePA()
sp = jarvis.Speaker(pa)
for _ in range(100):
    sp.play(OLD)
check("D uzun cevap kuyrukta eksiksiz", sp._queued_bytes >= 99 * len(OLD), f"kuyrukta {sp._queued_bytes / 48000:.1f} sn / 10")
sp.clear()
sp.close()

# --- I: arka arkaya iki kez araya girme. Ilk cevap 0.5'te kesilir (sunucu 0.8'de onaylar), yeni cevap 1.0'da baslar,
#        kullanici onu da 1.5'te keser (onay 1.8). Iki eski cevap da kesildigi yerde kalir; ucuncu cevap tam calar.
OLD2 = b"\x03\x00" * 2400
script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(50)]
script += [(0.8, Msg(interrupted=True)), (0.82, Msg(turn_complete=True))]
script += [(1.0 + i * 0.02, Msg(OLD2)) for i in range(30)]
script += [(1.8, Msg(interrupted=True)), (1.82, Msg(turn_complete=True))]
script += [(2.3 + i * 0.02, Msg(NEW)) for i in range(10)]
script += [(2.6, Msg(turn_complete=True))]
old, new, sent = run(script, [0.5, 1.5])
old2 = bytes(run.pa_written).count(b"\x03\x00") / jarvis.OUT_RATE
check("I iki kez araya girme: ikisi de kesildi, son cevap tam", old < 0.7 and old2 < 0.7 and abs(new - 1.0) < 0.05,
      f"ilk eski {old:.2f} sn, ikinci eski {old2:.2f} sn, yeni {new:.2f} sn")

# --- J: sunucu kesmeyi GEC onayliyor ama kullanicinin sozu yaziya dokuluyor: eski cevabin kalan sesi
#        2,5 sn sonra GERI GELMEMELI (eskiden LIMIT dolunca kaldigi yerden devam ediyordu).
script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(25)]
script += [(0.9, Msg(heard="bir dakika onu demedim"))]
script += [(1.0 + i * 0.1, Msg(OLD)) for i in range(40)]           # 4 sn daha eski ses (onay yok)
script += [(5.1, Msg(turn_complete=True))]
script += [(5.3 + i * 0.02, Msg(NEW)) for i in range(10)]
script += [(5.6, Msg(turn_complete=True))]
old, new, sent = run(script, 0.5)
check("J gec onayda kesilen cevap geri gelmedi", old < 0.7, f"eski ses {old:.2f} sn (0.5 sn'de kesildi)")
check("J sonraki yeni cevap tam calindi", abs(new - 1.0) < 0.05, f"yeni ses {new:.2f} sn / 1.00")


# --- K: ilk kelime kaybolmaz: JARVIS konusurken mikrofon gonderilmez ama on tamponda tutulur; kesme aninda
#        kullanicinin sozunun basladigi kareden (ilk kanit - 5 kare) itibaren SIRAYLA gonderilir.
class IndexMic(FakeMic):
    def __init__(self):
        self.i = 0

    def read(self, n, _overflow):
        time.sleep(n / jarvis.IN_RATE)
        import struct
        self.i += 1
        return struct.pack("<h", 0) * (n - 2) + struct.pack("<i", self.i)


script = [(0.0 + i * 0.02, Msg(OLD)) for i in range(60)]
script += [(1.4, Msg(interrupted=True)), (1.42, Msg(turn_complete=True))]
old, new, sent = run(script, 1.0, mic=IndexMic(), lead=22)
import struct as _st  # noqa: E402
ids = [_st.unpack("<i", d[-4:])[0] for _t, d in run.session.sent_data]
burst = ids[:28]
check("K kesmede on tampon sirali ve bitisik gonderildi", len(burst) == 28 and burst == list(range(burst[0], burst[0] + 28)),
      f"ilk gonderilen kareler {burst[:3]}..{burst[-3:]}")
check("K sozun basindan itibaren (ilk kanit 22 kare once + 5 pay + simdiki)", len(ids) > 28 and ids[27] - ids[0] == 27,
      f"ilk kare {ids[0] if ids else None}, kesme karesi {ids[27] if len(ids) > 27 else None}")
old, new, sent = run(script, 1.0, mic=IndexMic(), lead=3)
ids = [_st.unpack("<i", d[-4:])[0] for _t, d in run.session.sent_data]
check("K kanit gec basladiysa bile en az 600 ms (20 kare) on tampon", len(ids) > 21 and ids[20] - ids[0] == 20,
      f"ilk kare {ids[0] if ids else None}, kesme karesi {ids[20] if len(ids) > 20 else None}")

print("SONUC:", "HEPSI GECTI" if not fails else "BASARISIZ: " + ", ".join(fails))
sys.exit(1 if fails else 0)
