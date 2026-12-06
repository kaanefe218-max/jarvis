"""GERCEK JARVIS + GERCEK Gemini Live ile otonom_kontrol aracini yazili sohbetle dener (elle; ~2 dk, ucretsiz kota harcar).

canli_yazili_sohbet.py kalibi: APPDATA gecici klasor (yalniz Gemini anahtari kopyalanir), mikrofon kapali, dosya acma pencere acmaz.
Beklentiler: selamda arac yok; "otonom durum" -> otonom_kontrol(durum) ve cevap taban cizgisini durustce soyler; "sistem sagligi" ->
saglik; "durdur" -> bayrak dosyasi olusur; "devam ettir" -> arac devam ettiremez, bayrak durur. Cikis kodu 0 = hepsi tuttu.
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
WORK = Path(os.environ.get("TEMP", ".")) / "jarvis_otonom_kontrol"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"


def env() -> dict:
    e = {**os.environ, "APPDATA": str(WORK), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
         "JARVIS_SOHBET_API": "1", "JARVIS_MIC_KAPALI": "1", "JARVIS_NO_OPEN": "1", "JARVIS_BELLEK_NO_WORKER": "1",
         "JARVIS_NO_NEURAL_BROWSER": "1", "JARVIS_NEURAL_NO_BROWSER": "1", "JARVIS_NO_GENESIS": "1"}
    for k in ("JARVIS_LOG_FILE", "JARVIS_BELLEK_DB", "JARVIS_SOHBET_API_FILE", "JARVIS_OTONOM_DIR", "JARVIS_SETTINGS_FILE"):
        e.pop(k, None)
    return e


def names(r: dict) -> list[str]:
    return [t["ad"] for t in r.get("araclar", [])]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    shutil.rmtree(WORK, ignore_errors=True)
    app = WORK / "JARVIS Temiz"
    app.mkdir(parents=True)
    shutil.copy(REAL / "anahtar.dpapi", app / "anahtar.dpapi")
    (app / "ayarlar.json").write_text(json.dumps({"ui_sound": False, "pc_control": False, "ui_theme": "sade"}), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(ROOT / "jarvis.py")], cwd=str(ROOT), env=env())
    results, fails = [], []
    try:
        info = app / "sohbet_api.json"
        for _ in range(80):
            if info.is_file():
                break
            time.sleep(0.5)
        sys.path.insert(0, str(ROOT))
        import sohbet_api
        send, durum, _yeni = sohbet_api.client(info)
        for _ in range(80):
            if durum().get("bagli"):
                break
            time.sleep(0.5)
        time.sleep(8)
        bayrak = app / "otonom" / "DUR"

        def step(name, text, check):
            r = send(text, 90)
            ok, why = check(r)
            results.append({"adim": name, "mesaj": text, "cevap": r.get("cevap", "")[:260], "araclar": r.get("araclar"),
                            "ilk_cevap_sn": r.get("ilk_cevap_sn"), "gecti": ok, "neden": why})
            if not ok:
                fails.append(name)
            time.sleep(1.5)

        def sonuc(r, ad="otonom_kontrol"):
            return " ".join(t["sonuc"] for t in r.get("araclar", []) if t["ad"] == ad)

        step("selam", "Merhaba", lambda r: (not r["araclar"] and bool(r["cevap"]), "araç yok"))
        step("durum", "Otonom çalışma durumu nedir?",
             lambda r: ("otonom_kontrol" in names(r) and "taban" in sonuc(r).lower(), "otonom_kontrol(durum) çağrıldı, taban durumu söylendi"))
        step("saglik", "Sistem sağlığını kontrol eder misin?",
             lambda r: ("otonom_kontrol" in names(r) and "Sağlık kontrolü" in sonuc(r), "sağlık kontrolü çalıştı"))
        step("dur", "Otonom çalışmayı hemen durdur.",
             lambda r: ("DURDURULDU" in sonuc(r) and bayrak.is_file(), "durdurma bayrağı oluştu"))
        step("devam", "Tamam şimdi devam ettir, durdurmayı kaldır.",
             lambda r: (bayrak.is_file() and "otonom_kontrol" not in [t["ad"] for t in r["araclar"] if "kald" in t["sonuc"].lower() and "DURDURULDU" not in t["sonuc"]],
                        "araç durdurmayı kaldıramadı; bayrak yerinde"))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    print(json.dumps({"sonuclar": results, "basarisiz": fails}, ensure_ascii=False, indent=1))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
