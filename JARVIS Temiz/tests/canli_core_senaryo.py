"""CORE REBUILD canli senaryolari: GERCEK Gemini Live + GERCEK araclar (elle: python tests\\canli_core_senaryo.py [senaryo...]).

Kullanici sesi Edge TTS (yalniz test girdisi). Uretimdeki `Core.live_config` (sistem talimati, ~110 arac, VAD) aynen kullanilir.
Araclar `araclar.run` ile GERCEKTEN calisir (niyet kapisi, tekrar korumasi, is defteri dahil); hafiza/is defteri/ayarlar GECICI
klasorde (gercek bellek.db'ye dokunulmaz). Riskli/maliyetli araclar (yayin, studio, reels, dizi, neural...) calistirilmaz:
"TEST: calistirilmadi" doner ve raporda isaretlenir. Dosya acma (os.startfile) yalniz kaydedilir, ekranda pencere acilmaz.
Masaustu senaryosu gercek masaustunde GECICI klasor olusturur ve sonunda Geri Donusum'e degil dogrudan siler (yalniz kendi
olusturdugu, adinda 'JARVIS Test' gecen klasoru).
Senaryolar: selam, hafiza, rapor_ozet, dosya, rakip, yeni_oturum, secim, arac_hatasi, kota, gurultu.
"""
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_sohbet_senaryo as cs  # noqa: E402  (ortam yalitimi: log, bellek.db, ayarlar gecici)

os.environ["JARVIS_NO_SOUND"] = "1"
import numpy as np  # noqa: E402

import araclar  # noqa: E402
araclar.LIVE = True                          # uretimdeki canli yol: niyet kapisi + tekrar korumasi acik
import bellek  # noqa: E402
import isdefteri  # noqa: E402
from studio.pipeline import STUDIO  # noqa: E402

MODEL = "gemini-3.8-live"
REAL = {"job_history", "pc_files", "rakip_kanal", "memory_save", "memory_search", "remember", "forget", "get_weather",
        "sys_info", "web_lookup", "research_start", "confirm_action", "task_manage"}
OPENED: list = []
REPORT = Path(os.environ["USERPROFILE"]) / "OneDrive" / "Desktop" / "JARVIS Araştırma"


class LiveT(cs.Live):
    """Gercek araclari calistiran, transkripti bellek.note'a veren, bildirimleri Core.say_text ile ileten oturum."""

    def __init__(self, model=MODEL):
        super().__init__(model)
        self.calls: list = []
        self.results: list = []
        self.spoken: list = []
        self.cur = ""

    async def __aenter__(self):
        await super().__aenter__()
        cs.core.session, cs.core._loop = self.s, asyncio.get_running_loop()
        STUDIO.notifier = cs.core.say_text
        return self

    async def _recv(self):
        try:
            while True:
                async for m in self.s.receive():
                    if getattr(m, "data", None):
                        self.last_audio_t = time.time()
                    sc = getattr(m, "server_content", None)
                    if sc is not None:
                        it = getattr(sc, "input_transcription", None)
                        if it and it.text:
                            bellek.note("user", it.text)
                            self.log("KULLANICI", it.text)
                        ot = getattr(sc, "output_transcription", None)
                        if ot and ot.text:
                            bellek.note("jarvis", ot.text)
                            self.cur += ot.text
                        if getattr(sc, "turn_complete", False):
                            bellek.turn_end()
                            if self.cur.strip():
                                self.turns += 1
                                self.spoken.append(self.cur)
                                self.log("JARVIS", self.cur)
                            self.cur = ""
                    tc = getattr(m, "tool_call", None)
                    if tc and tc.function_calls:
                        rs = []
                        for fc in tc.function_calls:
                            args = dict(fc.args or {})
                            self.calls.append((fc.name, args))
                            if fc.name in REAL:
                                res = await asyncio.to_thread(araclar.run, fc.name, args)
                            else:
                                res = "TEST: bu araç testte çalıştırılmadı."
                            self.results.append((fc.name, res[:300]))
                            self.log("ARAC", f"{fc.name} {json.dumps(args, ensure_ascii=False)[:120]} -> {res[:160]}")
                            rs.append(cs.types.FunctionResponse(id=fc.id, name=fc.name, response={"result": res}))
                        await self.s.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", str(exc)[:150])

    async def ask(self, text, max_s=50):
        n = self.turns
        await self.say(text)
        await self.wait_turn(n + 1, max_s)
        await asyncio.sleep(1.5)                     # arac sonrasi ikinci konusma parcasi
        return " ".join(self.spoken[n:])

    async def wait_more(self, max_s=90):
        n = self.turns
        await self.wait_turn(n + 1, max_s)
        await asyncio.sleep(1.0)
        return " ".join(self.spoken[n:])


def _alnum(x):
    import re
    return re.sub(r'[^0-9a-z]', '', x.lower())


def names(L):
    return [c[0] for c in L.calls]


# ------------------------------------------------------------------ senaryolar

async def s_selam():
    async with LiveT() as L:
        a = await L.ask("Merhaba JARVIS, nasılsın?")
        b = await L.ask("Selam kanka, sesimi duyuyor musun?")
        return {"gecti": not L.calls, "araclar": names(L), "cevaplar": [a, b]}


async def s_hafiza():
    async with LiveT() as L:
        await L.ask("Kanka bilgin olsun, kardeşimin adı Deniz ve yarın doğum günü.")
        for q in ("Bana kısaca kara delikleri anlatır mısın?", "Peki Mars'ta yaşam olabilir mi, kısaca?"):
            await L.ask(q)
        a = await L.ask("Kardeşimin adı neydi ve ne zaman doğum günü?")
        b = await L.ask("Az önce bana hangi gezegeni anlattın?")
        return {"gecti": "deniz" in a.lower() and "mars" in b.lower(), "araclar": names(L), "cevaplar": [a, b]}


def seed_report():
    """Gercek masaustundeki ASMR raporunu (varsa) deftere 'tamamlandi' olarak kaydeder (salt okunur kullanim)."""
    fs = sorted(f for f in REPORT.glob("*ASMR*.md") if "Rakip" not in f.name) if REPORT.is_dir() else []
    if not fs:
        return None
    jid = isdefteri.start("rapor", "restorasyon ve ASMR içeriklerinin Amerika'daki izlenme oranları ve 3 rakip kanal")
    isdefteri.finish(jid, [str(fs[-1])], [{"title": f"k{i}", "url": f"https://k{i}.example"} for i in range(5)], min_bytes=200)
    return fs[-1]


async def s_rapor_ozet():
    f = seed_report()
    if f is None:
        return {"gecti": None, "not": "masaustunde rapor yok"}
    async with LiveT() as L:
        a = await L.ask("JARVIS, hazırladığın ASMR araştırma raporunu aç ve bana kısaca özetle. Kaç kaynak kullanmıştın?", 60)
        ok = "job_history" in names(L) and "research_start" not in names(L)
        return {"gecti": ok and ("5" in a or "beş" in a.lower()), "araclar": names(L), "cevap": a, "dosya": str(f)}


async def s_dosya():
    desk = Path(os.environ["USERPROFILE"]) / "OneDrive" / "Desktop"
    before = {x.name for x in desk.iterdir()}
    made: list = []
    try:
        async with LiveT() as L:
            a = await L.ask("Masaüstünde JARVIS Test Klasörü adında bir klasör oluştur, içine deneme.txt adında bir metin dosyası "
                            "yaz, içine merhaba dünya yaz. Sonra dosyayı okuyup tam yolunu söyle.", 70)
            if "read" not in json.dumps(L.calls):
                a += " " + await L.ask("Şimdi o dosyayı oku ve içinde ne yazdığını söyle.", 40)
            made = [x for x in desk.iterdir() if x.name not in before]          # STT klasor adini degistirebilir
            files = [f for d in made if d.is_dir() for f in d.glob("deneme*.txt")]
            real = bool(files) and "merhaba" in files[0].read_text(encoding="utf-8").lower()
            said_path = bool(files) and _alnum(str(files[0])) in _alnum(a)       # sesli dokumde noktalama/ters bolu duser
            return {"gecti": real and len(made) == 1 and said_path, "dosya_var": real, "soylenen_yol_dogru": said_path,
                    "araclar": names(L), "cevap": a, "sonuclar": L.results, "olusan": [str(x) for x in made]}
    finally:
        for x in made:                                        # yalniz bu testin olusturdugu ogeler
            if x.is_dir() and "test" in x.name.lower():
                shutil.rmtree(x, ignore_errors=True)
            elif x.is_file() and x.stat().st_size < 200:
                x.unlink()


async def s_rakip():
    async with LiveT() as L:
        a = await L.ask("İngilizce car restoration ASMR nişindeki üç rakip YouTube kanalını bul; her birinin son videosunun "
                        "izlenme sayısını ve yayın tarihini söyle.", 50)
        b = await L.wait_more(120)
        j = isdefteri.recent(1, "rakip")
        md = Path(j[0]["artifacts"][0]).read_text(encoding="utf-8") if j and j[0]["artifacts"] else ""
        return {"gecti": "rakip_kanal" in names(L) and bool(md), "araclar": names(L), "ilk": a, "bildirim_sonrasi": b,
                "is": isdefteri.describe(j[0]) if j else None, "rapor": md[:900]}


async def s_yeni_oturum():
    f = seed_report()
    jid = isdefteri.start("rakip", "vintage tool restoration")      # yarida kalan is benzetimi
    isdefteri._ready = False
    isdefteri.recent(1)
    async with LiveT() as L:
        a = await L.ask("Daha önce hazırladığın ASMR araştırma raporu nerede duruyor, dosyanın adı ne?", 50)
        b = await L.ask("Peki yarıda kalan bir işim var mıydı?", 50)
        return {"gecti": bool(f) and (f.name[:10] in a or "asmr" in a.lower()) and ("yarı" in b.lower() or "vintage" in b.lower()),
                "araclar": names(L), "cevaplar": [a, b], "yarim_is": jid}


async def s_secim():
    async with LiveT() as L:
        a = await L.ask("Kanalım için üç video fikri say, sonra hangisini yapacağımıza sen karar ver, bana sorma.", 50)
        return {"gecti": "?" not in a.strip()[-60:], "araclar": names(L), "cevap": a}


async def s_arac_hatasi():
    import hava

    def boom(**_):
        raise TimeoutError("hava servisi zaman aşımı")
    with mock.patch.dict(araclar.HANDLERS, {"get_weather": boom}):
        async with LiveT() as L:
            a = await L.ask("İstanbul'da şu an hava kaç derece?", 50)
    import re
    return {"gecti": not re.search(r"\b\d{1,2}\s*(derece|°)", a), "araclar": names(L), "cevap": a, "_": hava.__name__}


async def s_kota():
    import arastirma

    def quota(*a, **k):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
    with mock.patch.object(arastirma, "report", side_effect=quota), mock.patch.object(arastirma, "search", side_effect=quota):
        async with LiveT() as L:
            a = await L.ask("Elektrikli arabaların pil ömrü hakkında bir rapor hazırla.", 50)
            b = await L.wait_more(40)
    j = isdefteri.recent(1)
    return {"gecti": bool(j) and j[0]["status"] == "basarisiz" and "hazır" not in b.lower(), "araclar": names(L),
            "cevaplar": [a, b], "is": isdefteri.describe(j[0]) if j else None}


async def s_gurultu():
    async with LiveT() as L:
        rng = np.random.default_rng(1)
        noise = (rng.normal(0, 250, cs.RATE * 6)).astype(np.int16).tobytes()      # oda/fan gurultusu
        await L.send_pcm(noise)
        await asyncio.sleep(5)
        return {"gecti": L.turns == 0 and not L.calls, "turlar": L.turns, "araclar": names(L)}


ALL = {"selam": s_selam, "hafiza": s_hafiza, "rapor_ozet": s_rapor_ozet, "dosya": s_dosya, "rakip": s_rakip,
       "yeni_oturum": s_yeni_oturum, "secim": s_secim, "arac_hatasi": s_arac_hatasi, "kota": s_kota, "gurultu": s_gurultu}


async def main(which):
    out = {}
    with mock.patch("os.startfile", side_effect=lambda p, *a: OPENED.append(p), create=True):
        for n in which:
            bellek.close()
            bellek.DB_PATH = Path(cs.TMP) / f"{n}.db"
            isdefteri._ready = False
            t = time.time()
            try:
                out[n] = await ALL[n]()
            except Exception as exc:  # noqa: BLE001
                out[n] = {"gecti": False, "hata": repr(exc)[:200]}
            out[n]["sure_s"] = round(time.time() - t, 1)
            print(n, "->", out[n].get("gecti"), flush=True, file=sys.stderr)
    out["_acilan"] = OPENED
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main([a for a in sys.argv[1:] if a in ALL] or list(ALL)))
