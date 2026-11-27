"""Gemini Live sesli sohbet davranışı (ağ ve mikrofon gerekmez).

Burada sınananlar: tek yapay zekâ (Gemini Live) ilkesi, sohbet kuralları (serbest sohbette araç yok, yarım cümlede bekleme, kendini düzeltme,
önceki konuşmaya gönderme, belirsizlikte tek soru), doğal duraksama için VAD ayarı, oturum sürdürme, ve yankı/söz kesme:
 - sahte mikrofon + sahte oturumla (tests/akis_sesi_testi.py) söz kesmede oynatılan sesin kesilmesi, kuyruğun temizlenmesi, eski cevabın
   geri gelmemesi;
 - yankı simülasyonu (gerçek WebRTC AEC + gerçek BargeDetector, Türkçe konuşma kayıtlarıyla): JARVIS'in kendi sesi oda yankısıyla mikrofona
   girince söz kesme SAYILMAZ, kullanıcı araya girince sayılır.
GERÇEK mikrofon/hoparlör ve gerçek Gemini ile doğrulama: tests/canli_sohbet_senaryo.py (elle) ve tests/EVDE_YAPILACAK_TESTLER.md.
"""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import ast
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_sohbet_"), "j.log"))
os.environ["JARVIS_COKLU"] = "1"

import numpy as np  # noqa: E402

import jarvis  # noqa: E402

FIX = ROOT / "tests" / "ses_fixture"
try:
    import yanki
    _aec = yanki.create(100)
except Exception:  # noqa: BLE001
    _aec = None
try:
    import webrtcvad  # noqa: F401
    HAS_VAD = True
except ImportError:
    HAS_VAD = False


class TekYapayZeka(unittest.TestCase):
    def test_ses_yolunda_baska_yapay_zeka_yok(self):
        tree = ast.parse((ROOT / "jarvis.py").read_text(encoding="utf-8"))
        bad = {"faster_whisper", "whisper", "edge_tts", "pyttsx3", "speech_recognition", "ollama", "openai", "vosk", "anthropic", "gtts"}
        found = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                found |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                found.add(n.module.split(".")[0])
        self.assertEqual(found & bad, set(), "sesli sohbet yoluna ayri STT/TTS/LLM girmemeli")

    def test_kullanici_sozu_sabit_komut_listesine_gitmez(self):
        src = (ROOT / "jarvis.py").read_text(encoding="utf-8")
        self.assertNotIn(".route(", src)               # yerel cümle ayrıştırıcı yalnız Gemini'nin çağırdığı pc_do aracının içinde
        # konuşma transkripti yalnız ekrana/hafızaya yazılır, araç seçiminde kullanılmaz
        recv = src.split("async def receive")[1].split("last_sent")[0]
        self.assertIn("self.emit(\"text\", (\"user\", it.text))", recv)
        self.assertNotIn("araclar.run(\"", recv)

    def test_canli_ayar_dogal_duraksama_ve_devam(self):
        from google.genai import types
        core = jarvis.Core(__import__("queue").Queue(), dict(jarvis.DEFAULTS))
        cfg = core.live_config(types, True, "gemini-3.8-live")
        vad = cfg.realtime_input_config.automatic_activity_detection
        self.assertFalse(vad.disabled)                                  # düğme/"JARVIS" demek gerekmez: sunucu VAD'i açık
        self.assertGreaterEqual(vad.silence_duration_ms, 700)           # kısa duraksamada cümle bölünmez
        self.assertEqual(str(vad.end_of_speech_sensitivity).split(".")[-1], "END_SENSITIVITY_LOW")
        self.assertIsNotNone(cfg.session_resumption)                    # aynı oturum/konuşma sürer
        self.assertIsNotNone(cfg.context_window_compression)
        self.assertEqual(cfg.speech_config.language_code, "tr-TR")
        self.assertEqual([str(m).split(".")[-1].upper() for m in cfg.response_modalities], ["AUDIO"])


class SohbetKurallari(unittest.TestCase):
    def test_sohbet_kurali_talimatta_reels_kurali_sonda(self):
        p = jarvis.SYSTEM_PROMPT
        self.assertIn(jarvis.SOHBET_KURALI, p)
        self.assertLess(p.index(jarvis.SOHBET_KURALI), p.index(jarvis.REELS_RULE))     # REELS_RULE en sonda kalmali (ölçülmüş en güçlü etki)
        self.assertTrue(p.rstrip().endswith(jarvis.REELS_RULE.strip()))
        low = p.lower()
        for k in ("bugun ne yapsak", "hicbir arac cagirma", "cumlenin devamini bekle", "yok onu demedim", "az onceki", "ikinci fikir",
                  "tek, kisa bir soru", "sozunu keserse hemen sus"):
            self.assertIn(k, low, k)

    def test_gunluk_ozet_araci_sohbette_cagrilmaz(self):
        import ozet
        d = next(x for x in ozet.DECLARATIONS if x["name"] == "daily_brief")["description"]
        self.assertIn("ASLA", d)
        self.assertIn("bugün ne yapsak", d)
        self.assertNotIn("'bugün neler var' denince çağır", d)

    def test_arac_tanimlari_genel_sohbet_cumlesiyle_tetiklenmez(self):
        import araclar
        riskli = ["bugün ne yapsak", "canım sıkıldı", "ne dersin", "fikir ver"]
        for decl in araclar.DECLARATIONS:
            if isinstance(decl, dict) and "description" in decl:
                desc = decl["description"].lower()
                for r in riskli:
                    if r in desc:                                    # sohbet cümlesi tanımda geçiyorsa yalnız "ASLA" uyarısı olarak
                        self.assertIn("asla", desc, f"{decl['name']} tanımı sohbet cümlesini ({r}) yönlendiriyor")


class SahteOturumSozKesme(unittest.TestCase):
    def test_soz_kesme_kuyruk_ve_geri_gelmeme_senaryolari(self):
        """tests/akis_sesi_testi.py: sahte mikrofon + sahte Gemini oturumu (A-H senaryoları; ~20 sn)."""
        r = subprocess.run([sys.executable, str(ROOT / "tests" / "akis_sesi_testi.py")], capture_output=True, text=True, timeout=240,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"}, errors="replace")
        self.assertIn("SONUC: HEPSI GECTI", r.stdout, r.stdout[-1500:] + r.stderr[-500:])


def _wav(p):
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)


def simulate(gain=0.6, delay_ms=110, est_delay=100, user_at=None, seed=0):
    """JARVIS sesi hoparlörden çıkıp odadan yankıyla mikrofona sızar; user_at verilirse kullanıcı o anda konuşur.
    Dönen: (söz kesme kare sayısı, ilk kesme anı sn). Gerçek AEC + gerçek BargeDetector (üretimdeki 'detector' kuralı)."""
    import yanki
    spk24 = _wav(FIX / "jarvis_cevap_24k.wav")
    usr16 = _wav(FIX / "kullanici_16k.wav")
    idx = np.linspace(0, len(spk24) - 1, int(len(spk24) * 16000 / 24000))
    spk16 = np.interp(idx, np.arange(len(spk24)), spk24)
    rng = np.random.default_rng(seed)
    d = int(16000 * delay_ms / 1000)
    n = int(16000 * 0.155)
    h = np.zeros(n, np.float32)
    h[d] = 1.0
    t = np.arange(n - d)
    h[d:] += rng.normal(0, 0.10, n - d) * np.exp(-t / (16000 * 0.035))
    mic = np.convolve(spk16, h)[: len(spk16)] * gain + rng.normal(0, 40, len(spk16))
    if user_at is not None:
        s = int(user_at * 16000)
        e = min(len(mic), s + len(usr16))
        mic[s:e] += usr16[: e - s]
    mic = np.clip(mic, -32000, 32000).astype(np.int16)
    spk24i = spk24.astype(np.int16)
    aec = yanki.EchoCanceller(est_delay)
    det = jarvis.BargeDetector()
    cuts, first = 0, None
    for i in range(len(mic) // jarvis.CHUNK):
        aec.far(spk24i[i * 720:(i + 1) * 720].tobytes())
        raw = mic[i * jarvis.CHUNK:(i + 1) * jarvis.CHUNK].tobytes()
        clean = aec.near(raw) or raw
        _duck, cut = det.inspect(clean, jarvis.rms(raw), jarvis.rms(clean), aec.far_frames >= 20)
        if cut:
            cuts += 1
            first = first if first is not None else i * 0.03
    return cuts, first


@unittest.skipUnless(_aec is not None and HAS_VAD and (FIX / "kullanici_16k.wav").exists(), "livekit/webrtcvad/ses kayıtları yok")
class YankiVeSozKesmeSimulasyonu(unittest.TestCase):
    def test_kendi_sesi_yanki_olarak_soz_kesme_sayilmaz(self):
        for gain in (0.3, 0.6, 1.0):
            for est in (100, 60, 160):                       # AEC gecikme tahmini gerçekten farklı olsa da
                cuts, _ = simulate(gain=gain, est_delay=est)
                self.assertEqual(cuts, 0, f"yankı söz kesme sanıldı (kazanç {gain}, tahmini gecikme {est})")

    def test_kullanici_araya_girince_hizla_algilanir(self):
        for gain in (0.3, 0.6, 1.0):
            cuts, first = simulate(gain=gain, user_at=3.0)
            self.assertGreater(cuts, 3, f"kullanıcının araya girmesi algılanmadı (kazanç {gain})")
            self.assertLess(first - 3.0, 1.0, f"kesme gecikti: {first - 3.0:.2f} sn (kazanç {gain})")

    def test_v3_ham_esik_kurali_yankiyi_kesme_sanar_bu_yuzden_varsayilan_degil(self):
        self.assertNotEqual(jarvis.DEFAULTS["barge_rule"], "v3")
        self.assertEqual(jarvis.DEFAULTS["barge_rule"], "akilli")   # 2026-11-27: gercek cihazda olculen akilli kural (test_araya_girme)
        self.assertTrue(jarvis.DEFAULTS["aec"])


class SozKesmeAyarlari(unittest.TestCase):
    def test_varsayilanlar_kendi_sesini_kesmez_yanki_korumali(self):
        d = jarvis.DEFAULTS
        # 2026-11-24'te eski 'detector' kurali gercek hoparlorde kendini kesti -> kapatilmisti. 2026-11-27: 'akilli' kural ayni laptopta
        # canli olculdu (yanki kacagi, klavye, masa, CPU yuku: 0 yanlis kesme; tests/test_araya_girme.py gercek kayitlari yeniden oynatir).
        self.assertTrue(d["local_barge"])
        self.assertTrue(d["aec"])
        self.assertEqual(d["barge_rule"], "akilli")
        self.assertFalse(d["full_duplex"])                        # AEC'siz tam çift yönlü kendi sesini duyurur


if __name__ == "__main__":
    unittest.main()
