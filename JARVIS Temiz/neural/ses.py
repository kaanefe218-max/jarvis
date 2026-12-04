"""Neural V9 sesli yönetim: mevcut Gemini Live oturumunun çağırdığı 4 araç (ezber cümle yok; niyeti Gemini seçer).

* neural_ac       — Sistem ekranını aç / bir departmana, hataya ya da geçmişe odaklan
* neural_durum    — GERÇEK durumdan cevap: aktif ajanlar, hatalar, neden başarısız, ajan ne yapıyor, dağılım, bütçe, geçmiş
* neural_gorev    — ajan ekibine çok adımlı görev (basit istekte ajan çalışmaz; Gemini doğrudan cevaplar)
* neural_kontrol  — duraklat / devam (kaldığın yerden) / iptal / hepsini durdur / acil durdur / yeniden dene / onayla / reddet
Onay sesle verilecekse onay.STRICT: kullanıcının "evet"i transkriptte DUYULMALI (model "onaylandı" diyemez).
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional

from . import kayit

UI_OPEN: Optional[Callable[[str], None]] = None      # jarvis.App bağlar: ("neural_open", odak)

DEPT_WORDS = {"arastirma": ("araştırma", "arastirma", "research"), "studyo": ("stüdyo", "studyo", "studio", "video", "shorts"),
              "finans": ("finans", "piyasa", "kripto"), "yazilim": ("yazılım", "yazilim", "geliştirici", "kod", "test"),
              "kalite": ("kalite", "denetim", "güvenlik"), "operasyon": ("operasyon", "yayın", "rapor")}


def _engine():
    import neural
    return neural.engine()


def _fold(s: str) -> str:
    return (s or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))


def find_agent(word: str) -> Optional[kayit.Agent]:
    w = _fold(word).strip()
    if not w:
        return None
    if w in kayit.AGENTS:
        return kayit.AGENTS[w]
    m = re.search(r"\b(\d{1,2})\b", w)
    if m:
        for a in kayit.AGENTS_LIST:
            if a.no == int(m.group(1)):
                return a
    best, score = None, 0
    for a in kayit.AGENTS_LIST:
        name = _fold(a.ad + " " + a.uzmanlik)
        sc = sum(1 for t in re.findall(r"\w{4,}", w) if t[:5] in name)
        if sc > score:
            best, score = a, sc
    return best


def find_dept(word: str) -> str:
    w = _fold(word)
    for d, keys in DEPT_WORDS.items():
        if any(_fold(k) in w for k in keys):
            return d
    return ""


def _ago(ts: float) -> str:
    s = max(0, int(time.time() - (ts or time.time())))
    return f"{s} sn önce" if s < 90 else f"{s // 60} dk önce" if s < 5400 else f"{s // 3600} sa önce"


# ---------------------------------------------------------------- araçlar
def neural_ac(odak: str = "", **_) -> str:
    target = ""
    if odak:
        d = find_dept(odak)
        a = find_agent(odak) if not d else None
        f = _fold(odak)
        target = ("hatalar" if "hata" in f else "gecmis" if "gecmis" in f or "geçmiş" in odak.lower() else
                  f"dept:{d}" if d else f"ajan:{a.id}" if a else "")
    if UI_OPEN is None:
        return "Sistem ekranı şu an açılamıyor (arayüz bağlı değil)."
    UI_OPEN(target)
    return "Neural System V9 ekranını açıyorum" + (f" ({odak} odaklı)." if target else ".")


def neural_durum(soru: str = "genel", hedef: str = "", **_) -> str:
    e = _engine()
    snap = e.snapshot()
    ag = snap["ajanlar"]
    q = _fold(soru)
    if q.startswith("aktif") or "calis" in q:
        act = [a for a in ag.values() if a["status"] in ("active", "retrying", "waiting", "approval")]
        if not act:
            return f"Şu an çalışan ajan yok; {snap['sayaclar']['toplam_birim']} birimin hepsi beklemede."
        return "Çalışan ajanlar: " + "; ".join(f"{a['ad']} — {a['step'] or a['status']}" for a in act[:8]) + "."
    if q.startswith("hata"):
        bad = [a for a in ag.values() if a["status"] == "error" or (a.get("last_error") and a.get("failed"))]
        if not bad:
            # Kapsam acik olmali: canli testte (2026-11-28) model bunu 'sistemde hic hata yok, her sey saat gibi' diye genellestirdi.
            return ("Ajan sisteminde şu an hata durumunda ajan yok. Bu yalnız ajanların anlık durumudur, JARVIS'in genel sağlık "
                    "analizi DEĞİLDİR; 'her şey kusursuz' deme. Kullanıcı kendini analiz etmeni istiyorsa neural_gorev ile analiz başlat.")
        return "Hata alan ajanlar: " + "; ".join(f"{a['ad']}: {a['last_error'][:90]}" for a in bad[:6]) + "."
    if q.startswith("neden") or "basarisiz" in q:
        ts = [t for t in snap["gecmis"] + snap["gorevler"] if t["state"] in ("basarisiz", "iptal") or
              any(s["state"] == "hata" for s in t["steps"])]
        if not ts:
            return "Başarısız olan bir görev kaydı yok."
        t = ts[0]
        errs = [f"{s['title']} ({kayit.AGENTS[s['agent']].ad}): {s['error']}" for s in t["steps"] if s["state"] in ("hata", "reddedildi")]
        return f"\"{t['title']}\" {t['state']}. Sebep: " + ("; ".join(errs[:3]) or t.get("error") or "bilinmiyor") + "."
    if q.startswith("dept") or (hedef and not q.startswith("ajan") and find_dept(hedef)):
        d = find_dept(hedef or soru)
        dep = kayit.DEPT.get(d)
        if not dep:
            return "Hangi departmanı sorduğunu anlayamadım."
        members = [a for a in kayit.AGENTS_LIST if a.dept == d]
        return f"{dep.ad} ekibi: " + "; ".join(f"{a.ad} ({ag[a.id]['status']})" for a in members) + "."
    if q.startswith("ajan") or hedef:
        a = find_agent(hedef or soru)
        if a is None:
            return "Hangi ajanı sorduğunu anlayamadım."
        s = ag[a.id]
        if s["status"] in ("idle", "done"):
            last = f" Son işi: {s['last_result'][:120]}" if s.get("last_result") else ""
            return f"{a.ad} şu an boşta.{last}"
        return f"{a.ad} şu an: {s['step'] or s['status']} (durum {s['status']}, görev {s['task_id']})."
    if q.startswith("dagilim") or "dagit" in q:
        ts = snap["gorevler"] or snap["gecmis"]
        if not ts:
            return "Dağıtılmış bir görev yok."
        t = ts[0]
        by: dict = {}
        for s in t["steps"]:
            by.setdefault(kayit.AGENTS[s["agent"]].ad, []).append(s["title"])
        return f"\"{t['title']}\" işini {len(by)} ajana dağıttım: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in by.items()) + "."
    if q.startswith("gelisim") or q.startswith("evrim") or "gelistirme" in q:
        evo = [t for t in snap["gorevler"] + snap["gecmis"] if t["kind"] in ("evrim", "onarim") or t["kind"].startswith("evrim")]
        inc = snap["olaylar"][:5]
        if not evo and not inc:
            return "Henüz kendini geliştirme ya da onarım görevi çalışmadı."
        parts = []
        for t in evo[:3]:
            plan_ = next((s for s in t["steps"] if s["action"] in ("gelistirme_plani", "onarim_ozeti") and s.get("ozet")), None)
            parts.append(f"\"{t['title']}\" {t['state']}" + (f": {plan_['ozet'][:120]}" if plan_ else ""))
        if inc:
            parts.append("Hata kayıtları: " + ", ".join(f"{i['signature'][:50]} ({i['state']})" for i in inc[:3]))
        return "Geliştirme sonuçları: " + "; ".join(parts) + ". Ana koda yalnız senin onayınla uygulanır."
    if q.startswith("uyari") or q.startswith("proaktif"):
        w = (snap.get("v9") or {}).get("uyarilar") or []
        return ("Uyarılar: " + " ".join(w)) if w else "Şu an önemli bir uyarı yok."
    if q.startswith("api_ag") or q.startswith("apiler") or q == "api":
        a = (snap.get("v9") or {}).get("api_ag") or {}
        off = a.get("devre_disi") or []
        return (f"Ücretsiz API ağı: {a.get('api_sayisi', 0)} API, {a.get('yetenek_sayisi', 0)} yetenek, ücretli API {a.get('ucretli', 0)}. "
                f"Son canlı test {a.get('son_test_basarili', 0)}/{a.get('son_test_toplam', 0)} başarılı, bugün {a.get('bugun_cagri', 0)} çağrı."
                + (f" Geçici devre dışı: {', '.join(off)}." if off else ""))
    if q.startswith("butce") or "api" in q or "kota" in q:
        u = snap["butce"]
        wait = f" Kota beklemesi: {u['kota_bekleme_s']} sn." if u.get("kota_bekleme_s") else ""
        return (f"Bugün ölçülen Gemini metin çağrısı: toplam {u['gemini_tum']}, ajan sistemi {u['gemini_neural']}/{u['gunluk_sinir']}."
                f" Ücretli harcama 0 TL (bütçe {u['ucretli_tl']} TL).{wait} Sesli Gemini Live bu sayıya dahil değil.")
    if q.startswith("gecmis"):
        h = snap["gecmis"][:5]
        if not h:
            return "Geçmiş görev yok."
        return "Son görevler: " + "; ".join(f"{t['title']} — {t['state']} ({_ago(t['ended'] or t['created'])})" for t in h) + "."
    if q.startswith("onay"):
        p = snap["onaylar"]
        if not p:
            return "Bekleyen onay yok."
        return "Bekleyen onaylar: " + "; ".join(f"{x['id']}: {x['summary'][:100]}" for x in p[:3]) + "."
    c = snap["sayaclar"]
    cur = snap["gorevler"][0] if snap["gorevler"] else None
    return (f"Neural V9: {c['toplam_birim']} birim, {c['aktif_ajan']} aktif ajan, bugün {c['tamamlanan_bugun']} görev tamamlandı, "
            f"durum {c['genel_durum']}." + (f" Şu anki görev: {cur['title']} (%{int(cur['progress'] * 100)})." if cur else ""))


def neural_gorev(hedef: str = "", oncelik: int = 3, **_) -> str:
    hedef = (hedef or "").strip()
    if len(hedef) < 4:
        return "Görevi biraz daha açık söyler misin?"
    r = _engine().submit(hedef, origin="ses", priority=oncelik or 3)
    if not r.get("ok"):
        if r.get("basit"):
            return "Bu basit bir istek; ajan ekibi gerekmiyor, doğrudan sen cevap ver ya da ilgili aracı kullan."
        return r.get("mesaj") or "Görev başlatılamadı."
    agents = {s.split(" → ")[-1] for s in r["adimlar"]}
    return (f"Görev ekibe verildi: {r['baslik']} ({r.get('v9_ad') or r['mod']} modu, {len(agents)} ajan). "
            "Bitince haber vereceğim. Başka bir araç çağırma; kullanıcıya yalnız bunu kısaca söyle.")


def neural_kontrol(islem: str = "", gorev: str = "", **_) -> str:
    e = _engine()
    i = _fold(islem)
    tid = gorev or None
    if i.startswith("duraklat"):
        return e.pause(tid)
    if i.startswith(("devam", "surdur", "kaldig")):
        if e.estopped:
            return e.release()
        r = e.resume(tid)
        return r if "sürüyor" in r else e.retry_failed(tid)
    if i.startswith("iptal"):
        return e.cancel(tid)
    if i.startswith(("hepsini", "tum", "butun")):
        return e.pause_all()
    if i.startswith("acil"):
        return e.emergency_stop()
    if i.startswith("yeniden"):
        return e.retry_failed(tid)
    if i.startswith(("geri", "geri_al")):
        import onay
        cands = [x for x in e.incidents.listing(50) if x.get("state") in ("aktarildi", "dogrulandi")]
        if not cands:
            return "Geri alınacak (JARVIS'in uyguladığı) bir düzeltme yok."
        c = next((x for x in cands if x["id"] == gorev), cands[0])
        return onay.request("neural_geri_al", {"id": c["id"]}, f"\"{c['signature'][:100]}\" düzeltmesi ana koddan geri alınsın mı?")
    if i.startswith(("onayla", "reddet")):
        pend = e.approvals.pending()
        if not pend:
            return "Bekleyen onay yok."
        aid = gorev if gorev.startswith("onay-") else pend[0]["id"]
        p = next((x for x in pend if x["id"] == aid), pend[0])
        if i.startswith("reddet"):
            return e.decide(p["id"], False, "ses")
        import onay
        return onay.request("neural_onay", {"id": p["id"], "yes": True}, f"\"{p['summary'][:140]}\" — onaylıyor musun?")
    return "Ne yapmamı istediğini anlayamadım (duraklat, devam, iptal, hepsini durdur, acil durdur, yeniden dene, onayla, geri al)."


def neural_geri_al(id: str = "", confirmed: bool = False, **_) -> str:  # noqa: A002
    """Yalnız onay.confirm (duyulan 'evet') çağırır: JARVIS'in uyguladığı yamayı geri alır."""
    if not confirmed:
        return "Geri alma yalnız kullanıcının açık 'evet'iyle yapılır; işlem yapılmadı."
    return _engine().rollback(id, "ses")


def neural_onay(id: str = "", yes: bool = False, confirmed: bool = False, **_) -> str:  # noqa: A002
    """Yalnız onay.confirm (duyulan 'evet') çağırır; modelden gelen çağrıda confirmed=True olamaz (araclar.run atar)."""
    if not confirmed:
        return "Onay yalnız kullanıcının açık 'evet'iyle verilir; işlem yapılmadı."
    return _engine().decide(id, bool(yes), "ses")


_S = "STRING"
DECLARATIONS = [
    {"name": "neural_ac", "description": "Neural System V9 (ajan/sinir sistemi) ekranını açar; 'stüdyo ekibini göster', 'hata alan ajanları göster' gibi odak verilebilir.",
     "parameters": {"type": "OBJECT", "properties": {"odak": {"type": _S, "description": "departman, ajan, 'hatalar' ya da 'geçmiş' (boş olabilir)"}}}},
    {"name": "neural_durum", "description": "Ajan sisteminin ANLIK GERÇEK durumu ('kendini analiz et/sorunlarını bul' ve yazılım sağlık kontrolü için DEĞİL: onlar neural_gorev). soru: aktif | hatalar | neden (görev neden başarısız) | ajan (hedef=ajan adı) | dagilim (işi hangi ajanlara dağıttın) | butce (bugünkü API kullanımı) | gelisim (geliştirme/onarım sonuçları) | uyari | apiler (ücretsiz API ağı) | gecmis | onaylar | dept | genel.",
     "parameters": {"type": "OBJECT", "properties": {"soru": {"type": _S}, "hedef": {"type": _S, "description": "ajan/departman adı"}}}},
    {"name": "neural_gorev", "description": "Kullanıcı ajan ekibine çok adımlı iş verdiğinde çağır: 'bu konuyu derinlemesine araştır', 'kendini analiz et ve geliştirebileceğin yerleri bul', 'sistemindeki hataları tespit et ve çözüm geliştir', 'yazılımın sağlığını kontrol et', 'yeni ücretsiz API'ler araştır ve test et', 'ekiple piyasa analizi'. Basit soru, Reels/Shorts/kanal videosu ve animasyon dizisi isteklerinde ÇAĞIRMA (kendi araçları var).",
     "parameters": {"type": "OBJECT", "properties": {"hedef": {"type": _S, "description": "kullanıcının istediği iş"}, "oncelik": {"type": "INTEGER", "description": "1 acil - 5 düşük"}}, "required": ["hedef"]}},
    {"name": "neural_kontrol", "description": "Ajan görevlerini yönetir. islem: duraklat | devam (kaldığın yerden) | iptal | hepsini_durdur | acil_durdur | yeniden_dene | onayla | reddet | geri_al (JARVIS'in uyguladığı son düzeltmeyi geri al).",
     "parameters": {"type": "OBJECT", "properties": {"islem": {"type": _S}, "gorev": {"type": _S, "description": "görev ya da onay kimliği (boşsa en son)"}}, "required": ["islem"]}},
]
HANDLERS = {"neural_ac": neural_ac, "neural_durum": neural_durum, "neural_gorev": neural_gorev,
            "neural_kontrol": neural_kontrol, "neural_onay": neural_onay, "neural_geri_al": neural_geri_al}
