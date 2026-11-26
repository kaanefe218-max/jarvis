# JARVIS — Bilinen Sorunlar ve Sınırlar

| # | Konu | Durum | Not |
|---|---|---|---|
| 1 | Gemini Live (3.8) konuşma ortasında 1007 ile kapanabiliyor | Çözüldü (yeniden bağlan + handle) | Google tarafı; model değiştirme |
| 2 | Ücretsiz anahtarda flash metin modelleri çoğunlukla 503/504 | Açık | `modeller.py` flash-lite'a düşer, 15 dk'da bir yeniden dener |
| 3 | Live oturuma ekran karesi göndermek güvenilmez | Karar | Ekran analizi ayrı `generate_content` çağrısıyla |
| 4 | Spotify Store uygulaması bulunamazsa `spotify:` protokol yedeği | Doğrulanmadı | Gerçek bilgisayarda denenmeli |
| 5 | Kulaklıksız yankı (AEC) | Katmanlı çözüm var | Kulaklık sorunu tamamen çözer |
| 6 | Mikrofon çıkarma / `pythonw` sonlandırma / çift başlatma | Testlerle simüle edildi, **gerçek cihazda doğrulanmadı** | §3f |
| 7 | Holografik arayüz akıcılığı, ölçek %125/%150 | Ekran dışı ölçüldü; **gerçek ekranda doğrulanmadı** | §3g |
| 8 | Studio ve Hafıza ayrı pencereleri holografik değil | Açık (T6) | İşlev tamam |
| 9 | Otonom görev motoru yok | Açık (T8) | Panelde "kullanılamıyor" |
| 10 | Tk `Variable.__del__` iş parçacığında → ana döngü yokken ~1 sn takılma | Testte `gc.collect()` ile önlendi | Gerçek uygulamada mainloop var, sorun değil |
| 11 | Konuşan kişi kamerada değilse Shorts kadrajı ayırt edemez | Sınır | Dudak-ses eşleşmesi yok |
| 13 | Arayüz sesleri kulaklıksız laptopta mikrofona karışabilir | Önlem var (Gemini konuşurken çalmaz, kısa/düşük seviye, ayardan kapatılır) | Gerçek ortamda doğrulanmadı (§3h) |
| 16 | Test ortamında gerçek AppData sızıntısı riski: yeni modüllerin sabit dosya yolları env ile yalıtılmalı | `VeriYalitimi` testi + `KNOWN_FIXED_PATHS` | Yeni sabit yol eklenince testi güncelle |
| 14 | Otonom görev motoru yalnız beyaz listeli, salt-okunur/yerel-not araçlarıyla çalışır; tek seferlik plan (sonuca göre yeniden planlama yok) | Tasarım kararı (güvenlik) | T8b |
| 15 | `jarvis.py` 2300+ satır (Core+App tek dosya) | Teknik borç | Çalışan kod; bölmek ses altyapısını riske atar → ertelendi |
| 12 | PySceneDetect 12 dk videoda 14+ dk | Kullanılmıyor | Kendi hafif sahne farkımız |
| 17 | Restorasyon modu gerçek restorasyon görüntüsünde doğrulanmadı (yalnız sentetik + gerçek ama restorasyon olmayan videolar) | Açık | `JARVIS_NEXT_TASKS.md` |
| 18 | Anlatım TTS: yerelde yalnız Windows Zira (robotik), ticari kullanım koşulu doğrulanamadı; Edge çevrimiçi | Karar: önerilen yol kendi kayıt | Kokoro kurulumu onay bekliyor |
| 19 | `test_panel.Esdeger.test_arka_planda_cok_gorev` zamanlama testi kırmızı (değişikliklerden önce de) | Açık | Studio ile ilgisiz |
| 20 | gemini-2.5-flash-native-audio-latest (seçili model): 1011 internal error (özellikle araç çağrısında), dolgu sözcüğüne erken cevap, bazı cümleler algılanmıyor; gemini-3.8-live aynı senaryoları geçti | Açık (model seçimi kullanıcıda) | `ayarlar.json`'dan `model` silinirse 3.8-live |
| 21 | AEC + söz kesme (`detector`) gerçek laptop hoparlör/mikrofonunda doğrulanmadı (yalnız simülasyon) | Doğrulanmadı | `tests/EVDE_YAPILACAK_TESTLER.md` §1b; sorun olursa `local_barge:false` |
| 22 | Neural V9 sesli araçları canlı Gemini Live ile denenmedi (sahte oturum + doğrudan çağrı testleri var) | Doğrulanmadı | EVDE §6 |
| 23 | Neural günlük Gemini sınırı (varsayılan 40) Reels/Studio gibi diğer JARVIS işlerinin çağrılarını SAYAR ama SINIRLAMAZ; yalnız ajan sistemini sınırlar | Tasarım | `ayarlar.json → "neural"` |
| 24 | Neural Sistem ekranı Edge/Chrome gerektirir; yoksa tkinter 2D yedek (onay orada verilmez) | Karar | WebGL yoksa sayfa kendi 2D tuvaline düşer |
| 25 | Kendini onarma yalnız proje içi tek fonksiyonu düzeltir; korunan dosyalar (güvenlik/bütçe/onay/ses/testler) asla otomatik değişmez; onaydan sonra commit yapılmaz | Tasarım (güvenlik) | `git diff` ile gözden geçir |
