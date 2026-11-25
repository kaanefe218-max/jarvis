"""YouTube kanal komutlari GERCEK Gemini Live ile (elle: python tests\\canli_youtube_senaryo.py). Uretim yapilandirmasi + GERCEK araclar.run.
Ses girdisi sentetik Turkce; mikrofon/hoparlor yok. Google kanali bagli degilse araclar bunu soyler. Son senaryoda kanal TAKLIT edilir
(ag yok): onay sorusu, modelin kendi kendine onaylayamamasi ve 'evet' sonrasi yukleme cagrisi sinanir."""
import asyncio
import glob
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_sohbet_senaryo as cs  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
import araclar  # noqa: E402
import bellek  # noqa: E402
import onay  # noqa: E402
import yt_kanal as yk  # noqa: E402
from google.genai import types  # noqa: E402
from studio.pipeline import STUDIO  # noqa: E402

TEXT = "--metin" in sys.argv
import yt_yonet  # noqa: E402
NAMES = {d["name"] for d in yk.DECLARATIONS + yt_yonet.DECLARATIONS} | {"studio_yt", "studio_yt_open", "confirm_action"}


class Live(cs.Live):
    async def _recv(self):
        try:
            while True:
                async for m in self.s.receive():
                    sc = getattr(m, "server_content", None)
                    if sc is not None:
                        if sc.input_transcription and sc.input_transcription.text:
                            bellek.note("user", sc.input_transcription.text)             # jarvis.py ile ayni yol (onay duyma)
                            self.log("KULLANICI", sc.input_transcription.text)
                        if sc.output_transcription and sc.output_transcription.text:
                            self.out_text += sc.output_transcription.text
                        if sc.turn_complete:
                            if not self.out_text:
                                continue                              # arac cagrisi turu: konusma henuz gelmedi
                            self.turns += 1
                            self.log("JARVIS", self.out_text)
                            self.out_text = ""
                    if m.tool_call and m.tool_call.function_calls:
                        rs = []
                        for fc in m.tool_call.function_calls:
                            a = dict(fc.args or {})
                            res = await asyncio.to_thread(araclar.run, fc.name, a) if fc.name in NAMES else "Bu test ortaminda kapali."
                            self.tools.append((fc.name, a))
                            self.log("ARAC", f"{fc.name} {a} -> {res[:260]}")
                            rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": res}))
                        await self.s.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", str(exc)[:150])


async def run(model, says, wait=35):
    async with Live(model) as L:
        for s in says:
            n = L.turns
            if TEXT:                                              # --metin: ses algilamasini atla, arac secimi + akis
                L.log("YAZ", s)
                bellek.note("user", s)
                await L.s.send_realtime_input(text=s)
            else:
                await L.say(s)
            await L.wait_turn(n + 1, wait)
            await asyncio.sleep(2)
        for t, k, x in L.events:
            print(f"  {t:5.1f} {k:9s} {x[:330]}")
        return L


async def main():
    model = "gemini-3.8-live"
    opened = []
    root = os.path.expanduser("~/OneDrive/Desktop/shorts")
    pk = sorted(glob.glob(root + "/*rusty pliers*/bes_shorts.json"))[-1]
    grp = json.loads(Path(pk).read_text(encoding="utf-8"))
    with mock.patch("os.startfile", lambda p: opened.append(p)):
        for s in (["Son videonun yorumlarını özetle."], ["Bu ay en iyi giden Shorts hangisi, neden?"], ["Bu hafta ne çekelim?"],
                  ["Far parlatma için beş Shorts hazırla."]):
            print("==", s[0])
            await run(model, s, 60)
        for _ in range(60):
            if not STUDIO.busy:
                break
            await asyncio.sleep(3)
        print("   STUDIO:", STUDIO.message[:500])
        STUDIO.bes_result = grp
        print("== Üçüncüyü aç / özel yükle (gerçek durum: bağlı değil)")
        await run(model, ["Üçüncüyü aç.", "Üçüncüyü özel yükle."])
        print("   acilan:", opened, "| beklenen:", grp["shorts"][2]["file"])
        print("== Üçüncüyü özel yükle (kanal TAKLIT, ag yok)")
        ups = []
        ok = {**grp, "shorts": [{**x, "rights_note": ""} for x in grp["shorts"]]}
        with mock.patch.object(STUDIO, "bes_result", ok), mock.patch.object(yk, "_store", lambda p=Path(tempfile.mkdtemp()) / "y.dpapi": p), \
                mock.patch.object(yk, "level", lambda: "yukleme"), mock.patch.object(yk, "channel", lambda refresh=False: {"id": "UC1", "title": "Deneme Kanalı"}), \
                mock.patch.object(yk, "_rights_block", lambda s: ""), mock.patch.object(yk, "_http", side_effect=AssertionError("ag")), \
                mock.patch.object(yk, "upload_private", lambda p, *a, **k: ups.append(p) or {"id": "TEST1234567", "url": "https://youtu.be/TEST1234567"}), \
                mock.patch.object(yk, "verify_video", lambda v: {"privacy": "private"}):
            await run(model, ["Üçüncüyü özel yükle."])
            print("   onaydan once yukleme:", ups, "| bekleyen:", (onay._pending or {}).get("tool"))
            ups.clear()
            onay._pending = None
            await run(model, ["Üçüncüyü özel yükle.", "Evet, onaylıyorum."])
            print("   onaydan sonra yukleme:", ups)


if __name__ == "__main__":
    asyncio.run(main())
