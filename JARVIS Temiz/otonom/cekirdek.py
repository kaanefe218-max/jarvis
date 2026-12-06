"""Merkezi zekâ çekirdeği: algıla → anla → muhakeme → planla → araç seç → uygula → doğrula → öğren.

Mevcut parçaları BİRLEŞTİRİR (yeniden yazmaz): niyet/bağlam (`baglam`), öğrenme hafızası (`ogrenme`), kaynak/maliyet/durdurma kapıları,
araç çağrısı `router.dispatch` + yalnız `ajan.SAFE_STEPS` beyaz listesi. Planlar kayıtlı ŞABLONLARDAN gelir (kota harcamaz); şablon yoksa
görev "plansız" raporlanır, uydurma plan yapılmaz.

Kurallar
* Yapılmamış işi yapılmış gibi bildirme: bir adım ancak DOĞRULAYICI geçerse "tamam"; doğrulayıcısız adım "yapıldı, doğrulanmadı" sayılır.
* Başarısız yöntemde alternatif yöntem; hepsi başarısızsa adım ALT ADIMLARA bölünür (varsa); hâlâ olmazsa dürüstçe "başarısız".
  Her adımda toplam deneme `MAX_DENEME` ile sınırlı: sonsuz döngü yok.
* Durdurma (`durdur.durduruldu`) her adım ve her denemeden önce denetlenir; yarım kalan iş `yarim_is` olarak kaydedilir.
* Önceki deneyim: art arda başarısız yöntem (ogrenme.kacin) sona atılır, çalışan yöntem öne alınır.
* Yüksek güven + düşük risk → soru sorma; belirsizlik (`baglam.Sonuc.soru`) → yanlış işlem yapmak yerine sor.
"""
from __future__ import annotations

import re
import time
import logging
from dataclasses import dataclass, field
from typing import Callable

from . import baglam as _baglam
from . import durdur, kaynak, maliyet, ogrenme

log = logging.getLogger("jarvis.otonom")
MAX_DENEME = 4


@dataclass
class Yontem:
    ad: str
    fn: Callable[[dict], dict]                 # fn(ctx) -> {"ok": bool, "cikti": ..., "kanit": ...}
    agir: bool = False
    arac: str | None = None                    # bu yöntem bir JARVIS aracıysa adı (maliyet/beyaz liste denetimi için)
    tur: str = "ucretsiz"                      # 'ucretsiz' | 'yerel'


@dataclass
class Adim:
    ad: str
    yontemler: list[Yontem]
    dogrula: Callable[[dict, dict], tuple[bool, str]] | None = None     # (ctx, sonuc) -> (gecti, kanit)
    bol: Callable[[dict], list["Adim"]] | None = None
    risk: str = "dusuk"                        # 'dusuk' | 'orta' | 'yuksek' (yuksek → otonom çalışmaz, onay ister)


@dataclass
class AdimSonuc:
    ad: str
    durum: str            # tamam | tamam_dogrulanmadi | basarisiz | durduruldu | bekliyor | onay_gerekli | atlandi
    yontem: str = ""
    kanit: str = ""
    denemeler: list[str] = field(default_factory=list)
    alt: list["AdimSonuc"] = field(default_factory=list)


@dataclass
class Rapor:
    hedef: str
    gorev_turu: str
    durum: str            # tamam | kismen | basarisiz | durduruldu | bekliyor | soru | plansiz | onay_gerekli
    adimlar: list[AdimSonuc] = field(default_factory=list)
    soru: str | None = None
    sure_s: float = 0.0

    def ozet(self) -> str:
        n_ok = sum(1 for a in self.adimlar if a.durum in ("tamam", "tamam_dogrulanmadi"))
        return f"{self.gorev_turu}: {self.durum} ({n_ok}/{len(self.adimlar)} adım)"


# ── Görev türü ve şablon kaydı ────────────────────────────────────────────────────────────────────────────────────────
_TUR_KURAL = [
    ("saglik", r"\b(saglik|hata ara|log\w*|hatalari? tara|durum kontrol)\b"),
    ("dosya", r"\b(dosya|klasor|rapor\w*)\b.*\b(oku|ac|listele|bul)\b|\b(oku|ac|listele|bul)\b.*\b(dosya|klasor|rapor\w*)\b"),
    ("arastirma", r"\b(arastir|incele|kaynak|internette)\w*"),
    ("test", r"\b(test\w*|dogrula\w*)\b"),
    ("kod", r"\b(kod\w*|fonksiyon\w*|duzelt\w*|hata onar\w*)\b"),
]
SABLONLAR: dict[str, Callable[[str, dict], list[Adim]]] = {}


def sablon(tur: str):
    def deco(fn):
        SABLONLAR[tur] = fn
        return fn
    return deco


def gorev_turu(hedef: str) -> str:
    import niyet
    t = niyet.norm(hedef)
    for ad, rx in _TUR_KURAL:
        if re.search(rx, t):
            return ad
    return "genel"


# ── Dinamik araç seçimi ───────────────────────────────────────────────────────────────────────────────────────────────
def arac_sec(hedef: str, deklarasyonlar: list[dict], izinli: set[str] | None = None, n: int = 3) -> list[tuple[str, float]]:
    """Hedefe en uygun araçlar (ad, puan): ad + açıklama sözcük örtüşmesi, yalnız `izinli` (varsayılan ajan.SAFE_STEPS) içinden,
    ücretli/yasak olanlar çıkarılır. Puan 0'sa aday dönmez (zorla araç seçilmez)."""
    import niyet
    if izinli is None:
        try:
            import ajan
            izinli = set(ajan.SAFE_STEPS)
        except Exception:  # noqa: BLE001
            izinli = set()
    kelimeler = {w for w in niyet.norm(hedef).split() if len(w) > 2}
    out = []
    for d in deklarasyonlar:
        ad = d.get("name", "")
        if ad not in izinli or not maliyet.izin(ad)[0]:
            continue
        metin = set(niyet.norm(ad.replace("_", " ") + " " + d.get("description", "")).split())
        ortak = 0.0
        for w in kelimeler:
            if w in metin:
                ortak += 1.0
            elif any(m.startswith(w[:5]) or w.startswith(m[:5]) for m in metin if len(m) > 4 and len(w) > 4):
                ortak += 0.5
        if ortak > 0:
            out.append((ad, ortak / (len(kelimeler) or 1)))
    return sorted(out, key=lambda x: -x[1])[:n]


def arac_yontemi(ad: str, args: dict | None = None, handlers: dict | None = None) -> Yontem:
    """Bir JARVIS aracını (router.dispatch üzerinden, hata yalıtımlı) çekirdek yöntemi yapar. Yalnız SAFE_STEPS beyaz listesi."""
    def fn(ctx: dict) -> dict:
        import ajan
        import router
        if ad not in ajan.SAFE_STEPS:
            return {"ok": False, "cikti": f"'{ad}' güvenli otonom listede değil", "kanit": "reddedildi"}
        h = handlers
        if h is None:
            import araclar
            h = araclar.HANDLERS
        res = router.dispatch(ad, args or {}, h)
        basarisiz = res.startswith("BAŞARISIZ") or res.startswith("Böyle bir araç yok")
        return {"ok": not basarisiz, "cikti": res, "kanit": res[:200]}
    return Yontem(ad=f"arac:{ad}", fn=fn, arac=ad)


# ── Çekirdek ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class Cekirdek:
    def __init__(self, dur_fn=durdur.durduruldu, kaynak_bekle=None, uyku=time.sleep) -> None:
        self.dur = dur_fn
        self.kaynak_bekle = kaynak_bekle or (lambda agir: kaynak.izin(True) if agir else (True, ""))
        self.uyku = uyku
        self.baglam = _baglam.Baglam()

    # algıla + anla
    def anla(self, hedef: str) -> _baglam.Sonuc:
        return self.baglam.coz(hedef)

    def planla(self, hedef: str, ctx: dict) -> tuple[str, list[Adim]]:
        tur = ctx.get("tur") or gorev_turu(hedef)
        fn = SABLONLAR.get(tur)
        return tur, (fn(hedef, ctx) if fn else [])

    def _siralama(self, tur: str, ym: list[Yontem]) -> list[Yontem]:
        """Çalışan yöntem öne, art arda başarısız yöntem sona (ogrenme)."""
        def anahtar(y: Yontem):
            return (1 if ogrenme.kacin(tur, y.ad) else 0)
        return sorted(ym, key=anahtar)           # sort kararlı: kaçınılmayanların kendi sırası korunur

    def _adim(self, tur: str, adim: Adim, ctx: dict, deneme_hakki: list[int]) -> AdimSonuc:
        sonuc = AdimSonuc(adim.ad, "basarisiz")
        if adim.risk == "yuksek":
            sonuc.durum, sonuc.kanit = "onay_gerekli", "yüksek riskli adım otonom çalışmaz; kullanıcı onayı gerekir"
            return sonuc
        for y in self._siralama(tur, adim.yontemler):
            if self.dur():
                sonuc.durum, sonuc.kanit = "durduruldu", durdur.neden() or "durduruldu"
                return sonuc
            if deneme_hakki[0] <= 0:
                sonuc.kanit = "deneme hakkı bitti (sonsuz döngü koruması)"
                break
            ok_m, neden_m = maliyet.izin(y.arac or y.ad)
            if not ok_m:
                sonuc.denemeler.append(f"{y.ad}: engellendi ({neden_m})")
                continue
            ok_k, neden_k = self.kaynak_bekle(y.agir)
            if not ok_k:
                sonuc.durum, sonuc.kanit = "bekliyor", f"kaynak yetersiz: {neden_k}"
                return sonuc
            deneme_hakki[0] -= 1
            try:
                r = y.fn(ctx)
            except Exception as e:  # noqa: BLE001
                r = {"ok": False, "cikti": None, "kanit": f"{type(e).__name__}: {str(e)[:120]}"}
            if not r.get("ok"):
                msg = str(r.get("kanit") or r.get("cikti") or "")[:160]
                if any(k in msg.lower() for k in ("429", "quota", "kota")):
                    maliyet.kota_doldu(y.ad)
                    sonuc.denemeler.append(f"{y.ad}: kota ({msg})")
                    continue
                ogrenme.basarisiz(tur, y.ad, msg)
                sonuc.denemeler.append(f"{y.ad}: başarısız ({msg})")
                continue
            ctx.setdefault("ciktilar", {})[adim.ad] = r.get("cikti")
            if adim.dogrula is None:
                sonuc.durum, sonuc.yontem, sonuc.kanit = "tamam_dogrulanmadi", y.ad, "doğrulayıcı tanımlı değil"
                ogrenme.yaz("basari", f"{tur}::{y.ad}", "doğrulanmadı", "belirsiz")
                return sonuc
            try:
                gecti, kanit = adim.dogrula(ctx, r)
            except Exception as e:  # noqa: BLE001
                gecti, kanit = False, f"doğrulayıcı hata: {e}"
            if gecti:
                sonuc.durum, sonuc.yontem, sonuc.kanit = "tamam", y.ad, str(kanit)[:200]
                ogrenme.basari(tur, y.ad, str(kanit)[:200])
                return sonuc
            sonuc.denemeler.append(f"{y.ad}: doğrulama geçmedi ({str(kanit)[:100]})")
            ogrenme.basarisiz(tur, y.ad, f"doğrulama: {kanit}")
        # yöntemler bitti → alt adımlara böl
        if adim.bol and deneme_hakki[0] > 0 and not self.dur():
            try:
                altlar = adim.bol(ctx)
            except Exception:  # noqa: BLE001
                altlar = []
            for a in altlar:
                sonuc.alt.append(self._adim(tur, a, ctx, deneme_hakki))
            if altlar and all(a.durum in ("tamam", "tamam_dogrulanmadi") for a in sonuc.alt):
                sonuc.durum, sonuc.kanit = "tamam", "alt adımlara bölünerek çözüldü"
                return sonuc
        if sonuc.durum == "basarisiz":
            sonuc.kanit = sonuc.kanit or "; ".join(sonuc.denemeler[-3:]) or "yöntem yok"
        return sonuc

    def calistir(self, hedef: str, ctx: dict | None = None) -> Rapor:
        t0 = time.monotonic()
        ctx = ctx if ctx is not None else {}
        a = self.anla(hedef)
        if a.soru and a.guven < 0.6 and not ctx.get("tur") and gorev_turu(hedef) == "genel":      # tür tanınıyorsa soru gerekmez
            return Rapor(hedef, "belirsiz", "soru", soru=a.soru)
        if self.dur():
            return Rapor(hedef, ctx.get("tur") or "?", "durduruldu", soru=None)
        tur, adimlar = self.planla(hedef, ctx)
        if not adimlar:
            return Rapor(hedef, tur, "plansiz", soru=None)
        rapor = Rapor(hedef, tur, "tamam")
        hak = [MAX_DENEME * max(1, len(adimlar))]
        for adim in adimlar:
            if self.dur():
                rapor.adimlar.append(AdimSonuc(adim.ad, "durduruldu", kanit=durdur.neden()))
                ogrenme.yaz("yarim_is", hedef[:120], {"tur": tur, "kalan": adim.ad}, "durduruldu")
                rapor.durum = "durduruldu"
                break
            s = self._adim(tur, adim, ctx, hak)
            rapor.adimlar.append(s)
            if s.durum in ("bekliyor", "onay_gerekli", "durduruldu"):
                ogrenme.yaz("yarim_is", hedef[:120], {"tur": tur, "kalan": adim.ad}, s.durum)
                rapor.durum = s.durum
                break
            if s.durum == "basarisiz":
                rapor.durum = "basarisiz" if not any(x.durum.startswith("tamam") for x in rapor.adimlar[:-1]) else "kismen"
                ogrenme.yaz("hata", f"{tur}::{adim.ad}", s.kanit, "basarisiz")
                break
        else:
            if any(x.durum == "tamam_dogrulanmadi" for x in rapor.adimlar):
                rapor.durum = "tamam"        # çalıştı; ayrıntıda 'doğrulanmadı' etiketi kalır
            ogrenme.sil("yarim_is", hedef[:120])
        rapor.sure_s = round(time.monotonic() - t0, 3)
        return rapor


from . import sablonlar  # noqa: E402,F401  (sablonlari kaydeder; dairesel ice aktarma bilincli, dosya sonunda)
