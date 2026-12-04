# JARVIS Otonom Geliştirme Raporu — 28-29 Kasım 2026

Dal: `gelistirme/otonom-gelistirme` (worktree `C:\Users\kaane\jarvis-calisma\otonom`), taban `0430e48` (`gelistirme/yeni-ozellikler`).
Ana dala birleştirme ve push YAPILMADI; inceleme için hazır.

## Kısa özet
- 4 Aralık (otonom zekâ çekirdeği, dal `gelistirme/otonom-zeka`): JARVIS'in altına bağımsız bir "bekçi" eklendi: güvenlik, bütçe, durdurma ve kurtarma
  dosyalarının özetini JARVIS'in dışında saklıyor, bu dosyalara dokunan değişikliği reddediyor, bozulursa temiz kopyadan geri yüklüyor. JARVIS ücretli
  hiçbir şeye geçemez: bütçe ayarı ne yazarsa yazsın 0 TL (eskiden ayardan açılabiliyordu, düzeltildi). Yeni muhakeme çekirdeği bir işi planlıyor, her
  adımı doğrulıyor, başarısız yöntemi öğrenip bir sonrakinde denemiyor, kullanıcı durdurunca duruyor. Ayrıntılı ve dürüst döküm `JARVIS_OTONOM_ZEKA_RAPORU.md`
  dosyasında. Tam paket 1403 test geçti; izole yama önerisi hattı ve yönetici izinli sert durdurma eklendi; bekçi taban çizgisi yazıldı, sürücü zamanlanmış görev olarak çalışıyor; yerel kodlama modeli bilerek eklenmedi (beyin yalnız Gemini).
- 29 Kasım (ses turu): laptopa dokunma, sürtünme, klavye ve rüzgâr gibi sesler artık JARVIS'in sesini kısmıyor ve kesmiyor.
  JARVIS artık bir sesi "kullanıcı" saymak için insan sesine özgü perdeyi (sesli harf titreşimi) arıyor; kısa darbeleri ve tek
  karelik sesleri yok sayıyor. Ölçüm: gerçek cihaz kayıtlarına karıştırılan 17 mekanik sesin önceden 16'sı tepki tetikliyordu
  (3'ü JARVIS'i tamamen susturdu), şimdi hiçbiri. Gerçek kullanıcı sözü yine her seferinde yakalanıyor.
- Türkçe algılama araştırıldı: JARVIS'in mikrofon işlemesi (yankı engelleme + gürültü bastırma) Türkçeyi bozmuyor (ölçüldü).
  Gerçek kullanımdaki hataların kaynağı Google'ın yazıya dökmesi ve konuşma duraklamasında cümlenin bölünmesi; bunlar Gemini
  tarafında, kullanıcıyla gerçek sesle denenmeden değiştirilmedi.
- GitHub'da 27 açık kaynak proje incelendi (yıldız, lisans, bakım). Yeni bağımlılık eklenmedi: ölçümler mevcut sistemin bu
  sorunları çözdüğünü gösterdi; gerekçeler aşağıda.
- 28 Kasım turunda 11 hata düzeltilmişti (kendi yankısıyla susma, "yarın" hatırlatıcı/hava, ajan sonucu, araştırma...).

## Güncel durum
- 29 Kasım ses turu bitti ve ana dala (`gelistirme/yeni-ozellikler`) birleştirildi. Tam paket: **1279 testin hepsi geçti**
  (kısa TEMP ile, 21 dk). JARVIS'i yeniden açınca devreye girer.
- Gerçek sesle (kendi sesin, laptopa dokunma) denenmesi gerekenler: `tests/EVDE_YAPILACAK_TESTLER.md` §8.

## 29 Kasım ses turu — ayrıntı
### Ses sisteminde gerçekte ne çalışıyor (kodda doğrulandı)
| Teknoloji | Durum |
|---|---|
| VAD | Var: yerelde WebRTC VAD (söz kesme adayı), sunucuda Gemini otomatik VAD (START/END LOW, sessizlik 800 ms, ön dolgu 300 ms) |
| AEC | Var: WebRTC AEC (livekit APM), gecikme ölçülür |
| Gürültü bastırma (NS) | Var: WebRTC NS (APM içinde) |
| Otomatik kazanç (AGC) | Kapalı (bilinçli) |
| Konuşmacı doğrulama / ayrıştırma | YOK (kayıt/onay gerektirir; kullanıcı zorunlu kayıt istemedi) |
| Darbe/geçici gürültü ayırma | YENİ: perde (otokorelasyon) + hızlı sönme elemesi |
| Ön tampon (pre-roll) | Var: ~1 sn, kesmede ilk kanıttan 150 ms önceden |
| İki aşamalı söz kesme | Var ve iyileştirildi: aşama 1 kısma (≥2 kanıt/95 ms), aşama 2 kesme (600 ms'de ≥5 kanıt) + beklemeli kesme |
| Yanlış tetiklenmede devam | Var: doğrulanmayan kesmede kaldığı yerden sürer (gerçek kullanımda 29.11 01:03:21 görüldü) |

### Ölçümler (önce → sonra)
- Mekanik gürültüde tepki: 16/17 → 0/17; yanlış kesme 3 → 0; yanlış kısma 19 → 0 (gerçek cihaz kayıtları + sentetik
  sürtünme/darbe/klavye/rüzgâr; gerçek gövde dokunuşu kayıtlarda yok, EVDE §8).
- Gerçek kullanıcı (hoparlörden vekil ses) yakalama: 2/2 → 2/2; kesme gecikmesi 0,68/0,55 sn → 0,80/0,55 sn.
- JARVIS'in kendi yankısıyla tek karelik hafif kısma: 2 → 0.
- Ek işlem maliyeti: 0,03 ms/kare (kare 30 ms).
- 3-4 ms tepki hedefi: teknik olarak mümkün değil. Mikrofon karesi 30 ms; hoparlör→mikrofon gecikmesi bu laptopta 200-430 ms;
  güvenilir karar en az 2 kare (60 ms) ister. Daha kısa eşik yankı ve darbelerle yanlış tetikler.
- Türkçe kelime hata oranı (yerel faster-whisper ile, 10 cümle × normal/hızlı × temiz/gürültülü): ham 7,9-10,1 %, JARVIS işleme
  sonrası 5,6-11,2 %; fark ölçüm gürültüsü içinde (1 kelime ≈ %1). Hataların çoğu yazım farkı ("dokuzda" ↔ "9'da").
- Gerçek kullanım dökümü (29.11 01:03-01:07, 18 söz): çoğu doğru; hatalar "AI Shorts Stüdyo" → "Art Art Shore Stüdyo",
  bir cümlenin "…yapar mısın bir" diye duraklamada bölünmesi (sunucu VAD'ı).

### Hoparlörle sentetik canlı deneme (29.11 01:18-01:24)
- Üç denemede de Gemini oturumu hoparlörden çalınan kullanıcı sesini hiç yazıya dökmedi (mikrofon tepesi 1100-5500).
- Aynı durum dünkü doğrulanmış kodda da oldu → sorun kodda değil, ortamda (gece ses seviyesi/cihaz ya da Google tarafı).
  Bu yüzden bu tur hoparlörlü canlı sonuç YOK; doğrulama gerçek cihaz kayıtlarıyla yapıldı.

### GitHub araştırması (29.11.2026, GitHub API: yıldız | son güncelleme | lisans)
| Proje | Yıldız | Güncelleme | Lisans | Karar |
|---|---|---|---|---|
| snakers4/silero-vad | 10,8 bin | 2026-11-26 | MIT | Ertelendi: perde+sönme elemesi ölçülen sorunu 0'a indirdi; Silero modeli indirme + gerçek kayıtla kıyas ister |
| livekit/livekit (+APM) | 22,4 bin | 2026-11-28 | Apache-2.0 | Zaten kullanılıyor (AEC/NS) |
| xiph/rnnoise | 6,0 bin | 2025-02 | BSD-3 | Reddedildi: WebRTC NS zaten var, Türkçe ölçümde NS sorun çıkarmadı |
| Rikorose/DeepFilterNet | 5,1 bin | 2026-11-06 | MIT/Apache | Reddedildi: torch/ağır, gerçek zamanlı CPU yükü; ölçülen ihtiyaç yok |
| speechbrain/speechbrain | 12,0 bin | 2026-11-25 | Apache-2.0 | Reddedildi (şimdilik): konuşmacı doğrulama kayıt (enrollment) ister + torch |
| pyannote/pyannote-audio | 10,8 bin | 2026-11-24 | MIT | Reddedildi: ayrıştırma çevrimdışı/ağır, HF anahtarı ister |
| SYSTRAN/faster-whisper | 27,1 bin | 2026-11-25 | MIT | Zaten kurulu (Studio); bu turda ölçüm aracı olarak kullanıldı |
| ggml-org/whisper.cpp | 55,6 bin | 2026-11-26 | MIT | Gerek yok (faster-whisper var); Gemini ASR'yi değiştirmek kural dışı |
| livekit/agents | 15,4 bin | 2026-11-28 | Apache-2.0 | Fikir: iki aşamalı kesme zaten benzer; çerçeve değiştirilmez |
| pipecat-ai/pipecat | 17,5 bin | 2026-11-28 | BSD-2 | Fikir kaynağı; ikinci ses altyapısı kurulmaz |
| pipecat-ai/smart-turn | 1,7 bin | 2026-11-09 | BSD-2 | Aday (sonraki): cümle-sonu tahmini, cümle bölünmesine çare olabilir; Gemini VAD'ını elle yönetmeyi gerektirir → gerçek mikrofon denemesi şart |
| TEN-framework/ten-framework | 11,2 bin | 2026-11-28 | Apache+şart | Reddedildi: ayrı ajan çerçevesi |
| dscripka/openWakeWord | 3,0 bin | 2025-12 | Apache-2.0 | Gerek yok (sürekli dinleme; uyandırma kelimesi istenmedi) |
| wiseman/py-webrtcvad | 2,5 bin | 2024-07 | MIT | Kullanılıyor |
| ricky0123/vad | 2,1 bin | 2026-09 | ISC | Tarayıcı içindir, uygun değil |
| langchain-ai/langgraph | 45,5 bin | 2026-11-26 | MIT | Reddedildi (Neural V9 kararı: ağır bağımlılık) |
| microsoft/autogen | 62,0 bin | — | arşivlendi | Reddedildi: arşivlenmiş |
| crewAIInc/crewAI | 61,3 bin | 2026-11-28 | MIT | Reddedildi: litellm vb. ağır, mevcut ajan motoru var |
| OpenHands | — | — | MIT | Reddedildi: Docker + ayrı ajan; JARVIS içine uygun değil |
| browser-use/browser-use | 122,3 bin | 2026-11-28 | MIT | Ertelendi: Playwright + LLM; ücretsiz Gemini kotasıyla güvenilir değil |
| microsoft/playwright-python | 15,1 bin | 2026-11-27 | Apache-2.0 | Ertelendi (T9: gerçek masaüstünde test gerekir) |
| mem0ai/mem0 | 69,6 bin | 2026-11-27 | Apache-2.0 | Reddedildi (önceki karar: FTS5 hafıza yeterli, yazma başına LLM çağrısı) |
| letta-ai/letta | 25,6 bin | 2026-10-18 | Apache-2.0 | Reddedildi: sunucu tabanlı |
| modelcontextprotocol/python-sdk | 25,0 bin | 2026-11-17 | MIT | Ertelendi (Neural: MCP istemcisi onay bekliyor) |
| public-apis/public-apis | 501,9 bin | 2026-11-27 | MIT | Zaten kullanılıyor (api_ag kaynak listesi) |
| FFmpeg | 68,3 bin | 2026-11-28 | LGPL/GPL | Zaten kullanılıyor |
| ComfyUI | — | — | GPL-3 | Onay bekliyor (≈10+ GB model indirme, Dizi Stüdyosu) |

### Bu turda değişen dosyalar
`soz_kesme.py` (perde şartı `voicing`, `VOICE_MIN`, hızlı sönme `DECAY_MAX`, kısma `DUCK_NEED=2`/`DUCK_SPAN`), yeni
`tests/test_mekanik_gurultu.py`, `tests/ses_altyapisi_hash.json` (bilinçli güncelleme). Geri dönüş etiketi
`geri-donus-ses-iyilestirme-oncesi` (= `3bb0fac`).

## Önceki tur özeti (28 Kasım)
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

## 28 Kasım turunun durumu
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
# 2026-12-01 — OpenJarvis uyumluluk katmanı

- OpenJarvis'in ayrı çalışma kopyası ana JARVIS'e ikinci bir ses/beyin olarak bağlanmadı; bunun yerine mevcut kalıcı modüllere güvenli bir yetenek eşleme katmanı eklendi.
- Yeni `openjarvis_entegrasyon.py`: derin araştırma, FTS5 hafıza, planlı izleme, Neural ajan orkestrasyonu, kod asistanı, günlük özet, araç/skill kataloğu ve denetim durumunu salt okunur raporlar.
- Yeni `panel/m_openjarvis.py`: AYARLAR menüsünde yetenek eşleştirmesi ve OpenJarvis kaynak klasörü görünümü.
- Yeni `openjarvis_status` aracı: sesli komutla yalnızca entegrasyon durumunu bildirir; işlem başlatmaz.
- Koruma: `jarvis.py`, Gemini Live, mikrofon/hoparlör, ses kesme ve mevcut kalıcı hafıza akışlarına dokunulmadı.
- Doğrulama: yeni entegrasyon testleri 2/2 geçti; Python derleme kontrolü geçti. Tam panel testi bu makinede eksik `numpy/psutil/PIL` ve ağ/kota kaynaklı mevcut test bağımlılıkları nedeniyle temiz tamamlanamadı.

# 2026-12-01 — Uzun video motoru, ilk teknik prototip

> Depolama düzeltmesi (sonraki ölçüm): C: üzerinde 113.901.641.728 bayt, yaklaşık 106 GiB boş alan var; D: sürücüsü bu Windows oturumunda bağlı değil. Aşağıdaki 7,6 GiB değeri ilk ölçümün anlık durumuydu ve artık model seçimini sınırlayan güncel veri olarak kullanılmamalı. RTX 4060 Laptop GPU'nun 8 GiB VRAM ve sistemin 16 GiB RAM sınırı sürüyor. ComfyUI'nin resmi Wan2.2 5B kılavuzu, 8 GB VRAM'de yerel offload ile çalışabileceğini belirtiyor; bir sonraki izole gerçek model denemesi için aday budur. Bu makinede ComfyUI/torch henüz kurulu değil.

> Kurulum güncellemesi: Son cümledeki "henüz kurulu değil" durumu değişti. Resmi ComfyUI kaynakları izole `Documents/Codex/.../work/ComfyUI` alanına klonlandı; ayrı Python ortamına PyTorch 2.14.1+cu130 ve ComfyUI 0.46.0 bağımlılıkları kuruldu. `torch.cuda.is_available() == True`; yerel `127.0.0.1:8189/system_stats` API'si RTX 4060'ı ve 8.185.216.000 bayt VRAM'i raporladı. Test sunucusu kapatıldı. Ana JARVIS Python ortamına dokunulmadı.
>
> Resmi ComfyUI Wan2.2 TI2V 5B dosyaları: diffusion 9.999.658.848, VAE 1.409.400.960, text encoder 6.735.906.897 bayt; toplam yaklaşık 18,15 GB. Depolama yeterli. Doğrudan CDN aktarımı yaklaşık 0,4 MB/sn (ilk 10 GB için saatler), Hugging Face Xet denemesi de düşük hız verdi; uzun indirme durduruldu. 7.786.496 baytlık eksik ilk dosya `.partial` olarak korunuyor, model dosyası sayılmıyor. Gerçek AI metinden/fotoğraftan video henüz üretilmedi; bundan sonraki adım model ağırlıklarını tamamlayıp kısa işin VRAM/RAM ve kalite sonucunu ölçmek.

- İzole `gelistirme/video-motoru` worktree'sinde geliştirilen `studio/uzun_video.py` ana çalışma ağacına eklendi. Mevcut `jarvis.py`, Gemini Live, ses çekirdeği, HUD ve kalıcı veri modülleri değişmedi.
- Programatik kare üretimi: gerçek hareket eden yörünge nesneleri ve animasyonlu veri grafiği; FFmpeg ile 1920×1080, 30 FPS, H.264. İsteğe bağlı WAV seslendirme AAC olarak eklenir.
- Donanım: RTX 4060 Laptop GPU 8188 MiB VRAM (ölçüm anında 7573 MiB boş), i5-12450H, 16 GB RAM, C: üzerinde yaklaşık 7,6 GiB boş alan. Mevcut Python ortamında imageio-ffmpeg, Pillow ve Kokoro ONNX zaten bulunuyor; büyük model indirilmedi, ücretli servis kullanılmadı.
- Gerçek kısa test: 4,00 saniye, 120 kare, 1920×1080/30 FPS, H.264 + AAC, 514 KB; yerel Kokoro İngilizce anlatım 3,37 saniye. Render 0,59 saniye. 0,5 ve 2,5 saniyedeki kareler farklı; görsel gözle incelendi.
- 8 dakika teknik kapasite testi: 8 adet 60 saniyelik programatik bölüm; 14.400 kare, 480 saniye, 35,3 MB, render 62,79 saniye. Bu örnek sessiz ve basit grafik döngülerinden oluşuyor: belgesel kalitesi veya 8 dakikalık tamamlanmış içerik olarak **kabul edilmiyor**.
- Açık işler: lisansı doğrulanmış hareketli kaynak görüntü akışı, metinden/fotoğraftan üretici model seçimi ve donanım denemesi, gerçek sahne planı, anlatım-zaman çizelgesi, müzik/efekt, özgün 8 dakikalık bölüm, otomatik kalite kapısı, UI/ajan çağrısı. Bunlar tamamlanmış gibi gösterilmemeli.
- Model kararı: 8 GB VRAM ve 7,6 GiB boş disk ile LTX Desktop'ın 9 GiB/100 GiB eşiklerinin altında; HunyuanVideo 45–60 GB VRAM ister. Wan 2.2 ve LTX 2B daha sonra ayrı depolama/VRAM ölçümüyle değerlendirilmeli. Remotion lisansı ticari bağlama göre özel şartlar içerir. Öncelik mevcut FFmpeg, Kokoro ve JARVIS'in `dizi/render.py` hareketli 2D hattını geliştirmek.

