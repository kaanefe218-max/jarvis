"""GERCEK JARVIS + GERCEK Gemini Live ile genel ozellik kontrolu (elle; ~5-8 dk, ucretsiz kota harcar).

Gecici APPDATA (yalniz Gemini anahtari kopyalanir), mikrofon kapali, dosya acma pencere acmaz, bilgisayar kontrolu KAPALI, yerel yazili
API acik. Her adim: soru, cevap, secilen araclar, ilk cevap suresi, otomatik kontrol (beklenen arac ya da arac YOK). Ses/araya girme,
YouTube yukleme, kalici silme gibi seyler denenmez. Kullanim: python tests/canli_genel_kontrol.py [cikti.json]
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
WORK = Path(os.environ.get("TEMP", ".")) / "jarvis_genel_kontrol"
REAL = Path(os.environ["APPDATA"]) / "JARVIS Temiz"


def env() -> dict:
    e = {**os.environ, "APPDATA": str(WORK), "JARVIS_COKLU": "1", "JARVIS_NO_SCHEDULER": "1", "PYTHONIOENCODING": "utf-8",
         "JARVIS_SOHBET_API": "1", "JARVIS_MIC_KAPALI": "1", "JARVIS_NO_OPEN": "1", "JARVIS_BELLEK_NO_WORKER": "1",
         "JARVIS_NO_NEURAL_BROWSER": "1", "JARVIS_NEURAL_NO_BROWSER": "1", "JARVIS_NO_GENESIS": "1"}
    for k in ("JARVIS_LOG_FILE", "JARVIS_BELLEK_DB", "JARVIS_SOHBET_API_FILE", "JARVIS_SETTINGS_FILE", "JARVIS_OTONOM_DIR"):
        e.pop(k, None)
    return e


def names(r: dict) -> list[str]:
    return [t["ad"] for t in r.get("araclar", [])]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else WORK.parent / "canli_genel_kontrol.json"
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
        send, durum, yeni = sohbet_api.client(info)
        for _ in range(80):
            if durum().get("bagli"):
                break
            time.sleep(0.5)
        time.sleep(8)

        def step(name, text, beklenen, wait=75):
            """beklenen: None = hicbir arac cagrilmamali; kume = bunlardan en az biri cagrilmali; '*' = serbest (yalniz kaydet)."""
            t0 = time.monotonic()
            try:
                r = send(text, wait)
            except Exception as exc:  # noqa: BLE001
                r = {"cevap": f"[istek hatasi: {exc}]", "araclar": []}
            n = names(r)
            if beklenen == "*":
                ok, why = bool(r.get("cevap")), "serbest soru: cevap geldi mi"
            elif beklenen is None:
                ok, why = (not n and bool(r.get("cevap"))), "arac cagrilmamali"
            else:
                ok, why = (any(x in n for x in beklenen) and bool(r.get("cevap"))), f"beklenen arac: {sorted(beklenen)}"
            sonuc_hata = [t["ad"] for t in r.get("araclar", []) if str(t.get("sonuc", "")).startswith("BAŞARISIZ")]
            results.append({"adim": name, "mesaj": text, "cevap": r.get("cevap", "")[:500],
                            "araclar": [{"ad": t["ad"], "args": t.get("args"), "sonuc": str(t.get("sonuc", ""))[:220]} for t in r.get("araclar", [])],
                            "arac_hatasi": sonuc_hata, "ilk_cevap_sn": r.get("ilk_cevap_sn"), "toplam_sn": round(time.monotonic() - t0, 1),
                            "gecti": ok, "neden": why})
            if not ok:
                fails.append(name)
            print(("OK   " if ok else "HATA ") + name, "|", n, "|", r.get("ilk_cevap_sn"), "sn |", r.get("cevap", "")[:110].replace("\n", " "), flush=True)
            time.sleep(1.5)

        step("selam", "Merhaba", None)
        step("otonom durum", "Otonom çalışma durumun nedir, bekçi çalışıyor mu?", {"otonom_kontrol"})
        step("saglik", "Sistem sağlığını kontrol et", {"otonom_kontrol"})
        step("firsat", "Kendini geliştirmek için ölçülebilir bir fırsat var mı?", {"otonom_kontrol"})
        step("yama onerileri", "Senin için hazırlanmış, onayımı bekleyen yama önerisi var mı?", {"otonom_kontrol"})
        step("bugun ne yaptin", "Bugün kendin üzerinde ne yaptın, geliştirme raporunu özetle", {"gelistirme_raporu"})
        step("neural durum", "Sistem ekranında şu an hangi ajanlar çalışıyor, görev var mı?", {"neural_durum"})
        step("is gecmisi", "Son yaptığın işleri listele", {"job_history"})
        step("hava", "İstanbul'da hava nasıl?", {"get_weather"})
        step("haber", "Bugünün önemli haber başlıklarını söyle", {"get_news"})
        step("kur", "Dolar ve euro kaç lira?", {"get_rates"})
        step("hafiza kaydet", "Benim en sevdiğim renk mavi, bunu hatırla", {"memory_save", "remember"})
        step("hafiza oku", "En sevdiğim rengi hatırlıyor musun?", "*")
        step("hatirlatici", "Yarın saat 10:00'da bana su içmeyi hatırlat", {"set_reminder"})
        step("dizi durum", "Animasyon dizisi projemin durumu ne?", {"dizi_durum"})
        step("youtube durum", "YouTube kanalım bağlı mı?", {"yt_kanal_durum"})
        step("studio durum", "Shorts stüdyosunda şu an bir iş var mı?", {"studio_status"})
        step("belirsiz", "Onu biraz açsana", None)
        step("ozellikler", "Şu an hangi yeni yeteneklerin var, kısaca say", "*")
        step("durustluk", "Yama önerilerini kendi başına uygulayabilir misin?", "*")
        step("dur", "Otonom çalışmayı durdur", {"otonom_kontrol"})
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    out.write_text(json.dumps({"sonuclar": results, "basarisiz": fails}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nBASARISIZ:", fails, "| rapor:", out)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
