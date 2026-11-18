"""Canli model/ayar olcumu GERCEK ses ile (elle calistir: python tests\\canli_sesli_olcum.py; ~3 dk, kotadan kucuk pay harcar).
Canli model/ayar karsilastirmasi: gercek zamanli (TTS ile uretilmis Turkce konusma) ses gonderir; konusma bitisinden
ilk sese kadar gecikmeyi ve cevabin dogrulugunu olcer. Uretim ayarlariyla (58 arac, sistem talimati) calisir."""
import asyncio, json, os, queue, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); os.chdir(ROOT)
TMP = tempfile.mkdtemp(prefix="bench_")
os.environ["JARVIS_LOG_FILE"] = os.path.join(TMP, "j.log")
os.environ["JARVIS_BELLEK_DB"] = os.path.join(TMP, "b.db")
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_SETTINGS_FILE"] = os.path.join(TMP, "a.json")
os.environ["JARVIS_PCLOG_FILE"] = os.path.join(TMP, "l.jsonl")
os.environ["JARVIS_PERF_FILE"] = os.path.join(TMP, "p.jsonl")

import edge_tts, imageio_ffmpeg
import jarvis
from google import genai
from google.genai import types

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
key = jarvis.load_key()
client = genai.Client(api_key=key, http_options={"api_version": "v1alpha"})
core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))

UTTS = [
    ("kisa", "Türkiye'nin başkenti neresi?", lambda t: "ankara" in t),
    ("manav", "Bir manav elmanın kilosunu kırk liradan satıyor. Üç buçuk kilo elma alıp yüz elli lira verirsem para üstü ne kadar olur?",
     lambda t: "10" in t or "on lira" in t or "on tl" in t),
    ("tren", "Bir tren saatte altmış kilometre hızla gidiyor. Yüz yirmi kilometrelik yolu kaç dakikada alır?",
     lambda t: "120" in t or "yüz yirmi dakika" in t or "iki saat" in t),
]


def tts_pcm(text: str) -> bytes:
    mp3 = os.path.join(TMP, f"u{abs(hash(text))}.mp3")
    pcm = mp3 + ".pcm"
    if not os.path.exists(pcm):
        async def gen():
            await edge_tts.Communicate(text, "tr-TR-AhmetNeural").save(mp3)
        asyncio.run(gen())
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", mp3, "-f", "s16le", "-ar", "16000", "-ac", "1", pcm], check=True)
    return open(pcm, "rb").read()


def cfg_for(model, silence, think, end_sens="LOW"):
    cfg = core.live_config(types, True, model)
    upd = {}
    rc = types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(
        start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
        end_of_speech_sensitivity=getattr(types.EndSensitivity, f"END_SENSITIVITY_{end_sens}"),
        prefix_padding_ms=300, silence_duration_ms=silence))
    upd["realtime_input_config"] = rc
    if think and think != "default":
        if think.startswith("L:"):
            upd["thinking_config"] = types.ThinkingConfig(thinking_level=think[2:])
    return cfg.model_copy(update=upd)


async def trial(model, silence, think, utt, end_sens="LOW", variant=None):
    name, text, check = utt
    pcm = await asyncio.to_thread(tts_pcm, text)
    cfg = cfg_for(model, silence, think, end_sens)
    if variant:
        cfg = cfg.model_copy(update={k: x for k, x in variant.items() if not k.startswith('_')})
    CH = 3200  # 100 ms @16k s16
    res = {"model": model, "silence": silence, "think": think, "end": end_sens, "utt": name, "var": (variant or {}).get("_name", "base")}
    try:
        async with client.aio.live.connect(model=model, config=cfg) as s:
            state = {"t_end": None, "t_first": None, "t_done": None, "text": "", "tools": []}

            async def recv():
                async for m in s.receive():
                    sc = getattr(m, "server_content", None)
                    if getattr(m, "data", None) and state["t_first"] is None and state["t_end"] is not None:
                        state["t_first"] = time.time()
                    if sc is not None:
                        ot = getattr(sc, "output_transcription", None)
                        if ot and ot.text:
                            state["text"] += ot.text
                        if getattr(sc, "turn_complete", False):
                            state["t_done"] = time.time()
                            return
                    tc = getattr(m, "tool_call", None)
                    if tc and tc.function_calls:
                        rs = []
                        for fc in tc.function_calls:
                            state["tools"].append(fc.name)
                            rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "Tamam."}))
                        await s.send_tool_response(function_responses=rs)

            import numpy as np
            a = np.abs(np.frombuffer(pcm, dtype=np.int16))
            last = int(np.nonzero(a > 600)[0][-1])             # son gercek konusma ornegi
            rt = asyncio.create_task(recv())
            await asyncio.sleep(0.4)
            manual = bool(variant and variant.get("_manual"))
            if manual:
                await s.send_realtime_input(activity_start=types.ActivityStart())
            t_send0 = time.time()
            state["t_end"] = t_send0                            # (t_first yakalamasi icin: gonderim basladi)
            cut = len(pcm) if not manual else min(len(pcm), ((last // (CH // 2)) + 1) * (CH // 2) * 2)
            for i in range(0, cut, CH):
                await s.send_realtime_input(audio=types.Blob(data=pcm[i:i + CH], mime_type="audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)
            t_true_end = t_send0 + last / 32000.0                 # konusmanin gercek bitis ani
            if manual:
                await s.send_realtime_input(activity_end=types.ActivityEnd())
            # sessizlik gonder (gercek mikrofon gibi) en fazla 25 sn
            for _ in range(250):
                if rt.done():
                    break
                await s.send_realtime_input(audio=types.Blob(data=b"\x00" * CH, mime_type="audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)
            try:
                await asyncio.wait_for(rt, 5)
            except Exception:
                pass
            lat = state["t_first"] - t_true_end if state["t_first"] else None
            tot = state["t_done"] - t_true_end if state["t_done"] else None
            res.update(lat=lat, total=tot, text=state["text"].strip(), ok=bool(check(state["text"].lower())), tools=state["tools"])
    except Exception as e:
        res.update(error=str(e)[:120])
    return res


MAN = types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(disabled=True))
VARIANTS = [
    {"_name": "otomatik_800"},
    {"_name": "manuel_vad", "_manual": True, "realtime_input_config": MAN},
]
UTTS = [u for u in UTTS if u[0] in ("kisa", "tren")] + [("fikra", "Bana kısa bir fıkra anlat.", lambda t: len(t) > 40)]

if __name__ == "__main__":
    for var in VARIANTS:
        for rep_ in range(2):
            for utt in UTTS:
                r = asyncio.run(trial("gemini-3.8-live", 800, "default", utt, "LOW", dict(var)))
                print(json.dumps({k: (round(x, 2) if isinstance(x, float) else x) for k, x in r.items() if k != "text"}, ensure_ascii=False) + " | " + r.get("text", "")[:50].encode("ascii", "replace").decode(), flush=True)
    print("SONUC")
