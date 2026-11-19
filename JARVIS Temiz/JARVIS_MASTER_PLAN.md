# JARVIS — Ana Plan

Amaç: çalışan JARVIS'i **bozmadan** en akıllı, hızlı, güvenilir, sinematik ve kullanışlı kişisel asistana dönüştürmek.
Rastgele özellik yığmak hedef değil; her iş ölçülebilir fayda üretmeli ve testle doğrulanmalı.

## Değişmez kurallar
1. **Gemini tek beyin.** Ollama/yerel LLM yok (`tests/test_gemini_only.py` geri gelmesini engeller).
2. **Canlı ses altyapısına (Gemini Live: `Core`, `Speaker`, `BargeDetector`, `yanki.py`, VAD ayarları) dokunma.** Gecikmeyi artıracak değişiklik yok.
3. **Merkez çekirdek** (`_draw_film_core`, `_core_hud`) aynen kalır.
4. Çalışan modüller (hava, harita/konum, Shorts/Studio, Reels, kripto, hafıza, PC kontrolü) bozulmaz; yeni iş eskisinin testlerini geçirmeli.
5. API anahtarı DPAPI ile şifreli kalır; asla loglanmaz/yedeklenmez.
6. Onay gerektirenler (kalıcı silme, mesaj/e-posta, yayınlama, ödeme/finansal işlem, ücretli API, güvenlik ayarı) kullanıcıdan açık onay ister; onaysız yapılmaz, `JARVIS_NEXT_TASKS.md`'de "Onay bekliyor" diye kalır.
7. Yeni bağımlılık yalnızca gerçekten gerekliyse; ücretli servis yok.
8. Doğrulanmayan şey "başarılı" yazılmaz. Gerçek mikrofon/ekran/donanım gerektirenler `tests/EVDE_YAPILACAK_TESTLER.md`'de.

## Çalışma düzeni
- Kararlı dal: `fix/akici-konusma`. `gelistirme/otonom` kullanıcı onayıyla ona birleştirildi (etiket `kararli-2026-11-19-otonom`). Önceki kararlı: `kararli-2026-11-19-holografik`.
  Yeni işler için `gelistirme/<konu>` dalı aç; geri dönüş: ilgili etikete `git checkout`.
- Her iş: incele → küçük değişiklik → ilgili test → tam paket (`python -m unittest discover -s tests`) → commit → bu belgeleri güncelle.
- Aynı başarısız girişim 3 kez denenir; sonra `JARVIS_KNOWN_ISSUES.md`'ye yazılır, başka işe geçilir.
- Her 3 görevde bir kalite denetimi (tekrar kod, gereksiz API çağrısı, bloke işlem, ölü buton, bağımlılık, güvenlik).

## Öncelikler ve durum (2026-11-19 denetimi)
| Öncelik | Alan | Durum |
|---|---|---|
| A | Zekâ ve hafıza | **Büyük ölçüde tamam**: SQLite+FTS5 hafıza, profil, konuşma özeti çıkarımı, düzeltme/silme/geri alma, görev/proje takibi, hafıza paneli + düğüm ağı. Eksik: anlamsal (embedding) arama (ücretsiz katmanda API maliyeti → ertelendi) |
| B | Bilgisayar kontrolü | **Tamam** (pencere, uygulama, ses, klavye/fare, Chrome kısayolları, Spotify, dosya, ekran görüntüsü, izinli komutlar, onay/engel politikası). Eksik: çok adımlı doğrulamalı otomasyon (`pc_do` tek adım), gerçek donanım testi |
| C | Araştırma ve ajanlar | **Kısmen**: araştırma (atıflı rapor), görev yöneticisi (iptal/ilerleme), araç yönlendirici, ekran analizi var. **Eksik: otonom görev motoru** ("Otonom Görevler" panelinde kullanılamıyor olarak duruyor) |
| D | YouTube Shorts | **Çalışıyor** (analiz, 3 alternatif, kadraj, altyazı, loudnorm, meta, önizleme). Eksik/iyileştirilebilir: render çıktı doğrulaması otomatik testi, lisans/izin hatırlatması |
| E | Ek araçlar | Kripto analizi (CoinGecko, SMA/EMA/RSI/MACD), hatırlatıcılar, sistem performansı, log analizi, modül yöneticisi **var**. Eksik: planlı otomasyonlar. Finansal işlem **yapılmaz** |
| UI | Sinematik arayüz | Holografik pencere sistemi + modül görselleri + efekt kalitesi **tamam**. Eksik: **arayüz ses efektleri**, Studio/Hafıza ayrı pencerelerinin holografik görünümü |
| Test | Otomasyon | 279 test. Eksik: tüm modüller import/derleme testi, buton-bağlantı denetimi, otomatik kaynak/bellek sızıntı testi |

Ayrıntılı sıralı iş listesi: `JARVIS_NEXT_TASKS.md`. İlerleme günlüğü: `JARVIS_PROGRESS.md`.
