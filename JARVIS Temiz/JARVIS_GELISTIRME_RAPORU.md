# JARVIS Otonom Geliştirme Raporu — 28 Kasım 2026

Dal: `gelistirme/otonom-gelistirme` (worktree `C:\Users\kaane\jarvis-calisma\otonom`), taban `0430e48` (`gelistirme/yeni-ozellikler`).
Ana dala birleştirme ve push YAPILMADI; inceleme için hazır.

## Kısa özet
- En önemli düzeltme: JARVIS bazen kendi sesini kullanıcı sanıp cümlesini yarıda kesiyordu. 28 Kasım gece kullanımında bu 2 kez
  oldu. Artık böyle bir kesmede cevabı atmıyor; kısa bir süre durup kesme doğrulanmazsa kaldığı yerden devam ediyor. Gerçek araya
  girme eskisi gibi çalışıyor; gerçek Gemini'yle denendi ve iki araya girmenin ikisi de yakalandı.
- Google bağlantısı koptuktan sonra JARVIS gereksiz yere daha zayıf bir ses modeline (3.8'den 3.1'e) geçiyordu. Düzeltildi.
- "Yarın dörtte hatırlat" denince hatırlatıcı bugüne kuruluyordu. "Yarın hava nasıl" sorusuna da şu anki hava "yarın" diye
  anlatılıyordu. İkisi de düzeltildi.
- Ajan ekibine verilen iş bitince artık sonucu sesli söylüyor; önceden "haber vereceğim" deyip yalnız ekrana yazıyordu.
- Araştırma, arama motoru sınırlayınca "internet yok" diyordu. Vikipedi yedeği de bozuktu. Düzeltildi.
- "Kendini analiz et" isteği yanlış araca gidiyor ve "her şey saat gibi çalışıyor" diye abartılıyordu. Düzeltildi.
- "Bugün ne yaptın?" sorusuna bu rapordan cevap veren salt okunur araç eklendi.
- JARVIS ile 4 tur gerçek konuşma yapıldı (yazılı test kanalı + gerçek Gemini Live, 41 adım). Bulunan 6 sorun düzeltildi ve
  yeniden denendi.

## Güncel durum
- Bitti. Bütün düzeltmeler ayrı commit'lerde, dal `gelistirme/otonom-gelistirme` (15+ commit). Kullanıcının çalışan JARVIS'i (ana klasör, dal
  `gelistirme/yeni-ozellikler`) DEĞİŞMEDİ; yeni davranışlar dal birleştirilince gelir.
- Son tam paket: 1276 testten 1275'i geçti; kalan 1 kararsız testin nedeni de düzeltildi.
- Gerçek insan sesiyle denenmesi gerekenler: `tests/EVDE_YAPILACAK_TESTLER.md` §8.

## Envanter (kodda doğrulandı)
- Modüller: kök dizinde 62 Python modülü, `studio/` `neural/` `dizi/` `panel/` paketlerinde 103 modül, yaklaşık 110 sesli araç.
- Instagram / TikTok: yalnız "siteyi tarayıcıda aç" (`open_website`) ve Reels/Shorts video üretimi var. Yükleme, hesap ya da API
  entegrasyonu YOK.
- YouTube: gerçek entegrasyon var (OAuth, analitik, özel yükleme, onaylı yayın). Kullanıcının kanalı bağlı. Gerçek yükleme hiç
  denenmedi, bu oturumda da denenmedi (kural).
- EVREN: VAR, ama proje dışında: `%LOCALAPPDATA%\EVREN-Claude\` (MCP sunucusu `evren`, `evren_api.py`, ücret kapısı).
  Ücretsiz dönem 2026-12-01'e kadar. `gorev_yurutucu.py` Claude limitinde EVREN'e geçebiliyor. JARVIS'in kendisi EVREN kullanmıyor.
- Araya girme ayarı: kullanıcının `ayarlar.json`'unda `local_barge: true`, `barge_rule: "akilli"` (doğrulandı).
- Çalışıyor (bu oturumda gerçek olarak denendi): Gemini Live sohbet, hafıza kaydet/hatırla, hava, kur, kripto, hatırlatıcı,
  saat, dosya oluştur/oku, araştırma (`research_start`), Neural ajan görevi (araştırma ve evrim), sistem durumu, Reels üretimi
  (40-45 sn, 1080×1920, −17 LUFS), video fikri önerisi (`yt_oneri`), araya girme.
- Görünürde çalışıp gerçekte eksik olanlar (bulundu ve düzeltildi): "yarın" hatırlatıcısı, "yarın" havası, Neural "haber
  vereceğim" sözü, araştırmanın Vikipedi yedeği.

## Bulunan ve düzeltilen hatalar
1. **Yanlış söz kesme (yankı) cevabın kalanını siliyordu.** Kanıt: `jarvis.log` 2026-11-28 02:42:18 ve 03:38:19.
   - Log satırları: `kullanici sozu kesti … cevap=suruyordu`, fazlalık 2,2-2,3.
   - Sunucu kesmeyi onaylamadı; kullanıcı 8-9 sn sonra konuştu.
   - Düzeltme: beklemeli kesme (`Speaker.hold/resume`, `BargeGate.pending`).
     - Kesmeyi kesinleştirenler: sunucu onayı, kullanıcı sözünün yazısı, yeni cevap ya da yankı kuyruğundan sonra mikrofonda
       ≥150 ms gerçek ses.
     - Hiçbiri olmazsa 1,5 sn (cevap bitmişse 3 sn) sonra JARVIS devam eder.
     - Mikrofon kapatılırsa bekleme bırakılır.
   - Ses altyapısı hash'i bilinçli güncellendi. Commit'ler `e210d77`, `4089b2e`.
2. **1008 "session not found or expired" model hatası sanılıyordu**, bu yüzden 3.8'den 3.1'e geçiliyordu. Kanıt: log 2026-11-23,
   2026-11-25 ve bu oturumdaki canlı test. Düzeltme: `jarvis.stale_resume`. Aynı modelle yeni oturum açılıyor.
   Commit `eb8b662`; kodun kendisi `e210d77` içinde.
3. **Hatırlatıcı "yarın"ı bilmiyordu.** Araç yalnız `SS:DD` kabul ediyordu, bu yüzden "yarın 16:00" bugüne kuruldu ama JARVIS
   "yarın" dedi. Commit `b3eef93`.
4. **"Yarın hava" isteğine şu anki hava veriliyordu.** wttr.in'in 3 günlük verisi kullanılıyor (`gun` parametresi).
   Commit `8145392`.
5. **Neural "bitince haber vereceğim" deyip sesli haber vermiyordu.** Commit `3ee3b0b`.
6. **Araştırma bozuluyordu:** DuckDuckGo art arda aramada bot sayfası (202 + "anomaly") veriyor, Vikipedi sahte tarayıcı
   kimliğine 429 dönüyordu. Sonuçta kullanıcıya "internet bağlantısını kontrol et" deniyordu.
   - Düzeltme: Vikipedi'ye dürüst kimlik, uzun cümlede anahtar kelime, DuckDuckGo 90 sn dinlendirme, doğru mesaj.
   - Commit `53b6cea`.
7. **"Kendini analiz et" yanlış yere gidiyordu.**
   - `neural_durum(hatalar)` → model bunu "her şey saat gibi" diye abarttı.
   - "Sistemini analiz et" web araştırması sanıldı.
   - Commit `ee4c66e`. Canlı yeniden denemede doğru plan çıktı (AUTONOMOUS EVOLUTION, 8 ajan).
8. Mikrofon kapalıyken Google oturumu 2 dk'da bir "client inactivity" ile kapatıyor; her seferinde hata kaydı düşüyordu
   (log 2026-11-25). Artık sessiz, olağan yeniden bağlanma (`b0dcaf0`).
9. Yerel sohbet API'si reddedilen isteğe yanıt yerine bağlantı sıfırlıyordu (Windows RST). Commit sonda (`sohbet_api`).
10. Küçük düzeltmeler: `studio/anlatim.py` her açılışta SyntaxWarning basıyordu (`1e4cdf4`), test docstring'i (`1e7045b`).

## Yapılan geliştirmeler
- `gelisim_rapor.py`: `gelistirme_raporu` aracı (salt okunur; ağ ve Gemini çağrısı yok) + kısa sistem talimatı `RAPOR_KURALI`.
  `REELS_RULE` hâlâ talimatın en sonunda.
- `tests/canli_otonom_sohbet.py`: gerçek JARVIS + gerçek Gemini ile 3 turluk gerçek kullanıcı senaryosu.
  - Gerçek veriye dokunmaz: geçici APPDATA, mikrofon kapalı.
  - Tek test dosyası Masaüstüne yazılır ve silinir.
  - Reels çıktısı geçici klasöre gider.
- `tests/test_otonom_gelistirme.py`: bu oturumun düzeltmelerinin birim testleri (ağsız).

## Değişen dosyalar
`jarvis.py`, `notlar.py`, `hava.py`, `arastirma.py`, `araclar.py`, `niyet.py`, `neural/motor.py`, `neural/plan.py`, `neural/ses.py`,
`studio/anlatim.py`, yeni `gelisim_rapor.py`, `JARVIS_GELISTIRME_RAPORU.md`.
Testler: `tests/akis_sesi_testi.py`, `tests/test_araya_girme.py`, `tests/test_neural.py`, `tests/test_butunluk.py`,
`tests/ses_altyapisi_hash.json`, `tests/EVDE_YAPILACAK_TESTLER.md`, yeni `tests/test_otonom_gelistirme.py` ve
`tests/canli_otonom_sohbet.py`.

## Testler
- **Taban tam paket** (değişiklik öncesi, ana klasör): 1257 test, 5 başarısız (`test_gunluk.Render`). İkinci koşu (dal, ara
  sürüm): 1270 test, aynı 5 başarısız. **Neden bulundu:** benim seçtiğim çok uzun TEMP klasörü (scratchpad, ~105 karakter) +
  proje/kanal/üretim alt klasörleri Windows'un 260 karakter yol sınırını aşıyor; ffmpeg ses dosyasını yazamıyor (kod 0, çıktı
  yok). Ürün hatası DEĞİL: kısa TEMP'te aynı test yeşil. Teşhis için hata mesajı artık ffmpeg kodunu söylüyor (`f236298`).
- **Hedefli** (her düzeltmeden sonra):
  - `akis_sesi_testi`: A0 yeni yanlış kesme senaryoları dahil HEPSİ GEÇTİ.
  - Araya girme, ses, sohbet, regresyon, gece testleri: 76/76.
  - Neural, V9, core rebuild, arka uç, finans, API ağı testleri yeşil.
- **Son tam paket** (dal, tüm değişikliklerle, kısa TEMP): **1276 test, 1275 geçti, 1 hata**. `test_gunluk` 5 hatası kayboldu.
  Kalan hata `test_yazili_sohbet.YerelAPI` (yerel API reddinde bağlantı sıfırlanması): kök neden düzeltildi (`sohbet_api`
  reddedilen POST gövdesini okumuyordu → Windows RST), sonra o modül 15/15 koşuda yeşil. Tam paket bu son düzeltmeyle
  yeniden koşulmadı.

## JARVIS ile yapılan test konuşmaları (gerçek Gemini Live)
1. **Sesli araya girme** (`tests/canli_araya_girme_jarvis.py`): laptop hoparlörü/mikrofonu, sentetik Edge TTS kullanıcı sesi.
   - JARVIS konuşurken yanlış kesme: 0.
   - İki araya girme 1,6 ve 1,9 sn'de yakalandı, sunucu ikisini de onayladı.
   - Google 1011 kopması oldu; hata 2 bu denemede ortaya çıktı.
2. **Yazılı sohbet tur 1** (12 adım, 12/12; ilk cevap 0,65-2,6 sn).
   - Adımlar: günlük sohbet (araç yok), hafıza kaydet ve sonra hatırla (turuncu), hava, "hem dolar hem bitcoin" (iki araç
     birden), kendini düzeltme ("üçte, yok yok dörtte" → 16:00), Masaüstü dosya oluştur ve oku (diskte doğrulandı ve silindi),
     belirsiz "şunu aç" (tek soru, araç yok), araştırma (28 sn'de gerçekten bitti), "bugün ne yaptın", uydurma tuzağı ("YouTube'a
     yüklediğin videonun izlenmesi" → "bağlı değilim").
   - Bulunan: hata 3.
3. **Yazılı sohbet tur 2** (12 adım, 12/12).
   - Adımlar: selam, yarın hatırlatıcısı (araç sonucu "yarın 29.11 09:00" doğrulandı), hatırlatıcı listesi, ajan ekibi
     araştırması, sistem durumu, "sen karar ver" (üretim başlatmadı; bilinen sorun #36 bu denemede görülmedi), kur çevirme,
     yarın İstanbul havası, tarih, bağlamdan hatırlama, Neural durumu, "boşver".
   - Bulunan: hata 4 ve 5. İkisi de düzeltilip aynı turla yeniden denendi; sonuçlar konuşma kaydından doğrulandı.
4. **Tur 3** (Reels + evrim; iki kez).
   - "Konuyu sen seç" → `make_reels` konu sormadan başladı.
   - Çift çağrıda tek iş başladı.
   - Durum sorusunda gerçek ilerleme söylendi.
   - Reels 40-45 sn, 1080×1920, −16,9/−17,0 LUFS (ffmpeg ebur128 ile ölçüldü), viral skor 75-100.
   - "Kendini analiz et" düzeltmeden sonra AUTONOMOUS EVOLUTION planına gitti.
   - Bulunan: hata 6 ve 7.

## Performans (ölçüm; tam paket arka planda koşarken, gürültülü)
| | Eski (ana klasör) | Yeni (dal) |
|---|---|---|
| Gemini Live bağlantısı | 5,1 sn | 4,9 sn |
| İlk karşılama sesi | 7,3 sn | 6,0 sn |
| Boşta CPU (tek çekirdek %, ortanca) | 40,6 | 35,9 |
| RAM | 171 MB | 176 MB |

Fark ölçüm gürültüsü içinde; değişiklikler performansı bozmadı. Boşta ≈%36-40 tek çekirdek (12 çekirdekte ≈%3) çoğunlukla
arayüz çizimi. Çekirdek görseli korunan alan olduğu için bu oturumda dokunulmadı.

## Claude ve EVREN görevleri
- EVREN kotası: ücretsiz, günlük sınırın çok altında.
- Kod incelemesi iki kez istendi: biri zaman aşımına uğradı, öteki boş cevap döndü (1200 jetonun hepsi düşünmeye gitti). Kullanılabilir
  sonuç alınamadı; inceleme Claude tarafından yapıldı (mikrofon kapatma kenar durumu bulundu, düzeltildi).
- Gizli/kişisel veri EVREN'e gönderilmedi; yalnız `jarvis.py` diff'i.
- Claude limiti bu oturumda dolmadı; görev yürütücüsü kullanılmadı.

## Çözülemeyenler / doğrulanamayanlar
- Gerçek insan sesiyle araya girme ve beklemeli kesmenin hissi (EVDE §8).
- Yanlış kesmenin asıl nedeni olan yankı kaçağı eşiği (fazlalık 2,2-2,5 bölgesi) yeniden ayarlanmadı. Elde yalnız 2 gerçek örnek
  var, bu yüzden eşiği oynatmak yerine kesme zararsız hâle getirildi.
- Çok uzun klasör yollarında (260 karakter üstü) Studio render'ı ses dosyasını yazamıyor; normal kullanıcı yollarında sorun yok.
- Bilinen sorunlar #34 (ajan araştırması yerine `research_start`) ve #36 ("sen karar ver" ile üretim): bu oturumdaki denemelerde
  görülmedi, ama kesin çözüm yapılmadı.
- Gemini TTS ile Reels ses seviyesi (#27, −22 LUFS) ölçülmedi: günlük 10 istek kotası korunmak için Edge kullanıldı (−17 LUFS).
- Boştaki arayüz CPU'su (≈%36-40 tek çekirdek): ölçüldü, iyileştirilmedi.

## Geri alma
- Bu çalışmanın tamamı ayrı dalda: dalı birleştirmemek yeterli.
- Birleştirildiyse: `git checkout geri-donus-otonom-gelistirme-oncesi -- "JARVIS Temiz"`. Etiket = `0430e48`.
- Zip: `%APPDATA%\JARVIS Temiz\yedek\otonom-gelistirme-oncesi.zip`.
- Ayar yedeği: `%APPDATA%\JARVIS Temiz\yedek\ayarlar.otonom-oncesi.json`. Ayarlar bu oturumda değiştirilmedi.
- Tek bir düzeltmeyi geri almak: ilgili commit'i `git revert <commit>` ile geri al.
