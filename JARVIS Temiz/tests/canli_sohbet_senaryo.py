"""Canli sesli sohbet senaryolari GERCEK Gemini Live oturumuyla (elle calistir: python tests\\canli_sohbet_senaryo.py [model] [senaryo...]).

Mikrofon/hoparlor YOK: kullanici sesi Edge TTS ile uretilmis Turkce konusmadir (yalniz TEST girdisi; urun yolunda ayri TTS/STT yoktur).
Uretimdeki `Core.live_config` (sistem talimati, araclar, VAD ayarlari, oturum surdurme) aynen kullanilir; ucretsiz kotadan kucuk pay harcar.
Senaryolar: serbest sohbet, cumle ortasi duraksama, kendini duzeltme, onceki konusmaya donme, belirsizlikte soru, konusurken araya girme.
Sonuc: her senaryo icin zaman damgali olaylar + dokumu (insan okur); otomatik kontroller yalniz kaba ipuclaridir.
"""
import asyncio
import json
import os
import queue
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
TMP = tempfile.mkdtemp(prefix="sohbet_")
os.environ["JARVIS_LOG_FILE"] = os.path.join(TMP, "j.log")
os.environ["JARVIS_BELLEK_DB"] = os.path.join(TMP, "b.db")
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_SETTINGS_FILE"] = os.path.join(TMP, "a.json")
os.environ["JARVIS_PCLOG_FILE"] = os.path.join(TMP, "l.jsonl")
os.environ["JARVIS_PERF_FILE"] = os.path.join(TMP, "p.jsonl")

import edge_tts  # noqa: E402
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402
import jarvis  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
RATE = 16000
CH = 3200            # 100 ms @16k s16
core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))
_cache: dict = {}


def tts_pcm(text: str, voice: str = "tr-TR-AhmetNeural") -> bytes:
    key = (text, voice)
    if key in _cache:
        return _cache[key]
    mp3 = os.path.join(TMP, f"u{abs(hash(key))}.mp3")
    pcm = mp3 + ".pcm"

    async def gen():
        await edge_tts.Communicate(text, voice).save(mp3)
    asyncio.run(gen())
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", mp3, "-f", "s16le", "-ar", str(RATE), "-ac", "1", pcm], check=True)
    d = open(pcm, "rb").read()
    a = np.abs(np.frombuffer(d, dtype=np.int16))
    nz = np.nonzero(a > 500)[0]
    d = d[max(0, int(nz[0]) - 1600) * 2:(int(nz[-1]) + 800) * 2] if len(nz) else d     # bas/son sessizligi kirp
    x = np.frombuffer(d, dtype=np.int16).astype(np.float32)
    act = x[np.abs(x) > 300]
    gain = 2500.0 / max(1.0, float(np.sqrt((act ** 2).mean()))) if act.size else 1.0       # gercek mikrofon konusma seviyesi (~2500 rms)
    d = np.clip(x * gain, -30000, 30000).astype(np.int16).tobytes()
    _cache[key] = d
    return d


def silence(sec: float) -> bytes:
    return b"\x00" * (int(RATE * sec) * 2)


class Live:
    """Uretim yapilandirmasiyla tek bir canli oturum; olaylari zaman damgasiyla toplar."""

    def __init__(self, model: str):
        self.model = model
        self.events: list[tuple[float, str, str]] = []
        self.t0 = time.time()
        self.turns = 0
        self.audio_bytes = 0
        self.tools: list[tuple[str, dict]] = []
        self.interrupted = 0
        self.last_audio_t = 0.0
        self.out_text = ""
        self.in_text = ""
        self._turn_texts: list[str] = []
        self._had_int = False

    def log(self, kind: str, text: str = "") -> None:
        self.events.append((round(time.time() - self.t0, 2), kind, text))

    async def __aenter__(self):
        client = genai.Client(api_key=jarvis.load_key(), http_options={"api_version": "v1alpha"})
        cfg = core.live_config(types, True, self.model)
        self.cm = client.aio.live.connect(model=self.model, config=cfg)
        self.s = await self.cm.__aenter__()
        self.rt = asyncio.create_task(self._recv())
        self.mic_q: asyncio.Queue = asyncio.Queue()
        self.pump = asyncio.create_task(self._pump())
        await asyncio.sleep(0.5)
        return self

    async def _pump(self):
        """Gercek mikrofon gibi: her 100 ms'de bir parca gider (konusma varsa konusma, yoksa sessizlik)."""
        try:
            while True:
                try:
                    chunk = self.mic_q.get_nowait()
                except asyncio.QueueEmpty:
                    chunk = silence(0.1)
                await self.s.send_realtime_input(audio=types.Blob(data=chunk, mime_type=f"audio/pcm;rate={RATE}"))
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", "mikrofon: " + str(exc)[:100])

    async def __aexit__(self, *a):
        self.pump.cancel()
        self.rt.cancel()
        try:
            await self.cm.__aexit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass

    async def _recv(self):
        try:
            while True:
                async for m in self.s.receive():
                    sc = getattr(m, "server_content", None)
                    if getattr(m, "data", None):
                        self.audio_bytes += len(m.data)
                        self.last_audio_t = time.time()
                    if sc is not None:
                        it = getattr(sc, "input_transcription", None)
                        if it and it.text:
                            self.in_text += it.text
                            self.log("KULLANICI", it.text)
                        ot = getattr(sc, "output_transcription", None)
                        if ot and ot.text:
                            self.out_text += ot.text
                            self.log("JARVIS", ot.text)
                        if getattr(sc, "interrupted", False):
                            self.interrupted += 1
                            self._had_int = True
                            self.log("KESILDI")
                        if getattr(sc, "turn_complete", False):
                            if self._had_int:                       # kesilen cevabin sonu: yeni cevap sayilmaz
                                self._had_int = False
                                self.log("KESILEN_CEVAP_BITTI")
                                self.out_text = ""
                            else:
                                self.turns += 1
                                self._turn_texts.append(self.out_text)
                                self.out_text = ""
                                self.log("CEVAP_BITTI")
                    tc = getattr(m, "tool_call", None)
                    if tc and tc.function_calls:
                        rs = []
                        for fc in tc.function_calls:
                            args = dict(fc.args or {})
                            self.tools.append((fc.name, args))
                            self.log("ARAC", f"{fc.name} {args}")
                            rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "Tamam, yapıldı."}))
                        await self.s.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", str(exc)[:150])

    async def send_pcm(self, pcm: bytes, realtime: bool = True) -> None:
        n = 0
        for i in range(0, len(pcm), CH):
            self.mic_q.put_nowait(pcm[i:i + CH].ljust(CH, bytes(1)))
            n += 1
        while not self.mic_q.empty():                 # gonderilene kadar bekle
            await asyncio.sleep(0.05)

    async def say(self, text: str, voice: str = "tr-TR-AhmetNeural") -> None:
        self.log("SOYLE", text)
        await self.send_pcm(await asyncio.to_thread(tts_pcm, text, voice))

    async def wait_turn(self, n_turns: int, max_s: float = 40) -> bool:
        """Sessizlik (gercek mikrofon gibi) gondererek n. cevap bitene kadar bekler."""
        t = time.time()
        while time.time() - t < max_s and self.turns < n_turns:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.3)
        return self.turns >= n_turns

    def turn_text(self, i: int) -> str:
        return self._turn_texts[i] if i < len(self._turn_texts) else ""


# ------------------------------------------------------------------ senaryolar

async def s_serbest(model):
    async with Live(model) as L:
        await L.say("Bugün ne yapsak?")
        ok = await L.wait_turn(1)
        return L, {"cevap_geldi": ok, "arac_yok": not L.tools, "metin": L.turn_text(0)}


async def s_duraksama(model):
    """Cumle ortasinda 1,0 sn ve 1,6 sn duraksama: tek cevap ve cevap TUM cumleye gore olmali."""
    out = {}
    LL = []
    for pause in (1.0, 1.6):
        async with Live(model) as L:
            await L.say("Şey")
            await L.send_pcm(silence(pause))
            await L.say("yarın İstanbul'da hava nasıl olacak diye merak ediyordum.")
            ok = await L.wait_turn(1)
            LL.append(L)
            out[f"duraksama_{pause}"] = {"cevap_sayisi": L.turns, "arac": [t[0] for t in L.tools], "metin": L.turn_text(0)[:160],
                                          "ilk_cevap_kullanici_bitmeden_mi": any(k == "CEVAP_BITTI" and t < 3.0 for t, k, _ in L.events)}
    return LL[-1], out


async def s_bi_dakika(model):
    """'Şey, bi dakika' deyip uzun susma; sonra asil istek."""
    async with Live(model) as L:
        await L.say("Şey, bi dakika.")
        await L.send_pcm(silence(4.0))
        mid_turns = L.turns
        mid_text = L.turn_text(0)
        await L.say("Tamam. Bana akşam için bir film öner.")
        ok = await L.wait_turn(mid_turns + 1)
        return L, {"susma_sirasinda_cevap_sayisi": mid_turns, "susma_sirasinda_metin": mid_text[:120],
                   "asil_istek_cevabi": L.turn_text(mid_turns)[:200], "cevap_geldi": ok}


async def s_duzeltme(model):
    """Kendini duzeltme: arac cagrisi dogru degerle olmali."""
    async with Live(model) as L:
        await L.say("Yarın öğleden sonra saat üçte, yok yok, dörtte bir toplantı hatırlatıcısı kur.")
        ok = await L.wait_turn(1)
        return L, {"cevap_geldi": ok, "araclar": L.tools, "metin": L.turn_text(0)[:200]}


async def s_onceki_mesaj(model):
    """Ayni oturumda: 3 fikir -> 'az onceki ikinci fikri ac' -> 'yok onu demedim, ilkini'."""
    async with Live(model) as L:
        await L.say("Hafta sonu için bana kısaca üç fikir say.")
        await L.wait_turn(1)
        await L.say("Az önceki ikinci fikri biraz açsana.")
        await L.wait_turn(2)
        await L.say("Yok onu demedim, ilkini kastetmiştim.")
        ok = await L.wait_turn(3)
        return L, {"fikirler": L.turn_text(0)[:300], "ikinci_acilim": L.turn_text(1)[:300], "birinci_acilim": L.turn_text(2)[:300], "cevap_geldi": ok}


async def s_belirsiz(model):
    """Antecedent yokken 'onu biraz açsana' -> kisa soru beklenir."""
    async with Live(model) as L:
        await L.say("Onu biraz açsana.")
        ok = await L.wait_turn(1)
        return L, {"cevap_geldi": ok, "metin": L.turn_text(0)[:200], "soru_mu": "?" in L.turn_text(0) or "hangi" in L.turn_text(0).lower() or "neyi" in L.turn_text(0).lower(),
                   "araclar": L.tools}


async def s_belirsiz4(model):
    """'Onu biraz açsana' (gonderilen yok) 4 ayri oturumda: arac tahmini mi, kisa soru mu?"""
    out = []
    for _ in range(4):
        async with Live(model) as L:
            await L.say("Onu biraz açsana.")
            await L.wait_turn(1, 25)
            out.append({"metin": L.turn_text(0)[:90], "araclar": [t[0] for t in L.tools]})
    return None, {"denemeler": out, "soru_sayisi": sum(1 for o in out if "?" in o["metin"]), "arac_sayisi": sum(1 for o in out if o["araclar"])}


async def s_onu_ac(model):
    """Uc fikirden sonra gonderi belirsiz ('onu biraz acsana'): hangisi diye sormali ya da fikri acmali; ses ayari DEGIL."""
    async with Live(model) as L:
        await L.say("Hafta sonu için bana kısaca üç fikir say.")
        await L.wait_turn(1)
        await L.say("Onu biraz açsana.")
        ok = await L.wait_turn(2)
        return L, {"cevap_geldi": ok, "ikinci": L.turn_text(1)[:200], "araclar": L.tools}


async def s_araya_girme(model):
    """Sunucu tarafi: JARVIS uzun konusurken mikrofon sesi gonderilirse 'interrupted' gelir mi, ses kesilir mi, yeni soruya devam eder mi?"""
    async with Live(model) as L:
        await L.say("Bana uzun bir hikaye anlat, en az bir dakikalık olsun.")
        t = time.time()
        while time.time() - t < 25 and L.audio_bytes < 24000 * 2 * 3:        # ~3 sn ses geldi
            await asyncio.sleep(0.1)
        before = L.audio_bytes
        t_int = time.time()
        await L.say("Dur dur, bir saniye. Yok onu demedim, hikâye değil, bana sadece bir fıkra anlat.")
        # kullanici konusurken ve sonrasinda cevabin sesi ne kadar sürdü?
        ok = await L.wait_turn(1, 40)
        late_audio = L.last_audio_t - t_int
        return L, {"kesildi_mesaji": L.interrupted, "kesme_oncesi_ses_sn": round(before / 48000, 1), "yeni_cevap": ok,
                   "cevap_metni": L.turn_text(0)[:200]}


SCEN = {"serbest": s_serbest, "duraksama": s_duraksama, "bi_dakika": s_bi_dakika, "duzeltme": s_duzeltme,
        "onceki": s_onceki_mesaj, "belirsiz": s_belirsiz, "belirsiz4": s_belirsiz4, "onu_ac": s_onu_ac, "araya_girme": s_araya_girme}


async def main(model, names):
    for n in names:
        print(f"\n=== {n} (model {model}) ===", flush=True)
        try:
            L, res = await SCEN[n](model)
        except Exception as exc:  # noqa: BLE001
            print("HATA:", str(exc)[:200])
            continue
        print(json.dumps(res, ensure_ascii=False, indent=1))
        if L is not None:
            for t, k, x in L.events:
                if k in ("SOYLE", "KULLANICI", "JARVIS", "KESILDI", "KESILEN_CEVAP_BITTI", "CEVAP_BITTI", "ARAC", "HATA"):
                    print(f"  {t:6.1f} {k:11s} {x[:110]}")


if __name__ == "__main__":
    real = os.path.join(os.environ.get("APPDATA", ""), "JARVIS Temiz", "ayarlar.json")        # kullanicinin gercek model secimi
    try:
        cur = json.load(open(real, encoding="utf-8")).get("model") or "gemini-3.8-live"
    except Exception:  # noqa: BLE001
        cur = "gemini-3.8-live"
    model = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("gemini") else cur
    names = [a for a in sys.argv[1:] if a in SCEN] or list(SCEN)
    asyncio.run(main(model, names))
