"""GERCEK JARVIS + GERCEK Gemini Live ile sesli araya girme denemesi (elle; ~2 dk, hoparlorden ses calar, ucretsiz kota harcar).

Normal giris yolu: jarvis.py tam olarak acilir (pencere, mikrofon, hoparlor, AEC, Gemini Live). Kullanicinin sesi Edge TTS ile
uretilip laptop hoparlorunden calinir; JARVIS onu mikrofondan duyar (kendi 'far' sesine dahil degil = odadaki bir kisi gibi).
Gercek veriye dokunmaz: APPDATA gecici klasore yonlendirilir (yalniz Gemini anahtar dosyasi kopyalanir; DPAPI ayni kullanici).

Senaryo: 1) "uzun bir hikaye anlat" -> JARVIS konusurken 5 sn bekle (bu arada kesme OLMAMALI) -> "Bir dakika, onu demedim. Yarin hava nasil?"
2) tekrar uzun cevap iste -> araya gir ("Tamam tamam, baska bir sey soracagim. Saat kac?"). Sonuc: log + gecici hafizadaki konusma kaydi.
Kullanim: python tests/canli_araya_girme_jarvis.py [--kulaklik]   (--kulaklik: JARVIS sesi sanal cikisa; destekli degil, yalniz not)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("TEMP", ".")) / "jarvis_araya_girme_e2e"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"

SAYS = {
    "hikaye": "Jarvis, bana uzay hakkında uzun bir hikaye anlat. Acele etme, en az bir dakika anlat.",
    "kes1": "Bir dakika, onu demedim. Yarın İstanbul'da hava nasıl?",
    "uzun2": "Peki bana yapay zekanın tarihini baştan sona uzun uzun anlat.",
    "kes2": "Tamam tamam, başka bir şey soracağım. Saat kaç?",
}


def tts(text: str, path: Path) -> None:
    import edge_tts
    import imageio_ffmpeg
    mp3 = path.with_suffix(".mp3")
    asyncio.run(edge_tts.Communicate(text, "tr-TR-EmelNeural").save(str(mp3)))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(mp3), "-ac", "1", "-ar", "24000", str(path)], check=True)
    if USER_DB is not None:          # kullanici sesini Gemini'nin olculen konusma seviyesine (RMS ~8500) gore ayarla
        import numpy as np
        with wave.open(str(path)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64)
        fr = x[: len(x) // 720 * 720].reshape(-1, 720)
        r = np.sqrt((fr ** 2).mean(1))
        x = np.clip(x * (8500 * 10 ** (USER_DB / 20) / max(np.median(r[r > 300]), 1)), -32767, 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(x.tobytes())


USER_DB: float | None = None          # None: Edge TTS'in kendi seviyesi (Gemini sesinden ~8,5 dB kisik)


def play(path: Path) -> float:
    import pyaudio
    with wave.open(str(path)) as w:
        data = w.readframes(w.getnframes())
    pa = pyaudio.PyAudio()
    st = pa.open(format=8, channels=1, rate=24000, output=True, frames_per_buffer=1024)
    t = time.time()
    st.write(data)
    st.stop_stream()
    st.close()
    pa.terminate()
    return t


def log_lines(log: Path) -> list[str]:
    try:
        return log.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []


def wait_for(log: Path, pattern: str, after: int, timeout: float) -> int | None:
    end = time.time() + timeout
    while time.time() < end:
        lines = log_lines(log)
        for i in range(after, len(lines)):
            if re.search(pattern, lines[i]):
                return i
        time.sleep(0.2)
    return None


def main() -> None:
    global USER_DB
    sys.stdout.reconfigure(encoding="utf-8")
    if "--kullanici-db" in sys.argv:
        USER_DB = float(sys.argv[sys.argv.index("--kullanici-db") + 1])
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    app = WORK / "JARVIS Temiz"
    app.mkdir(parents=True)
    shutil.copy(REAL / "anahtar.dpapi", app / "anahtar.dpapi")
    (app / "ayarlar.json").write_text(json.dumps({"local_barge": True, "barge_rule": "akilli", "aec": True, "voice": "Charon",
                                                  "ui_sound": False, "pc_control": False}), encoding="utf-8")
    clips = {}
    for k, v in SAYS.items():
        clips[k] = WORK / f"{k}.wav"
        tts(v, clips[k])
    env = {**os.environ, "APPDATA": str(WORK), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
           "JARVIS_SOZ_KESME_IZ": str(WORK / "soz_kesme_iz.jsonl")}
    env.pop("JARVIS_LOG_FILE", None)
    log = app / "jarvis.log"
    proc = subprocess.Popen([sys.executable, str(ROOT / "jarvis.py")], cwd=str(ROOT), env=env)
    marks: dict[str, float] = {}
    try:
        if wait_for(log, r"baglandi:", 0, 60) is None:
            raise SystemExit("Gemini'ye baglanamadi (log: %s)" % log)
        time.sleep(9)                                   # karsilama cumlesi bitsin
        for first, cut in (("hikaye", "kes1"), ("uzun2", "kes2")):
            marks[first] = play(clips[first])        # play() soz bitince doner
            durum = [l for l in log_lines(log) if "durum:" in l]
            i = 0 if durum and "KONUŞUYOR" in durum[-1] else wait_for(log, r"durum: KONUŞUYOR", len(log_lines(log)), 30)
            if i is None:
                print("JARVIS konusmaya baslamadi:", first)
                continue
            marks[first + "_konusma"] = time.time()
            time.sleep(6)                               # JARVIS konusuyor; bu arada kesme OLMAMALI
            marks[cut] = play(clips[cut])
            marks[cut + "_bitti"] = time.time()
            time.sleep(12)                              # yeni cevabi dinle
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    lines = log_lines(log)

    def ts(line: str) -> float:
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d+)", line)
        return time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) + int(m.group(2)) / 1000 if m else 0.0
    cuts = [(ts(l), l) for l in lines if "kullanici sozu kesti" in l]
    conf = [ts(l) for l in lines if "sunucu soz kesmeyi onayladi" in l]
    tools = [l.split(" INFO ", 1)[-1][:160] for l in lines if " INFO arac " in l]
    report = {"kesmeler": []}
    for first, cut in (("hikaye", "kes1"), ("uzun2", "kes2")):
        if cut not in marks:
            continue
        a, b = marks.get(first + "_konusma", 0), marks[cut]
        early = [round(t - a, 2) for t, _ in cuts if a <= t < b]
        mine = [t for t, _ in cuts if b <= t <= marks[cut + "_bitti"] + 1.0]
        report["kesmeler"].append({"senaryo": f"{first} -> {cut}",
                                   "jarvis_konusurken_yanlis_kesme": early,
                                   "araya_girme_algilandi_sn": round(mine[0] - b, 2) if mine else None,
                                   "sunucu_onayi": any(b <= t <= b + 5 for t in conf)})
    report["araclar"] = tools
    try:                                            # konusma kaydi (gecici APPDATA'da; gercek hafizaya yazilmaz)
        rows = json.loads((app / "bellek_bekleyen.json").read_text(encoding="utf-8"))
        report["konusma"] = [f"{r['r']}: {r['t'][:160]}" for r in rows][-30:]
    except Exception as exc:  # noqa: BLE001
        report["konusma"] = f"okunamadi: {exc}"
    report["iz_dosyasi"] = str(WORK / "soz_kesme_iz.jsonl")
    report["zamanlar"] = {k: round(v, 3) for k, v in marks.items()}
    report["log"] = [l[:200] for l in lines if any(k in l for k in ("sozu kesti", "onayladi", "susturma", "durum:", "konusma:", "arac "))][-60:]
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
