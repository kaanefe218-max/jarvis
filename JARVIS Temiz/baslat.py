"""JARVIS koruyucu baslatici (JARVIS.bat bunu acar): JARVIS beklenmedik sekilde kapanirsa (cokme, yerel kutuphane hatasi) kendini
yeniden baslatir. Normal kapatma (Esc / KAPAT, cikis kodu 0) bitirir. 3 dk icinde 5 kez cokerse durur ve nedenini soyler.
Kayit: %APPDATA%\\JARVIS Temiz\\baslatici.log
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
LOG = Path(os.environ.get("JARVIS_BASLATICI_LOG") or (APP_DIR / "baslatici.log"))
BACKOFF = (2, 5, 10, 20, 30)
MAX_CRASHES = 5
WINDOW_S = 180


def log(msg: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.replace(LOG.with_suffix(".log.eski"))
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def hedef_komut() -> list[str]:
    hedef = os.environ.get("JARVIS_BASLAT_HEDEF") or str(HERE / "jarvis.py")      # (test icin degistirilebilir)
    return [sys.executable, hedef]


def denetle(komut_fn=hedef_komut, bekle=time.sleep, simdi=time.monotonic, max_crashes: int = MAX_CRASHES,
            pencere: float = WINDOW_S, backoff=BACKOFF) -> str:
    """Cocugu calistirir. Doner: 'normal' (kod 0) | 'cokme-dongusu' (cok sik coktu, birakildi)."""
    coktu: list[float] = []
    baslangic = 0
    while True:
        baslangic += 1
        env = dict(os.environ, JARVIS_KORUYUCU="1", JARVIS_YENIDEN_BASLATMA=str(baslangic - 1))
        log(f"baslatiliyor (deneme {baslangic})")
        kod = subprocess.Popen(komut_fn(), cwd=str(HERE), env=env).wait()
        if kod == 0:
            log("normal kapandi (kod 0)")
            return "normal"
        t = simdi()
        coktu = [x for x in coktu if t - x < pencere] + [t]
        log(f"beklenmedik kapanma (kod {kod}); {len(coktu)}/{max_crashes} son {int(pencere)} sn icinde")
        if len(coktu) >= max_crashes:
            log("cok sik coktu; yeniden baslatma birakildi")
            return "cokme-dongusu"
        bekle(backoff[min(len(coktu) - 1, len(backoff) - 1)])


def acilis_bekcisi() -> None:
    """Her acilista: korunan dosyalar tabandan sapmis mi (YALNIZ kaydeder, geri yuklemez: kullanicinin mesru degisikligini ezmesin) ve"""
    """ucretli ayar acilmis mi (0 TL politikasi: bu otomatik kapatilir)."""
    try:
        from otonom import guardian
        d = guardian.dogrula()
        if d['degisen'] or d['eksik']:
            log(f"BEKCI: korunan dosya sapmasi {d['degisen'] + d['eksik']}; python -m otonom kurtar ya da kasitliysa taban-yenile --kullanici")
        fixed = guardian.maliyet_duzelt()
        if fixed:
            log(f"BEKCI: ucretli ayar kapatildi: {fixed}")
    except Exception as e:  # noqa: BLE001
        log(f"bekci acilis denetimi calismadi: {e}")


def main() -> int:
    acilis_bekcisi()
    sonuc = denetle()
    if sonuc == "cokme-dongusu" and (not os.environ.get("JARVIS_BASLAT_HEDEF") or os.environ.get("JARVIS_KURTARICI_TEST")):
        # Bagimsiz kurtarici (otonom/kurtarici.py): korunan dosya sapmasi/derleme hatasi varsa son SAGLAM surume doner, bir kez daha dener.
        try:
            from otonom import kurtarici
            r = kurtarici.bir_tur()
            log(f"kurtarici: onarilan={r['bekci']['onarilan']} derleme={len(r['derleme'])} geri_alindi={bool(r['geri_alindi'])}")
            if r["bekci"]["onarilan"] or r["geri_alindi"]:
                sonuc = denetle()
        except Exception as e:  # noqa: BLE001
            log(f"kurtarici calismadi: {e}")
    if sonuc == "cokme-dongusu" and os.name == "nt" and not os.environ.get("JARVIS_BASLAT_HEDEF"):
        try:
            ctypes.windll.user32.MessageBoxW(
                None, "JARVIS art arda kapandı, bu yüzden yeniden başlatmayı bıraktım.\n\n"
                      "Ayrıntı: JARVIS_KONSOL.bat ile aç ya da %APPDATA%\\JARVIS Temiz\\jarvis.log dosyasına bak.",
                "JARVIS", 0x10)
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
