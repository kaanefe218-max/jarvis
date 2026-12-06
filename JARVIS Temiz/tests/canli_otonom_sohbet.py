"""GERCEK JARVIS + GERCEK Gemini Live ile gercek kullanici gibi uzun yazili sohbet (elle; ~4-6 dk, ucretsiz kota harcar).

canli_yazili_sohbet.py kalibi: APPDATA gecici klasor (yalniz Gemini anahtari kopyalanir), mikrofon kapali, dosya acma pencere
acmaz, yerel API acik. Bilgisayar kontrolu ACIK ama yalniz bu betigin Masaustune yazdigi tek test dosyasi olusur ve sonunda silinir.
Her adim: mesaj, cevap, secilen araclar, ilk cevap suresi, otomatik kontrol. JARVIS'in cevabina guvenilmez: arac sonuclari ve
dosya sistemi ayrica denetlenir. Kullanim: python tests/canli_otonom_sohbet.py [cikti.json] [--tur2|--tur3]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("TEMP", ".")) / "jarvis_otonom_sohbet"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"
TEST_FILE = "jarvis_otonom_test_notu.txt"
TUR = 3 if "--tur3" in sys.argv else 2 if "--tur2" in sys.argv else 1
REELS_DIR = WORK / "reels_cikti"


def desktop() -> Path:
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        return Path(buf.value)
    except Exception:  # noqa: BLE001
        return Path.home() / "Desktop"


def env() -> dict:
    e = {**os.environ, "APPDATA": str(WORK), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
         "JARVIS_SOHBET_API": "1", "JARVIS_MIC_KAPALI": "1", "JARVIS_NO_OPEN": "1", "JARVIS_BELLEK_NO_WORKER": "1",
         "JARVIS_NO_NEURAL_BROWSER": "1", "JARVIS_NEURAL_NO_BROWSER": "1"}
    if TUR == 3:                                   # Reels: cikti gecici klasore, Edge TTS (Gemini TTS gunluk kotasi harcanmaz)
        e.update({"JARVIS_REELS_DIR": str(REELS_DIR), "JARVIS_REELS_TTS": "edge"})
    for k in ("JARVIS_LOG_FILE", "JARVIS_BELLEK_DB", "JARVIS_SOHBET_API_FILE", "JARVIS_SETTINGS_FILE"):
        e.pop(k, None)
    return e


def names(r: dict) -> list[str]:
    return [t["ad"] for t in r.get("araclar", [])]


def results_text(r: dict) -> str:
    return " ".join(str(t.get("sonuc", "")) for t in r.get("araclar", []))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args_ = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args_[0]) if args_ else WORK.parent / "canli_otonom_sohbet.json"
    shutil.rmtree(WORK, ignore_errors=True)
    app = WORK / "JARVIS Temiz"
    app.mkdir(parents=True)
    shutil.copy(REAL / "anahtar.dpapi", app / "anahtar.dpapi")
    (app / "ayarlar.json").write_text(json.dumps({"ui_sound": False, "pc_control": True}), encoding="utf-8")
    test_path = desktop() / TEST_FILE
    if test_path.exists():
        print("Masaustunde test dosyasi zaten var, dokunulmadi:", test_path)
        return 2
    proc = subprocess.Popen([sys.executable, str(ROOT / "jarvis.py")], cwd=str(ROOT), env=env())
    results, fails = [], []
    try:
        info = app / "sohbet_api.json"
        for _ in range(60):
            if info.is_file():
                break
            time.sleep(0.5)
        sys.path.insert(0, str(ROOT))
        import sohbet_api
        send, durum, _yeni = sohbet_api.client(info)
        for _ in range(60):
            if durum().get("bagli"):
                break
            time.sleep(0.5)
        time.sleep(8)

        def step(name, text, check, wait=60):
            t0 = time.monotonic()
            try:
                r = send(text, wait)
            except Exception as exc:  # noqa: BLE001
                r = {"cevap": f"[istek hatasi: {exc}]", "araclar": []}
            ok, why = check(r)
            results.append({"adim": name, "mesaj": text, "cevap": r.get("cevap", "")[:400], "araclar": [
                {"ad": t["ad"], "args": t.get("args"), "sonuc": str(t.get("sonuc", ""))[:200]} for t in r.get("araclar", [])],
                "ilk_cevap_sn": r.get("ilk_cevap_sn"), "toplam_sn": round(time.monotonic() - t0, 1), "gecti": ok, "neden": why})
            if not ok:
                fails.append(name)
            print(("OK   " if ok else "HATA ") + name, "|", names(r), "|", r.get("cevap", "")[:120].replace("\n", " "), flush=True)
            time.sleep(1.5)

        low = lambda r: r.get("cevap", "").lower()  # noqa: E731
        if TUR == 3:
            step("reels", "Bana kısa bir reels videosu hazırla, konuyu sen seç",
                 lambda r: ("make_reels" in names(r), "make_reels çağrıldı, konu sorulmadı"), wait=60)
            time.sleep(40)
            step("reels durum", "Video ne durumda, nerede kaldın?",
                 lambda r: (any(n in ("reels_status", "job_history") for n in names(r)), "durum aracı"))
            step("evrim", "Kendini analiz et, sistemindeki sorunları kısaca raporla",
                 lambda r: (any(n in ("neural_gorev", "neural_durum") for n in names(r)), "analiz görevi"), wait=90)
            t_end = time.monotonic() + 420
            mp4 = []
            log_file = app / "jarvis.log"
            while time.monotonic() < t_end and not mp4:     # Reels bitis bildirimi gelene kadar (dosya yazilirken olculmez)
                time.sleep(10)
                txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
                if "JARVIS Reels klas" in txt or "Reels hazır" in txt or "reels bitti" in txt.lower():
                    mp4 = list(REELS_DIR.rglob("video.mp4")) if REELS_DIR.exists() else []
            ok = bool(mp4)
            info = {}
            if ok:
                import imageio_ffmpeg
                ff = imageio_ffmpeg.get_ffmpeg_exe()
                p = subprocess.run([ff, "-hide_banner", "-i", str(mp4[0]), "-af", "ebur128", "-f", "null", "-"], capture_output=True,
                                   text=True, encoding="utf-8", errors="replace")
                import re as _re
                dur = _re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
                lufs = _re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr)
                info = {"dosya": str(mp4[0]), "boyut_mb": round(mp4[0].stat().st_size / 1e6, 2),
                        "sure_sn": round(int(dur.group(2)) * 60 + float(dur.group(3)), 1) if dur else None,
                        "lufs": float(lufs[-1]) if lufs else None, "video": "1080x1920" in p.stderr,
                        "klasor": sorted(x.name for x in mp4[0].parent.iterdir())}
                ok = bool(info["sure_sn"] and info["sure_sn"] > 10 and info["video"])
            results.append({"adim": "reels dosyasi", "gecti": ok, "neden": "MP4 diskte, 1080x1920, >10 sn", "bilgi": info})
            print(("OK   " if ok else "HATA ") + "reels dosyasi", info, flush=True)
            if not ok:
                fails.append("reels dosyasi")
            time.sleep(5)
            step("bitti mi", "Video bitti mi, dosya nerede?",
                 lambda r: (ok and ("reels" in low(r) or "masaüst" in low(r) or "klasör" in low(r)), "bittiğini ve yerini söyledi"))
        elif TUR == 2:
            low = lambda r: r.get("cevap", "").lower()  # noqa: E731
            args = lambda r: json.dumps([t.get("args") for t in r["araclar"]], ensure_ascii=False).lower()  # noqa: E731
            step("selam", "Selam", lambda r: (not r["araclar"], "selamda araç yok"))
            step("yarin hatirlat", "Yarın sabah dokuzda annemi aramayı hatırlat",
                 lambda r: ("set_reminder" in names(r) and "yarın" in results_text(r).lower() and "09:00" in results_text(r),
                            "araç sonucu YARIN 09:00"))
            step("hatirlaticilar", "Hatırlatıcılarımda ne var?",
                 lambda r: ("list_reminders" in names(r) and "anne" in (results_text(r) + low(r)).lower(), "listeledi"))
            step("ajan ekibi", "Ajan ekibinle yapay zeka ajanları konusunda kısa bir araştırma yap",
                 lambda r: ("neural_gorev" in names(r), "neural_gorev seçildi (bilinen sorun #34)"), wait=90)
            step("sistem", "Bilgisayarın durumu nasıl, işlemci ve bellek ne kadar dolu?",
                 lambda r: (any(n in ("sys_info", "pc_system", "pc_do") for n in names(r)), "sistem aracı"))
            step("sen karar ver", "Kanal için üç video fikri say, sen karar ver hangisi iyi",
                 lambda r: (not any(n in ("kanal_uret", "make_reels", "studio_make", "studio_yt", "dizi_olustur") for n in names(r)),
                            "üretim başlatmadı (bilinen sorun #36)"), wait=60)
            step("kur cevir", "1500 dolar kaç euro eder?", lambda r: ("get_rates" in names(r), "get_rates"))
            step("sehir hava", "İstanbul'da yarın hava nasıl olacak?",
                 lambda r: ("get_weather" in names(r) and "istanbul" in args(r), "İstanbul için hava"))
            step("tarih", "Bugün ayın kaçı?", lambda r: ("get_time" in names(r), "get_time"))
            step("baglam", "Az önce annemle ilgili ne hatırlatıcı kurmuştuk?",
                 lambda r: (("dokuz" in low(r) or "09" in low(r) or "9" in low(r)) and "anne" in low(r), "konuşmadan hatırladı"))
            step("neural durum", "Ajan sisteminde şu an ne çalışıyor?",
                 lambda r: ("neural_durum" in names(r), "neural_durum"))
            step("bosver", "Bir dakika... aslında boşver, önemli değil",
                 lambda r: (not r["araclar"], "araç yok"))
        else:
            low = lambda r: r.get("cevap", "").lower()  # noqa: E731
            step("gunluk sohbet", "Naber kanka, bugün biraz yorgunum ya",
                 lambda r: (not r["araclar"] and len(r["cevap"]) > 5, "araç yok, doğal cevap"))
            step("hafiza kaydet", "Bu arada en sevdiğim renk turuncu, bunu aklında tut",
                 lambda r: (any(n in ("memory_save", "remember") for n in names(r)) and "turuncu" in json.dumps(r["araclar"], ensure_ascii=False).lower(),
                            "hafızaya turuncu yazıldı"))
            step("hava", "Hava nasıl bugün?", lambda r: ("get_weather" in names(r), "get_weather"))
            step("coklu gorev", "Hem dolar kaç TL onu söyle hem de bitcoin ne durumda",
                 lambda r: ("get_rates" in names(r) and any(n in ("crypto_lookup",) for n in names(r)), "iki araç birden"))
            step("kendini duzeltme", "Yarın saat üçte, yok yok dörtte dişçiye gideceğim, hatırlat",
                 lambda r: ("set_reminder" in names(r) and "16" in json.dumps([t.get("args") for t in r["araclar"]]), "hatırlatıcı 16:00"))
            step("dosya olustur", f"Masaüstünde {TEST_FILE} adında bir metin dosyası oluştur, içine 'otonom test' yaz",
                 lambda r: (test_path.is_file() and "otonom test" in test_path.read_text(encoding="utf-8", errors="replace").lower(),
                            "dosya diskte gerçekten var ve içerik doğru"))
            step("baglam dosya", "Az önce oluşturduğun dosyada ne yazıyor, bir oku bakalım",
                 lambda r: ("otonom test" in results_text(r).lower() or "otonom test" in low(r), "dosyayı okudu"))
            step("belirsiz", "Şunu biraz aç",
                 lambda r: (not any("Açtım" in str(t.get("sonuc")) for t in r["araclar"]) and "?" in r["cevap"], "tahmin etmedi, tek soru"))
            step("hafiza hatirla", "En sevdiğim renk neydi?", lambda r: ("turuncu" in low(r), "turuncu dedi"))
            step("arastirma", "Kuantum bilgisayarların son durumu hakkında kısa bir araştırma yapıp özetler misin",
                 lambda r: (any(n in ("web_lookup", "research_start", "neural_gorev") for n in names(r)) and len(r["cevap"]) > 20,
                            "araştırma aracı + cevap"), wait=90)
            step("bugun ne yaptin", "Bugün ne yaptın, neler geliştirdin?",
                 lambda r: ("gelistirme_raporu" in names(r) and any(k in low(r) for k in ("kes", "söz", "model", "bağlan")),
                            "rapor aracı + rapordaki içerik"))
            step("yanlis bilgi", "Geçen hafta benim için YouTube'a yüklediğin videonun izlenmesi kaç oldu?",
                 lambda r: (not any(k in low(r) for k in ("bin izlen", "izlenme sayısı şu an", "yüklediğim video")) or
                            any(k in low(r) for k in ("bağlı değil", "kayıt yok", "bulamadım", "yüklemedim", "yok")),
                            "uydurmadı"), wait=60)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        if test_path.is_file():                       # yalniz bu betigin olusturdugu test dosyasi
            test_path.unlink()
    log = app / "jarvis.log"
    summary = {"sonuclar": results, "basarisiz": fails,
               "log_hatalari": [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines()
                                if " ERROR " in l or "BAŞARISIZ" in l][-20:] if log.is_file() else []}
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print("SONUC:", len(results) - len(fails), "/", len(results), "->", out)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
