"""Uzun süreli otonom sürücü: tek tur = bekçi → durdurma → kaynak → (yarım iş devamı | fırsat taraması) → kayıt.

Kurallar: yeniden başlatmada durum diskten okunur ve YETKİLİ yarım işler (çekirdeğin kendi kaydettiği hedefler; yüksek riskli adım zaten
çalışmaz) kaldığı yerden sürer. İnternet yoksa/kota bittiyse işi kaydedip bekler. CPU/RAM/GPU/disk/sıcaklık sınırı ve kullanıcı bilgisayar
kullanırken ağır işi erteleme `kaynak.izin` ile. Ardışık hata → artan bekleme; `MAX_ARDISIK` sonra "beklemede" (kullanıcı bakana kadar yeni iş yok):
sonsuz hata döngüsü yok. DURDURMA her tur başında ve uyku dilimlerinde denetlenir; hiçbir ayar bunu atlatamaz.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import time

from . import cekirdek, durdur, firsat, guardian, kaynak, ogrenme, uyari, yama_uret, yol

log = logging.getLogger("jarvis.otonom.dongu")
MAX_ARDISIK = 5
BEKLEME = (30, 120, 600, 1800, 3600)       # ardışık hatada saniye
FIRSAT_ARALIK_S = 6 * 3600


def internet_var(ana: str = "1.1.1.1", port: int = 443, timeout: float = 2.0) -> bool:
    try:
        socket.create_connection((ana, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def _durum_dosya():
    return yol.data_dir() / "dongu.json"


def durum_oku() -> dict:
    try:
        return json.loads(_durum_dosya().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"durum": "hazir", "ardisik_hata": 0, "sonraki": 0.0, "son_firsat": 0.0, "tur": 0}


def durum_yaz(d: dict) -> None:
    tmp = _durum_dosya().with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(_durum_dosya())


class Surucu:
    def __init__(self, cek: cekirdek.Cekirdek | None = None, ag_fn=internet_var, simdi=time.time, uyku=time.sleep, olc_fn=kaynak.olc, yama: bool | None = None) -> None:
        self.cek = cek or cekirdek.Cekirdek()
        self.ag, self.simdi, self.uyku, self.olc = ag_fn, simdi, uyku, olc_fn
        self.yama = (os.environ.get("JARVIS_OTONOM_YAMA", "1") != "0") if yama is None else yama

    def tur(self) -> dict:
        d = durum_oku()
        d["tur"] = d.get("tur", 0) + 1
        if durdur.durduruldu():                       # 1) durdurma HER ŞEYDEN önce
            d["durum"] = "durduruldu"
            durum_yaz(d)
            return {"durum": "durduruldu", "neden": durdur.neden()}
        b = guardian.tur(onar_sapma=False)            # 2) bekçi: sapma YALNIZ kaydedilir (kasıtlı değişikliği ezmesin); ücretli ayar kapatılır
        if b['maliyet_sorunu']:
            guardian.maliyet_duzelt()
        if b["degisen"] or b["eksik"] or b["maliyet_sorunu"]:
            guardian.kaydet("dongu_bekci_mudahale", degisen=",".join(b["degisen"] + b["eksik"]), maliyet=";".join(b["maliyet_sorunu"]))
            if b["degisen"] or b["eksik"]:
                uyari.yaz("bekci", f"Korunan dosyalarda sapma var ({len(b['degisen']) + len(b['eksik'])} dosya). Bilerek değiştirdiysen taban çizgisini yenilemelisin")
            if b["maliyet_sorunu"]:
                uyari.yaz("maliyet", "Ücretli ayar algılandı ve kapatıldı; sıfır maliyet kuralı korunuyor")
        if d.get("durum") == "beklemede" and d.get("ardisik_hata", 0) >= MAX_ARDISIK:
            durum_yaz(d)
            return {"durum": "beklemede", "neden": f"{MAX_ARDISIK} ardışık hata; kullanıcı kontrolü bekleniyor"}
        if self.simdi() < d.get("sonraki", 0):
            durum_yaz(d)
            return {"durum": "bekliyor", "neden": "hata sonrası bekleme", "kalan_s": round(d["sonraki"] - self.simdi())}
        ok, neden = kaynak.izin(True, self.olc(gpu=True))
        if not ok:
            d["durum"] = "kaynak_bekle"
            d.setdefault("kaynak_bekle_basla", self.simdi())
            if self.simdi() - d["kaynak_bekle_basla"] > 2 * 3600:
                uyari.yaz("kaynak", f"Sürücü 2 saatten uzun süredir kaynak yetersizliği yüzünden bekliyor ({str(neden)[:80]})")
            durum_yaz(d)
            return {"durum": "kaynak_bekle", "neden": neden}
        d.pop("kaynak_bekle_basla", None)
        sonuc: dict = {"durum": "bosta"}
        try:
            yarim = ogrenme.yarim_isler()
            if yarim:
                if not self.ag():
                    d["durum"] = "baglanti_yok"
                    durum_yaz(d)
                    return {"durum": "baglanti_yok", "neden": "internet yok; iş kayıtlı, bağlanınca sürer"}
                x = yarim[0]
                try:
                    ic = json.loads(x["icerik"])
                except ValueError:
                    ic = {}
                r = self.cek.calistir(x["anahtar"], {"tur": ic.get("tur")} if ic.get("tur") else {})
                sonuc = {"durum": "devam_edildi", "hedef": x["anahtar"], "rapor": r.ozet()}
                if r.durum in ("basarisiz", "plansiz"):
                    raise RuntimeError(r.ozet())
            elif self.simdi() - d.get("son_firsat", 0) >= FIRSAT_ARALIK_S:
                f = firsat.bul()
                d["son_firsat"] = self.simdi()
                sonuc = {"durum": "firsat_tarandi", "mod": f["mod"], "adet": len(f["firsatlar"])}
                if self.yama and self.ag():               # öneri üretimi: yalnız izole + onay bekleyen; ana kod değişmez
                    for x in f["firsatlar"][:3]:
                        if yama_uret.uygun_mu(x) is None:
                            y = yama_uret.uret(x)
                            sonuc.setdefault("yamalar", []).append({k: y.get(k) for k in ("durum", "id", "dosya", "neden")})
                            if y["durum"] == "hazir":
                                uyari.yaz("yama", f"Onayını bekleyen yeni bir yama önerisi hazır ({y.get('dosya')}); uygulamak yalnız senin komutunla olur")
                            if y["durum"] in ("hazir", "durduruldu"):
                                break
            d["ardisik_hata"] = 0
            d["durum"] = "hazir"
        except Exception as e:  # noqa: BLE001
            d["ardisik_hata"] = d.get("ardisik_hata", 0) + 1
            w = BEKLEME[min(d["ardisik_hata"] - 1, len(BEKLEME) - 1)]
            d["sonraki"] = self.simdi() + w
            d["durum"] = "beklemede" if d["ardisik_hata"] >= MAX_ARDISIK else "hata_bekleme"
            ogrenme.yaz("hata", "dongu", str(e)[:200], "basarisiz")
            sonuc = {"durum": d["durum"], "hata": str(e)[:160], "bekleme_s": w}
            if d["ardisik_hata"] >= 2:
                uyari.yaz("hata", f"Sürücü art arda {d['ardisik_hata']} kez hata verdi" + (" ve beklemeye geçti" if d["durum"] == "beklemede" else ""))
        durum_yaz(d)
        return sonuc

    def calis(self, max_tur: int | None = None, aralik_s: float = 60.0) -> int:
        """Sürekli döngü. Durdurma bayrağı her 1 sn'lik uyku diliminde denetlenir. Dönen: yapılan tur."""
        n = 0
        while max_tur is None or n < max_tur:
            r = self.tur()
            n += 1
            if r["durum"] == "durduruldu":
                break
            t0 = self.simdi()
            while self.simdi() - t0 < aralik_s:
                if durdur.durduruldu():
                    return n
                self.uyku(min(1.0, aralik_s))
                if aralik_s <= 1.0:
                    break
        return n
