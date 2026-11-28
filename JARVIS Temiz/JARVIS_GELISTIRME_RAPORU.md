# JARVIS Otonom Geliştirme Raporu — 28 Kasım 2026

Dal: `gelistirme/otonom-gelistirme` (worktree `C:\Users\kaane\jarvis-calisma\otonom`), taban `0430e48`.
Geri dönüş: git etiketi `geri-donus-otonom-gelistirme-oncesi` (= 0430e48) + zip `%APPDATA%\JARVIS Temiz\yedek\otonom-gelistirme-oncesi.zip`
+ ayar yedeği `%APPDATA%\JARVIS Temiz\yedek\ayarlar.otonom-oncesi.json`. Ana dala birleştirme ve push YAPILMADI (inceleme bekliyor).

## Kısa özet
- En önemli sorun: JARVIS bazen kendi sesini kullanıcı sanıp cümlesini yarıda kesiyordu (28 Kasım gece kullanımında 2 kez).
  Artık böyle bir kesmede cevabı atmıyor; birkaç saniye bekleyip doğrulanmazsa kaldığı yerden devam ediyor. Gerçek araya girme
  eskisi gibi çalışıyor (gerçek Gemini ile denendi, iki araya girme de yakalandı).
- Google bağlantısı koptuktan sonra JARVIS gereksiz yere daha zayıf bir ses modeline (3.1) geçiyordu; düzeltildi, aynı modelle
  yeniden bağlanıyor.
- "Bugün ne yaptın?" sorusuna bu rapordan cevap veren salt okunur araç eklendi.

## Güncel durum
- Çalışma sürüyor. Aşağıdaki bölümler her adımda güncelleniyor.

## Envanter (kodda doğrulandı)
- Instagram / TikTok: YALNIZ "siteyi tarayıcıda aç" (`open_website`) ve Reels/Shorts video üretimi var. Yükleme, hesap ya da API
  entegrasyonu YOK.
- EVREN: VAR, proje dışında `%LOCALAPPDATA%\EVREN-Claude\` (MCP sunucusu `evren`, `evren_api.py`, ücret kapısı). Ücretsiz dönem
  2026-12-01'e kadar. `gorev_yurutucu.py` Claude limitinde EVREN'e geçebiliyor.
- Araya girme ayarı: kullanıcının `ayarlar.json`'unda `local_barge: true`, `barge_rule: "akilli"` (doğrulandı).

## Bulunan ve düzeltilen hatalar
1. Yanlış söz kesme (yankı) → cevabın kalanı kayboluyordu. Kanıt: `jarvis.log` 2026-11-28 02:42:18 ve 03:38:19
   ("kullanici sozu kesti … cevap=suruyordu", fazlalık 2,2-2,3, sunucu onayı YOK, kullanıcı 8-9 sn sonra konuştu).
   Düzeltme: beklemeli kesme (`Speaker.hold/resume`, `BargeGate.pending`). Commit `e210d77`.
2. 1008 "session not found or expired" model hatası sanılıyordu → 3.8-live'dan 3.1'e geçiş. Kanıt: log 2026-11-23, 2026-11-25 ve
   bu oturumdaki canlı test. Düzeltme: `jarvis.stale_resume`. Commit `eb8b662`.

## Testler
- Taban tam paket (değişiklik öncesi, ana klasör): 1257 test, 5 başarısız (hepsi `test_gunluk.Render`; tek başına 19/19 geçti,
  koşu sırasında aynı anda canlı ses testi çalışıyordu: ffmpeg "moov atom not found" → yük/eşzamanlılık şüphesi).
- Hedefli: `akis_sesi_testi` (A0 yeni yanlış kesme senaryoları dahil) HEPSİ GEÇTİ; araya girme + ses + sohbet + regresyon 76/76.

## JARVIS ile yapılan test konuşmaları
- Gerçek JARVIS + gerçek Gemini Live + laptop hoparlörü/mikrofonu, sentetik Edge TTS kullanıcı sesi (`tests/canli_araya_girme_jarvis.py`):
  JARVIS konuşurken yanlış kesme 0; iki araya girme 1,6 ve 1,9 sn'de yakalandı, sunucu ikisini de onayladı. Arada Google 1011
  kopması oldu (Google tarafı); hata 2'yi bu deneme ortaya çıkardı.

## Claude ve EVREN görevleri
- EVREN kota: ücretsiz, günlük sınırın çok altında. Kod incelemesi isteği zaman aşımına uğradı (EVREN'e ulaşılamadı); sonuç alınamadı.

## Çözülemeyenler / doğrulanamayanlar
- Gerçek insan sesiyle araya girme ve beklemeli kesmenin hissi (EVDE testi gerekir).

## Geri alma
- Bu çalışmanın tamamı: `git checkout geri-donus-otonom-gelistirme-oncesi` (ya da dalı birleştirmemek yeterli).
