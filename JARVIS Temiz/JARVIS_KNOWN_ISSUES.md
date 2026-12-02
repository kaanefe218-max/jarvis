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
| 26 | "Robotik ses" ölçümle ayırt edilemiyor: Windows SAPI (Zira) perde oynaklığı 2,58 yt, Edge 2,25, Gemini sesleri 2,65-4,1 (2026-11-27 ölçüm) | Sınır (dürüst) | `studyo_kalite` yalnız düz/monoton perdeyi ölçer; robotik MOTOR üretim hattının bildirdiği addan işaretlenir (`tts_motor="sapi"`) |
| 27 | Reels videolarının ses seviyesi ≈ −22 LUFS (Gemini TTS; Shorts için önerilen −14…−16) | **Çözüldü (2026-12-02)** | `reels.encode_ffmpeg` loudnorm (I=-16, TP=-1,5): −22,6 → −16,2 LUFS ölçüldü. Kapatmak için `JARVIS_REELS_NO_LOUDNORM=1`. PyAV yedek kodlayıcısı (`encode_pyav`) ffmpeg yokken kullanılır ve DEĞİŞMEDİ |
| 28 | Canlı sesli denemede gemini-3.8-live bir kez `neural_gorev` sonucundan hemen sonra kendiliğinden `make_reels {}` çağırdı (kullanıcı video istemedi) | İzleniyor | Araç cevabı kısaltıldı ("başka araç çağırma"); ikinci denemede tekrar etmedi (1/1). Kök neden model davranışı; `REELS_RULE` ("HEMEN make_reels") etkili olabilir |
| 29 | Sanal ortamdaki `pip` sürümünde 10 bilinen güvenlik açığı (OSV.dev, 2026-11-27; düzeltilen sürüm ≥26.2) | Onay bekliyor | Paket yükseltmek bağımlılık değişikliği: kullanıcı onayı; Self-Evolution otomatik kurmaz |
| 30 | Web araştırması konu dışı kaynak getirebiliyor (ör. "gecikme" sorusuna "gürültü azaltma" sayfaları); çapraz doğrulama konu uygunluğunu ölçmüyor | Açık | `arastirma.gather` arama kalitesi; Wikipedia uzun Türkçe cümlede sonuç vermiyor (anahtar kelime çıkarımı yok) |
| 31 | Self-Evolution yalnız tek fonksiyonluk düzeltme üretir; özellik ekleme/çok dosyalı değişiklik için yalnız görev planı (`instruction_to_task`) | Tasarım | İzolasyon Docker değil git çalışma kopyası + ayrı süreç (Docker kurulu değil) |
| 32 | OpenAlex anahtarsız kullanımda IP başına paylaşılan küçük günlük bütçe | Sınır | Yönlendiricide son sırada; arXiv → Crossref önce |
| 33 | V9 sesli araçlar (gelişim/uyarı/apiler/geri al) gerçek mikrofonla denenmedi; sentetik sesle gerçek Gemini Live denemesi yapıldı | Doğrulanmadı | `tests/canli_v9_ses.py` |
| 34 | Gemini Live, "ajan ekibinle ... araştır" isteğinde 5 denemenin 2'sinde `neural_gorev` yerine eski `research_start` aracını seçti (rapor yine kaynaklı, ama ajan ekibi kullanılmadı) | Açık | `research_start` açıklamasına yönlendirme eklendi; kesin çözüm iki aracı tek araçta birleştirmek ya da research_start'ı ajan motoruna yönlendirmek (ayrı iş) |
| 35 | Sunucu VAD'ı uzun cümleyi ortadan bölebiliyor (model yarım cümleye araç çağırabiliyor; canlı testte "...YouTube Shorts" + "Tamam.") | Açık | VAD `live_config` içinde (korunan ses kodu); önce gerçek mikrofonla ölçülmeli (EVDE §7) |
| 36 | "Üç fikir say, sen karar ver" denince model seçip üretimi de (`kanal_uret`) kendiliğinden başlatabiliyor (canlı test, araç testte çalıştırılmadı) | Açık | İş yerel taslak üretir, yayın onaylı; istenirse "üretime başlamadan önce sor" kuralı eklenebilir |
| 37 | Bağlam sıkıştırma 16k iken JARVIS her turda konuşmayı unutuyordu (önek ≈15 bin token) | **Çözüldü (CORE REBUILD)** | 48k/32k; araç eklerken `BaglamPenceresi` testi korur |
| 38 | "Raporu kaydettim" sonrası "kayıt yok" | **Çözüldü** | Rapor gerçekti; iş defteri + gerçek yol bildirimi + dosya aracı onarıldı |
| 39 | Hoparlörde araya girme: Gemini sesi yüksekken WebRTC AEC çift konuşmada kullanıcıyı da bastırıyor → algılama gecikir, ilk kelimeler kaybolabilir | **İyileştirildi (2026-11-28)** | İlk kanıtta hafif kısma (−7 dB) + ≥2 kanıtta tam kısma: gerçek Gemini ile 0 yanlış kesme, 0 dB ve −8 dB kullanıcıda 4/4 yakalandı (0,9-3,7 sn). Kısık kullanıcıda ara sıra kaçabilir; ilk kelimeler yine kaybolabilir. Kulaklıkla sorun yok |
| 40 | Saat sorusuna UTC ile cevap | **Çözüldü (2026-11-28)** | `zaman.get_time` (yerel saat); gerçek Gemini 2/2 doğru |
| 41 | `test_neural.SenaryoC_KendiniOnarma` zamanlamaya bağlı kararsızdı (5'te 1) | **Çözüldü (2026-11-28)** | Test anlık ajan durumu yerine olay kaydına bakıyor (10/10) |
| 42 | Görev yürütücüsü gerçek limit mesajıyla denenemedi: bu bilgisayardaki `claude` CLI oturum açmamış | Doğrulanamadı | Kullanıcı bir kez `claude` → `/login`; sahte CLI testleri geçiyor |
| 43 | Tam paket koşusu sırasında `%TEMP%` altındaki test klasörleri dışarıdan silinebiliyor (252 sahte hata) | Ortam | Tam paketi özel TEMP ile çalıştır |
| 44 | Hoparlörde yankı kaçağı ara sıra "kullanıcı sözü" sayılıyor (gerçek log 2026-11-28 02:42:18 / 03:38:19; fazlalık 2,2-2,3) ve JARVIS'in cevabı yarıda siliniyordu | **Zararsızlaştırıldı (2026-11-28, dal `gelistirme/otonom-gelistirme`)** | Beklemeli kesme: doğrulanmayan kesmede 1,5 sn (cevap bitmişse 3 sn) durup kaldığı yerden sürer. Eşik ayarı yapılmadı (yalnız 2 gerçek örnek); EVDE §8 |
| 45 | 1008 "session not found or expired" sonrası 3.8-live'dan 3.1'e geçiş | **Çözüldü (2026-11-28)** | `jarvis.stale_resume` |
| 46 | "Yarın" hatırlatıcısı bugüne kuruluyordu; "yarın hava" şu anki havayı veriyordu | **Çözüldü (2026-11-28)** | `notlar._parse_when`, `hava.get_weather(gun=)` |
| 47 | Art arda araştırmada DuckDuckGo bot sayfası (202 'anomaly'); Vikipedi sahte tarayıcı kimliğine 429 → "internet yok" | **Çözüldü (2026-11-28)** | DDG 90 sn dinlenir, Vikipedi dürüst kimlik + anahtar kelime. DDG engeli sürdükçe aramalar yalnız Vikipedi'ye düşer (kalite düşük) |
| 48 | `test_gunluk.Render` (5 test) tam pakette kırmızı | **Nedeni bulundu (2026-11-28)** | Çok uzun TEMP yolu → 260 karakter sınırı, ffmpeg yazamıyor (kod 0, çıktı yok). Tam paketi KISA TEMP ile çalıştır (ör. `C:\Users\kaane\jt`). Ürün: 260+ karakterli yollarda Studio render'ı aynı nedenle başarısız olur |
| 49 | Boşta arayüz CPU ≈%36-40 tek çekirdek (12 çekirdekte ≈%3), ölçüm tam paket koşarken | Ölçüldü | Çekirdek çizimi korunan alan; ayrı, ölçümlü iş |
| 50 | Mikrofon kapalıyken Gemini Live oturumu 2 dk'da bir "client inactivity" (1008) ile kapanıyor | **Zararsızlaştırıldı (2026-11-28)** | Sessiz yeniden bağlanma (devam anahtarıyla); bağlantı yine 2 dk'da bir yenilenir |
| 51 | Laptopa dokunma/sürtünme/klavye/rüzgâr JARVIS'in sesini kısıyor ya da kesiyordu (kullanıcı şikâyeti; sentetik ölçümde 16/17) | **İyileştirildi (2026-11-29)** | Perde şartı + hızlı sönme elemesi + kısma ≥2 kanıt: 0/17. Gerçek dokunuş kaydı yok → EVDE §8b |
| 52 | Arka plandaki başka insan sesi (TV, oda) kullanıcı sanılabilir | Sınır | Konuşmacı doğrulama kayıt (enrollment) ister; yapılmadı |
| 53 | Sunucu VAD'ı düşünme duraklamasında cümleyi bölebiliyor (gerçek kullanım 29.11 01:04:42 '…yapar mısın bir') | Açık (#35) | Aday çözüm pipecat-ai/smart-turn (yerel cümle-sonu modeli) ama Gemini VAD'ını elle yönetmek gerekir → gerçek mikrofonla deney şart |
| 54 | Gemini yazıya dökme özel adları bozabiliyor ('AI Shorts Stüdyo' → 'Art Art Shore Stüdyo') | Sınır | Gemini Live özel sözlük desteklemiyor; JARVIS'in mikrofon işlemesi Türkçeyi bozmuyor (ölçüldü) |
| 55 | Ana klasörde COMMIT'LENMEMİŞ Ultron/OpenJarvis çalışması var (başka oturum, 1 Aralık): `ultron_uyarlama.py`, `ultron_ui.py`, `ui/ultron/` (kapalı kaynaklı JARVIS V4 kurulumundan kopyalanmış ses/arayüz varlıkları), `openjarvis_entegrasyon.py`, `studio/uzun_video.py`. `jarvis.py` `Core.live_config` (korunan ses kodu) değişmiş → `test_sesler.test_canli_ses_kodu_degismedi` kırmızı | **Onay bekliyor** | Varlıkların lisansı doğrulanmadı; ses kodu değişikliği bilinçli karar + gerekçe ister. Bu oturum dokunmadı |
