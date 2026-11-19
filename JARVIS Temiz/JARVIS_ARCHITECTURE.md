# JARVIS — Mimari (kısa harita; ayrıntı CLAUDE.md)

```
JARVIS.bat → baslat.py (koruyucu başlatıcı) → jarvis.py
jarvis.py
 ├─ Core (asyncio thread): mikrofon → yanki.py(AEC) → Gemini Live (v1alpha, gemini-3.8-live) → Speaker → hoparlör
 │    BargeDetector/BargeGate (söz kesme), watchdog, yeniden bağlanma, araç çağrıları → router.dispatch → araclar.HANDLERS
 └─ App (tkinter ana thread): canvas HUD (çekirdek, sol sistem halkaları, sağ bağlantı paneli, harita, kripto) + alt çubuk
      └─ panel/ (ControlPanel): AYARLAR menüsü + HoloWindow (sağ pencere) + 13 modül (m_*.py), TASKS (arka plan işleri)
Araçlar (Gemini'nin çağırdığı): araclar.py (open_app/open_website/web_lookup) + hafiza/bellek, kamera, kripto, hava, konum, pc, reels, shorts,
  studio.voice, panel_arac, arastirma, ekran, notlar (hatırlatıcı)
Veri: %APPDATA%\JARVIS Temiz\ (anahtar.dpapi, ayarlar.json, bellek.db, hafiza.json, notlar.json, jarvis.log, yedek\, studio_cache\)
```

| Katman | Dosyalar | Not |
|---|---|---|
| Ses/Beyin | `jarvis.py` (Core, Speaker, live_config), `yanki.py`, `modeller.py`, `kamera.py` | **Dokunulmaz** (gecikme/stabilite) |
| Hafıza | `bellek.py` (SQLite+FTS5), `hafiza.py` (eski JSON), `bellek_ui.py` | Konuşma sırasında ağ çağrısı yok |
| PC | `pc.py`, `router.py` (onay/engel politikası, performans günlüğü), `onay.py`, `sistem.py` | Riskli işler onay ister |
| Araştırma | `arastirma.py`, `ekran.py`, `kripto.py`, `kripto_analiz.py`, `hava.py`, `konum.py` | Yalnız Gemini |
| Video | `studio/` (asr, signals, vision, scoring, meta, edit, captions, pipeline, ui, voice), `shorts.py`, `reels.py` | Yayınlama yok |
| Dayanıklılık | `baslat.py`, `saglamlik.py`, `yedek.py` | Tek kopya, kancalar, bozuk dosya kurtarma, günlük yedek |
| Arayüz | `panel/hud.py` (FX, HoloWindow, anim), `panel/viz.py`, `panel/kit.py`, `panel/theme.py`, `panel/shell.py`, `panel/m_*.py`, `sesler.py` (UI sesleri) | tkinter canvas |
| Test | `tests/` (unittest), `TEST_CALISTIR.bat` | Ortam değişkenleri testleri gerçek veriden yalıtır |

Veri akışı kuralları: panel modülleri `import jarvis` yapmaz (`__main__` çift yüklenir); Core'a `app.core`, ayarlara `app.settings` ile erişir.
Panel→UI iş parçacığı: uzun işler `panel.tasks.TASKS` ile arka planda, geri çağrılar `pump()` ile ana thread'de.
