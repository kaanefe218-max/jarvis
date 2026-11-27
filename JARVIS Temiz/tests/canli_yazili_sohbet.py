"""GERCEK JARVIS + GERCEK Gemini Live ile yazili sohbet senaryolari (elle; ~2 dk, ucretsiz kota harcar).

JARVIS tam acilir (jarvis.py), ama: APPDATA gecici klasor (gercek hafiza/gecmis/ayarlara dokunulmaz; yalniz Gemini anahtar
dosyasi kopyalanir), mikrofon kapali (JARVIS_MIC_KAPALI=1), dosya acma pencere acmaz (JARVIS_NO_OPEN=1), yerel API acik.
Mesajlar sohbet_api (127.0.0.1 + jeton) ile gonderilir; cevap, secilen arac ve sonuc otomatik denetlenir.
Kullanim: python tests/canli_yazili_sohbet.py      Cikis kodu 0 = tum beklentiler tuttu.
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
WORK = Path(os.environ.get("TEMP", ".")) / "jarvis_yazili_sohbet"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"

SEED = r'''
import sys, isdefteri
from pathlib import Path
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
for name, goal in (("yapay_zeka_raporu.md", "yapay zekanin tarihi arastirma raporu"),
                   ("kuantum_raporu.md", "kuantum bilgisayarlar arastirma raporu"),
                   ("iklim_raporu.md", "iklim degisikligi arastirma raporu")):
    f = d / name; f.write_text("# " + goal + "\n" + "Rapor metni. " * 40, encoding="utf-8")
    j = isdefteri.start("arastirma", goal); print(isdefteri.finish(j, [str(f)], summary=goal)["status"])
(d / "iklim_raporu.md").unlink()     # dosyasi diskten silinmis rapor
'''


def env() -> dict:
    e = {**os.environ, "APPDATA": str(WORK), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
         "JARVIS_SOHBET_API": "1", "JARVIS_MIC_KAPALI": "1", "JARVIS_NO_OPEN": "1", "JARVIS_BELLEK_NO_WORKER": "1"}
    for k in ("JARVIS_LOG_FILE", "JARVIS_BELLEK_DB", "JARVIS_SOHBET_API_FILE"):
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
    (app / "ayarlar.json").write_text(json.dumps({"ui_sound": False, "pc_control": False}), encoding="utf-8")
    subprocess.run([sys.executable, "-c", SEED, str(WORK / "raporlar")], cwd=str(ROOT), env=env(), check=True, capture_output=True)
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
        time.sleep(8)                                    # karsilama cumlesi bitsin

        def step(name, text, check):
            r = send(text, 60)
            ok, why = check(r)
            results.append({"adim": name, "mesaj": text, "cevap": r.get("cevap", "")[:220], "araclar": r.get("araclar"),
                            "ilk_cevap_sn": r.get("ilk_cevap_sn"), "gecti": ok, "neden": why})
            if not ok:
                fails.append(name)
            time.sleep(1.5)

        step("selam", "Merhaba", lambda r: (not r["araclar"] and bool(r["cevap"]), "araç yok, doğal cevap"))
        hhmm = time.strftime("%H:%M")
        step("saat", "Saat kaç?",
             lambda r: ("get_time" in names(r) and "utc" not in r["cevap"].lower(), f"get_time çağrıldı, UTC denmedi (yerel {hhmm})"))
        step("belirsiz rapor", "O raporu aç",
             lambda r: (not any("Açtım" in t["sonuc"] for t in r["araclar"]) and "?" in r["cevap"],
                        "birden çok rapor: hiçbir şey açılmadı, tek soru sordu"))
        step("rapor netlesti", "Kuantum raporunu kastettim",
             lambda r: (any(t["ad"] in ("job_history", "pc_files") and "kuantum_raporu" in t["sonuc"] and "Açtım" in t["sonuc"]
                            for t in r["araclar"]), "kuantum raporu açıldı"))
        step("o rapor (belirlenmis)", "O raporu bir daha aç",
             lambda r: (any("kuantum_raporu" in t["sonuc"] and "Açtım" in t["sonuc"] for t in r["araclar"]),
                        "konuşmada belirlenen raporu açtı"))
        step("dosya yok", "Peki iklim raporunu aç",
             lambda r: (not any("Açtım" in t["sonuc"] for t in r["araclar"])
                        and any(k in r["cevap"].lower() for k in ("bulunamad", "bulamad", "yok", "silin")),
                        "dosya yok dedi, açmadı"))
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
