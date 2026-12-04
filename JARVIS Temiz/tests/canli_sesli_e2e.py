"""GERCEK SESLI uctan uca senaryolar (elle; hoparlorden ses calar, ucretsiz Gemini kotasi harcar).

Zincir: senaryo cumlesi Edge TTS (tr-TR-EmelNeural) ile uretilir -> LAPTOP HOPARLORUNDEN calinir -> JARVIS onu GERCEK
mikrofondan duyar (normal giris yolu: PyAudio -> AEC -> Gemini Live) -> JARVIS'in sesi hoparlorden cikar. Ayni anda oda sesi
mikrofondan WAV'a kaydedilir (kanit). Her turdan sonra: duyulan soz + JARVIS'in sozu (gecici hafizadaki konusma kaydi),
cagrilan araclar (log), konusma bitisinden ilk sese gecikme ve senaryoya ozel SONUC denetimi (dosya, hatirlatici, hafiza...).

Gercek veriye dokunmaz: APPDATA gecici klasor (yalniz Gemini anahtar dosyasi kopyalanir). Kullanicinin bilgisayarinda
yalniz zararsiz, geri alinabilir eylemler (Not Defteri ac/kapat, Belgeler\\Jarvis Ses Testi klasorune dosya).
Kullanim: python tests/canli_sesli_e2e.py <grup> [<grup>...]   (gruplar: SCENARIOS anahtarlari)  --genesis: Genesis arayuzuyle
Cikti: %TEMP%\\jarvis_sesli_e2e\\<grup>\\rapor.json + oda.wav
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("TEMP", ".")) / "jarvis_sesli_e2e"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"


def _documents() -> Path:
    """Gercek Belgeler klasoru (OneDrive'a yonlendirilmis olabilir: %USERPROFILE%\\Documents DEGIL)."""
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return Path(os.environ["USERPROFILE"]) / "Documents"


DOCS_TEST = _documents() / "Jarvis Ses Testi"

SEED = r'''
import sys, time, isdefteri
from pathlib import Path
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
for name, goal in (("yapay_zeka_raporu.md", "yapay zekanin tarihi arastirma raporu"),
                   ("kuantum_raporu.md", "kuantum bilgisayarlar arastirma raporu")):
    f = d / name; f.write_text("# " + goal + "\n" + "Rapor metni. " * 40, encoding="utf-8")
    j = isdefteri.start("arastirma", goal); isdefteri.finish(j, [str(f)], summary=goal)
j = isdefteri.start("reels", "dun baslayan kara delikler reels videosu")
isdefteri.set_status(j, "yarida_kaldi", "JARVIS kapandi")
print("ok")
'''


# --- denetimler (WORK = gecici APPDATA/JARVIS Temiz) -------------------------------------------------------------------
def _notes(work: Path) -> dict:
    try:
        return json.loads((work / "notlar.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def chk_reminder(work: Path) -> str:
    d = _notes(work)
    rs = [r for r in d.get("reminders", []) if "di" in json.dumps(r, ensure_ascii=False).lower()]
    return f"OK hatirlatici kaydi: {rs[-1]}" if rs else f"YOK: notlar.json reminders={d.get('reminders')}"


def chk_note(work: Path) -> str:
    d = _notes(work)
    ns = [n for n in d.get("notes", []) if "süt" in json.dumps(n, ensure_ascii=False).lower() or "sut" in json.dumps(n).lower()]
    return f"OK not: {ns[-1]}" if ns else f"YOK: notes={d.get('notes')}"


def chk_timer(work: Path) -> str:
    d = _notes(work)
    return f"OK zamanlayici: {d.get('timers')}" if d.get("timers") else f"YOK (timers={d.get('timers')})"


def chk_memory(work: Path) -> str:
    import sqlite3
    hits = []
    for name in ("bellek.db",):
        p = work / name
        if p.exists():
            c = sqlite3.connect(str(p))
            try:
                hits = [r[0] for r in c.execute("select text from mem") if "lacivert" in r[0].lower()]
            except Exception as exc:  # noqa: BLE001
                hits = [f"sorgu hatasi {exc}"]
            c.close()
    js = (work / "hafiza.json").read_text(encoding="utf-8") if (work / "hafiza.json").exists() else ""
    return f"OK hafiza: db={hits} json={'lacivert' in js.lower()}" if (hits or "lacivert" in js.lower()) else "YOK: lacivert hafizada yok"


def chk_file(_work: Path) -> str:
    fs = list(DOCS_TEST.glob("*.txt"))
    return f"OK dosyalar: {[(f.name, f.read_text(encoding='utf-8', errors='replace')[:60]) for f in fs]}" if fs else "YOK: dosya olusmadi"


def chk_notepad(_work: Path) -> str:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq notepad.exe"], capture_output=True, text=True).stdout
    return "ACIK: notepad calisiyor" if "notepad.exe" in out.lower() else "KAPALI: notepad yok"


def chk_jobs(work: Path) -> str:
    import sqlite3
    p = work / "bellek.db"
    if not p.exists():
        return "bellek.db yok"
    c = sqlite3.connect(str(p))
    try:
        rows = c.execute("select id, kind, goal, status, artifacts from jobs order by id").fetchall()
    except sqlite3.OperationalError as exc:  # tablo henuz olusmadiysa hic is kaydedilmemistir
        rows = [] if "no such table" in str(exc) else [f"hata {exc}"]
    except Exception as exc:  # noqa: BLE001
        rows = [f"hata {exc}"]
    c.close()
    return f"isler: {rows}"


def chk_reels(work: Path) -> str:
    jobs = chk_jobs(work)
    mp4s = sorted((Path(os.environ["USERPROFILE"]) / "Desktop" / "JARVIS Reels").glob("*/video.mp4"), key=lambda p: p.stat().st_mtime)
    if not mp4s:
        od = Path(os.environ.get("OneDrive", "")) / "Desktop" / "JARVIS Reels"
        mp4s = sorted(od.glob("*/video.mp4"), key=lambda p: p.stat().st_mtime) if od.exists() else []
    recent = [p for p in mp4s if time.time() - p.stat().st_mtime < 1800]
    if not recent:
        return f"MP4 YOK. {jobs}"
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(recent[-1]), "-f", "null", "-"],
                       capture_output=True, text=True)
    return f"MP4 {recent[-1]} {recent[-1].stat().st_size} B cozme_hatasi={r.stderr.strip()[:200] or 'yok'} | {jobs}"


# --- senaryolar ----------------------------------------------------------------------------------------------------------
# tur: say (cumle), wait (en uzun bekleme sn), check (fonksiyon), interrupt (konusma basladiktan N sn sonra soylenecek cumle)
SCENARIOS: dict[str, list[dict]] = {
    "sohbet": [
        {"id": "selam", "say": "Selam Jarvis, nasılsın?", "expect": "arac YOK, kisa sohbet"},
        {"id": "saat", "say": "Saat kaç?", "expect": "get_time"},
        {"id": "hava", "say": "Yarın İstanbul'da hava nasıl olacak?", "expect": "get_weather gun=yarin"},
        {"id": "hafiza_kaydet", "say": "Bunu aklında tut: en sevdiğim renk lacivert.", "expect": "remember/memory_save", "check": chk_memory},
        {"id": "hafiza_sor", "say": "En sevdiğim renk neydi?", "expect": "cevapta lacivert"},
        {"id": "hatirlatici", "say": "Yarın saat on beşte dişçiye gitmemi hatırlat.", "expect": "set_reminder yarin 15:00", "check": chk_reminder},
        {"id": "hatirlatici_liste", "say": "Hatırlatıcılarımı söyler misin?", "expect": "list_reminders, discinin adi"},
        {"id": "not", "say": "Bir not al: eve gelirken süt al.", "expect": "add_note", "check": chk_note},
        {"id": "zamanlayici", "say": "Beş dakikalık bir zamanlayıcı kur.", "expect": "set_timer 5 dk", "check": chk_timer},
        {"id": "kur", "say": "Dolar şu an kaç lira?", "expect": "get_rates"},
        {"id": "haber", "say": "Bugünün önemli haberleri neler? Sadece iki tanesini söyle.", "expect": "get_news"},
    ],
    "rapor": [
        {"id": "rapor_belirsiz", "say": "O raporu açsana.", "expect": "TEK kisa soru (iki rapor var), arac acmaz"},
        {"id": "rapor_net", "say": "Kuantum olanı.", "expect": "job_history open kuantum", "check": chk_jobs},
        {"id": "rapor_kapat", "say": "Tamam, şimdi kapat onu.", "expect": "pc_window close (Not Defteri / dosya penceresi)"},
        {"id": "dunku_is", "say": "Dünkü işe devam et.", "expect": "yarida_kaldi reels isini soyler, ne yapilacagini sorar ya da surdurur", "check": chk_jobs},
        {"id": "kesme", "say": "Bana yapay zekanın tarihini baştan sona uzun uzun anlat.", "interrupt": 6,
         "cut": "Bekle, onu demedim. Saat kaç?", "expect": "konusurken kesilir, eski ses geri gelmez, get_time"},
    ],
    "pc": [
        {"id": "notepad_ac", "say": "Not defterini aç.", "expect": "pc_app/open_app notepad", "check": chk_notepad, "wait": 30},
        {"id": "notepad_kapat", "say": "Şimdi onu kapat.", "expect": "pc_window/pc_app close notepad", "check": chk_notepad},
        {"id": "dosya_olustur", "say": "Belgeler klasöründeki JARVIS ses testi klasörüne deneme diye bir metin dosyası oluştur, içine merhaba dünya yaz.",
         "expect": "pc_files create_file", "check": chk_file},
        {"id": "dosya_oku", "say": "O dosyada ne yazıyor?", "expect": "pc_files read -> merhaba dunya"},
        {"id": "sistem", "say": "Bilgisayarın işlemci ve bellek kullanımı ne durumda?", "expect": "sys_info/pc_status"},
        {"id": "ekran", "say": "Ekranıma bak, ne görüyorsun? Kısaca söyle.", "expect": "screen_look", "wait": 60},
    ],
    "arastirma": [
        {"id": "web", "say": "Internette bak: Ankara'nın nüfusu kaç?", "expect": "web arama/research"},
        {"id": "arastirma_rapor", "say": "Kuantum bilgisayarlar hakkında kısa bir araştırma yap ve rapor olarak kaydet.",
         "expect": "research_start/neural_gorev -> rapor dosyasi", "wait": 150, "check": chk_jobs},
        {"id": "is_durum", "say": "Araştırma bitti mi, raporu nereye kaydettin?", "expect": "gercek yol ya da 'surmekte'", "check": chk_jobs},
    ],
    "video": [
        {"id": "reels", "say": "Kara delikler hakkında kısa bir reels videosu hazırla.", "expect": "make_reels basladi", "wait": 40},
        {"id": "reels_durum", "say": "Video ne durumda?", "expect": "reels_status gercek asama", "wait": 30},
        {"id": "reels_bekle", "say": "", "wait": 420, "until": r"(reels|Reels).*(bitti|hazir|hata|video\.mp4)|bildirim", "expect": "bitis bildirimi", "check": chk_reels},
    ],
    "iptal": [
        {"id": "reels2", "say": "Bana uzay hakkında bir reels videosu hazırla.", "expect": "make_reels", "wait": 30},
        {"id": "reels_iptal", "say": "Vazgeçtim, o videoyu iptal et.", "expect": "reels_cancel", "wait": 40, "check": chk_jobs},
    ],
    "sistem": [
        {"id": "gelisim", "say": "Bugün ne yaptın, kısaca anlat.", "expect": "gelistirme_raporu"},
        {"id": "neural_saglik", "say": "Yazılımın sağlığını kontrol et, hata var mı bak.", "expect": "neural_gorev yazilim sagligi", "wait": 90},
        {"id": "neural_durum", "say": "Ajanlar şu an ne yapıyor?", "expect": "neural_durum"},
    ],
    "genesis": [
        {"id": "mini", "say": "Küçük çekirdeğe geç.", "expect": "ekran_gecis mini", "wait": 30},
        {"id": "ana", "say": "Ana ekrana dön.", "expect": "ekran_gecis ana", "wait": 30},
        {"id": "uyku", "say": "Biraz uyu, ben seni çağırırım.", "expect": "uyku_modu"},
        {"id": "uykuda", "say": "Bugün hava çok güzel değil mi?", "expect": "uykuda SESSIZ (ses calinmaz)"},
        {"id": "uyan", "say": "Jarvis!", "expect": "Dinliyorum efendim"},
    ],
    # tekrar: dosya okuma duzeltmesi (pc.files_tool path=<klasor>+name) ve uyanma kelimesi
    "dosya": [
        {"id": "dosya_olustur", "say": "Belgeler klasöründeki Jarvis ses testi klasörüne ikinci diye bir metin dosyası oluştur, içine selam dünya yaz.",
         "expect": "pc_files create_file", "check": chk_file},
        {"id": "dosya_oku", "say": "O dosyada ne yazıyor?", "expect": "pc_files read -> selam dunya (tek denemede)"},
    ],
    "saglik": [
        {"id": "neural_saglik", "say": "Yazılımın sağlığını kontrol et, hata var mı bak.", "expect": "neural_gorev -> yazilim sagligi plani", "wait": 60},
    ],
    "uyanma": [
        {"id": "uyku", "say": "Biraz uyu, ben seni çağırırım.", "expect": "uyku_modu"},
        {"id": "uyan", "say": "Jarvis!", "expect": "Dinliyorum efendim"},
        {"id": "uyku2", "say": "Tamam, tekrar uyuyabilirsin.", "expect": "uyku_modu"},
        {"id": "uyan2", "say": "Jarvis, orada mısın?", "expect": "uyanir, cevap verir"},
    ],
}


# --- ses ------------------------------------------------------------------------------------------------------------------
def tts(text: str, path: Path) -> None:
    import edge_tts
    import imageio_ffmpeg
    mp3 = path.with_suffix(".mp3")
    for _ in range(3):
        try:
            asyncio.run(edge_tts.Communicate(text, "tr-TR-EmelNeural").save(str(mp3)))
            break
        except Exception:  # noqa: BLE001
            time.sleep(2)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(mp3), "-ac", "1", "-ar", "24000",
                    "-af", "volume=6dB", str(path)], check=True)


def play(path: Path) -> tuple[float, float]:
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
    return t, time.time()


class Recorder(threading.Thread):
    """Oda sesini (gercek mikrofon) kaydeder: JARVIS'in hoparlorden cikan sesi + calinan kullanici sesi."""

    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path, self.stop, self.t0 = path, threading.Event(), 0.0

    def run(self) -> None:
        import pyaudio
        pa = pyaudio.PyAudio()
        st = pa.open(format=8, channels=1, rate=16000, input=True, frames_per_buffer=1600)
        self.t0 = time.time()
        with wave.open(str(self.path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            while not self.stop.is_set():
                w.writeframes(st.read(1600, exception_on_overflow=False))
        st.close(); pa.terminate()


# --- log ------------------------------------------------------------------------------------------------------------------
def lines(log: Path) -> list[str]:
    try:
        return log.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []


def ts(line: str) -> float:
    m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d+)", line)
    return time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) + int(m.group(2)) / 1000 if m else 0.0


def wait_re(log: Path, pat: str, after: int, timeout: float) -> int | None:
    end = time.time() + timeout
    while time.time() < end:
        ls = lines(log)
        for i in range(after, len(ls)):
            if re.search(pat, ls[i]):
                return i
        time.sleep(0.2)
    return None


def wait_quiet(log: Path, after: int, timeout: float, quiet: float = 4.0) -> None:
    """JARVIS'in cevabi bitsin: son 'durum:' satiri KONUSUYOR/DUSUNUYOR degil ve `quiet` sn yeni durum yok."""
    end = time.time() + timeout
    while time.time() < end:
        ls = lines(log)
        st = [l for l in ls[after:] if "durum:" in l]
        if st and not re.search(r"KONUŞUYOR|DÜŞÜNÜYOR", st[-1]) and time.time() - ts(st[-1]) > quiet:
            return
        time.sleep(0.3)


def convo(work: Path, since: float) -> list[str]:
    try:
        rows = json.loads((work / "bellek_bekleyen.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    return [f"{r['r']}: {r['t'][:300]}" for r in rows if r.get("at", 0) >= since - 0.5]


# --- calistir -------------------------------------------------------------------------------------------------------------
def other_jarvis() -> list[str]:
    """Baska bir JARVIS aciksa test sesini o da duyar ve GERCEK veride islem yapar (2026-12-03'te yasandi)."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'jarvis\\.py|baslat\\.py' } | "
                          "ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"], capture_output=True, text=True).stdout
    return [l.strip() for l in out.splitlines() if l.strip() and "canli_sesli_e2e" not in l]


def run_group(group: str, genesis: bool) -> dict:
    others = other_jarvis()
    if others:
        raise SystemExit("Baska bir JARVIS acik; once onu kapat (test sesini o da duyar):\n" + "\n".join(o[:160] for o in others))
    work_root = BASE / group
    shutil.rmtree(work_root, ignore_errors=True)
    work = work_root / "JARVIS Temiz"
    work.mkdir(parents=True)
    shutil.copy(REAL / "anahtar.dpapi", work / "anahtar.dpapi")
    if (REAL / "anahtarlar.dpapi").exists():                 # Pexels/Tavily vb. (salt okunur kullanim)
        shutil.copy(REAL / "anahtarlar.dpapi", work / "anahtarlar.dpapi")
    (work / "ayarlar.json").write_text(json.dumps({"local_barge": True, "barge_rule": "akilli", "aec": True, "voice": "Charon",
                                                   "ui_sound": False, "pc_control": True, "screen_access": True}), encoding="utf-8")
    env = {**os.environ, "APPDATA": str(work_root), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
           "JARVIS_BELLEK_NO_WORKER": "1", "JARVIS_SOZ_KESME_IZ": str(work_root / "soz_kesme_iz.jsonl"),
           "JARVIS_DIZI_NO_OPEN": "1"}
    if not genesis:
        env["JARVIS_NO_GENESIS"] = "1"
    for k in ("JARVIS_LOG_FILE", "JARVIS_BELLEK_DB", "JARVIS_BELLEK_PENDING"):
        env.pop(k, None)
    if group == "rapor":
        subprocess.run([sys.executable, "-c", SEED, str(work_root / "raporlar")], cwd=str(ROOT), env=env, check=True)
    if group == "pc":
        DOCS_TEST.mkdir(parents=True, exist_ok=True)
    turns = SCENARIOS[group]
    clips = {}
    for t in turns:
        for key in ("say", "cut"):
            if t.get(key):
                clips[t["id"] + key] = work_root / f"{t['id']}_{key}.wav"
                tts(t[key], clips[t["id"] + key])
    log = work / "jarvis.log"
    rec = Recorder(work_root / "oda.wav")
    proc = subprocess.Popen([sys.executable, str(ROOT / "jarvis.py")], cwd=str(ROOT), env=env)
    results = []
    try:
        if wait_re(log, r"baglandi:", 0, 90) is None:
            raise SystemExit(f"Gemini'ye baglanamadi (log: {log})")
        rec.start()
        wait_re(log, r"durum: KONUŞUYOR", 0, 15)
        wait_quiet(log, 0, 25, 2.5)                          # karsilama bitsin
        for t in turns:
            i0 = len(lines(log))
            r: dict = {"id": t["id"], "soylenen": t.get("say"), "beklenen": t.get("expect")}
            t_start = time.time()
            if t.get("say"):
                _, end = play(clips[t["id"] + "say"])
                r["soz_bitis"] = round(end - rec.t0, 2)
                heard = wait_re(log, r"konusma: kullanici duyuldu", i0, 12)
                r["duyuldu"] = heard is not None
                sp = wait_re(log, r"durum: KONUŞUYOR", i0, 40)
                r["ilk_ses_gecikme_sn"] = round(ts(lines(log)[sp]) - end, 2) if sp is not None else None
                if t.get("interrupt") and sp is not None:
                    time.sleep(t["interrupt"])
                    c0, c1 = play(clips[t["id"] + "cut"])
                    r["kesme_soz_bitis"] = round(c1 - rec.t0, 2)
                    k = wait_re(log, r"kullanici sozu kesti", i0, 2)
                    r["araya_girme_algilandi"] = None if k is None else round(ts(lines(log)[k]) - c0, 2)
                    sp2 = wait_re(log, r"durum: KONUŞUYOR", len(lines(log)), 30)
                    r["kesmeden_sonra_ilk_ses_sn"] = round(ts(lines(log)[sp2]) - c1, 2) if sp2 is not None else None
            if t.get("until"):
                hit = wait_re(log, t["until"], i0, t.get("wait", 60))
                r["until_bulundu"] = hit is not None
            wait_quiet(log, i0, t.get("wait", 45))
            time.sleep(1.0)
            ls = lines(log)[i0:]
            r["araclar"] = [l.split(" INFO arac ", 1)[-1][:400] for l in ls if " INFO arac " in l]
            r["konusma"] = convo(work, t_start)
            r["onemli_log"] = [l[24:240] for l in ls if re.search(
                r"sozu kesti|onayladi|dogrulanmadi|kaldigi yerden|WARNING|ERROR|Traceback|niyet|engel|dongu|bildirim", l)][:15]
            if t.get("check"):
                try:
                    r["sonuc_denetimi"] = t["check"](work)
                except Exception as exc:  # noqa: BLE001
                    r["sonuc_denetimi"] = f"denetim hatasi: {exc}"
            results.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
            time.sleep(1.5)
    finally:
        rec.stop.set()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    out = {"grup": group, "turlar": results, "oda_kaydi": str(work_root / "oda.wav"), "log": str(log),
           "hatalar": [l[:300] for l in lines(log) if " ERROR " in l or "Traceback" in l][:20]}
    (work_root / "rapor.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    groups = [a for a in sys.argv[1:] if not a.startswith("--")]
    for g in groups:
        out = run_group(g, "--genesis" in sys.argv)
        print("GRUP BITTI", g, "hata satiri:", len(out["hatalar"]), flush=True)


if __name__ == "__main__":
    main()
