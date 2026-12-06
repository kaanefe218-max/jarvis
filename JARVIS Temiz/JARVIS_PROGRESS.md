# JARVIS — İlerleme Günlüğü

Her kayıt: ne değişti · neden · hangi dosyalar · hangi testler · sonuç · kalan sorun · sıradaki.

## 2026-11-19 — Önceki oturumlar (özet; ayrıntı CLAUDE.md ve git geçmişi)
- Kontrol paneli (14 modül), çekirdek HUD, Gemini-only beyin, en iyi ücretsiz model seçimi + ölçüm, kararlılık katmanı (`baslat.py`, `saglamlik.py`),
  tek AYARLAR düğmesi + yuvarlak sistem göstergeleri, holografik pencere sistemi (`panel/hud.py`, `panel/viz.py`), efekt kalitesi ayarı.
- Son durum: 279 test OK, etiket `kararli-2026-11-19-holografik`, commit `c2c16a8`.

## 2026-11-19 — Otonom geliştirme oturumu
- **Kullanıcı denemesinden sonra `gelistirme/otonom` → `fix/akici-konusma` birleştirildi (fast-forward, d2d8a81, etiket `kararli-2026-11-19-otonom`).** Gerçek donanım kontrolleri hâlâ `EVDE_YAPILACAK_TESTLER.md` §3f-3h'de.
- Dal `gelistirme/otonom`, geri dönüş etiketi `geri-donus-otonom-oncesi`, kararlı etiket `kararli-2026-11-19-holografik`. Plan/belgeler oluşturuldu (47e6ad1).

### T1 — Bütünlük testleri (2313833)
Ne: `tests/test_butunluk.py` (tüm .py derlenir, modüller import edilir, bilinmeyen 3. taraf bağımlılık yok, kullanılmayan import sayısı ≤25, araç bildirimi↔işleyici uyumu (HANDLERS'ta olmayanlar Core'da işlenmeli),
araç tanımı boyutu <60k, hiçbir panel butonu komutsuz değil, pasif butonlar "Henüz kullanılamıyor" der). Neden: ölü/uyumsuz kodu otomatik yakalamak. Değişen: 20 dosyada 43 kullanılmayan import silindi.
Test: 290 OK. Kalan: yok.

### T2 — Arayüz ses efektleri (c4460b8)
Ne: `sesler.py` (numpy ile üretilen open/close/click/boot/shutdown/scan/ok/err; winsound ayrı iş parçacığı; Gemini konuşurken çalmaz; hız sınırı; seviye eğrisi + tepe sınırı %55).
Bağlantılar: panel aç/kapa (`shell`), buton basışı (`kit`), başarı/hata mesajı, tarama (research/screen/shorts işleri), açılış/kapanış (`jarvis.App`), Ayarlar > "Arayüz sesleri" (aç-kapa, seviye, dene).
Ses altyapısı korunumu: `tests/ses_altyapisi_hash.json` (Speaker, BargeDetector, BargeGate, Core.live_config, Core._session kararlı sürümle birebir aynı). Gerçek winsound denemesi: hata yok, `play()` 2 ms.
Test: `tests/test_sesler.py` 20 test. Kalan: gerçek hoparlörde duyulabilirlik/denge ve mikrofonun sesi duyup duymadığı kullanıcı kontrolü (EVDE §3h).

### T3 — Kaynak testleri · T4 — Shorts çıktı doğrulama (c4460b8)
`tests/test_kaynak.py`: 60 aç/kapat döngüsü sonrası widget/zamanlayıcı birikmez, animasyonlu hızlı aç-kapa temiz, mesaj seli bellek şişirmez, 500 kare sonrası RSS<+30 MB / iş parçacığı / tuval öğesi sabit.
`studio/dogrula.py`: 1080x1920, kodek, süre, ses kanalı, tam sessizlik, siyah açılış denetimi (bilgilendirici; `render_one` sonucuna `dogrulama` ve kalite sorunlarına eklenir, render'ı asla bozmaz). `tests/test_studio_dogrula.py` 11 test (gerçek ffmpeg, sentetik klipler).

### T5 — Kalite denetimi #1
Bulgular/düzeltmeler: (1) `modeller.probe_all` her 15 dk 4 Gemini çağrısı yapıyordu → son 45 dk'da başarılı model atlanır (`_good` TTL), `tests/test_modeller.py` +1 test; (2) 43 ölü import silindi; (3) güvenlik taraması temiz;
(4) araç tanımı boyutu testle sınırlandı. Açık: `Core`/`App` çok büyük dosya (jarvis.py 2300+ satır) — çalışan kod, bölme riski yüzünden dokunulmadı.

### T6 — Ayrı pencerelere holografik çerçeve · T7 — Planlı otomasyonlar · T10 — Kalite denetimi #2
T6: `hud.decorate_window` (4 köşe parantezi, ince ışık çizgisi, `-alpha` belirme) Hafıza ve Studio pencerelerine; işlev değişmedi; testle bir hata yakalandı (Canvas.lift widget yükseltmez → `tk.Misc.lift`).
T7: `zamanli.py` (+ panelde Otonom Görevler > Planlı otomasyon: Ekle / Şimdi çalıştır / Aç-kapat / Sil), `jarvis.App` sonucu `sys` bildirimi + "ok" sesi olarak gösterir; `JARVIS_NO_SCHEDULER=1` testte kapatır. `tests/test_zamanli.py` 18 test.
T10: test izolasyon denetimi → konuşma kuyruğu (`bellek_bekleyen.json`) testlerde gerçek AppData'ya yazıyordu (test_ajan içe aktarma sırası değişince ortaya çıktı); gerçek dosya yedekten geri yüklendi, `JARVIS_BELLEK_PENDING` test ortamına eklendi, `VeriYalitimi` testi sabit yolları denetler.

### T8 (v1) — Otonom görev motoru
Ne: `ajan.py` (SAFE_STEPS beyaz listesi: web_lookup, memory_search, get_weather, sys_info, list_notes/reminders/events/timers, task_manage(list), add_note), plan doğrulama, adım çalıştırma (`router.dispatch`), iptal/duraklat, onay isteyen adımı atlama,
Gemini ile rapor (yoksa ham sonuç), geçmiş (`ajan_gecmisi.json`, son 15). Panel: Otonom Görevler → hedef girişi, Planla ve çalıştır / Duraklat-Devam / İptal, adım tablosu, rapor, görev akışı zinciri. "Zamanlanmış otomasyon" pasif.
Gerçek doğrulama: "İstanbul'da hava ve CPU/RAM" → 2 adım (get_weather, sys_info) + Türkçe rapor, 30 sn (soğuk model seçimiyle). Test: `tests/test_ajan.py` 30 test.
Kalan: sesli başlatma, yeniden planlama, planlı otomasyon.

## 2026-11-20 — PC: klasör/dosya oluşturma (`gelistirme/pc-dosya`)
- Kullanıcı isteği: "masaüstüne klasör oluşturabilsin, PC'de istediklerimi yapabilsin". Tarama sırasında `pc_do` "Masaüstüne yeni bir klasör oluştur" cümlesini anlayamamıştı.
- `pc.files_tool`: yeni eylemler create_folder, create_file, copy, move, rename (+ `name/text/dest` parametreleri); `place_dir()` masaüstü/belgeler/indirilenler/resimler/videolar/müzik adlarını (ek almış hâlleriyle: "masaüstüne") gerçek klasöre çözer (OneDrive yönlendirmesi dahil: `C:\Users\kaane\OneDrive\Desktop`).
- `route()`: "Masaüstüne X adında klasör oluştur", "Belgelerime Fatura klasörü yap", `"Ad" klasörü`, "notlar.txt dosyası oluştur" gibi cümleler yerelde (LLM'siz) anlaşılır.
- Güvenlik: hiçbir şey ezilmez/silinmez ("(2)" eklenir), yalnız kullanıcı klasörleri; sistem/AppData/Program Files/JARVIS proje/git içi reddedilir; yalnız metin uzantıları (.txt .md .csv .json .log .srt .rtf), çalıştırılabilir uzantıya yeniden adlandırma yok; 1 GB üstü kopya yok; silme hâlâ onaylı + Geri Dönüşüm. Otonom görev beyaz listesi (`ajan.SAFE_STEPS`) değişmedi: ajan bu araçları kullanamaz.
- Test: `tests/test_pc_olustur.py` (21 test, gerçek masaüstüne dokunmaz). Gerçek masaüstünde elle denendi (klasör + dosya oluştu, sonra temizlendi).

## 2026-11-21 — GitHub'daki JARVIS projelerinden eksik özellikler (`gelistirme/yeni-ozellikler`)
- Araştırma: adirangel/JARVIS, qItzblue/Jarvis, FatihMakes/Mark-L, bertrandmbanwi/Jarvis, harsh-raj00/my-jarvis README'leri (küçük projeler; yalnız README okundu, kod çalıştırılmadı).
- Eklendi: `haber.py` (haber + kur), `ozet.py` (günlük özet), `pc_clipboard`, `bellek.consolidate` (eski konuşma özetlerini birleştirme). Ayrıntı ve bilerek yapılmayanlar: CLAUDE.md.
- Test: `tests/test_yeni_ozellikler.py` (23), `tests/test_bellek_ozet.py` (7); haber/kur/özet gerçek ağda, pano gerçek Windows panosunda elle denendi (eski pano geri yüklendi).

## 2026-11-21 — API Anahtarları sekmesi (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "API'ler diye bir sekme/tuş; JARVIS'e gerekli bütün API'ler orada olsun, olmayanları akşam eve gidince yükleyeyim".
- `anahtarlar.py` (yeni): servis kataloğu (Gemini = ZORUNLU; Finnhub, AviationStack, Telegram bot, Pexels, YouTube Data = isteğe bağlı, "yer ayrılmış") + şifreli depo
  `%APPDATA%\JARVIS Temiz\anahtarlar.dpapi` (Windows DPAPI, tek şifreli JSON). Ortam değişkeni önceliklidir. Gemini eskisi gibi `anahtar.dpapi` + `jarvis.change_key`
  ile yönetilir (ses çekirdeğine dokunulmadı); burada yalnızca durumu okunur. Değer kayda/mesaja yazılmaz, yedeklenmez; `get(id)` ileride bağlanacak modüller içindir.
- `panel/m_api.py` (yeni, 14. modül, 🔑 "API'ler", AYARLAR menüsünde): her servis için kart (durum: kayıtlı/eksik/ortamdan), maskeli giriş, Kaydet, Sil (onaylı), "Anahtarı al ↗"
  (servisin kayıt sayfasını açar), "Eksikleri panoya kopyala" (yalnız ad + adres), anahtar gerektirmeyen çalışan servislerin listesi.
- DİKKAT: yer ayrılmış servisleri henüz hiçbir özellik kullanmıyor; kaydetmek onları devreye sokmaz, sadece hazır bekletir. Şu an gerçekten gereken tek anahtar Gemini.
- Test: `tests/test_api_anahtar.py` (21), tam paket 450 OK. Panel/test sayıları 13→14 modül olarak güncellendi.
- Genişletme (aynı gün, kullanıcı isteği "ücretsiz bütün API'leri ekle"): katalog 22 servise çıktı, 7 gruba ayrıldı (Finnhub, Alpha Vantage, CoinGecko, GNews, Tavily, OpenWeather, OpenRouteService, AviationStack, 17TRACK, ElevenLabs, Spotify id/secret, Pexels, Pixabay, YouTube, Telegram, GitHub, NASA, TMDB, football-data). Başka LLM anahtarı bilerek yok (beyin yalnız Gemini). Testler 24; kayıt koşulları servislerce değişebilir, doğrulanmadı.

## 2026-11-23 — Reels: animasyonlu video (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "reels videosu hazırla dediğimde sadece yazı ve ses olmasın, animasyon da olsun". Önceki video: gradyan arka plan + altyazı.
- `reels_anim.py` (yeni): her sahneye Gemini'nin seçtiği renkli emoji "kahraman" (hareketli: pop / düşme-zıplama / dönerek giriş, süzülme, her kelime grubunda nabız) +
  dönen ışınlar / genişleyen halkalar / yörüngede mini ikonlar (sahneye göre dönüşümlü), süzülen ışık lekeleri, yükselen parçacıklar, sahne geçişinde beyaz parlama,
  başlığın kayarak girmesi, kapakta ikon. Yeni bağımlılık yok (Pillow+numpy); emoji yazı tipi Windows `seguiemj.ttf`, yoksa parlayan küre yedeği.
- `reels.py`: komut istemine sahne başına `emoji` alanı; `assign_emojis` (model emojisi geçersizse metinden anahtar kelime, o da yoksa tona göre); `Renderer` ikonu çizer,
  başlık üste, altyazı alta (H*0.70) taşındı. `JARVIS_REELS_STATIC=1` eski yazılı videoyu verir; animasyon modülü bozulursa video yine yazılı çıkar.
- Gerçek görüntü kontrolü: 12 kareli kontak sayfası ve kapak elle incelendi; ek maliyet ≈33 ms/kare (eskiden toplam ≈75 ms/kare, ffmpeg dahil).
- Sınırlar: ikonlar emoji (yapay zekâ görseli/stok video değil; Pexels anahtarı eklenirse gerçek stok video sonraki adım olabilir). ZWJ/ten rengi emojiler tek karaktere iner.
- Test: `tests/test_reels_anim.py` (19).

## 2026-11-23 — Reels: gerçek fotoğraflar + geçişler (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "gerçek fotolar, animasyonlar, geçişler olsun". Emoji animasyonu (21458fc) sonrası bir adım ileri.
- `reels_foto.py` (yeni): sahne başına arama → Pexels/Pixabay (anahtar varsa) ya da Wikimedia Commons (anahtarsız) → ≤3 aday indir → Gemini (LITE) ana özneye göre seçer → uymazsa
  sahne fotoğrafsız kalır. Lisans süzgeci (CC0/PD/BY/BY-SA), https+sunucu beyaz listesi, Pillow ile doğrula + yeniden kodla, kaynaklar `metin.txt`'ye.
- `reels.py`: komut istemine `foto` alanı; foto araması seslendirmeyle paralel; `Renderer` fotoğrafı Ken Burns + karartma ile çizer, sahne sınırlarında 0,4 sn geçiş (push/zoom/wipe/fade).
  Emoji sahnesindeki eski "beyaz parlama" geçişle değişti. `video=false` yanlış kullanımı için araç açıklaması sıkılaştırıldı (de3cc4c).
- Gerçek denemeler: 5 sahnelik kahve videosu 59 sn'de, 11,7 MB; kareler elle incelendi. Bulunan hata: dikey fotoğrafta Ken Burns kutusu yuvarlama yüzünden negatif çıkıyordu (testle yakalandı, düzeltildi).
- Bilinen sınırlar: Commons ile alaka kusurlu (bir denemede "coffee cherry branch" için domuz yavrusu seçildi; Gemini isteminde "emin değilsen 0" sıkılaştırıldı, yine de ara sıra olur); Commons 429 verebilir.
  Pexels/Pixabay anahtarı API sekmesine girilirse otomatik öncelik alır (kod hazır, anahtarla henüz denenmedi). Kaynak gösterimi (CC BY/SA) kullanıcıya düşer.
- Test: `tests/test_reels_foto.py` (23), `tests/test_reels_anim.py` (19).

## 2026-11-23 — Reels: daha kaliteli foto, altyazı ve seslendirme (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "güzel ama fotoğraflar, altyazı ve seslendirme daha kaliteli olsun".
- **Seslendirme** (`reels_ses.py`, yeni): Edge TTS yerine Gemini TTS (ücretsiz anahtarla çalışıyor; v1beta). Doğal tonlama, ton başına stil talimatı, sessizlik kırpma + ses seviyesi dengeleme.
  Başarısızlıkta tüm iş Edge'e düşer (tek ses). Ses seçenekleri `ses_ornekleri/reels_*.wav` (Puck, Orus, Fenrir hızlı; Charon, Kore, Aoede yavaş) + eski Edge Ahmet örneği.
- **Altyazı**: kelime zamanlı karaoke vurgusu. Gemini sesi için whisper-small hizalaması (≈0,4x gerçek zaman, CPU), Edge için `WordBoundary`. Parçalar ≤3 kelime/20 harf, noktalamada biter.
  Parça sonları artık bir sonrakinin başlangıcıyla çakışmıyor/boşluk bırakmıyor.
- **Fotoğraf**: önizleme→Gemini seçimi→tam boyut (orijinal ≤8 MB); bulanık/küçük elenir; ana özne odağı Ken Burns'ü yönlendirir; sahne başına keskinleştirme+canlılık.
  Önceki sürüm 1600 px küçük kopya indiriyordu (yumuşak görünüyordu); artık yerel çözünürlük (≈3000-4000 px).
- Bulunan sorunlar: (1) Wikimedia bu oturumda sık deneme yüzünden 429 verdi (IP sınırı) → 120 sn "dinlenme" devre kesicisi, 2 işçi, ≥0,45 sn aralık, yeniden deneme azaltıldı;
  (2) standart olmayan küçük resim boyutu (480/3000 px) 400/429 veriyordu → standart 500/1920 px; (3) API sekmesinde kayıtlı **Pexels anahtarı 401 veriyor** (geçersiz/yanlış yapıştırılmış olabilir) →
  reddedilen anahtar oturum boyunca denenmiyor, Commons'a geçiliyor; kullanıcıya bildirildi.
- Test: `tests/test_reels_ses.py` (23), `tests/test_reels_foto.py` (28), `tests/test_reels_anim.py` (19).

## 2026-11-23 — API anahtarları: canlı doğrulama (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "API geçersizse geçersiz ya da doğrulanamadı yazsın, onaylamasın" + "APİ'leri yükledim, bunları nerede kullanacak JARVIS?".
- `anahtar_dogrula.py` (yeni): 19 servis + Spotify çifti için canlı doğrulama; 3 durum (geçerli / geçersiz / doğrulanamadı); anahtar sızdırmaz (hata metninden temizlenir), yalnız https.
- `anahtarlar.py`: `verify/verify_all/status`, durum dosyası `anahtar_durum.json` (anahtarsız), anahtar değişince sonuç silinir. Pexels/Pixabay "kullanılıyor" işaretlendi.
- `panel/m_api.py`: kayıt sonrası "doğrulanıyor…" → sonuç; kart renkleri (✔ yeşil / ✘ GEÇERSİZ kırmızı / ? sarı / ○ doğrulanmadı), kart başına Doğrula, "Tüm anahtarları doğrula", ilk açılışta otomatik doğrulama, menü noktası uyarır.
- Kullanıcının kayıtlı 11 anahtarı gerçek servislere sorularak denendi (değerler yazdırılmadı): Gemini, Finnhub, Alpha Vantage, GNews, Tavily, AviationStack geçerli; ElevenLabs geçerli
  (kullanıcı bilgisi izni kapalı); **Spotify (Client ID/Secret) geçersiz, Pexels geçersiz (401), YouTube geçersiz**.
- Kullanım haritası: yalnız Gemini + Pexels/Pixabay (Reels fotoğrafı) bağlı; kalan geçerli anahtarlar henüz hiçbir araca bağlanmadı (kullanıcıya soruldu: hangileri önce).
- Test: `tests/test_api_anahtar.py` 53 (29 yeni).

## 2026-11-23 — Finans ve haber araçları: kullanıcının API anahtarları devrede (`gelistirme/yeni-ozellikler`)
- Kullanıcı seçimi: "Finans ve haber". Geçerli çıkan Finnhub, Alpha Vantage, GNews, Tavily anahtarları artık gerçekten kullanılıyor.
- `finans.py` (yeni): `get_stock` (Finnhub; şirket adı → sembol araması, ABD ana hissesi seçimi, 60 sn önbellek, Borsa İstanbul için açık ret) ve `get_gold` (Alpha Vantage `GOLD_SILVER_SPOT`;
  limit dolunca anahtarsız `gold-api.com`; gram TL tahmini). Çıktı her zaman "yatırım tavsiyesi değildir" der. `ajan.SAFE_STEPS`'e eklendi.
- `tavily_ara.py` (yeni) + `arastirma.lookup`: sesli web araması önce Tavily (2,3 sn, kısa hazır cevap), olmazsa DuckDuckGo. Canlıda "TCMB faiz kararı" doğru ve güncel yanıt verdi.
- `haber.py`: GNews yedeği. GERÇEK ÖLÇÜM: GNews ücretsiz planı haberleri 3-12 gün gecikmeli veriyor → birincil yapılmadı (Google Haberler gerçek zamanlı), yalnız yedek ve notlu.
  `get_rates("altın")` artık `get_gold`'a yönlendiriyor.
- API sekmesi: bu 4 servis "Şu an kullanılıyor" işaretlendi. Gerçek anahtarlarla tüm araçlar canlıda denendi (Apple/Tesla/NVDA, altın/gümüş, Tavily, GNews yedeği).
- Öğrenilen: Alpha Vantage `CURRENCY_EXCHANGE_RATE` XAU için geçersiz, `GOLD_SILVER_SPOT` doğru; Finnhub BIST 403; AV BIST `GLOBAL_QUOTE` boş. Ücretsiz AV saniyede 1 istek (art arda deneme "Information" döndürdü).
- Test: `tests/test_finans.py` (34); tam paket 586 OK.

## 2026-11-23 — Ses: Alp Ünlü'nün JARVIS V3'ü gibi (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: "sesi daha doğal yap, Alp Ünlü'nün JARVIS'i hangi sesi kullanmış, ondan kopyala" → "Alp nasıl yaptıysa aynı şekil yap".
- V3 incelemesi: ses `Charon` (bizim varsayılanla aynı ad), model `gemini-2.5-flash-native-audio-latest`, v1alpha, language_code/VAD/sıkıştırma yok, `personas.py`'de "KONUŞMA TEMPOSU" talimatı, karşılama cümlesi duraklamalı. Başka ses özelliği yok (ses çalma kodu bizimkinden basit).
- Yapılan: `ayarlar.json` → model 2.5 native audio + Charon; `jarvis.VOICE_STYLE`; duraklamalı karşılama. 6 karşılaştırma örneği `ses_ornekleri/canli/`. Gerçek config ile uçtan uca canlı deneme: araç çağrısı + ses OK.
- Bilinen bedel: 2.5 native audio ilk sesi daha geç (araçsız 3-4 sn) ve akıl yürütmede zayıf; geri dönüş: `ayarlar.json`'dan `model` satırını sil.

## 2026-11-23 — Açılış/kapanış sesleri: ark reaktörü (`gelistirme/yeni-ozellikler`)
- `sesler.py`: açılış (~3,6 sn) alçak vızıltı + yükselen elektrik çığlığı + ateşleme + kararlı vızıltı; kapanış (~2,3 sn) çığlık iner, vızıltı söner, röle "tık". `App.quit` kapanış sesinin bitmesini bekler.

## 2026-11-23 — Atlas arayüzü (`gelistirme/yeni-ozellikler`)
- Kullanıcı isteği: ChatGPT'de tasarladığı "JARVIS-Arayuz-Atlasi.pdf" (43 sayfa) gibi olsun, "biraz bilimkurgu havası ver, olmadıysa geri çevirebileceğimiz şekilde entegre et".
- Yapılan: `atlas_cekirdek.py` (halkalı çekirdek: noktalı küre, 14 tıklanır modül kutucuğu, dönen yaylar), `atlas_ui.py` (tam ekran + panel açıkken dar sütun düzeni, kartlar), `jarvis.py`/`panel/shell.py` bağlantıları,
  Ayarlar > "Arayüz teması". Geri dönüş: `ui_theme: "klasik"` + `yedek\atlas-oncesi.zip`. Gerçek ekranda ekran görüntüsüyle doğrulandı (hazır/dinliyor/konuşuyor/düşünüyor/sessiz/anahtar geçersiz, hover, panel açık).
- Bilinen eksik: modül sayfalarının içi henüz eski holografik çerçevede (atlas'ın düz sayfa tasarımına geçiş sıradaki iş); küçük konum haritası atlas ana ekranında yok.
- Test: `tests/test_atlas.py` (15).
- Aynı gün, ikinci iş: kullanıcı `JARVIS-Ana-Ekran.pdf` gönderdi ("ana ekran böyle olsun ama..." — mesaj "ama"da kesildi, devamı bilinmiyor) → yeni varsayılan tema `sade` (çekirdek + CPU/RAM + hava), `hava.current/kind_of`,
  `atlas_cekirdek.weather_icon`, çekirdek PDF'e yaklaştırıldı (küre küçüldü, ikonlar inceldi, gümüş yaylar). Atlas kartlı ekranı `ui_theme: "atlas"` ile duruyor. Test: `tests/test_atlas.py` 23.
- Üçüncü iş: kullanıcı "çekirdeğin yapısını bozma, fotoğrafta neyse o olsun, yalnız içindeki parçacıklar konuştukça sese göre hareket etsin" dedi → çekirdek PDF'teki görselin kendisi oldu (`atlas_foto.py`, `gorseller/cekirdek_taban.png`), küre canlı.
  Bulunan hata: atlas çiziminde `_voice_level` hiç güncellenmiyordu (yalnız klasik çizim güncelliyordu) → düzeltildi (ses seviyesi `atlas_ui.draw` içinde). Test: `tests/test_atlas.py` 27.

## 2026-11-23 — Studio: Restorasyon / ASMR modu (`gelistirme/yeni-ozellikler`; commit edilmedi)
- İstek: YouTube Shorts Stüdyosu'nu İngilizce restorasyon / satisfying ASMR kanalı için profesyonel editör gibi çalıştır; slayt hissi, robotik anlatım, gerileyen çıktı; bütçe 0 TL, varsayılan YEREL.
- Bulgu: eski Studio hattı konuşma gerektirir (`Videoda yeterli konuşma bulunamadı`) → konuşmasız işlem videosunda HİÇ çıktı vermez (referans: sentetik kaynakta eski hat bu hatayla düştü). Ayrıca `Settings.zoom` varsayılanı açıktı (her kesim/cümle başında 1,0↔1,10 nabız zoom'u) → kapatıldı. `git log -- studio`: son Studio değişiklikleri 11-19 (çerçeve/doğrulama); 11-23 commit'leri yalnız Reels → Studio kodunda bir gerileme commit'i bulunamadı.
- Yapılan: `studio/sahne.py, kurgu.py, montaj.py, sesmix.py, anlatim.py, kontrol.py, gozlem.py, restorasyon.py, ui_restore.py` (ayrıntı CLAUDE.md "Studio: Restorasyon / ASMR modu"); `pipeline.Studio.restore_*`, `voice.studio_restore` (studio.voice araç sayısı 9 → 10), arayüzde MOD seçici + kesit kartları + önizlemede kadraj çerçevesi; `dogrula.verify_output(min_bytes=)` parametresi.
- Doğrulama: `tests/test_studio_restorasyon.py` 40 test; tam paket 727 test: yalnız `test_panel.Esdeger.test_arka_planda_cok_gorev` (zamanlama) kırmızı — bu test değişikliklerden ÖNCEki HEAD'de de aynı şekilde kırmızı (git archive kopyasında doğrulandı). `test_regresyon` studio.voice araç sayısı 9→10 güncellendi.
- Gerçek restorasyon görüntüsü bu makinede bulunamadı (Downloads: konuşmacı/ekran kaydı, önbellek: oyun trailer'ı, eski çıktılar: yanık altyazılı konuşmalı klip) → kurgu KALİTESİ gerçek restorasyon videosunda doğrulanmadı; sentetik kaynak yalnız yapıyı sınar. Sahne motoru gerçek 3 dk'lık 1620×1080 videoda (trailer) çökmeden 8 sn'de analiz etti, plan+render+kontrol geçti.
- 2026-11-24 ek: kullanıcı "örnek vermeden kendisi video hazırlasın" dedi → "internetten ücretsiz klip bulsun" seçildi: `studio/bul.py` (Pixabay + YouTube CC BY arama; indirme yalnız onayla), arayüzde 🔎 ÜCRETSİZ KLİP BUL + onay kartları, `studio_restore(find/get)`. Gerçek restorasyon klibiyle (onaylı indirme) ilk gerçek doğrulama yapıldı; bulunan 3 sorun düzeltildi (siyah son kareler, kısa outro'yu sonuç seçme, yakın çekim uyarı gürültüsü). Testler `tests/test_studio_restorasyon.py` 47.
- 2026-11-24 ek 2: kullanıcı "videolar güzel, altyazıların rengini boyutunu videoya göre ayarla" dedi → `studio/altyazi.py` (renk/boyut/konum görüntüden ölçülerek seçilir), anlatım cümlesi altyazı olarak basılır, kesit yazıları da aynı stili kullanır; `montaj.py` eski sabit yazı fonksiyonları kaldırıldı, tutma karelerinde çift yazı karışımı hatası düzeltildi. Test: `tests/test_studio_restorasyon.py` 54. Gerçek pliers klibinde görsel doğrulandı (beyaz yazı + siyah kontur bulanık şeritte, mavi vurgu).
- 2026-11-24 ek 3: kullanıcı "hiçbir şeye dokunma, sadece altyazıların rengi ve konumu videoya göre ayarlansın" dedi → boyut uyarlaması geri alındı (sabit 92 px), konum en sade banda göre seçilir, renk bölge parlaklığı/tonuna göre. Test 55.

## 2026-11-24 — Studio: Konu seç → YouTube araştır → 5 Shorts (`gelistirme/yeni-ozellikler`; commit edilmedi)
- İstek: "Shorts hazırlayalım" → 3 konu önerisi (ilki otomotiv ASMR) → YouTube'da gerçek referans araştırması (izlenme yaşla, erişim durumu dürüst) → güçlü anlar (gerekçeli) → 5 farklı 9:16 Short → arayüzde 1-5 kart + sesli "Beş Shorts hazır. Hangisini beğendin?" + sesli seçim.
- Yapılan: `studio/konu.py, yt_ara.py, kaynak.py, bes.py, ui_bes.py`, `pipeline.Studio.bes_*`, `voice.studio_yt/studio_yt_open`, `kurgu.StoryOptions.lead/result`, `bul.download` → kaynak defteri. studio.voice araç sayısı 10 → 12 (`test_regresyon` güncellendi).
- GERÇEKTEN doğrulananlar: (1) YouTube araştırması canlı (far parlatma: 16 referans, tarih/izlenme/gün, 4-5 transkript); (2) an analizi + 5 Short üretimi gerçek CC BY klip (7 dk, "Rusty Electric Pliers Restoration") üzerinde: 5 farklı açılış, çakışmasız aralıklar, 1080×1920 H.264+AAC, kontrol geçti; (3) kaynak yokken akış doğru davranıyor (far parlatma: kayıtlı pense konuya uymadığı için kullanılmadı, eksik çekim tarif edildi). Doğrulanamayanlar: otomotiv (far/jant/paslı parça) görüntüsünde kalite; canlı Gemini sesli konuşmasının araçları doğru sırayla çağırması (araç tanımları yazıldı, canlı oturum denenmedi); "Shorts" etiketli referanslar (aramada çıkmadı).
- Testler: `tests/test_studio_bes.py` 25.

## 2026-11-24 — Gemini Live sohbet doğrulaması ve düzeltmeleri (`gelistirme/yeni-ozellikler`; commit edilmedi)
- İstek: sesli sohbeti Google'daki Gemini Live deneyimine yaklaştır (tek AI, duraksamada bekle, aynı oturum + önceki konuşmaya dönme, araya girince sesi kes, sohbet komut listesine gitmesin); yeni API/model/abonelik yok.
- Bulgular ve düzeltmeler ayrıntısı CLAUDE.md "Gemini Live sohbet davranışı doğrulaması": araç yanlış yönlendirmesi (`daily_brief`), eksik sohbet kuralları (prompt), araya girmenin kullanıcı ayarlarında kapalı olması (`aec/local_barge` false), 2.5 native audio güvenilmezliği (öneri: 3.8-live).
- Testler: `tests/test_sohbet.py` (11; yankı simülasyonu + sahte oturumla söz kesme + prompt/araç tanımı korumaları), canlı elle senaryo `tests/canli_sohbet_senaryo.py`. `test_regresyon` varsayılan ayar beklentisi bilinçli güncellendi.


## 2026-11-24 — Kendi YouTube kanalın: analitik + onaylı özel taslak yükleme + altyazı (`yt_kanal.py`; commit edilmedi)
- İstek: `youtube-studio-mcp` incelendi; faydalı olan A (salt okunur analitik), B (onaylı özel taslak yükleme), C (altyazı) alındı; yorum/silme/yayınlama/kanal ayarı bilerek alınmadı. Kod kopyalanmadı, yalnız standart kütüphane.
- Ayrıntı ve kurulum: CLAUDE.md "Kendi YouTube kanalın". Testler `tests/test_yt_kanal.py` (27, HTTP taklit). GERÇEK Google ile denenmedi (kullanıcının OAuth istemcisi gerekir).
- Sıradaki: analitiği Studio puanlamasına bağlamak (hangi Short tuttu → şablon ağırlığı).

## 2026-11-24 — YouTube kanal yönetimi + beş Shorts + güvenli yükleme (commit edilmedi)
- Ayrıntı CLAUDE.md "YouTube kanal yönetimi". Gerçek Google hesabıyla DENENMEDİ (OAuth istemcisi bekleniyor).

## 2026-11-24 (akşam) Eksikleri tamamlama turu
- Tam paket: 840 test (475 sn). Tek kırık eski `test_arka_planda_cok_gorev` idi; test hatası (sahte görev kendiliğinden bitiyordu) düzeltildi, sınıf yeşil.
- Gemini görüntü denetimi (`gozlem.py`) GERÇEK anahtarla denendi: tek istek, 9 kesit, gemini-3.5-flash-lite; açıklamalar görüntüyle uyumlu, aşamalar doğru. Varsayılan kapalı kalır.
- Yanık altyazı bilgi notu (`restorasyon._burned/_note_burned`): görüntüyü değiştirmez, plana uyarı ekler. +3 test (`YanikYaziNotu`).
- Hâlâ açık (onay/gerçek kaynak ister): doğal yerel TTS (Kokoro: torch kurulumu), ek gerçek restorasyon klipleri, kesit kesit önizleme.
- **Kokoro yerel doğal ses:** `kokoro-onnx` (torch yok, ek bağımlılık 6 küçük paket) kuruldu, model dosyaları (354 MB) `%APPDATA%\JARVIS Temiz\models\kokoro\` altına indirildi. `anlatim` motoru `kokoro` (varsayılan ses am_michael, hız 0,95); arayüzde "Yerel doğal ses (Kokoro)". whisper cümleyi doğru çözdü; anlatımlı sürüm uçtan uca QC geçti. Paket/model yoksa açık hata, diğer motorlar etkilenmez.
- **Üç yeni gerçek CC BY klip** (3 dk pas giderme, bozuk para temizliği, Prentiss mengene) + eski ikisi kurgulandı. Gözle bakınca: bitiş reklam kartı (FULL VIDEOS VISIT...) SONUÇ seçilmişti, sunucu konuşması açılış/sonuç olmuştu. Çözüm `studio/dislama.py`: seyrek örnekle (≤300 kare) YuNet yüz (kare alanının ≥%1,5'i) + başlık/bitiş kartı (kenarda dar palet ya da ≥2 satır iri yazı); aralıklar kurgudan çıkarılır, kısa boşluklar birleşir, sondaki kart sona uzar; plana "Kurgudan çıkarıldı" notu; ayar `skip_faces` (arayüzde "Konuşan yüz / başlık kartlarını atla"). Eşikler gerçek karelerde ölçüldü (sunucu yüzü ≈%2,8, işlem klibinde yüz yok). Konuşan vlog (`_AY5krZErfg`) artık 14 sn'lik kısa çıktı verip "görüntü kısa" der (doğru: işlem videosu değil).
- **Kesit çıktı önizleme:** kartta "Çıktıyı göster".

## 2026-11-26 — Neural System V9 (`gelistirme/neural-v9`; etiket `geri-donus-neural-v9-oncesi`)
- İstek: ChatGPT'de hazırlanan şartname — 23 birimlik çok ajanlı sistem, gerçek olay altyapısı, bütçe/güvenlik/onay backend'de, kolektif hafıza, kendini onarma, simülasyon, 3D kontrol merkezi + ana ekrana tek "Sistem" düğmesi; ana ekran/çekirdek/ses kodu korunacak.
- Başlangıç: 1029 test yeşil (değişiklik öncesi). İş ayrı git çalışma kopyasında (`..\son jarvis-neural-v9`) yapıldı; kullanıcının günlük JARVIS klasörüne dokunulmadı.
- Yapılan: `neural/` paketi (ayrıntı CLAUDE.md "Neural System V9"), `jarvis.py` App'e Sistem düğmesi + `open_neural`, 4 sesli araç, gözlemci kancaları.
- Doğrulama: `tests/test_neural.py` 41 test; tarayıcı panelinde arayüz (WebGL + 2D tuval + simülasyon) gözle; gerçek Edge `--app` penceresi açılıp canlı bağlandı; gerçek internet + gerçek Gemini ile bir araştırma görevi uçtan uca.
- Aynı gün düzeltme (kullanıcı: "sisteme bastığımda tarayıcıda sekme açıyor, açılan sayfa JARVIS'in sayfası olsun"): Sistem ekranı Edge penceresi Win32 ile JARVIS'in orta alanına gömüldü, tarayıcı başlık çubuğu ölçülüp gizlendi; gerçek `jarvis.App` + gerçek Edge ile ekran görüntüsüyle doğrulandı (ilk açılış 1,7 sn, tekrar 0,6 sn, Esc/aynı düğmeyle dönüş). Klavye girişi gerçek klavyeyle denenmedi.
- Aynı gün ikinci düzeltme (kullanıcı: "YouTube'a video üret dedim, Sistem ekranında hiçbir şey çalışmadı, hangi ajanı kullandığını bilmiyorum"): kayıt `kanal_uret` aracının (Studio) çalıştığını, ajan ağının habersiz olduğunu gösterdi → `neural/kopru.py`: her sesli araç ilgili ajana, Studio/Reels işlerinin gerçek aşamaları ilgili ajanlara bağlandı (canlı "JARVIS işi" görevi). Studio/Reels'e yalnız hata yutan gözlemci listesi eklendi. 6 yeni test; gerçek pencerede doğrulandı.
- Doğrulanamayanlar: canlı Gemini Live sesli konuşmada yeni araçların doğru seçilmesi (gerçek mikrofon gerekir), gerçek Shorts üretiminin ajanlarla baştan sona (dakikalar + kota; sahte araçlarla test edildi), gerçek JARVIS deposunda kendini onarma (geçici git deposunda test edildi), GPU süresi.
- Aynı gün üçüncü tur (kullanıcı şartnamesi "Neural V9 görsel ve işlevsel iyileştirme"): 3 katmanlı damar + kuyruklu paket + kontrollü bloom, görev-kanal etkinliği arka uçta sayılıyor (paralel paylaşım dahil), ajan iş izi (araç/API/model/iletişim/veri/başlangıç/sonuç/ilerleme), bağlı araç tespiti (`neural/baglanti.py`, ağsız), damar kartı, yazılım simülasyon senaryosu. Doğrulama: tarayıcıda gerçek ve simülasyon modunda ölçüm (paket yönü 214/214, bitişte 0 yanık damar), gerçek JARVIS penceresinde görüntü, nvidia-smi ölçümü. 3 yeni test (54).

## 2026-11-26 — AI Film Stüdyosu: özgün animasyon dizisi (`dizi/`)
Ne: kullanıcı şartnamesi "JARVIS Autonomous AI Studio – Story Intelligence Engine". Tek sesli komutla (`dizi_olustur`) şu akış çalışır: kitle/trend → 4 özgün fikir → gerekçeli seçim → Series Bible (kilitli görünüş/ses) → sezon planı → senaryo → psikoloji denetimi + sınırlı düzeltme → storyboard → Kokoro seslendirme → yerel 2D animasyon render → müzik/efekt miksajı → kalite kontrol (tahmini 10 puan + kapı) → yayın paketi → önizleme. Yayın yalnız onaylı `yt_yayin` akışıyla. Ayrıntı CLAUDE.md "AI Film Stüdyosu" ve `dizi/ARASTIRMA.md`.
Geri dönüş etiketi `geri-donus-dizi-studyo-oncesi`. Ses kodu hash testi yeşil.
Gerçek denemeler (ücretsiz Gemini, gerçek Kokoro, NVENC):
1. Gemini Bible JSON'u düz metinde bozdu, sistem yedeğe düştü. Ayrıca düzeltme turu senaryoyu 13 sn'ye kısalttı ve kalite kapısı bunu geçirdi. Düzeltme: JSON kipi, düzeltme kabul şartları (sahne sayısı korunur, süre penceresinde kalır, puan artar), sıkı kalite kapısı, omuz üstü çekimde odak hatası giderildi.
2. "The Smiling Woods" (Gemini evreni) üretildi; senaryo 16 sn ile kısa kaldı ve kalite kapısı doğru biçimde reddetti. Düzeltme: prompta en az replik/kelime sayısı, ilk sözün gecikmemesi, yakın planda ön plan katmanının gizlenmesi.
3. Aynı pilot yeniden yazıldı: 4 sahne, 12 replik, 33 sn hikâye + 2,6 sn bitiş kartı, tahmini 9,7/10, 0 siyah kare, −16,4 LUFS, kalite kapısını GEÇTİ. Üretim ≈6 dk (render ≈4 dk).
Testler: `tests/test_dizi.py` 36. Tam paket 1119 test koştu; 3 hata yeni menü satırından çıktı, testler güncellendi ve etkilenen 147 test yeşil.
Kalan: SDXL/ComfyUI/Wan (onaylı indirme), fonem tabanlı dudak senkronu, Kokoro duygu tonu yok, gerçek YouTube yükleme/öğrenme gerçek kanalda denenmedi, 2.+ bölüm henüz üretilmedi.

## 2026-11-27 — MASTER DEVELOPMENT PROTOCOL V9 (dal `gelistirme/yeni-ozellikler`; etiket `geri-donus-master-v9-oncesi` = `36cb74b`)
- İstek: kullanıcının şartnamesi (5 sistem: Neural 22 ajan, Universal API Network, AI Studio, Self-Evolution, Advanced Intelligence
  Engine V9). Büyük kısmı vardı; önce boşluk analizi (`JARVIS_DEVELOPMENT_PLAN.md`), sonra yalnız eksikler.
- Başlangıç: tam paket 1119 test OK (19 dk 21 sn). Ses altyapısı hash testi her aşamada yeşil.
- Yapılan:
  - 22 ajan şartnameye birebir hizalandı (`kayit.SPEC_ROLES`, eylemler yeni sahiplerine; Live araçları: pc_* → a21, hafıza → a22, yt/dizi → a05).
  - V9: `neural/zeka.py` (FAST/DEEP/MULTI/EVOLUTION otomatik + gerekçe, 16 bileşen öz denetimi, Resource Manager, Context Manager,
    proaktif uyarılar, yetenek envanteri), `neural/denetim.py` (zincirli denetim günlüğü), çelişki tespiti, korunan güvenlik katmanı genişletildi.
  - `api_ag.py`: 16 ücretsiz API (13 yeni, public-apis listesinden), merkezi kayıt + yönlendirici + önbellek/yeniden deneme/devre
    kesici/kota/yedek; `api_kesif` (listeden aday süzme, otomatik ekleme yok).
  - AI Studio: `studyo_kalite.py` (ölçümlü kalite kapısı), `studyo_hafiza.py` (kalıcı üretim dersleri → dizi senarist istemi);
    Reels/Studio/Dizi bitince Neural'da Kalite (a17) + Hafıza (a22) adımları (`kopru._post_production`).
  - Self-Evolution: `neural/evrim.py` (kod/kayıt/performans/OSV analizi, önceliklendirme, çözüm araştırması, doğal dil → görev,
    geri alma), onarım hattına temel ölçüm + önce/sonra + entegrasyon testi + OTOMATİK geri alma + deneyim hafızası; elle onaylı geri alma.
  - Arayüz: görev kartı/geçmişte V9 modu; Sağlık sekmesinde bileşenler, API ağı, denetim zinciri, uyarılar. Sesli: `neural_durum`
    gelisim/uyari/apiler, `neural_kontrol geri_al` (onay.STRICT).
  - Özellik anahtarları: `ayarlar.json → neural.api_ag / kalite_kapisi / oto_onarim`.
- Testler: `tests/test_api_ag.py` (29), `tests/test_v9.py` (37); `test_neural`/`test_dizi` rol beklentileri güncellendi.
  Canlı (elle) betikler: `canli_api_testi.py`, `canli_v9_ajanlar.py`, `canli_v9_ses.py`, `canli_v9_arayuz.py`. Sonuçlar `JARVIS_TEST_REPORT.md`.
- Gerçek bulgular: OSV → venv `pip` 10 açık; Reels ≈ −22 LUFS; 3.8-live bir kez kendiliğinden `make_reels` çağırdı; "robotik ses" ölçümle ayrılamıyor.
- Kalan: `JARVIS_KNOWN_ISSUES.md` 26-33, `JARVIS_DEVELOPMENT_PLAN.md` §4.

## 2026-11-27 — JARVIS CORE REBUILD (dal `gelistirme/yeni-ozellikler`; etiket `geri-donus-core-rebuild-oncesi` = `877521d`)
- İstek: yeni özellik değil, temel güvenilirlik (doğal sohbet, hafıza, gerçekten yapılan ve doğrulanan işlemler).
- Kök nedenler (log + canlı ölçüm): bağlam penceresi 16k < talimat+araç öneki (≈15 bin token) → sürekli budama; araştırma bildirimi gerçek yolu taşımıyordu; geçmiş iş kaydı yoktu; `pc_files` yol/ad çözme, okuma yoktu; tam yollu `create_file` masaüstüne çöp dosya açıyordu; rakip kanal verisi aracı yoktu.
- Yapılan: bağlam 48k/32k; `isdefteri.py` + `job_history`; doğrulamalı araştırma bildirimi; kaybolmayan bildirim; `pc_files` read/recent/bulanık yol/tam yol; `rakip.py` (`rakip_kanal`); `niyet.py` (selamda iş yok); canlı yolda döngü koruması; "BAŞARISIZ" hata öneki; `DURUSTLUK_KURALI`.
- Testler: `tests/test_core_rebuild.py`; canlı 12 senaryo (`tests/canli_core_senaryo.py`, `canli_baglam_olcum.py`, `canli_sohbet_senaryo.py`, `canli_gecikme_testi.py`). Ayrıntı ve önce/sonra: `JARVIS_CORE_REBUILD_RAPORU.md`.

## 2026-11-28 — Otonom geliştirme (dal `gelistirme/otonom-gelistirme`; etiket `geri-donus-otonom-gelistirme-oncesi` = `0430e48`)
- Kaynak: gerçek `jarvis.log` (28 Kasım gece kullanımı) + gerçek JARVIS/Gemini Live ile 4 tur konuşma (yazılı test kanalı ve sentetik sesli araya girme).
- Düzeltilen 7 hata: beklemeli söz kesme (kendi yankısıyla cümle silinmesi), 1008 sonrası gereksiz model değişimi, "yarın" hatırlatıcısı, "yarın" hava tahmini,
  Neural sonucunun sesli söylenmesi, araştırmada DDG/Vikipedi engeli, "kendini analiz et" yönlendirmesi. Yeni: `gelistirme_raporu` ("Bugün ne yaptın?").
- Ayrıntı ve önce/sonra: `JARVIS_GELISTIRME_RAPORU.md`. Gerçek sesle denenecekler: EVDE §8.

## 2026-12-06 — Gece akıcılık (dal `gelistirme/gece-akicilik`)
- Genesis çekirdeğinin yanıp sönmesi düzeltildi (f59eed5, boşta da her yenilemede çizim).
- Cümle bölünmesi gerçek Gemini Live ile ölçüldü; VAD sessizliği 800 → 1200 ms (bölünme yarıya, +0,4 sn), `vad_silence_ms` ayarı.
- Üretim kapısı: fikir istemi / yarım cümle üretim başlatmaz (#36). Araştırmada "ajan ekibi" sözü Neural'a gider (#34).
- Ayrıntı: CLAUDE.md "Gece akıcılık", `JARVIS_GECE_AKICILIK_RAPORU.md`.
