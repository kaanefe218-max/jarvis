"""Gercek Gemini Live ile konusma gecikmesi olcumu (API anahtari ve internet gerekir; otomatik test DEGIL).

Kullanim:  python tests/canli_gecikme_testi.py [proje_klasoru]
Ayni metin istemleri icin 'gonderildi -> ilk ses/transkript' suresini olcer. Eski ve yeni surum klasorleriyle
calistirip karsilastirmak icin tasarlandi. Arac cagrilari taklit edilir (gercek bilgisayar islemi yapilmaz).
"""
import asyncio
import os
import queue
import statistics
import sys
import tempfile
import time

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_d = tempfile.mkdtemp()
os.environ["JARVIS_BELLEK_DB"] = os.path.join(_d, "t.db")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_d, "j.log"))
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_PCLOG_FILE"] = os.path.join(_d, "pc.jsonl")
sys.path.insert(0, ROOT)
import jarvis  # noqa: E402
import araclar  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

try:                                    # yeni surumde hafiza ornek verisi (profil dolu olsun)
    import bellek
    for t, k, i in (("Kaan'a kanka diye hitap et", "preference", 5), ("Fenerbahçeli", "fact", 3),
                    ("Kedisinin adı Pamuk", "fact", 3), ("Gece çalışmayı sever", "preference", 3)):
        bellek.save(t, k, i)
    bellek.project_update("JARVIS", "hafıza ve bilgisayar kontrolü yazılıyor")
except Exception:  # noqa: BLE001
    pass

PROMPTS = ["Selam, nasılsın?", "Bana kısa bir fıkra anlat.", "Python'da liste nasıl ters çevrilir, kısaca söyle.",
           "Bugün keyfin nasıl?"]


async def turn(session, text, timeout=45):
    t0 = time.perf_counter()
    await session.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=text)]),
                                      turn_complete=True)
    first, done = None, False
    async for msg in session.receive():
        if first is None and (getattr(msg, "data", None) or getattr(getattr(msg, "server_content", None),
                                                                      "output_transcription", None)):
            first = time.perf_counter() - t0
        sc = getattr(msg, "server_content", None)
        if sc is not None and getattr(sc, "turn_complete", False):
            done = True
            break
        if time.perf_counter() - t0 > timeout:
            break
    return first, time.perf_counter() - t0, done


async def main():
    core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))
    core.key = jarvis.load_key()
    client = genai.Client(api_key=core.key, http_options={"api_version": "v1alpha"})
    model = core.pick_model(client)
    for _ in range(6):
        cfg = core.live_config(types, True, model)
        try:
            t0 = time.perf_counter()
            async with client.aio.live.connect(model=model, config=cfg) as session:
                connect = time.perf_counter() - t0
                lat = []
                for q in PROMPTS:
                    first, total, done = await turn(session, q)
                    if first:
                        lat.append(first)
                    print(f"  {q[:36]:36s} ilk yanit {first and round(first, 2)} sn, toplam {round(total, 2)} sn")
                mem = jarvis.memory_prompt() if hasattr(jarvis, "memory_prompt") else jarvis.hafiza.prompt_text()
                print(f"MODEL {model} | baglanti {connect:.2f} sn | arac {len(araclar.DECLARATIONS)} | "
                      f"talimat {len(jarvis.SYSTEM_PROMPT) + len(mem)} karakter | ilk yanit medyan "
                      f"{statistics.median(lat):.2f} sn (ort {statistics.mean(lat):.2f})")
                return
        except Exception as exc:  # noqa: BLE001
            if any(s in str(exc).lower() for s in ("quota", "1011", "404", "not found")):
                nxt = core._next_live(model)
                print(f"  {model} kullanilamadi -> {nxt}")
                if not nxt:
                    raise
                model = nxt
            else:
                raise


asyncio.run(asyncio.wait_for(main(), 300))
