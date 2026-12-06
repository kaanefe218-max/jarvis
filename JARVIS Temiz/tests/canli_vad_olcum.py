"""Cumle bolunmesi olcumu (GERCEK Gemini Live; elle: python tests\\canli_vad_olcum.py [sessizlik_ms ...] [--tekrar N]).

Bilinen sorun #35/#53: kullanici dusunurken duraksayinca sunucu VAD'i cumleyi bolup yarim istege cevap veriyor.
Kullanici sesi Edge TTS (yalniz test girdisi; hoparlor/mikrofon YOK). Uretimdeki live_config kullanilir; yalniz VAD
`silence_duration_ms` (ve istenirse bitis hassasiyeti) olcum icin degistirilir.

Her senaryo: ilk parca + dusunme duraklamasi + ikinci parca. Olculen:
- erken: JARVIS ikinci parca baslamadan konusmaya/araca basladi mi (bolunme)
- gecikme: ikinci parcanin bitisinden ilk JARVIS sesine kadar sn (akicilik bedeli)
"""
import asyncio
import json
import sys
import time

import canli_sohbet_senaryo as cs  # noqa: E402  (ortam yalitimi ve Live sinifi oradan)

types = cs.types

SENARYOLAR = [
    ("hatirlatici", "Bana bir hatırlatıcı kurar mısın", "yarın sabah dokuzda doktora gideceğim diye."),
    ("fikir", "YouTube kanalım için", "kısa video fikirleri lazım, üç tane söyler misin?"),
    ("sey_hava", "Şey", "bugün İstanbul'da hava nasıl?"),
    ("yapar_misin", "Bana şu raporu bir özetler misin bir", "de en önemli üç maddeyi söyle."),
]
DURAKLAMALAR = (0.9, 1.4)

_ayar = {"ms": 800, "end": "LOW"}
_eski_enter = cs.Live.__aenter__


async def _enter(self):
    client = cs.genai.Client(api_key=cs.jarvis.load_key(), http_options={"api_version": "v1alpha"})
    cfg = cs.core.live_config(types, True, self.model)
    aad = cfg.realtime_input_config.automatic_activity_detection
    aad.silence_duration_ms = _ayar["ms"]
    aad.end_of_speech_sensitivity = getattr(types.EndSensitivity, "END_SENSITIVITY_" + _ayar["end"])
    self.cm = client.aio.live.connect(model=self.model, config=cfg)
    self.s = await self.cm.__aenter__()
    self.rt = asyncio.create_task(self._recv())
    self.mic_q = asyncio.Queue()
    self.pump = asyncio.create_task(self._pump())
    await asyncio.sleep(0.5)
    return self

cs.Live.__aenter__ = _enter

# Uretim kapisi (niyet.URETIM): uretimdeki gibi, uretim araci cagrisi kullanicinin o ana kadarki sozune gore engellenebilir.
import niyet  # noqa: E402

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
                        self.log("KESILDI")
                    if getattr(sc, "turn_complete", False):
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
                        why = niyet._uretim_gate(fc.name, self.in_text[-200:]) if (KAPI and fc.name in niyet.URETIM) else None
                        self.log("ARAC", f"{fc.name} {args}" + (" [KAPI ENGELLEDI]" if why else ""))
                        if why:
                            self.blocked = getattr(self, "blocked", 0) + 1
                        rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": why or "Tamam, yapıldı."}))
                    await self.s.send_tool_response(function_responses=rs)
    except asyncio.CancelledError:
        pass
    except Exception as exc:  # noqa: BLE001
        self.log("HATA", str(exc)[:150])

KAPI = "--kapisiz" not in sys.argv
cs.Live._recv = _recv


def ilk_jarvis(L, t_from):
    """t_from'dan sonraki ilk JARVIS belirtisi (ses dokumu ya da arac) zamani."""
    ts = [t for t, k, _ in L.events if k in ("JARVIS", "ARAC") and t >= t_from]
    return min(ts) if ts else None


async def bir(model, ad, p1, p2, dur):
    async with cs.Live(model) as L:
        await L.say(p1)
        await L.send_pcm(cs.silence(dur))
        t2 = time.time() - L.t0
        erken_ne = [f"{k}:{x[:40]}" for t, k, x in L.events if k in ("JARVIS", "ARAC") and t < t2]
        erken = bool(erken_ne)
        await L.say(p2)
        t_end = time.time() - L.t0
        await L.wait_turn(1, max_s=25)
        await asyncio.sleep(1.0)
        f = ilk_jarvis(L, t_end - 0.2)
        if not erken and f is None:
            f = ilk_jarvis(L, t2)
        arac = [n for n, _ in L.tools]
        son = [x for t, k, x in L.events if k == "JARVIS" and t >= t2]
        return {"senaryo": ad, "dur": dur, "erken": erken, "gecikme": None if f is None else round(f - t_end, 2),
                "cevap": L.turns, "arac": arac, "erken_ne": erken_ne[:3], "kapi": getattr(L, "blocked", 0), "son_soz": "".join(son)[:120], "kullanici": L.in_text[:90], "metin": L.turn_text(0)[:90]}


async def main(model, ms_list, tekrar, end):
    ozet = []
    for ms in ms_list:
        _ayar.update(ms=ms, end=end)
        sonuc = []
        for _ in range(tekrar):
            for ad, p1, p2 in SENARYOLAR:
                for dur in DURAKLAMALAR:
                    try:
                        r = await bir(model, ad, p1, p2, dur)
                    except Exception as exc:  # noqa: BLE001
                        r = {"senaryo": ad, "dur": dur, "hata": str(exc)[:120]}
                    r["ms"] = ms
                    print(json.dumps(r, ensure_ascii=False), flush=True)
                    sonuc.append(r)
                    await asyncio.sleep(1.0)
        ok = [r for r in sonuc if "hata" not in r]
        gec = sorted(r["gecikme"] for r in ok if r.get("gecikme") is not None and not r["erken"])
        ozet.append({"ms": ms, "end": end, "deneme": len(sonuc), "hata": len(sonuc) - len(ok),
                     "erken_bolunme": sum(r["erken"] for r in ok),
                     "gecikme_medyan": gec[len(gec) // 2] if gec else None, "gecikme_max": gec[-1] if gec else None})
        print("OZET", json.dumps(ozet[-1], ensure_ascii=False), flush=True)
    print("SONUC", json.dumps(ozet, ensure_ascii=False))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--kapisiz"]
    tekrar = 1
    end = "LOW"
    if "--tekrar" in args:
        i = args.index("--tekrar"); tekrar = int(args[i + 1]); del args[i:i + 2]
    if "--senaryo" in args:
        i = args.index("--senaryo"); keep = args[i + 1].split(","); del args[i:i + 2]
        SENARYOLAR[:] = [x for x in SENARYOLAR if x[0] in keep]
    if "--end" in args:
        i = args.index("--end"); end = args[i + 1].upper(); del args[i:i + 2]
    ms_list = [int(a) for a in args] or [800, 1100, 1400]
    asyncio.run(main("gemini-3.8-live", ms_list, tekrar, end))
