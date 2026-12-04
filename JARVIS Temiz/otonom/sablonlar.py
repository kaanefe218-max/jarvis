"""Çekirdeğin GERÇEK görev şablonları (kota harcamaz, mevcut modülleri bağlar). Her adımın bir doğrulayıcısı vardır.

saglik     bekçi taraması → öğrenme hafızası bütünlüğü → ölçülebilir fırsat taraması
arastirma  web_lookup (yöntem 1) → yerel hafıza araması (çevrimdışı alternatif); sonuç boş/kısaysa doğrulanmaz
kod        (ctx['dosya'] verilirse) etki analizi: kim bu dosyayı kullanıyor, hangi testler ilgili, korunan mı
"""
from __future__ import annotations

from . import firsat, guardian, indeks, kendi_kod, ogrenme
from .cekirdek import Adim, Yontem, arac_yontemi, sablon


def _yontem(ad, fn, **kw):
    return Yontem(ad=ad, fn=fn, **kw)


@sablon("saglik")
def saglik(hedef: str, ctx: dict) -> list[Adim]:
    def bekci(c):
        r = guardian.tur(onar_sapma=False)
        return {"ok": True, "cikti": r, "kanit": str(r)[:200]}

    def bekci_dogrula(c, r):
        t = r["cikti"]
        if not t["taban"]:
            return False, "korunan dosya taban çizgisi yok (kullanıcı: python -m otonom taban-yenile --kullanici)"
        if t["degisen"] or t["eksik"]:
            return False, f"korunan dosya sapması: {t['degisen'] + t['eksik']}"
        if t["maliyet_sorunu"]:
            return False, f"maliyet politikası: {t['maliyet_sorunu']}"
        return (t["gunluk_tutarli"], t["gunluk"])

    def hafiza(c):
        r = ogrenme.butunluk()
        return {"ok": True, "cikti": r, "kanit": str(r)}

    def firsat_tara(c):
        r = firsat.bul()
        return {"ok": True, "cikti": r, "kanit": f"mod={r['mod']} fırsat={len(r['firsatlar'])}"}

    return [Adim("bekci", [_yontem("guardian.tur", bekci)], dogrula=bekci_dogrula),
            Adim("ogrenme_butunlugu", [_yontem("ogrenme.butunluk", hafiza)], dogrula=lambda c, r: (r["cikti"]["tamam"], str(r["cikti"]))),
            Adim("firsat", [_yontem("firsat.bul", firsat_tara, agir=True)], dogrula=lambda c, r: ("mod" in r["cikti"], r["kanit"]))]


@sablon("arastirma")
def arastirma(hedef: str, ctx: dict) -> list[Adim]:
    def yerel_hafiza(c):
        import bellek
        txt = " ".join(r["text"] for r in bellek.search(hedef, limit=4, touch=False))
        return {"ok": bool(txt), "cikti": txt, "kanit": "yerel hafıza"}

    def dogrula(c, r):
        t = str(r.get("cikti") or "")
        ok = len(t) >= 40 and "bulunamad" not in t.lower()
        return ok, f"{len(t)} karakter" if ok else "sonuç boş/kısa/bulunamadı"

    return [Adim("bul", [arac_yontemi("web_lookup", {"query": hedef}), _yontem("yerel:hafiza", yerel_hafiza, tur="yerel")], dogrula=dogrula)]


@sablon("kod")
def kod(hedef: str, ctx: dict) -> list[Adim]:
    rel = ctx.get("dosya")
    if not rel:
        return []

    def etki(c):
        r = kendi_kod.etki_analizi(rel, indeks.Indeks())
        return {"ok": True, "cikti": r, "kanit": f"kullanan={r['kullanan_sayisi']} risk={r['risk']}"}

    return [Adim("etki_analizi", [_yontem("kendi_kod.etki_analizi", etki)], dogrula=lambda c, r: (bool(r["cikti"]["dosya"]), r["kanit"]))]
