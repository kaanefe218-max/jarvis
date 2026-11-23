"""JARVIS arayuzunun TUM sayfalarinin ekran goruntusunu alir (tasarim icin). Elle calistir:
    python tasarim\\ekran_al.py [cikti_klasoru]
- Gercek kullanici verisine DOKUNMAZ: tum dosyalar gecici klasore yonlendirilir, listeler ornek verilerle doldurulur.
- Pencereler GERCEK ekranda acilir (Tk yazilim cizimi ekran disi/PrintWindow ile dogru alinamiyor): calisirken ~1-2 dk
  JARVIS ekranin ustunde gorunur; dokunma. Goruntu PIL.ImageGrab ile alinir (DPI farkindaligi acik: gercek piksel).
- Mikrofon/Gemini/ag baglantisi baslatilmaz (App.start cagrilmaz).
"""
import ctypes
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tasarim_ornekleri"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
TMP = tempfile.mkdtemp(prefix="jarvis_ekran_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_BELLEK_PENDING", "bk.json"), ("JARVIS_PERF_FILE", "p.jsonl"),
             ("JARVIS_PCLOG_FILE", "l.jsonl"), ("JARVIS_SETTINGS_FILE", "a.json"), ("JARVIS_PANEL_STATE", "panel.json"),
             ("JARVIS_LOG_FILE", "j.log"), ("JARVIS_ANAHTAR_FILE", "ak.dpapi"), ("JARVIS_GEMINI_KEY_FILE", "gk.dpapi"),
             ("JARVIS_ANAHTAR_DURUM_FILE", "durum.json"), ("JARVIS_AJAN_FILE", "ajan.json"),
             ("JARVIS_NOTLAR_FILE", "notlar.json"), ("JARVIS_YEDEK_DIR", "yedek")):
    os.environ[k] = os.path.join(TMP, v)
for k in ("JARVIS_BELLEK_NO_WORKER", "JARVIS_COKLU", "JARVIS_NO_SOUND", "JARVIS_NO_SCHEDULER", "JARVIS_NO_ANIM"):
    os.environ[k] = "1"
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)      # gercek piksel (Windows olcekleme 'sanal' koordinat vermesin)
except Exception:  # noqa: BLE001
    pass
import tkinter as tk  # noqa: E402


def grab(widget):
    """Pencerenin ekrandaki goruntusu (en uste getirilir; gercek ekrandan alinir)."""
    from PIL import ImageGrab
    top = widget.winfo_toplevel()
    top.lift()
    try:
        top.attributes("-topmost", True)
    except tk.TclError:
        pass
    for _ in range(4):
        widget.update()
        time.sleep(0.08)
    x, y, w, h = widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()
    return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB")


SAVED = []


def save(img, name):
    p = OUT / f"{name}.png"
    img.save(p)
    SAVED.append((name, img.size))
    print(f"{name}.png  {img.size[0]}x{img.size[1]}", flush=True)


def seed():
    """Ornek veriler: bos ekranlar yerine gercekci listeler."""
    import bellek
    import notlar
    for text, kind, imp in (("Kaan kahveyi sade ve şekersiz içer", "preference", 4),
                            ("Kaan'ın JARVIS projesi: Türkçe sesli asistan, Gemini Live", "project", 5),
                            ("Akşam 8'de spor salonuna gidiyor", "fact", 3),
                            ("Reels için tonu 'makara' tercih ediyor", "preference", 3),
                            ("Annesinin doğum günü 14 Mart", "fact", 4),
                            ("Hafta sonu bisiklet turu planı", "note", 2),
                            ("Haftalık rapor cuma gününe kadar bitmeli", "task", 4)):
        bellek.save(text, kind, imp)
    try:   # API sekmesi icin sahte anahtarlar + dogrulama durumlari (gercek anahtar DEGIL)
        import anahtarlar
        for sid in ("finnhub", "alphavantage", "gnews", "tavily", "pexels", "youtube", "spotify_id"):
            anahtarlar.set_key(sid, "demo-anahtar-" + sid + "-1234")
        anahtarlar._write_status({
            "finnhub": {"state": "gecerli", "detail": "", "t": "23.11 01:40"},
            "alphavantage": {"state": "gecerli", "detail": "", "t": "23.11 01:40"},
            "gnews": {"state": "gecerli", "detail": "", "t": "23.11 01:40"},
            "tavily": {"state": "gecerli", "detail": "", "t": "23.11 01:40"},
            "pexels": {"state": "gecersiz", "detail": "Servis anahtarı reddetti (HTTP 401)", "t": "23.11 01:40"},
            "youtube": {"state": "gecersiz", "detail": "Google anahtarı geçersiz", "t": "23.11 01:40"},
            "spotify_id": {"state": "dogrulanamadi", "detail": "Spotify için Client ID ve Client Secret birlikte gerekir",
                           "t": "23.11 01:40"}})
    except Exception as exc:  # noqa: BLE001
        print("ornek anahtarlar eklenemedi:", exc)
    try:
        import datetime as dt
        notlar.add_note("Market: süt, yumurta, kahve")
        notlar.add_note("Toplantı fikirleri: yeni arayüz tasarımı")
        t = dt.datetime.now() + dt.timedelta(hours=2)
        notlar.set_reminder("İlaç saati", t.strftime("%H:%M"))
        notlar.add_event("Doktor randevusu", (dt.datetime.now() + dt.timedelta(days=1)).strftime("%Y-%m-%d 10:30"))
    except Exception as exc:  # noqa: BLE001
        print("ornek not/hatirlatma eklenemedi:", exc)


seed()
import jarvis  # noqa: E402

app = jarvis.App()
root = app.root
root.update()
root.lift()
root.attributes("-topmost", True)
root.update()
app._boot_done_at = time.monotonic() - 99
for k in app._boot:
    app._boot[k] = True


def pump(n=3, wait=0.15):
    for _ in range(n):
        try:
            app._tick_body()
        except Exception:  # noqa: BLE001
            pass
        app.draw()
        root.update()
        time.sleep(wait)


def say(kind, text):
    app.events.put(("text", (kind, text)))


# ---------------------------------------------------------------- ANA EKRAN (cekirdek + sohbet) durumlari
app.events.put(("model", "gemini-3.8-live"))
pump(4)
save(grab(root), "01_ana_ekran_hazir")
app.events.put(("status", "DİNLİYOR"))
say("user", "JARVIS, bugün hava nasıl olacak?")
pump(5)
save(grab(root), "02_ana_ekran_dinliyor")
app.events.put(("status", "KONUŞUYOR"))
say("jarvis", "Kanka bugün İstanbul'da hava parçalı bulutlu, 14 derece. Akşama doğru hafif yağmur olabilir, şemsiyeni al.")
say("sys", "⚙ Hava: İstanbul 14°C, parçalı bulutlu")
pump(6)
save(grab(root), "03_ana_ekran_konusuyor")
app.events.put(("status", "DÜŞÜNÜYOR"))
pump(4)
save(grab(root), "04_ana_ekran_dusunuyor")
app.events.put(("status", "DİNLİYOR"))
pump(3)

# ---------------------------------------------------------------- AYARLAR menusu + her modul (kontrol paneli)
panel = app.panel
if panel is not None:
    try:
        panel.toggle()                                   # AYARLAR dugmesi: acilir modul menusu
        pump(4, 0.3)
        save(grab(root), "05_ayarlar_acilir_menusu")
    except Exception as exc:  # noqa: BLE001
        print("menu hatasi:", exc)
    NAMES = {"home": "06_ana_sayfa", "chat": "07_gemini_sohbet", "memory": "08_hafiza_yonetimi",
             "pc": "09_bilgisayar_kontrolu", "screen": "10_ekran_analizi", "research": "11_internet_arastirmasi",
             "tasks": "12_otonom_gorevler", "shorts": "13_shorts_studyosu_paneli", "crypto": "14_kripto_analizi",
             "reminders": "15_hatirlaticilar", "system": "16_sistem_performansi", "apis": "17_api_anahtarlari",
             "settings": "18_ayarlar", "modules": "19_modul_yoneticisi"}
    for mid, name in NAMES.items():
        try:
            if mid == "apis":
                from panel.m_api import ApiModule
                ApiModule.AUTO_VERIFY = False
            panel.show(mid)
            pump(5, 0.3)
            if mid == "crypto":
                time.sleep(2.5)
                pump(3, 0.3)
            if mid == "system":
                time.sleep(1.5)
                pump(3, 0.3)
            save(grab(root), name)
        except Exception as exc:  # noqa: BLE001
            print("sayfa hatasi", mid, exc)
else:
    print("kontrol paneli yok")


# ---------------------------------------------------------------- ayri pencereler
def toplevels():
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]


def shoot_window(opener, name, wait=1.0):
    before = set(toplevels())
    try:
        opener()
    except Exception as exc:  # noqa: BLE001
        print("pencere acilamadi", name, exc)
        return
    pump(3, 0.3)
    time.sleep(wait)
    new = [w for w in toplevels() if w not in before]
    for i, w in enumerate(new):
        try:
            w.update()
            save(grab(w), name if i == 0 else f"{name}_{i + 1}")
        except Exception as exc:  # noqa: BLE001
            print("goruntu alinamadi", name, exc)
    for w in new:
        try:
            w.destroy()
        except Exception:  # noqa: BLE001
            pass


shoot_window(app.open_studio, "20_shorts_studyosu_penceresi")
shoot_window(app.open_memory, "21_hafiza_penceresi")
# Modal diyaloglar: acici bloklar; goruntuyu ic dongude (after) alip pencereyi kapatiyoruz
def snap_modal(name, opener, wait_ms=1400):
    before = set(toplevels())

    def _snap():
        new = [w for w in toplevels() if w not in before]
        if new:
            save(grab(new[0]), name)
            new[0].destroy()
        else:
            print("diyalog bulunamadi:", name)
    root.after(wait_ms, _snap)
    try:
        opener()
    except Exception as exc:  # noqa: BLE001
        print("diyalog hatasi", name, exc)


try:
    from panel import kit
    snap_modal("22_onay_penceresi", lambda: kit.confirm_dialog(
        root, "Dosya silinecek", "Masaüstündeki 'eski_rapor.docx' Geri Dönüşüm Kutusu'na taşınacak. Onaylıyor musun?", True))
    snap_modal("23_api_anahtari_sorma_penceresi", lambda: jarvis.ask_key(root, "Yeni anahtarı yapıştır. Eskisi silinir."))
    snap_modal("24_shorts_hazirla_penceresi", lambda: jarvis.ask_shorts(root))
except Exception as exc:  # noqa: BLE001
    print("diyaloglar alinamadi:", exc)

print("\nBitti:", len(SAVED), "goruntu ->", OUT)
os._exit(0)
