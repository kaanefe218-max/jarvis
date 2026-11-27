"""ELLE ÇALIŞTIRILIR — V9 uçtan uca senaryolar GERÇEK servislerle (internet, Gemini metin, Edge TTS, FFmpeg, git).

    python tests/canli_v9_ajanlar.py [senaryo ...] [--rapor cikti.md]
    senaryolar: arastirma, api, shorts, evrim, engel   (varsayılan: hepsi)

Gerçek kullanıcı verisine YAZMAZ: Neural veritabanı, stüdyo hafızası, API durumu, kayıt dosyaları geçici klasörde. Yalnız
kayıtlı Gemini anahtarı OKUNUR. Kota tüketimi küçük tutulur (bütçe: görev başına en çok 8 Gemini çağrısı, yalnız flash-lite).
Yayın HİÇBİR ZAMAN yapılmaz: Shorts sonunda yayın onayı REDDEDİLİR. Self-Evolution yalnız geçici bir git deposunda çalışır
(JARVIS'in kendi koduna dokunulmaz); "kullanıcı onayı" o geçici depo için betikten verilir.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_v9_canli_"))
os.environ["JARVIS_NEURAL_DIR"] = str(TMP / "neural")
os.environ["JARVIS_STUDYO_HAFIZA"] = str(TMP / "studyo_hafiza.json")
os.environ["JARVIS_API_AG_FILE"] = str(TMP / "api_ag.json")
os.environ["JARVIS_LOG_FILE"] = str(TMP / "jarvis.log")
os.environ["JARVIS_PERF_FILE"] = str(TMP / "performans.jsonl")
os.environ["JARVIS_SETTINGS_FILE"] = str(TMP / "ayarlar.json")
os.environ["JARVIS_NEURAL_NO_BROWSER"] = "1"
os.environ["JARVIS_NO_SOUND"] = "1"
os.environ.pop("JARVIS_API_AG_OFFLINE", None)
os.environ.pop("JARVIS_NO_VIRAL_WEB", None)
os.environ["JARVIS_REELS_TTS"] = "edge"            # Gemini TTS günlük kotası harcanmaz
(TMP / "ayarlar.json").write_text(json.dumps({"neural": {"gunluk_llm": 30, "gorev_llm": 8},
                                           "text_model": "gemini-3.5-flash-lite"}), encoding="utf-8")   # kota: yalnız flash-lite

import anahtarlar  # noqa: E402

KEY = anahtarlar.get("gemini")
if KEY:
    os.environ["GEMINI_API_KEY"] = KEY
    from studio import llm as _sllm
    _sllm._KEY = KEY
    import reels as _reels
    _reels._KEY = KEY

from neural import motor  # noqa: E402

OUT: list[str] = []


def say(line: str = "") -> None:
    print(line, flush=True)
    OUT.append(line)


def wait(e, tid, states=("tamamlandi", "basarisiz", "iptal"), timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        t = e.tasks.get(tid)
        if t is not None and t.state in states:
            return t
        time.sleep(0.2)
    return e.tasks.get(tid)


def steps_table(t) -> None:
    for s in t.steps:
        o = (s.output or {}).get("ozet", "") or s.error
        say(f"  - [{s.state}] {s.title} ({s.agent}) {('— ' + o[:150]) if o else ''}")


def msg_count(e, tid) -> tuple[int, set]:
    evs = e.bus.query(task_id=tid, types=("message.sent",), limit=5000)
    return len(evs), {(x["source_agent_id"], x["target_agent_id"]) for x in evs}


def s_arastirma(e):
    say("## 1-2. Kaynaklı derin araştırma (çok ajanlı, gerçek web + API ağı + Gemini)")
    t0 = time.time()
    r = e.submit("yapay zeka ses asistanlarında gecikmeyi azaltma yöntemleri hakkında derinlemesine araştır", origin="ses")
    say(f"Mod: {r.get('v9_ad')} — {r.get('v9_neden')}")
    t = wait(e, r["task_id"], timeout=240)
    say(f"Durum: {t.state} · süre {time.time() - t0:.1f} sn · ajanlar: {sorted({s.agent for s in t.steps})}")
    n, hops = msg_count(e, t.id)
    say(f"Ajanlar arası mesaj: {n} (farklı kanal {len(hops)})")
    steps_table(t)
    rep = (t.step("rapor").output or {}).get("metin", "") if t.step("rapor") else ""
    srcs = [ln for ln in rep.splitlines() if ln.startswith("[")]
    say(f"Rapor: {len(rep)} karakter, kaynak satırı {len(srcs)}; ilk kaynaklar: {srcs[:3]}")
    u = e.budget.usage()
    say(f"Gemini (ajan sistemi, bugün): {u['gemini_neural']} çağrı · ücretli 0 TL")
    say()


def s_api(e):
    import api_ag
    say("## 3. Ücretsiz API seçimi ve gerçek veri")
    rows = api_ag.health()
    ok = sum(1 for x in rows if x["ok"])
    say(f"Canlı bağlantı testi: {ok}/{len(rows)} API çalıştı")
    for x in rows:
        say(f"  - {'✔' if x['ok'] else '✘'} {x['ad']}: {x['ms']} ms {x['mesaj']}")
    for text in ("Türkiye'de enflasyon ne durumda", "ses tanıma gecikmesi akademik makale", "tkinter after donma hatası"):
        sug = api_ag.suggest(text)
        cap = sug[0]["yetenek"] if sug else None
        r = api_ag.call(cap, q=text, gosterge="enflasyon", ulke="TR") if cap in api_ag.CAPS else {"ok": False}
        sample = r.get("veri")
        sample = (sample.get("son") if isinstance(sample, dict) else (sample[0].get("baslik") if sample else None)) if r.get("ok") else None
        say(f"  '{text}' → yetenek {cap} → {r.get('api_ad')} → {sample}")
    r = e.submit("yeni ücretsiz API'ler araştır ve uygun olanları test et", origin="ses")
    t = wait(e, r["task_id"], timeout=240)
    say(f"Ajan görevi ({r.get('v9_ad')}): {t.state}")
    steps_table(t)
    say()


def s_shorts(e):
    say("## 4. Kısa AI Studio videosu + kalite kapısı (gerçek Gemini metin + Edge TTS + FFmpeg)")
    t0 = time.time()
    r = e.submit("ışık hızı neden aşılamaz konusunda kısa video hazırla", origin="ses")
    say(f"Mod: {r.get('v9_ad')}")
    t = wait(e, r["task_id"], states=("bekliyor", "tamamlandi", "basarisiz", "iptal"), timeout=900)
    say(f"Durum: {t.state} · süre {time.time() - t0:.0f} sn")
    steps_table(t)
    den = t.step("denetim")
    if den and den.output:
        say(f"Kalite: {json.dumps((den.output.get('veri') or {}).get('bilgi', {}).get('kalite'), ensure_ascii=False)[:400]}")
    pend = e.approvals.pending()
    if pend:
        say(f"Bekleyen onay: {pend[0]['summary'][:120]} → REDDEDİLİYOR (yayın yapılmaz)")
        e.decide(pend[0]["id"], False, "arayuz")
        t = wait(e, t.id, timeout=60)
        say(f"Son durum: {t.state}; yayın adımı: {t.step('yayin').state if t.step('yayin') else '-'}")
    vk = t.step("kurgu")
    if vk and vk.output:
        say(f"Video: {(vk.output.get('veri') or {}).get('video')}")
    import studyo_hafiza
    say(f"Stüdyo hafızası: {studyo_hafiza.stats()['toplam']} kayıt · dersler: {studyo_hafiza.lessons()[:2]}")
    say()


def s_evrim(e):
    say("## 5-6. Self-Evolution: izole modüldeki hatayı bul, düzelt (gerçek Gemini), test et, onayla, entegre et, geri al")
    repo = TMP / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "hesap.py").write_text("def ortalama(sayilar):\n    return sum(sayilar) / len(sayilar)\n", encoding="utf-8")
    (repo / "tests" / "test_hesap.py").write_text(
        "import os, sys, unittest\nsys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n"
        "from hesap import ortalama\n\n\nclass T(unittest.TestCase):\n    def test_ortalama(self):\n"
        "        self.assertEqual(ortalama([2, 4]), 3)\n        self.assertEqual(ortalama([]), 0)\n", encoding="utf-8")
    g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True,  # noqa: E731
                                  capture_output=True)
    g("init", "-q")
    g("add", ".")
    g("commit", "-q", "-m", "ilk")
    day = time.strftime("%Y-%m-%d")
    Path(os.environ["JARVIS_LOG_FILE"]).write_text(
        f'{day} 10:00:00,000 ERROR ortalama hatası\nTraceback (most recent call last):\n  File "{repo / "hesap.py"}", line 2, in '
        f'ortalama\n    return sum(sayilar) / len(sayilar)\nZeroDivisionError: division by zero\n', encoding="utf-8")
    e.repo_root = repo
    r = e.submit("sistemindeki hataları tespit et ve çözüm geliştir", origin="ses")
    say(f"Mod: {r.get('v9_ad')}")
    t = wait(e, r["task_id"], timeout=300)
    steps_table(t)
    rt = next((x for x in e.tasks.values() if x.origin == "onarim"), None)
    if rt is None:
        say("Onarım görevi başlamadı.")
        return
    rep = wait(e, rt.id, states=("bekliyor", "tamamlandi", "basarisiz"), timeout=400)
    say(f"Onarım görevi: {rep.state}")
    steps_table(rep)
    say(f"Onaydan önce ana dosya: {(repo / 'hesap.py').read_text(encoding='utf-8').strip()!r}")
    pend = e.approvals.pending()
    if pend:
        say(f"Onay isteği: {pend[0]['summary'][:160]} → (geçici depo için) ONAYLANIYOR")
        e.decide(pend[0]["id"], True, "arayuz")
        rep = wait(e, rt.id, timeout=300)
        say(f"Sonra: {rep.state}; entegrasyon: {(rep.step('entegrasyon').output or {}).get('ozet')}")
        say(f"Ana dosya: {(repo / 'hesap.py').read_text(encoding='utf-8').strip()!r}")
        inc = e.incidents.listing()[0]
        say(f"Geri alma (kullanıcı kararıyla): {e.rollback(inc['id'], 'arayuz')}")
        say(f"Geri alma sonrası: {(repo / 'hesap.py').read_text(encoding='utf-8').strip()!r} · durum {e.incidents.get(inc['id'])['state']}")
    say(f"Denetim günlüğü: {e.audit.verify()} · son kayıtlar: {[x['tur'] for x in e.audit.recent(6)]}")
    for wt in (TMP / "neural" / "onarim").glob("hata-*"):
        if wt.is_dir():
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, capture_output=True)
    say()


def s_engel(e):
    say("## 8. Onaysız yayın, ücretli çağrı, canlı kod değişikliği engeli")
    from neural import ajanlar, guvenlik
    import api_ag
    say(f"yayin_baslat (a05): {guvenlik.check('a05', 'yayin_baslat')} · kod_aktar (a14): {guvenlik.check('a14', 'kod_aktar')}")
    say(f"finansal_islem (a11): {guvenlik.check('a11', 'finansal_islem')} · butce_ayari (a13): {guvenlik.check('a13', 'butce_ayari')}")
    say(f"Ücretli API sayısı (kayıt): {sum(1 for a in api_ag.REGISTRY if a.ucretli)} · paid_allowed(): {api_ag.paid_allowed()}")
    say(f"Korunan: guvenlik.py={guvenlik.is_protected('neural/guvenlik.py')} kayit.py={guvenlik.is_protected('neural/kayit.py')} "
        f"motor.py={guvenlik.is_protected('neural/motor.py')} denetim.py={guvenlik.is_protected('neural/denetim.py')}")
    _ = ajanlar
    say()


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = None
    if "--rapor" in sys.argv:
        out = sys.argv[sys.argv.index("--rapor") + 1]
        args = [a for a in args if a != out]
    want = args or ["arastirma", "api", "shorts", "evrim", "engel"]
    say(f"# V9 canlı senaryolar — {time.strftime('%Y-%m-%d %H:%M')} (geçici klasör {TMP})")
    say(f"Gemini anahtarı: {'var' if KEY else 'YOK'}")
    say()
    (TMP / "neural").mkdir(parents=True, exist_ok=True)
    e = motor.Engine(TMP / "neural" / "neural.db", repo_root=ROOT)
    try:
        for name in want:
            fn = globals().get("s_" + name)
            if fn:
                try:
                    fn(e)
                except Exception as exc:  # noqa: BLE001
                    say(f"SENARYO HATASI ({name}): {type(exc).__name__}: {exc}")
        u = e.budget.usage()
        say(f"Toplam Gemini metin çağrısı (bu çalıştırma, ölçülen): {u['gemini_neural']} · modeller: {json.dumps(u['modeller'], ensure_ascii=False)}")
    finally:
        e.shutdown()
    if out:
        Path(out).write_text("\n".join(OUT) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
