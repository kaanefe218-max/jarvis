# JARVIS — Mimari (kısa harita; ayrıntı CLAUDE.md)

```
JARVIS.bat → baslat.py (koruyucu başlatıcı) → jarvis.py
jarvis.py
 ├─ Core (asyncio thread): mikrofon → yanki.py(AEC) → Gemini Live (v1alpha, gemini-3.8-live) → Speaker → hoparlör
 │    BargeDetector/BargeGate (söz kesme), watchdog, yeniden bağlanma, araç çağrıları → router.dispatch → araclar.HANDLERS
 └─ App (tkinter ana thread): canvas HUD (çekirdek, sol sistem halkaları, sağ bağlantı paneli, harita, kripto) + alt çubuk
      └─ panel/ (ControlPanel): AYARLAR menüsü + HoloWindow (sağ pencere) + 14 modül (m_*.py), TASKS (arka plan işleri)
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

## V9 katmanları (2026-11-27, MASTER DEVELOPMENT PROTOCOL V9)
```
Gemini Live (ses, DEĞİŞMEDİ) ──araç çağrısı──► router.dispatch ──► araclar.HANDLERS
        │                                          └─ router.OBSERVERS ─► neural/kopru.py (araç → yetenek sahibi ajan)
        └─ neural_gorev / neural_durum / neural_kontrol (neural/ses.py)
                     │
             neural/plan.py ── zeka.select_mode ─► FAST | DEEP | MULTI | EVOLUTION (gerekçeli)
                     │  (deterministik şablonlar: araştırma, finans, shorts, yazılım, evrim, api, dizi, onarım)
             neural/motor.py (Agent Orchestrator + Task Manager + Checkpoint) ── Resource Manager (zeka.resources_ok)
                     │  her adım: ajan (kayit.py, 22 + Core) → eylem (ajanlar.py, eylem_v9.py, onarim.py)
                     │  araç yalnız Ctx.tool → guvenlik.check (Permission Manager) → butce (Budget Manager)
                     ├─ api_ag.py (API Registry + Tool Router: 16 ücretsiz API, önbellek, yedek, devre kesici)
                     ├─ ortak.py (Memory/Knowledge Base: doğrulanmış, çözüm, deneyim) · bellek.db (kullanıcı, salt okunur)
                     ├─ olay.py (Event Bus) ──► denetim.py (Audit Logger, zincirli) · sunucu.py/web (Sistem ekranı)
                     └─ evrim.py + onarim.py (Self-Evolution: analiz → öncelik → izole onarım → önce/sonra → onay → entegrasyon → geri alma)
Studio/Reels/Dizi (motorlar DEĞİŞMEDİ) ──OBSERVERS(start/phase/end+dosya)──► kopru ──► studyo_kalite (Evaluation Engine) ──► studyo_hafiza
```
| Katman | Dosyalar | Korunur mu (Self-Evolution değiştiremez) |
|---|---|---|
| Güvenlik/onay/bütçe/denetim | `neural/guvenlik.py`, `onay.py`, `neural/butce.py`, `neural/denetim.py`, `neural/motor.py` (acil durdurma), `neural/kayit.py` (izinler), `neural/ajanlar.py` (Ctx.tool) | EVET |
| Zekâ/plan | `neural/zeka.py`, `neural/plan.py`, `neural/ses.py` | EVET |
| API ağı | `api_ag.py` | EVET (ücretli API kapısı içerir) |
| Üretim kalitesi/hafıza | `studyo_kalite.py`, `studyo_hafiza.py` | hayır (onarılabilir) |
