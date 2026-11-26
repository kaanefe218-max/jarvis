# JARVIS gece raporu (2026-11-26)

**YouTube işi:** AŞAMA 1 KODU BİTTİ, deneme bağdaştırıcısıyla (sahte YouTube) kabul testleri geçti. Gerçek kanalda yayın YAPILMADI.
**Genel bakım:** tarama, ölçülü 2 düzeltme ve ses cihaz testi aracı bitti. Ses sorununun kesin çözümü sabah 25 sn'lik cihaz testine bağlı (aşağıda).

**Son doğrulanmış durum (sabah):** tam test paketi **1029 test, hepsi geçti** (12 dk). Kod değişiklikleri commit EDİLMEDİ (commit/push senin onayınla). Gerçek kanalda yükleme/yayın/ayar değişikliği YOK; kutup ayısı videosunun yayın paketi yeni kurallarla hazır (yüklenmedi).
**Geçen testler nerede doğrulandı:** YouTube akışı = deneme bağdaştırıcısı (sahte YouTube) + gerçek Gemini; açılış = gerçek JARVIS penceresi + gerçek Gemini Live; ses = oda benzetimi (fiziksel mikrofon/hoparlör DEĞİL); gerçek YouTube'da bu gece hiçbir yazma işlemi yapılmadı.

## Başlangıç durumu
- Dal `gelistirme/yeni-ozellikler`, son commit `1701bbb`. Sana ait izlenmeyen klasörlere (`ses_ornekleri/`, `tasarim_ornekleri*`, `tests.test_sesler/`) dokunulmadı.
- Giriş noktaları: `JARVIS.bat` → `baslat.py` (koruyucu) → `jarvis.py main()`; Studio `studio/ui.py`; sesli araçlar `araclar.py` → `router.dispatch`.

## Aşama 1: YouTube iş akışı (yapılanlar)
| İstek | Ne yapıldı | Dosya |
|---|---|---|
| Tek soru | Üretim bitince önizleme açılır, hedef kanal + görünürlük gösterilir, **bir kez** "X kanalında herkese açık paylaşayım mı?" sorulur. "Beğendim" yüklemez ve soruyu tekrarlatmaz | `yt_yayin.offer/show`, `studio/pipeline.py` |
| "Paylaş / evet / yayınla / onaylıyorum" | Gösterilen bekleyen video için yeterli; ikinci onay ekranı yok. Her söz kendi içinde değerlendirilir (eski "dur" sonraki "paylaş"ı iptal etmez, aynı cümledeki olumsuzluk iptal eder) | `yt_yayin.decision/_segments`, `onay.mark/segments`, `bellek.note` |
| "Al bu videoyu direkt kanalda paylaş" | Komutun kendisi yetki (söz dökümden doğrulanır, model uyduramaz). Seçili/hazır paket ya da verilen dosya kullanılır; araştırma/kurgu yok. "Liste dışı/özel" ve planlı saat ("yarın 18'de") uygulanır | `yt_yayin.direct/prepare_file` |
| Otomatik yayın | Kanal başına, **varsayılan KAPALI** (`proje.json → auto_publish`). Yalnız "otomatik yayını aç" sözüyle açılır. Açıkken yayın amaçlı üretim kalite kontrolünden 10 sn sonra sormadan yüklenir; "taslak/önizlet" yüklemez; kapatınca başlamamış yükleme durur; takvim kurmaz | `yt_yayin.auto_set/_queue_auto/_auto_fire`, `studio/voice.kanal_uret(amac)` |
| Yetki bağı | Yetki = dosya özeti + kanal kimliği + başlık/açıklama/etiket/görünürlük/plan/beyan/kapak parmak izi. Biri değişirse yeni işlemde kullanılmaz | `yt_yayin.fp/start` |
| Eksik alanlar | Kanal başına yetki ("eski videolardaki eksik alanları doldur"): yalnız BOŞ açıklama/etiket doldurulur, geri okunur, `gecmis/metadata.json`'a yazılır | `yt_yayin.fill_missing` |
| Başlık/kapak | 4-5 başlık adayı puanlanır (konu adı, uzunluk, sürprizi söylememe, abartısızlık). Kapak: açılış yazıları bittikten sonra, zirveden önceki en net 3 kare; altyazı bantları bulanıklaştırılır, kısa büyük yazı eklenir; proje klasörüne kaydedilir | `yt_yayin.pick_title/_write/design`, `studio/kapak.design/candidates` |
| Tek bildirim | İşleme 90 sn içinde biterse kapak uygulanır ve "kanal + bağlantı + kapak durumu" tek mesajda söylenir; bitmezse "YouTube'a yüklendi, işleniyor… kapak işleme bitince uygulanacak" denir, sonrası yalnız sorun olursa konuşur | `yt_yayin._settle/_after` |
| Görev kaydı | Aşama süreleri (`isler.json → sureler`), canlı "Şu an: …" ("nerede kaldın"), yayın durumu proje özetinde. Yarım kalan günün işi aynı günün araştırmasını (≤6 sa) ve indirilmiş kesitleri yeniden kullanır; kullanılmış an tekrar seçilmez | `studio/pipeline._run/phase`, `gunluk.checkpoint`, `proje.status_text` |
| Analiz tekrarı | Hazır dosyanın Gemini analizi dosya kimliğiyle önbelleğe yazılır (başlık/kapak/açıklama aynı analizden) | `yt_yayin.prepare_file` |
| Yetki hatası | Google yetkisi yetmezse sebebi + mevcut giriş akışı söylenir | `yt_yayin.start` |

Kapak yöntemi resmi belgeden doğrulandı (thumbnails.set, Shorts için 2026-11-03'ten beri, işleme bitince; 50 MB). Ücretli tanıtım alanı 2026-11-16'dan beri açıkça gönderiliyor.

### Kabul testleri (deneme bağdaştırıcısı = sahte YouTube; gerçek kanal YOK)
| # | Test | Sonuç | Yer |
|---|---|---|---|
| 1 | GTA 6 üretimi konuda kalır, tek Shorts, zirve ortada, kapak hazır, bir kez sorulur | GEÇTİ | `test_gunluk.Render.test_kabul1_*`, `test_yt_yayin.Senaryo` |
| 2 | "Direkt paylaş" hazır dosyayı kullanır, ek onay yok | GEÇTİ | `test_yt_yayin.Dogrudan` |
| 3 | Otomatik yayın kapalı/açık/taslak/kapatınca durma | GEÇTİ | `test_yt_yayin.Otomatik` |
| 4 | Render sırasında kanal değişimi hedefi değiştirmez; sohbet ve "nerede kaldın" çalışır | GEÇTİ | `test_gunluk.Render.test_kabul4_*` |
| 5 | Yeniden açılışta ilerleme korunur; kesinti çift yükleme yapmaz | GEÇTİ | `test_gunluk.Render.test_kabul5_*`, `test_yt_yayin.Yukleme` |
| 6 | Uygun kaynak yoksa konu dışı MP4 yok; kapak uygulanamazsa doğru bildirilir | GEÇTİ | `test_gunluk...video_yok...`, `test_yt_yayin.Yukleme.test_kapak_uygulanamazsa_*` |

### Ölçümler (aynı gerçek video, gerçek Gemini, 3 tekrar)
| Aşama | Önce (sıralı) | Sonra (paralel) | Not |
|---|---|---|---|
| Yayın paketi (`prepare`) | 4,48 / 3,90 / 3,08 sn | 3,79 / 8,78 / 3,03 sn | Kare seçimi ≈1,2 sn, Gemini metni 3-9 sn: paralellik en çok ≈1,2 sn kazandırır, Gemini dalgalanması baskın. Anlamlı hızlanma iddia ETMİYORUM |
| Araştırma + an analizi (yarım kalan iş) | ≈150-200 sn (önceki gerçek koşular) | 0 sn (aynı gün yeniden kullanılır) | Testle doğrulandı; gerçek koşuda ölçülmedi |
| Render, doğrulama | değişmedi | — | Aşama süreleri artık her işte `isler.json → sureler`'e yazılıyor |
| Yükleme | ölçülemedi | — | Gerçek yükleme yapılmadı; sahte bağdaştırıcıda anlamsız |

### Kalan / senin katılımın gereken
- Gerçek YouTube'da yükleme, kapak, planlı yayın, eksik alan doldurma denenmedi (yetki ve açık komutun gerekir).
- Otomatik yayın ayarı: `Videolar\JARVIS Kanallar\<kanal kimliği>\proje.json → "auto_publish"` (sesle "otomatik yayını aç/kapat"; Studio'daki yayın penceresinde durumu yazar). Gece AÇILMADI.

## Aşama 2: genel tarama
Yöntem: gerçek `jarvis.log` (2026-11-18 → 26, 3.949 satır) sınıflandırıldı, normal giriş noktasından açılış ölçüldü (`tests/canli_acilis_olcum.py`), modüller testlerle tarandı.

| Bulgu (kayıttan) | Sıklık | Kök neden | Durum |
|---|---|---|---|
| `ip konumu alinamadi: 429` | 59 | Konum döngüsü dakikada bir ipapi.co'ya gidiyor (günlük ücretsiz sınır aşılıyor) ve her dakika PowerShell ile Windows konumu soruyor (25 sn'ye kadar) | **DÜZELTİLDİ** `konum.py`: başarı 6 sa (IP) / 5 dk (Windows), hata/izin yok 30 dk / 6 sa önbellek. Test `tests/test_gece.py::Konum` (60 dakikalık döngüde 1 istek) |
| Açılışta bağlantı öncesi bekleme | her açılış | Canlı ses istemcisi (`google.genai`, ~0,6 sn) çekirdek başlarken içe aktarılıyor | **DÜZELTİLDİ** `jarvis.main()`: pencere kurulurken arka planda ön yükleme |
| `oturum hatasi` | 39 | Hepsi 2026-11-22 tek gece, 2 dk arayla (Google tarafı; sonra yok) | Değişiklik yok |
| `pexels anahtari reddedildi` | 28 | API sekmesindeki Pexels anahtarı geçersiz (401) | Kod doğru davranıyor (Pixabay'e düşüyor); anahtarı sen yenilemelisin |
| `Task exception was never retrieved` (send_mic, 1011) | 2 | Google 1011 kapatmasında mikrofon görevinin istisnası okunmuyor; oturum zaten yeniden kuruluyor | Yalnız kayıt gürültüsü; korumalı ses kodunda (`Core._session`), dokunulmadı |
| `kesme onayi/cevap sonu gelmedi` | 4 | 2026-11-24'te yerel söz kesme açıkken yankı "kullanıcı" sanıldı, sunucu kesme görmedi, 2,5 sn sonra eski ses geri geldi | Ses bölümü |
| `arac hatasi yt_kanal_kur` | 3 | 2026-11-25 öğlen, kanal görseli açık dosyaya yazılamıyordu | Önceden düzeltilmişti |
| Yanlış sürüm etiketi (gerçek paket) | 1 | GTA 6 paketinde Gemini `#gtavii` (GTA 7) önerdi; bitişik yazılan sürüm elenmiyordu | **DÜZELTİLDİ** `konu_uyum.glued_version`, test `tests/test_gece.py::Etiket` |
| Kapak yazısı videodaki yazıyla çakışıyor (gerçek video) | 1 | Kapak karesi açılış yazısının olduğu andan seçiliyordu | **DÜZELTİLDİ** kareler yazılar bittikten sonradan, altyazı bantları bulanık (`kapak.candidates(since)`, `design(clean)`) |
| Tam test paketi bir kez takıldı | 1 | Paket koşarken dosyalar değiştirildi (eski kodla çalışan iş parçacığı) | Temiz koşuda tekrarlamadı (1028 test, 12 dk) |

### Ölçümler (normal giriş, gerçek Gemini Live, sessiz sahte mikrofon)
| | Önce | Sonra |
|---|---|---|
| Süreç başı → "DİNLİYOR" | 4,60 / 4,21 sn | 4,03 / 3,95 sn |
| Süreç başı → karşılama sesi | 6,56 / 4,98 sn | 4,78 / 4,78 sn (Google'ın cevabına bağlı, dalgalı) |
| Pencere (App) kurulumu | 0,6 sn | değişmedi |
| Arayüz kare aralığı (boşta) | medyan 48 ms, %95 52-64 ms, en uzun 156-182 ms | değişmedi (donma yok) |
| Komut → ilk yanıt | önceki ölçüm ≈2,7 sn (basit soru, 3.8-live); bu gece yeniden ölçülmedi | — |

Arka plan işi sırasında sohbet: Studio işi düşük öncelikli iş parçacığında; render sürerken "nerede kaldın" ve kanal değiştirme testte çalıştı (`test_kabul4`).

## Ses: hoparlörle konuşma ve araya girme
**Akış (koddan):** mikrofon 16 kHz/30 ms → WebRTC AEC (`yanki.near`) → JARVIS konuşmuyorsa doğrudan Gemini'ye; konuşuyorsa `local_barge` kapalıyken HİÇ gönderilmez (senin ayarın: kapalı) → Gemini sunucu VAD (düşük hassasiyet, 300 ms ön dolgu, 800 ms sessizlik) → 24 kHz ses `Speaker` kuyruğu → hoparlör (yazmadan önce `aec.far`).
1. **Araya girememe — kök neden ayar:** `local_barge: false` olduğu için JARVIS konuşurken sesin Gemini'ye hiç gitmiyor. 2026-11-24'te hoparlörde JARVIS kendi sesini "araya girme" sandığı için kapatılmıştı (kayıt: temiz/ham oran 0,3-2,0, yani AEC gerçek cihazda yankıyı neredeyse silmemiş).
2. **Simülasyon (bu gece):** gerçek AEC + gerçek dedektör, oda benzetimi. Gecikme ipucu yanlış olsa da (gerçek 350-450 / ipucu 200 ms) yanlış kesme 0, AEC 35-54 dB siliyor. Yanlış kesme YALNIZ çok yüksek ve bozuk hoparlörde çıktı (ERLE 15 dB, 4-6 yanlış kesme). Gerçek cihazdaki sorun büyük olasılıkla hoparlör bozulması / Windows ses efektleri ya da beklenmedik gecikme; simülasyonla kesinleşmiyor.
3. **Yapılan:** `ses_testi.py` + `SES_TESTI.bat` (25 sn). Örnek JARVIS sesini çalıp gerçek yankı gecikmesini (GCC-PHAT), AEC silme miktarını ve üretimdeki dedektörle yanlış kesme sayısını ölçer; sonra sen araya girersin, algılama süresini ölçer. Yalnız güvenliyse (0 yanlış kesme, ≥20 dB) `aec_delay_ms` = ölçülen ve `local_barge` = açık yapar (yedek `ayarlar.onceki-ses-testi.json`). Testler `tests/test_gece.py::SesTesti`.
4. **İlk hecelerin kırpılması:** sunucu ön dolgusu 300 ms (belgede 0'ın kırptığı yazıyor; bizde sorun yok). JARVIS cümlesini bitirirken senin konuşmaya başladığın son ≈0,25 sn (+cihaz gecikmesi) `local_barge` kapalıyken gönderilmiyor; araya girme açılınca bu da kalkar. Korumalı ses koduna bu gece DOKUNULMADI: cihaz ölçümü olmadan değiştirmek kendini kesme sorununu geri getirebilir.
5. **Söz kesince oynatma:** `Speaker.clear()` kuyruğu anında boşaltıyor (yazma ≈43 ms'lik parçalar); `interrupted` gelince kuyruk temizlenip eski cevabın kalanı `BargeGate` ile susturuluyor (resmi örnek ve live-api-web-console ile aynı yaklaşım). Kalan risk: sunucu kesmeyi onaylamazsa 2,5 sn sonra eski ses geri gelebiliyor (kayıtta 4 kez).

### İncelenen kaynaklar
- Gemini Live API: https://aistudio.google.com/docs/live-api/capabilities (eski https://ai.google.dev/gemini-api/docs/live-guide): `interrupted` gelince çalmayı durdur ve kuyruğu temizle; ön dolgu 0 olursa kelime başı kırpılır; sessizlik 500-800 ms. JARVIS bunları zaten yapıyor (`jarvis.py live_config / receive`).
- https://github.com/google-gemini/live-api-web-console `src/lib/audio-streamer.ts` (`stop()`: kuyruğu boşaltır, 0,1 sn'de sesi kısar), `src/lib/audio-recorder.ts` (tarayıcı `getUserMedia`; ayrı AEC kodu yok). Apache-2.0. Kod alınmadı.
- https://github.com/pipecat-ai/pipecat `src/pipecat/transports/base_output.py` (kesmede kesilebilir sesi atar); `src/pipecat/audio/` içinde yerel yankı engelleme yok. BSD-2. Kod alınmadı.
- YouTube Data API resmi belgeleri (videos.insert, videos, thumbnails.set, revision history): kapak, ücretli tanıtım, doğrulanmamış proje kuralları Aşama 1'de uygulandı.

## Sabah senin yapacağın en fazla 3 kontrol
1. JARVIS kapalıyken `SES_TESTI.bat`: önce 6 sn sus, "ŞİMDİ KONUŞ" yazınca normal sesle konuş. Uygunsa araya girme kendiliğinden açılır; sonra JARVIS'i aç, o konuşurken araya gir.
2. JARVIS'te "Bu kanala bugün yeni bir video üret": video gelince bir kez "paylaşayım mı?" sormalı. "Beğendim" de (yüklememeli), istersen "Özel yükle" ile ilk GERÇEK yüklemeyi dene; bağlantı ve kapak durumu söylenmeli.
3. Pexels anahtarını API sekmesinden yenile.

## Öncelikli kalan işler
- Ses testi sonucuna göre dedektör eşiğinin cihaza uyarlanması (korumalı ses kodu ancak cihaz ölçümüyle).
- Gerçek YouTube'da: kapak (Shorts), planlı yayın, eksik alan doldurma, otomatik yayın (hiçbiri gerçek kanalda denenmedi).
- Taranan: kayıt + testler + açılış yolu (jarvis, araclar, konum, hava, studio/*, yt_*, proje, onay, bellek, yanki). Ayrıntılı taranmayan: panel/* tek tek kullanıcı akışları, kripto, reels, restorasyon (yalnız testleri koştu).
