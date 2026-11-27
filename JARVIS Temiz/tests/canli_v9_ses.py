"""ELLE ÇALIŞTIRILIR — V9 sesli senaryo GERÇEK Gemini Live ile (mikrofon/hoparlör yok; kullanıcı sesi Edge TTS kaydı).

    python tests/canli_v9_ses.py [model] [--rapor cikti.md]

Ölçülen: (1) sesli komutla ajan ekibine kaynaklı araştırma verilmesi (model `neural_gorev` aracını çağırır, araç GERÇEKTEN
çalışır, ajanlar gerçek web + API ağı + Gemini ile çalışır); (7) ajanlar çalışırken sesli sohbetin sürmesi: konuşma bitişinden
ilk cevap sesine gecikme, ajanlar çalışmıyorken ve çalışırken. Üretimdeki `Core.live_config` aynen kullanılır.
Kullanıcı verisine yazılmaz (Neural/kayıt/ayar dosyaları geçici klasörde). Live kotasından küçük pay + en çok ~3 metin çağrısı.
"""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_v9_ses_"))
os.environ["JARVIS_NEURAL_DIR"] = str(TMP / "neural")
os.environ["JARVIS_STUDYO_HAFIZA"] = str(TMP / "studyo_hafiza.json")
os.environ["JARVIS_API_AG_FILE"] = str(TMP / "api_ag.json")
os.environ["JARVIS_NEURAL_NO_BROWSER"] = "1"
os.environ.pop("JARVIS_API_AG_OFFLINE", None)
os.environ.pop("JARVIS_NO_VIRAL_WEB", None)
os.environ["JARVIS_REELS_TTS"] = "edge"           # Gemini TTS günlük kotası harcanmaz

import canli_sohbet_senaryo as cs  # noqa: E402  (aynı test altyapısı: TTS girdisi, gerçek zamanlı mikrofon akışı)

Path(os.environ["JARVIS_SETTINGS_FILE"]).write_text(json.dumps({"neural": {"gunluk_llm": 20, "gorev_llm": 6},
                                                                 "text_model": "gemini-3.5-flash-lite"}), encoding="utf-8")
import anahtarlar  # noqa: E402

KEY = anahtarlar.get("gemini")
os.environ["GEMINI_API_KEY"] = KEY or ""
from studio import llm as _sllm  # noqa: E402

_sllm._KEY = KEY or ""
import reels as _reels  # noqa: E402

_reels._KEY = KEY or ""
import neural  # noqa: E402
from neural import motor, ses as nses  # noqa: E402

(TMP / "neural").mkdir(parents=True, exist_ok=True)
ENGINE = motor.Engine(TMP / "neural" / "neural.db", repo_root=ROOT)
neural._engine = ENGINE
REAL_TOOLS = {"neural_gorev", "neural_durum"}
OUT: list[str] = []


def say(line: str = "") -> None:
    print(line, flush=True)
    OUT.append(line)


class LiveV9(cs.Live):
    """Araç çağrıları GERÇEK çalışır (yalnız ajan araçları); her cevabın ilk ses anı kaydedilir."""

    def __init__(self, model):
        super().__init__(model)
        self.mark = 0.0
        self.first_audio: list[float] = []
        self.turn_audio = 0

    async def _recv(self):
        from google.genai import types
        try:
            while True:
                async for m in self.s.receive():
                    sc = getattr(m, "server_content", None)
                    if getattr(m, "data", None):
                        self.audio_bytes += len(m.data)
                        self.turn_audio += len(m.data)
                        now = time.time()
                        if self.mark and now > self.mark:
                            self.first_audio.append(now - self.mark)
                            self.mark = 0.0
                        self.last_audio_t = now
                    if sc is not None:
                        it = getattr(sc, "input_transcription", None)
                        if it and it.text:
                            self.log("KULLANICI", it.text)
                        ot = getattr(sc, "output_transcription", None)
                        if ot and ot.text:
                            self.out_text += ot.text
                        if getattr(sc, "turn_complete", False):
                            if not self.turn_audio and not self.out_text.strip():
                                self.log("ARAC_TURU", "(sessiz tur: yalnız araç çağrısı)")
                            else:
                                self.turns += 1
                                self._turn_texts.append(self.out_text)
                                self.log("JARVIS", self.out_text[:200])
                            self.out_text = ""
                            self.turn_audio = 0
                    tc = getattr(m, "tool_call", None)
                    if tc and tc.function_calls:
                        rs = []
                        for fc in tc.function_calls:
                            args = dict(fc.args or {})
                            self.tools.append((fc.name, args))
                            self.log("ARAC", f"{fc.name} {args}")
                            if fc.name in REAL_TOOLS:
                                res = await asyncio.to_thread(nses.HANDLERS[fc.name], **args)
                            else:
                                res = "Test ortamı: bu araç çalıştırılmadı."
                            self.log("ARAC_SONUC", str(res)[:200])
                            rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": str(res)}))
                        await self.s.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.log("HATA", str(exc)[:150])

    async def ask(self, text: str, max_s: float = 60) -> float | None:
        n, k = self.turns, len(self.first_audio)
        await self.say(text)
        self.mark = time.time()
        ok = await self.wait_turn(n + 1, max_s)
        await asyncio.sleep(1.5)                     # cevabın sesi bitsin (üst üste konuşma olmasın)
        return self.first_audio[k] if ok and len(self.first_audio) > k else None


def running_agents() -> list[str]:
    return [a for a, st in ENGINE.agents.items() if st.status in ("active", "retrying", "waiting")]


def cpu() -> float:
    import psutil
    return psutil.cpu_percent(interval=0.5)


async def heavy_phase(L) -> None:
    """Ajanlar GERÇEK ağır iş yaparken (Shorts: Gemini senaryo + Edge TTS + foto + FFmpeg kodlama) sesli sohbet gecikmesi."""
    qs = ["Bir sayı tut bakalım, bire ile ona arası.", "Peki en sevdiğin renk ne?"]
    base = []
    for q in qs:
        base.append(await L.ask(q))
    say(f"Yüksüz gecikmeler: {[b and round(b, 2) for b in base]} · CPU %{cpu()}")
    r = ENGINE.submit("ışık hızı neden aşılamaz konusunda kısa video hazırla", origin="ses")
    say(f"Shorts görevi: {r.get('baslik')} · {r.get('v9_ad')}")
    t = ENGINE.tasks[r["task_id"]]
    t0 = time.time()
    while time.time() - t0 < 400 and not any(s.state == "calisiyor" and s.action in ("seslendirme", "gorsel_bul", "video_kurgu")
                                             for s in t.steps) and t.state in ("kuyrukta", "calisiyor"):
        await asyncio.sleep(0.5)
    loaded = []
    for q in qs:
        busy = [s.action for s in t.steps if s.state == "calisiyor"]
        c = cpu()
        lat = await L.ask(q)
        loaded.append((lat, busy, c))
    say("Ajanlar çalışırken gecikmeler: " + "; ".join(f"{a and round(a, 2)} sn (çalışan: {b}, CPU %{c})" for a, b, c in loaded))
    while t.state in ("kuyrukta", "calisiyor") and time.time() - t0 < 900:
        if any(s.state == "calisiyor" and s.action == "video_kurgu" for s in t.steps):
            c = cpu()
            lat = await L.ask("Hâlâ orada mısın?")
            say(f"Video kodlanırken gecikme: {lat and round(lat, 2)} sn · CPU %{c}")
            break
        await asyncio.sleep(0.5)
    while t.state in ("kuyrukta", "calisiyor") and time.time() - t0 < 900:
        await asyncio.sleep(1)
    say(f"Shorts sonucu: {t.state} · süre {time.time() - t0:.0f} sn")
    for s in t.steps:
        o = (s.output or {}).get("ozet", "") or s.error
        say(f"  - [{s.state}] {s.title} ({s.agent}) {o[:140]}")
    den = t.step("denetim")
    if den and den.output:
        say("Kalite kapısı ölçümleri: " + json.dumps(((den.output.get("veri") or {}).get("bilgi") or {}).get("kalite"),
                                                      ensure_ascii=False)[:500])
    for a in ENGINE.approvals.pending():
        say(f"Bekleyen onay: {a['summary'][:120]} → REDDEDİLDİ (yayın yapılmaz)")
        ENGINE.decide(a["id"], False, "arayuz")
    await asyncio.sleep(2)
    say(f"Yayın adımı: {t.step('yayin').state if t.step('yayin') else '-'} · görev {t.state}")
    vk = t.step("kurgu")
    if vk and vk.output:
        say(f"Video dosyası: {(vk.output.get('veri') or {}).get('video')}")


async def main(model: str) -> None:
    say(f"# V9 sesli senaryo — {time.strftime('%Y-%m-%d %H:%M')} · model {model}")
    async with LiveV9(model) as L:
        l0 = await L.ask("Merhaba, bugün nasılsın?")
        say(f"Temel gecikme (ajan yok): {l0 and round(l0, 2)} sn · çalışan ajan: {running_agents()}")
        l1 = await L.ask("Ajan ekibinle yapay zeka sesli asistanlarında gecikmeyi azaltma yöntemlerini kaynaklı olarak araştır ve "
                         "bana rapor hazırla.", max_s=60)
        say(f"Araştırma isteği cevabı: {l1 and round(l1, 2)} sn · araç çağrıları: {[t[0] for t in L.tools]}")
        task = next(iter(sorted(ENGINE.tasks.values(), key=lambda t: -t.created)), None)
        say(f"Başlayan görev: {task.title if task else 'YOK'} · {task.v9 if task else ''}")
        ag = running_agents()
        l2 = await L.ask("Bu arada bana kısa bir şaka yapar mısın?")
        say(f"Ajanlar çalışırken sohbet gecikmesi: {l2 and round(l2, 2)} sn · soru anında çalışan ajanlar: {ag} · "
            f"görev durumu: {task.state if task else '-'}")
        l3 = await L.ask("Şu an bütün ajanlarının çalışma durumu ne?")
        say(f"Durum sorusu: {l3 and round(l3, 2)} sn · cevap: {L.turn_text(L.turns - 1)[:200]}")
        if "--agir" in sys.argv:
            await heavy_phase(L)
        say("Olaylar:")
        for tm, kind, text in L.events:
            say(f"  {tm:7.2f} {kind}: {text[:160]}")
    if task:
        t0 = time.time()
        while task.state not in ("tamamlandi", "basarisiz", "iptal") and time.time() - t0 < 240:
            await asyncio.sleep(0.5)
        say(f"Görev sonucu: {task.state}; ajanlar: {sorted({s.agent for s in task.steps})}")
        rep = task.step("rapor")
        text = (rep.output or {}).get("metin", "") if rep else ""
        say(f"Rapor kaynak satırı: {sum(1 for ln in text.splitlines() if ln.startswith('['))} · ilk sonuç: "
            f"{((task.step('sentez').output or {}).get('ozet', '') if task.step('sentez') else '')[:200]}")
    say(f"Gemini metin çağrısı (ajan sistemi): {ENGINE.budget.usage()['gemini_neural']}")


if __name__ == "__main__":
    model = next((a for a in sys.argv[1:] if a.startswith("gemini")), "gemini-3.8-live")
    try:
        asyncio.run(main(model))
    finally:
        ENGINE.shutdown()
        if "--rapor" in sys.argv:
            Path(sys.argv[sys.argv.index("--rapor") + 1]).write_text("\n".join(OUT) + "\n", encoding="utf-8")
