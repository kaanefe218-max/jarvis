"""Sesli/yazılı erişim: tek araç `otonom_kontrol` (durum | saglik | firsat | oneriler | rapor | dur). Salt okunur + durdurma.

Bilerek YOK: devam ettirme/taban yenileme/yama uygulama (bunlar yalnız kullanıcının bilgisayardan komutuyla: `python -m otonom devam`,
`taban-yenile --kullanici`); çünkü durdurmayı model kaldıramamalı. Cevaplar GERÇEK ölçümden gelir, olmayanı uydurmaz.
"""
from __future__ import annotations

from . import cekirdek, durdur, firsat, guardian, ogrenme


def otonom_kontrol(islem: str = "durum") -> str:
    islem = (islem or "durum").strip().lower()
    if islem == "dur":
        durdur.durdur("sesli/yazılı komut")
        return ("Otonom çalışma DURDURULDU. Yeniden başlatmak yalnız senin bilgisayardan vereceğin komutla olur "
                "(python -m otonom devam); ben kaldıramam.")
    if durdur.durduruldu():
        return f"Otonom çalışma durdurulmuş durumda ({durdur.neden()}). Önce senin devam komutun gerekir."
    if islem == "saglik":
        r = cekirdek.Cekirdek(kaynak_bekle=lambda a: (True, "")).calistir("sistem sağlık durumu kontrol et", {"tur": "saglik"})
        satir = "; ".join(f"{a.ad}: {a.durum} ({a.kanit[:90]})" for a in r.adimlar)
        return f"Sağlık kontrolü {r.durum}. {satir}"
    if islem == "firsat":
        f = firsat.bul()
        ilk = "; ".join(x["baslik"][:80] for x in f["firsatlar"][:3]) or "yok"
        return f"Mod: {f['mod']}. Ölçülebilir fırsat {len(f['firsatlar'])}: {ilk}. Hiçbir şey otomatik değiştirilmedi."
    if islem == "oneriler":
        from . import yama_uret
        bek = [x for x in yama_uret.listele() if x.get("durum") == "onay_bekliyor"]
        if not bek:
            return "Onayını bekleyen yama önerisi yok. Uygulamak istersen yalnız senin komutunla olur (python -m otonom yama-uygula <id> --kullanici)."
        return (f"Onayını bekleyen {len(bek)} yama önerisi var: " + "; ".join(f"{x['id']} → {x['dosya']} ({x.get('fonksiyon', '')})" for x in bek[:5])
                + ". Hiçbiri uygulanmadı; uygulamak yalnız senin komutunla olur.")
    if islem == "rapor":
        return f"Gelişim raporu yazıldı: {firsat.rapor_yaz('gunluk')}"
    b = guardian.tur(onar_sapma=False)
    ob = ogrenme.butunluk()
    taban = "var" if b["taban"] else "YOK (kullanıcı: python -m otonom taban-yenile --kullanici)"
    return (f"Otonom çalışma açık, durdurulmamış. Bekçi taban çizgisi: {taban}; sapma: {b['degisen'] + b['eksik'] or 'yok'}; "
            f"maliyet sorunu: {b['maliyet_sorunu'] or 'yok'}; sağlam anlık görüntü: {b['saglam_anlik']}; "
            f"öğrenme hafızası {ob['kayit']} kayıt, bütünlük {'tamam' if ob['tamam'] else 'BOZUK'}.")


DECLARATIONS = [{
    "name": "otonom_kontrol",
    "description": ("JARVIS'in otonom çekirdeği/bekçisi. 'Otonom durum', 'sistem sağlığı', 'kendini kontrol et', 'geliştirme fırsatı var mı', 'onay bekleyen yama önerisi var mı' (oneriler), "
                    "'otonom çalışmayı durdur' denince çağır; cevabı bundan ver, uydurma."),
    "parameters": {"type": "OBJECT", "properties": {
        "islem": {"type": "STRING", "description": "durum | saglik | firsat | oneriler | rapor | dur"}}},
}]
HANDLERS = {"otonom_kontrol": otonom_kontrol}
