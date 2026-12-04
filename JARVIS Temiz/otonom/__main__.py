"""Komut satırı: python -m otonom <komut>   (durum | tur | kurtar | dur | devam | taban-yenile --kullanici | geri-al | rapor | firsat | oneriler | yama-uygula <id> --kullanici)"""
from __future__ import annotations

import json
import sys


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "durum"
    if cmd in ("tur", "taban-yenile", "geri-al", "dogrula"):
        from . import guardian
        return guardian.main(argv)
    if cmd == "kurtar":
        from . import kurtarici
        r = kurtarici.bir_tur()
    elif cmd == "dur":
        from . import durdur
        durdur.durdur("komut satırı")
        r = {"durduruldu": True}
    elif cmd == "devam":
        from . import durdur
        r = {"kaldirildi": durdur.kaldir(by="kullanici")}
    elif cmd == "calis":
        from . import dongu
        r = {"tur": dongu.Surucu().calis()}
    elif cmd == "rapor":
        from . import firsat
        r = {"rapor": firsat.rapor_yaz("gunluk")}
    elif cmd == "oneriler":
        from . import yama_uret
        r = {"oneriler": yama_uret.listele()}
    elif cmd == "yama-uygula":
        from . import yama_uret
        r = yama_uret.uygula(argv[1] if len(argv) > 1 else "", kullanici="--kullanici" in argv)
    elif cmd == "firsat":
        from . import firsat
        r = firsat.bul()
    else:
        from . import durdur, guardian
        r = {"durduruldu": durdur.durduruldu(), "bekci": guardian.tur(onar_sapma=False)}
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
