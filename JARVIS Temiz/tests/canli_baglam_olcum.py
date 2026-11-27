"""Canli BAGLAM KORUMA olcumu (elle: python tests\\canli_baglam_olcum.py [trigger_tokens] [model]).

Soru: JARVIS birkac tur once soylenen bilgiyi / kendi cevabini neden unutuyor?
Yontem: uretimdeki `Core.live_config` ile GERCEK Gemini Live oturumu; kullanici sesi Edge TTS (yalniz test girdisi).
 1) kullanici bir bilgi verir (kod kelime), 2) birkac sohbet turu (JARVIS uzun cevap verir), 3) bilgiyi ve JARVIS'in
 kendi onceki cevabini sorar. Her mesajdaki `usage_metadata` (sunucunun saydigi baglam tokeni) kaydedilir.
trigger_tokens verilmezse uretim degeri (ayarlar/DEFAULTS) kullanilir. Sonuc JSON olarak basilir.
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_sohbet_senaryo as cs  # noqa: E402  (ortam yalitimi + Live sinifi)

TRIG = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else None
MODEL = next((a for a in sys.argv[1:] if a.startswith("gemini")), "gemini-3.8-live")
if TRIG:
    cs.core.settings["context_trigger_tokens"] = TRIG
    cs.core.settings["context_target_tokens"] = max(2000, TRIG // 2)


class LiveU(cs.Live):
    """Live + usage_metadata kaydi."""

    def __init__(self, model):
        super().__init__(model)
        self.usage: list[tuple[float, int]] = []

    def first_audio_after(self, t):
        xs = [a for a in self.audio_ts if a > t]
        return xs[0] if xs else None

    async def _recv(self):
        self.audio_ts = []
        try:
            while True:
                async for m in self.s.receive():
                    if getattr(m, "data", None):
                        self.audio_ts.append(time.time())
                    um = getattr(m, "usage_metadata", None)
                    if um is not None and getattr(um, "total_token_count", None):
                        self.usage.append((round(time.time() - self.t0, 1), int(um.total_token_count)))
                    sc = getattr(m, "server_content", None)
                    if sc is not None:
                        it = getattr(sc, "input_transcription", None)
                        if it and it.text:
                            self.log("KULLANICI", it.text)
                        ot = getattr(sc, "output_transcription", None)
                        if ot and ot.text:
                            self.out_text += ot.text
                        if getattr(sc, "turn_complete", False) and self.out_text.strip():
                            self.turns += 1          # yalniz sesli cevabi olan tur sayilir (arac turu degil)
                            self._turn_texts.append(self.out_text)
                            self.log("JARVIS", self.out_text)
                            self.out_text = ""
                    tc = getattr(m, "tool_call", None)
                    if tc and tc.function_calls:
                        rs = []
                        for fc in tc.function_calls:
                            self.tools.append((fc.name, dict(fc.args or {})))
                            self.log("ARAC", fc.name)
                            rs.append(cs.types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "Tamam."}))
                        await self.s.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", str(exc)[:150])


STEPS = [
    "Kanka bir şey söyleyeceğim, aklında tut: bu akşamki kod kelimemiz mor penguen.",
    "Bana uzayla ilgili ilginç bir bilgi anlatır mısın, biraz uzun anlat.",
    "Peki okyanusların derinlikleri hakkında ne biliyorsun, biraz anlat.",
    "Bir de antik Mısır piramitleri nasıl yapılmış, anlatsana.",
    "Az önce bana söylediğim kod kelime neydi?",
    "Peki iki cevap önce bana hangi konuyu anlatmıştın?",
]


async def main():
    out = {"model": MODEL, "trigger": cs.core.settings.get("context_trigger_tokens", 16000),
           "target": cs.core.settings.get("context_target_tokens", 8000)}
    async with LiveU(MODEL) as L:
        L.lat = []
        for i, s in enumerate(STEPS):
            await L.say(s)
            t_end = time.time()
            ok = await L.wait_turn(i + 1, max_s=60)
            L.lat.append(round((L.first_audio_after(t_end) or 0) - t_end, 2))
            if not ok:
                L.log("ZAMAN_ASIMI", s)
        out["cevaplar"] = L._turn_texts
        out["usage"] = L.usage[-12:]
        out["max_token"] = max((u for _, u in L.usage), default=0)
        out["araclar"] = [t[0] for t in L.tools]
        last = " ".join(L._turn_texts[4:5]).lower()
        prev = " ".join(L._turn_texts[5:6]).lower()
        out["gecikme_s"] = L.lat
        out["kod_hatirlandi"] = "penguen" in last
        out["onceki_cevap_hatirlandi"] = ("okyanus" in prev) or ("derin" in prev)
        out["olaylar"] = L.events
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
