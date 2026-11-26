# JARVIS Temiz — devir notu (Claude Code için)

Kaan'ın kişisel, Türkçe konuşan masaüstü sesli asistanı. Bu klasör **ana ve güncel JARVIS**.
Hedef: ChatGPT/Claude sesli modu gibi **akıcı, hızlı, zeki** sohbet, üstüne tek tek eklenen özellikler.
Kullanıcıyla Türkçe konuş, adımları basit tut, her seferinde **tek özellik** ekle ve test et.

## Çalıştırma
- Masaüstündeki `JARVIS Temiz.bat` → bu klasördeki `JARVIS.bat` → `pythonw jarvis.py`.
- `JARVIS.bat` eksik paketleri bir kez pip ile kurar (livekit==1.2.0, edge-tts, imageio-ffmpeg, webrtcvad-wheels).
- Hata görmek için `JARVIS_KONSOL.bat` (konsollu açar, sonra son 25 kayıt satırını basar).
- **Python ortamı:** `..\JARVIS V3 gelistirme\sistem\.venv` (Python 3.13, Windows). Kendi venv'i yok; V3'ün
  ortamını paylaşıyor. Hazır paketler: google-genai 3.2.0, pyaudio, numpy, pillow, opencv (cv2), psutil, pywin32.
- Pencere: tam ekran, çerçevesiz. **Esc** veya KAPAT düğmesi kapatır.

## Kalıcı veriler: `%APPDATA%\JARVIS Temiz\`
- `anahtar.dpapi`: Gemini API anahtarı, Windows DPAPI ile şifreli. İlk açılışta sorulur; ortam değişkeni
  `GEMINI_API_KEY` önceliklidir. Anahtarı asla düz metin olarak yazma veya loglama.
- `ayarlar.json` (opsiyonel; yoksa `DEFAULTS` kullanılır): voice (Charon), model ("" = otomatik), api_version
  (v1alpha), search, aec, aec_delay_ms, thinking_budget (0), context_trigger_tokens/target_tokens, barge_in_level...
- `hafiza.json`: JARVIS'in Kaan hakkında öğrendikleri (remember/forget aracı). Sistem talimatına eklenir.
- `jarvis.log`: her şeyin kaydı. Sorun ayıklarken **önce buraya bak**.

## Dosyalar
| Dosya | Görev |
|---|---|
| `jarvis.py` | Ana program. `Core` = mikrofon → Gemini Live → hoparlör (asyncio, ayrı thread). `App` = tkinter tam ekran HUD arayüz. `Speaker`, `BargeDetector`, `BargeGate`, `SYSTEM_PROMPT` burada. |
| `araclar.py` | Gemini'nin çağırdığı araçlar: `open_app` (Başlat menüsü .lnk + `Get-StartApps` Store uygulamaları + `spotify:` gibi protokol yedekleri), `open_website` (site sözlüğü + arama). Diğer modüllerin DECLARATIONS/HANDLERS'ını da toplar. |
| `kamera.py` | `camera_on/off`. OpenCV ile ~1 kare/sn JPEG'i `send_realtime_input(video=...)` ile gönderir, arayüzde önizleme gösterir. |
| `hafiza.py` | `remember/forget`. Kalıcı JSON hafıza. `prompt_text()` sistem talimatına eklenir. |
| `yanki.py` | Gerçek yankı engelleme: livekit `rtc.AudioProcessingModule` (WebRTC AEC + gürültü bastırma). Hoparlöre giden ses `far()`, mikrofon `near()` ile 10 ms karelerde işlenir. Gecikme açılışta PyAudio'dan ölçülür. |
| `reels.py` | `make_reels/reels_status/reels_cancel/reels_open_folder`. Konu → Gemini metin (JSON sahneler) → Edge TTS (tr-TR-AhmetNeural) → SRT → Pillow kareleri → ffmpeg ile 1080x1920 H.264+AAC. Çıktı: `Masaüstü\JARVIS Reels\<tarih> - <konu>\` (video.mp4, seslendirme.mp3, altyazi.srt, kapak.png, metin.txt). Arka planda thread; bitince pencerede 🎬 mesajı ve klasör açılır. |
| `reels_anim.py` | **Reels animasyonu (2026-11-23):** her sahneye Gemini'nin seçtiği (`emoji` alanı; geçersizse metindeki anahtar kelimeden, o da yoksa tona göre) renkli emoji "kahraman" + hareketli arka plan. Katmanlar: süzülen ışık lekeleri, yükselen parçacıklar, sahne efekti (dönen ışınlar / genişleyen halkalar / yörüngede mini ikonlar), kahraman (pop / düşme-zıplama / dönerek giriş + süzülme + her kelime grubunda nabız), sahne geçişinde beyaz parlama, başlık kayarak girer. Yalnız Pillow+numpy (yeni bağımlılık yok); emoji yazı tipi `seguiemj.ttf` (yoksa parlayan küre yedeği). ZWJ/ten rengi emojileri tek kareye dağıldığı için yalnız ilk temel karakter alınır. `JARVIS_REELS_STATIC=1` eski yazılı videoyu verir; modül bozulursa `Renderer.motion=None` ile video yine çıkar. Ölçüm: ≈33 ms/kare ek çizim. Testler `tests/test_reels_anim.py` |
| `reels_foto.py` | **Gerçek fotoğraf (2026-11-23):** Gemini her sahne için İngilizce `foto` arama ifadesi yazar → Pexels (API sekmesinde anahtar varsa) → Pixabay (anahtar varsa) → **Wikimedia Commons (anahtarsız, her zaman)**. Commons'ta yalnız CC0/Kamu malı/CC BY/CC BY-SA (NC/ND/GFDL elenir), harita/logo/çizim başlıkları elenir. Sahne başına ≤3 aday indirilir, Gemini (LITE modeller; flash'lar 429/504 veriyordu) küçük önizlemelerle **ana özneye göre** seçer, hiçbiri uymazsa o sahne fotoğrafsız (emoji animasyonu) kalır. Güvenlik: yalnız https + wikimedia/pexels/pixabay, baytlar Pillow ile doğrulanıp JPEG olarak yeniden yazılır (15 MB sınırı). Kaynak/lisans `metin.txt` sonuna yazılır (CC BY/SA için kaynak göstermek kullanıcıya düşer). Aramada Gemini'ye yalnız **500 px önizlemeler** gösterilir (hızlı, Wikimedia'yı yormaz), yalnız seçilen foto tam boyutta (orijinal ≤8 MB ise doğrudan, değilse standart 1920 px) indirilir; bulanık (Laplace) ve küçük fotolar elenir, Gemini ana öznenin konumunu (`odak`) da verir ve Ken Burns penceresi o noktaya oturur (özne kırpılmaz); kare başına hafif keskinleştirme/canlılık sahne başına bir kez. Commons **429** verirse (art arda isteklerde olur; bu geliştirme oturumunda IP'miz sınırlandı) 120 sn Commons'a hiç istek atılmaz, sahneler emoji animasyonunda kalır; istekler arası ≥0,45 sn. API sekmesindeki Pexels/Pixabay anahtarı reddedilirse (401/403) o oturumda bir daha denenmez. Seslendirmeyle paralel (ek bekleme ≈0-10 sn). `JARVIS_REELS_NO_PHOTOS=1` kapatır. Alaka sınırlı: Commons dosya adına göre arar; Pexels/Pixabay anahtarı eklenirse çok daha isabetli olur |
| `reels.Renderer` geçişler | Fotoğraflı sahnede Ken Burns (yavaş yakınlaşma/uzaklaşma + kayma), okunurluk için alt/üst karartma; sahne sınırında 0,4 sn geçiş (kaydırma → yakınlaşma → silme → eriyerek, sırayla). Fotoğraflı ve ikonlu sahneler karışık olabilir. Ölçüm ≈28 ms/kare (foto), ≈56 ms/kare (geçiş). Testler `tests/test_reels_foto.py` |
| Reels kurgu hareketi (2026-11-23, "slayt videosu gibi" geri bildirimi) | Fotoğraflar eskiden %16'lık yavaş zoom ile neredeyse duruyordu, altyazı anında yer değiştiriyordu. Şimdi: **kamera** `CAMERA_MOVES` (6 hareket: zoom giriş/çıkış %26-30 + kayma/yükselme, sahneye göre döner, `KB_PAD=1.42` geniş pencere, smootherstep), **vuruş** (`BEAT_PUNCH` %5,5: her altyazı parçasının başında kadraj yakınlaşıp 0,13 sn'de söner), el titremesi (±9 px), **ışık süpürmesi** (her sahnenin ilk 0,55 sn'si, çapraz beyaz şerit), **hareketli çıkartma** (foto sahnesinde sağ üstte sahnenin emojisi easeOutBack ile yaylanarak girer, salınır), **altyazı**: 112 pt, yumuşak gölge, easeOutBack giriş (0,6→1,1→1, 0,22 sn) + solarak gelme + her yeni kelimede nabız (`_caption`, `_pop_scale`). `JARVIS_REELS_STATIC=1` hepsini kapatır. Maliyet ≈48 ms/kare (eski 28). **Kota (2026-11-23 akşam):** bu ücretsiz anahtarda gün içinde flash modellerin HEPSİ 429 "kota doldu" verdi (3.5/3.6/3.7/3.8-flash, 4-argon/carbon/neon, omni; 2.5 ailesi 404), yalnız 3.5-flash-lite cevap veriyor (sık 503, 8-18 sn) → Reels "çok yoğun" ile düştü (kota test yoğunluğuyla da tükendi). `reels.llm`: kotası dolan model aynı çağrıda tekrar denenmez, 6 tur (4/8/15/25/40 sn bekleme), mesaj "hem yoğun hem kota dolu" / "kota dolu" / "yoğun" ayrımı yapar; isteğe bağlı çağrılar (`viral.live_brief`, senaryo düzeltme) `quick=True` (tek tur, ≤3 model, 15 sn). **Süre:** gerçek 21 sn'lik üretim 192 sn sürmüştü: yoğun "en iyi" modeller (3.6/3.5) `reels.llm`'de 40'ar sn bekleyip 504 veriyordu → artık `modeller.attempt_timeout` ile 12 sn (isteğe özel `http_options`), flash-lite yedekleri 40 sn. Testler `tests/test_reels_kurgu.py` (13: kamera hareketi eşiği, vuruş, altyazı, çıkartma, ışık) |
| `reels_ses.py` | **Seslendirme + altyazı kalitesi (2026-11-23):** Edge TTS yerine varsayılan **Gemini TTS** (ücretsiz anahtarla çalışıyor; `generate_content` + `api_version=v1beta`, modeller sırayla `gemini-3.1-flash-tts-preview` → `2.5-flash-preview-tts` → `3.8-flash-tts`; ses `ayarlar.json` → `reels_voice` / `JARVIS_REELS_VOICE`, varsayılan Puck; ton başına stil talimatı başa eklenir, okunmuyor). Sahne başına bir çağrı (2 paralel); baş/son sessizlik kırpılır, ses seviyesi dengelenir, sahneler arası 0,18 sn nefes. **Kelime zamanları:** faster-whisper `small` (GPU varsa orada) sesi dinler, kelimeler senaryo kelimelerine `difflib` ile eşlenir (yanlış tanınanlar aralıklarla doldurulur); whisper yoksa orantılı tahmin. Bir sahne bile olmazsa TÜM iş Edge TTS'e düşer (tek ses tutarlı kalsın; Edge `WordBoundary` ile gerçek kelime zamanı verir). `JARVIS_REELS_TTS=edge` Edge'e zorlar. Çıktı `seslendirme.mp3` (WAV→mp3 ffmpeg). Altyazı: kelime senkron **karaoke** (aktif kelime vurgu renginde), ≤3 kelime/20 harf, noktalamada biter, tek kısa kelime yalnız kalmaz; `altyazi.srt` aynı parçalardan. Gemini TTS: Charon/Kore/Aoede aynı metni ≈1,7x daha yavaş okur (sakin), Puck/Orus/Fenrir tempolu. Testler `tests/test_reels_ses.py` |
| Reels konu seçimi (2026-11-23) | Kullanıcı "reels videosu hazırla" deyince (konusuz) **hiçbir şey başlamıyordu**: 2.5 native audio modeli konu soruyor, kullanıcı tekrar "hazırla" deyince `reels_status` çağırıyor ("hazırlanan bir Reels yok") — log: 19:37 iki `reels_status`, `make_reels` yok. Çözüm: `make_reels.topic` ZORUNLU DEĞİL; boş/genel ("reels", "sen seç"...) ise `reels.pick_topic()` 40 konuluk listeden son 15'te olmayanı seçer (`%APPDATA%\JARVIS Temiz\reels_konular.json`), ton "bilgi"; araç cevabı seçilen konuyu söyler. `jarvis.REELS_RULE` talimatın EN SONUNA eklendi ("KONU SORMA... HEMEN make_reels") — aynı sınama gerçek canlı modelle yapıldı: 4/4 istekte `make_reels` çağrıldı (kural talimatın ortasındayken 3/4'te sormuştu; talimatın sonu en etkilisi). `reels_status` tanımı "yeni video isteğinde ASLA". Testler `tests/test_reels_konu.py`. **Metin yazma tekrarı (aynı gün):** Google'ın TÜM metin modelleri aynı anda 503/504 verince (log 19:57) `reels.llm` tek tur deneyip pes ediyor, "kota dolmuş" diye yanıltıyordu; artık geçici hatada (503/504/429/zaman aşımı) 4 tur, aralarda 4/8/15 sn bekler (`RETRY_WAITS`), 20 dk soğuma listesini yok sayar (BEST[:2]+LITE yeniden denenir), durum satırı "Gemini yoğun, tekrar deniyorum (2/4)", iptal bekleyişi keser; 404/güvenlik gibi kalıcı hatada tekrar yok; hâlâ olmazsa "Gemini şu an çok yoğun (Google tarafında)" der |
| `viral.py` (2026-11-23) | **Viral kısa video oyun kitabı.** Kullanıcı "internette araştır, nasıl videolar çok izleniyor analiz yap, ona göre edit ve video üret" dedi → 4 web araması (Sprout Social, vidIQ, Buffer/YouTube, Opus, Fanpage Karma 32.000 TikTok, Descript, CapCut, Kapwing...). **Ortak (tutarlı) bulgular:** ilk 1-3 sn kanca, izlenme süresi/bitirme, döngü (sonu başa bağla; YouTube tekrarı sayar), Instagram'da gönderme (DM) + beğeni/erişim, platformlar önce küçük kitleyle dener, sessiz izlenebilirlik (gömülü altyazı + ekran başlığı), tek fikir. **Tahmin (tek/ticari kaynak, resmi eşik DEĞİL):** 25-45 sn, 2-4 sn'de bir sahne/kesme, 2-3 kelime/sn altyazı. Kaynaklar `viral.SOURCES`, güven etiketi `PLAYBOOK` (testle). Hiçbir platform ağırlık yayınlamaz; skor "izlenme garantisi" değildir (metin.txt'de yazar). Akış: `reels.write_script` → `viral.live_brief(konu)` (Tavily/DuckDuckGo + Gemini özeti, ≤20 sn, 6 sa önbellek, alınamazsa atlanır; testlerde `JARVIS_NO_VIRAL_WEB=1`) → istem: kanca ≤10 kelime/selamlama yok, 9-11 sahne (3-5 sn), döngü + "gönder" kapanışı, güncel açılar → `viral.review` (7 kontrol, 0-100) → skor <75 ise bir kez düzeltme (daha iyi değilse atılır) → `metin.txt` sonuna VİRAL ANALİZ, bitince sesli mesajda "uyum skoru NN/100". Sesli araç `viral_analyze(topic?)` (ilkeleri + konunun güncel açılarını anlatır). Gerçek denemede (uyku konusu): canlı analiz + 10 sahne + 100/100. Henüz yapılmayan: Studio (uzun videodan kesme) puanlamasına oyun kitabı; yayın sonrası gerçek izlenme geri bildirimi (hesap girişi gerekir). Testler `tests/test_viral.py` (20) |
| `reels_test.py` + `REELS_TEST.bat` | Reels motorunu kayıtlı anahtarla gerçek olarak çalıştıran test. Sonuç `%APPDATA%\JARVIS Temiz\reels_test.txt`. |
| `OKU_BENI.txt` | Kullanıcı için kısa kullanım notu. |

**Reels SADE mod (KULLANICI KARARI 2026-11-24, varsayılan):** "video oluştur dediğimde emoji falan koymasın, sadece alt yazı olsun ekranda aşağıda". `reels.Renderer.minimal` (env `JARVIS_REELS_FANCY` ≠ "1"): emoji kahramanı/çıkartma/parçacık/ışık süpürmesi, açılış başlığı ve sahne başlıkları YOK; yalnız arka plan (Pexels/Commons fotoğrafı ya da gradyan; **her hecede/altyazıda kamera vuruşu ve el titremesi YOK**, yalnız yavaş tek yönlü kamera hareketi) + altta (ekranın %76'sı) karaoke altyazı, sahne geçişi yalnız eriyerek, kapakta emoji yok. Ses, kelime zamanı, foto seçimi aynı. Eski süslü video: `JARVIS_REELS_FANCY=1`. Testler `tests/test_reels_sade.py` (eski emoji/kurgu testleri `JARVIS_REELS_FANCY=1` ile süslü modu sınar).

**Kendi YouTube kanalın (`yt_kanal.py`, 2026-11-24; kullanıcının "A+B+C" seçimi; `mateogasme/youtube-studio-mcp` fikir olarak incelendi, KOD ALINMADI):** yalnız standart kütüphane (yeni bağımlılık yok). Google OAuth masaüstü istemcisi (PKCE, 127.0.0.1 dönüş; girişi/onayı KULLANICI yapar), istemci kimliği + yenileme jetonu DPAPI şifreli `%APPDATA%\JARVIS Temiz\youtube_kanal.dpapi` (API sekmesi kataloğuna girmedi). İzin seviyeleri `okuma` (analitik) / `yukleme` (+özel taslak) / `tam` (+altyazı; force-ssl geniş kapsamlıdır). Araçlar: `yt_kanal_durum`, `yt_baglan` (ilk kurulumda `client_secret_path`), `yt_analitik(days,top)` (A: salt okunur; en çok izlenenler, izlenme yüzdesi, TEMKİNLİ dersler; `yt_analitik.json`), `yt_yukle(short_no|path)` (B: videoyu HER ZAMAN `private` yükler, parametre olarak gizlilik/planlı yayın YOK; önce `onay.request`; açıklamaya kaynak/CC BY atfı eklenir), `yt_altyazi_yukle(video_id,srt_path)` (C; onaylı). Bilerek YOK: yorum yazma/silme, video silme, yayına alma, kanal ayarı. `ajan.SAFE_STEPS`'e girmez. Kurulum (kullanıcı): console.cloud.google.com → proje → YouTube Data API v3 + YouTube Analytics API etkinleştir → OAuth izin ekranı (Test, kendini test kullanıcısı ekle) → Kimlik bilgileri → OAuth istemci kimliği (Masaüstü) → JSON indir → `yt_baglan client_secret_path=...`. **GERÇEK Google ile denenmedi** (hesap/istemci gerekir): testler HTTP'yi taklit eder (`tests/test_yt_kanal.py`, 27). Analitik henüz Studio puanlamasına bağlanmadı (yalnız rapor).

**YouTube kanal yönetimi (2026-11-24, `yt_kanal.py` genişletildi; `yt_oneri.py`, `yt_kurulum.py`, `studio/kapak.py`, `studio/ui_kanal.py`):**
- Okuma: bağlanınca `channels.list` ile kanal adı doğrulanır; yayınlar/görünürlük/kapak, yorumlar, analitik, izleyici tutma. Eksik metrik `None` = "veri yok" (sıfır gösterilmez). Arayüz: Studio penceresinde "YouTube kanalım". Topluluk gönderisi için Studio bağlantısı.
- Yorumlar VERİDİR: ham metin canlı modele dönmez, ARAÇSIZ ayrı Gemini çağrısı özetler. Öneriler (`yt_oneri`) yalnız gerçekten var olan sinyal kimliklerine dayanabilir; uydurma kimlik atılır.
- **Onay sertleştirmesi:** modelin `confirmed=true` göndermesi `araclar.run`'da atılır (eskiden onay atlanabiliyordu, TÜM araçlar için). `onay.STRICT` YouTube yazma araçlarında kullanıcının onay kelimesi istekten SONRA transkriptte duyulmuş olmalı (`bellek.note` → `onay.user_spoke`).
- Yükleme: hep `private`; defter DPAPI deposunda (dosya sha256 + kanal); kopunca `Content-Range: bytes */N` ile durum sorulur ve sunucunun aldığı bayttan sürer; durum okunamazsa yeni yükleme BAŞLAMAZ; aynı dosya iki kez yüklenmez; sonunda `videos.list` ile gerçek görünürlük doğrulanır. Herkese açık yayın `yt_yayinla` = ayrı onay. "Üçüncüyü" = Studio'daki AKTİF grup (`STUDIO.bes_result`).
- **Resmi belge düzeltmesi:** videos.insert ayrı kovada günde 100 çağrı (1600 birim DEĞİL) ve doğrulanmamış projeler `private`e kilitlenMEZ (önceki notlar yanlıştı). channels.update ad/@kullanıcıadı/profil değiştirmez; verilmeyen alanları siler (birleştirerek gönderiyoruz).
- **Hak engeli:** `kaynak.set_block`: CC BY etiketi üçüncü taraf görüntü/müziği kapsamaz. Gözle görüldü: `y9_RCWY01pw` (Fox News + Asmongold) ve `oKuB3zm-Hwk` (müzik künyesi) → üretilir ama YÜKLENMEZ. Otomatik kontrol bunu göremez; yeni indirilen CC BY kaynakta kareler gözle incelenmeli.
- Gömülü yazı: `bes.burned_text` (OCR'sız) → kaynakta altyazı varsa tam kare (`fit`), yan kırpma yazıyı kesmez.
- Kapak karesi puanı cutawan `thumbnailScore.ts` (MIT) fikrinden numpy'ye yazıldı. Testler `tests/test_yt_kanal.py`; canlı ses: `tests/canli_youtube_senaryo.py` (elle).

## Gemini Live: öğrenilen kritik noktalar
- **KULLANICI KARARI (2026-11-23): ses Alp Ünlü'nün JARVIS V3'ü gibi.** V3 `gemini-2.5-flash-native-audio-latest` + `Charon` kullanıyor ve sistem talimatında "KONUŞMA TEMPOSU" (doğal, akıcı, acelesiz, kısa duraklamalar, kelimeleri yutma, mekanik okuma yok) var.
  Kullanıcının `ayarlar.json`'u artık `"model": "gemini-2.5-flash-native-audio-latest", "voice": "Charon"` (önceki: model otomatik/3.8-live, Puck; yedek `ayarlar.onceki-ses-modeli.json`). Kod değişmedi: `live_config` korunuyor, model `ayarlar.json`'dan geliyor.
  `jarvis.VOICE_STYLE` (SYSTEM_PROMPT'a eklenir, hash korumasında DEĞİL) V3'ün tempo cümlesini + duyguya göre ton, kalıp tekrarlama yok, sayıları doğal okuma kuralını taşır; karşılama cümlesi "Hoş geldin kanka... Tüm sistemler hazır. Bugün ne yapıyoruz?" (duraklamalı).
  Gerçek `live_config` (66 araç + google_search) ile 2.5 native audio canlıda denendi: araç çağrısı doğru (`get_weather`), ilk ses 1,5-2,3 sn. Bedel: aynı model akıl yürütmede zayıftı (aşağıdaki 2026-11-18 ölçümü: 3.8/3.1 doğru, 2.5 yanlış) ve araçsız basit soruda ilk ses 3-4 sn'ye çıkabiliyor.
  Eski davranışa dönmek: `ayarlar.json`'dan `model` satırını sil (otomatik 3.8-live'a döner).
- Canlı ses için client **`http_options={"api_version": "v1alpha"}`** olmalı; düz `v1`'de canlı modeller 404 verir.
  (Reels metni için düz client kullanılıyor; orada sorun yok.)
- Model seçimi: `client.models.list()` ile `bidiGenerateContent` destekleyenler bulunur, `PREFERRED_MODELS`
  sırasıyla denenir. **Kullanılan model: `gemini-3.8-live` (ücretsiz anahtarda çalışıyor, ilk yanıt ≈0,7-0,9 sn, 58 araçla araç
  çağrısı doğru).** Eskiden "ücretsiz anahtarda 3.8/3.1 kota hatası (1011)" sanılıyordu; asıl sebep **yerleşik `google_search` aracı**
  (ücretsiz anahtarda kotasız → 1011) ve 3.8'in `thinking_budget`'i reddetmesiydi (1007). Çözüm (`jarvis.live_config(types, search, model)`):
  `gemini-3*` canlı modellerde `google_search` ve `thinking_config` hiç gönderilmez; internet için kendi aracımız **`web_lookup`**
  (`araclar.WEB_DECLARATION`, `arastirma.lookup`: DuckDuckGo + ilk sayfalar paralel, ≤4 sn, ek Gemini çağrısı yok) araç listesine eklenir.
  Gerçek kota dolarsa `_next_live` zinciri (3.8 → 3.1 → 2.5 native audio) eskisi gibi çalışır; 2.5'te `google_search` + thinking sürer.
  `gemini-3.8-live-extended-thinking` düşünme seviyesi ister (1007), kullanılmıyor.
- **Canlı model ölçümü (2026-11-18, gerçek zamanlı TTS sesiyle, `tests/canli_sesli_olcum.py`)**: konuşma bitişinden ilk sese gecikme —
  basit soru: 3.8-live ≈2,7 sn, 3.1-flash-live ≈2,7 sn, 2.5-native-audio ≈4,4 sn; akıl yürütme (problem) soruları 3.8/3.1 ≈6-7 sn, 2.5 yanlış cevap.
  `thinking_level`/`thinking_budget` 3.8-live'da desteklenmez (1007); transkripsiyon/araç listesi/sistem talimatı gecikmeyi değiştirmedi
  (taban modelde, metin turunda 0,7 sn ama ses turunda ≈2 sn + sessizlik penceresi). **Sonuç: 3.8-live + otomatik VAD + `END_SENSITIVITY_LOW` +
  `silence_duration_ms=800` en iyi hız/zeka dengesi (4/4 doğru).** `silence` 500-650 ms ya da `END_SENSITIVITY_HIGH` cümleyi ortasında bölüp
  model yarım soruya cevap veriyor (2/4 doğru); 3.1 bölünmemek için ≥1400 ms ister (daha yavaş); 2.5 en kötüsü. İstemci tarafı manuel
  `activity_start/end` yalnızca ≈0,6 sn kazandırır, yankı/söz kesme mantığını karıştırdığı için yapılmadı.
- Bu modelde bilinen Google tarafı sorun: konuşma ortasında **1007 "CONTENT_TYPE_AUDIO is not supported"**
  ile kapanma ve uzun oturumda gecikme artışı. Çözüm kodda var: aynı modelle yeniden bağlan (resumption handle ile),
  90 sn içinde tekrar ederse geçmişi sıfırla. **Bu hatayı "model desteklemiyor" diye yorumlayıp model değiştirme.**
- Geçmiş şişmesin diye `context_window_compression` trigger 16k / target 8k, `thinking_budget=0`,
  JARVIS konuşurken susturulan mikrofon parçaları **hiç gönderilmiyor** (sessizlik de token harcar).
- Sunucu VAD: `START_SENSITIVITY_LOW` (HIGH gürültüyü konuşma sanıyordu: "ə", "1000" gibi transkriptler),
  `END_SENSITIVITY_LOW`, `silence_duration_ms=800`.
- Araçlar: `{"function_declarations": [...]}` + `{"google_search": {}}`. Araç çağrısı
  `msg.tool_call.function_calls` → `session.send_tool_response(function_responses=[types.FunctionResponse(...)])`.
- 35 sn cevap gelmezse watchdog oturumu yeniler.
- Metin modeli (reels): ücretsiz anahtarda `gemini-2.5-flash` **404 (yeni kullanıcılara kapalı)**,
  `gemini-3.8-flash` 40 sn+ (zaman aşımı), **`gemini-3.5-flash-lite` 2 sn'de çalışıyor**, bu yüzden ilk sırada.
  Client'ta 40 sn timeout ve tek deneme var; yoksa kota yüzünden sonsuza kadar asılı kalıyordu.

## Gemini Live sohbet davranışı doğrulaması (2026-11-24, "Google Gemini Live deneyimine yaklaştır")
Kapsam yalnız sesli sohbet; ses altyapısı kodu (`Speaker/BargeDetector/BargeGate/live_config/_session`) DEĞİŞMEDİ (hash testi yeşil). Tek yapay zekâ Gemini Live (`jarvis.py`'de başka STT/TTS/LLM importu yok, testle korunur); kullanıcı sözü sabit komut listesine gitmez (transkript yalnız ekrana/hafızaya yazılır, araçları Gemini seçer).
**GERÇEK Gemini Live ile sentetik sesli (Edge TTS girdisi) senaryo testi** `tests/canli_sohbet_senaryo.py [model] [senaryo...]` (elle; üretimdeki `live_config` + sürekli mikrofon akışı):
| Senaryo | gemini-3.8-live | gemini-2.5-flash-native-audio-latest (kullanıcının seçili modeli) |
|---|---|---|
| "Bugün ne yapsak?" serbest sohbet | araç yok, doğal sohbet | **düzeltmeden önce `daily_brief` çağırıyordu** (araç açıklaması "bugün neler var denince çağır" diyordu); düzeltmeden sonra sohbet |
| Cümle ortası duraksama (1,0 / 1,6 sn) | tek cevap, tüm cümleye göre (`get_weather İstanbul`) | "Şey"e erken cevap/8 araç birden / 1011 hata / bazı cümleler hiç algılanmadı |
| "Şey, bi dakika" + uzun sus | "Tabii, bekliyorum" sonra asıl isteğe tek cevap | cevap gelmedi (oturum sessiz kaldı) |
| Kendini düzeltme ("üçte, yok yok dörtte") | `set_reminder 16:00` | 3/3 denemede 1011 internal error |
| Önceki konuşmaya dönme (ikinci fikri aç, "yok ilkini kastetmiştim") | doğru öğeyi açtı (2/2) | doğru öğeyi açtı |
| Belirsiz "onu biraz açsana" | 4 denemede araç yok, kısa soru (3/4 soru) | kısa soru |
| Konuşurken araya girme (sunucu tarafı) | `interrupted` geldi, yeni isteğe cevap verdi | 3/3 denemede `interrupted` HİÇ gelmedi, hikâye sürdü (yerel kesmeden sonra `BargeGate` 2,5 sn'de açılınca eski cevabın sesi geri gelebilir) |
**Yapılan düzeltmeler:** (1) `ozet.daily_brief` tanımı yalnız açık istekte tetiklenir; (2) `SYSTEM_PROMPT`a `SOHBET_KURALI` (REELS_RULE hâlâ en sonda; hedefi belirsiz komutta tahmin yürütüp araç çağırmaz: "onu biraz aç" 8/8 denemede araç yok; sohbette araç yok, yarım cümlede bekle, kendini düzeltmede son söylenen, "onu/az önceki/ikinci fikir" gönderimleri aynı oturumdan çöz, emin değilsen TEK kısa soru, söz kesilince hemen sus); (3) **araya girme**: kullanıcının `ayarlar.json`'unda `aec:false, local_barge:false` vardı → JARVIS konuşurken mikrofon hiç gönderilmiyordu (log: her dakika "susturulan N, söz kesme 0") yani araya girmek MÜMKÜN DEĞİLDİ. Varsayılanlar `aec:true, local_barge:true, barge_rule:"detector"` oldu ve kullanıcının dosyası güncellendi (yedek `ayarlar.onceki-sohbet.json`). Yankı simülasyonu (gerçek WebRTC AEC + gerçek `BargeDetector`, Türkçe TTS kayıtları, yankı kazancı 0,3-1,0 × AEC gecikme tahmini 60/100/160 ms): yalnız yankıda 0 yanlış kesme, kullanıcı araya girince ≈0,6 sn'de kesme; eski "v3" ham eşik kuralı kazanç ≥0,6'da kendi yankısını kesme sanıyor (`tests/test_sohbet.py`, `tests/ses_fixture/`).
**DÜZELTME (2026-11-24 akşam, gerçek laptop):** kullanıcı "JARVIS kendi sesini cümlenin yarısında kapatıyor" dedi. Log (`kullanici sozu kesti: temiz=1000-4800 ham=… oran=0,3-2,0 cevap=suruyordu`, ardından `sunucu soz kesmeyi onayladi`): hoparlörlü laptopta AEC yankıyı yeterince silemiyor ve `detector` kuralı JARVIS'in KENDİ sesini kullanıcı sanıp kesiyor (simülasyon bunu yakalamamıştı; ölçülen ses gecikmesi 200 ms, ayardaki 100 ms). Bu yüzden `local_barge` varsayılanı ve kullanıcının `ayarlar.json`'u tekrar **false** (JARVIS konuşurken mikrofon gönderilmez → kendini kesmez, ama araya girilemez; yedek `ayarlar.onceki-kendini-kesme.json`). Araya girmek isteyen KULAKLIK takıp `local_barge:true` yapsın; hoparlörle denemeden önce `aec_delay_ms`=200 denenmeli ve log'daki `kullanici sozu kesti` satırları izlenmeli. Gerçek cihazda doğrulanana kadar varsayılan kapalı. **Doğrulanamayanlar (gerçek mikrofon/hoparlör gerekir):** gerçek laptop hoparlör+mikrofonunda yankının AEC ile gerçekten bastırılması (simülasyon doğrusal oda modelidir; hoparlör bozulması, çift konuşma gerçek cihazda denenmedi), kulaklıksız kullanımda yanlış kesme oranı, gerçek insan sesiyle duraksama davranışı. Liste: `tests/EVDE_YAPILACAK_TESTLER.md` §1b. **Model notu:** tüm bu senaryolarda 3.8-live belirgin biçimde daha güvenilir; 2.5 native audio (kullanıcının 2026-11-23 "Alp'in V3'ü gibi ses" kararı) 1011 hata verdi ve dolgu sözcüğüne erken cevapladı → modeli değiştirmek kullanıcı kararı; **KULLANICI KARARI (2026-11-24): "3.8'e geç"** → `ayarlar.json`'dan `model` satırı silindi (otomatik = gemini-3.8-live, Charon sesi aynı; yedek `ayarlar.onceki-model25.json`). Dikkat: `ayarlar.json` BOM'suz UTF-8 yazılmalı; BOM'lu dosya bozuk sayılıp eski yedekle değiştirilir (bu oturumda PowerShell `Set-Content -Encoding UTF8` ile yaşandı). (Önceki not: bu oturumda kullanıcının seçili modeline dokunulmamıştı) (`ayarlar.json`'dan `model` satırını silmek 3.8'e döndürür).

## Yankı / söz kesme (en çok uğraştıran kısım)
Kulaklıksız laptopta JARVIS kendi sesini duyup kendine cevap veriyordu. Şu anki katmanlar:
1. `yanki.py`: WebRTC AEC (livekit). Hoparlöre yazılan her parça `far()`'a verilir.
2. `BargeDetector`: AEC sonrası sese webrtcvad + seviye/oran kontrolü. 2 kare → hoparlörü kıs (duck),
   5 kare → söz kesme: yerelde hoparlör kuyruğunu temizle, `BargeGate` sunucu onayına kadar eski cevabın sesini bastırır.
3. JARVIS konuşmuyorken mikrofon sesi olduğu gibi gider.
Kulaklıkla tüm sorun ortadan kalkar; kullanıcıya bu hep önerilebilir.

## Kişilik (SYSTEM_PROMPT)
Kanka gibi, samimi, esprili, dobra, "makara" yapabilen; her konuda net fikir söyler, kaçamak kalıplar yok
("yorum yapamam" vb.). Kaan'a "kanka" diye hitap eder (hafızadaki tercih önceliklidir). Görünüş sorulunca
kameraya bakıp dürüst arkadaş yorumu yapar. Tek sınır: kimsenin ırkını, dinini ya da engelini aşağılamamak.
Kalıcı kişisel bilgileri kendiliğinden `remember` ile kaydeder.

## Test yöntemi (bu ortamda gerçek mikrofon/Google yok)
Sahte modüllerle (fake `google.genai`, `pyaudio`, `livekit.rtc`, `cv2.VideoCapture`) `Core.run()` uçtan uca
denenmişti: model seçimi, kota/1007 geri dönüşleri, araç çağrısı, kamera kareleri. Reels gerçek bilgisayarda
`REELS_TEST.bat` ile **başarıyla** test edildi (66 sn; video 2,2 MB, 29 sn, Türkçe seslendirmeli).
Gerçek davranış için her zaman `jarvis.log`'a bak.

## Bilinen açıklar / sıradaki fikirler
- Spotify Store uygulaması `Get-StartApps` listesinde görünmüyordu; `spotify:` protokol yedeği eklendi,
  gerçek bilgisayarda **henüz doğrulanmadı** (logda "magaza uygulamalari dahil: ..." satırına bak).
- Reels bittiğinde JARVIS sesli haber vermiyor, sadece ekrana yazıp klasörü açıyor.
- Kullanıcının istediği ama henüz yapılmamış olabilecekler: not/hatırlatma, müzik kontrolü (geç/durdur/ses),
  Reels'i otomatik yükleme (Instagram/YouTube; hesap girişi gerektirir, onaysız yapma).
- Ücretsiz kota dolarsa JARVIS 60 sn bekleyip tekrar dener.
- **Metin/görsel Gemini görevleri (`modeller.py`)**: hafıza çıkarımı, Studio puanı, araştırma, ekran okuma, Reels metni "en iyi ücretsiz" sırasıyla:
  BEST = 3.8/3.7/3.6/3.5-flash (çağrı başına en fazla 2 tanesi, 12 sn sınır), sonra LITE = 3.5-flash-lite, 3.1-flash-lite, 2.5-flash-lite.
  Hata veren model (503/504/429) 20 dk, 404 veren 6 saat atlanır; açılışta ve her ~15 dk arka planda yoklanır (`modeller.warm`), toparlanan
  model otomatik öne geçer. Bu anahtarda (2026-11-18) flash modeller çoğunlukla 503/504 (yoğun) → pratikte flash-lite (≈1 sn) kullanılıyor.
  `ayarlar.json` → `"text_model": "gemini-..."` bir modeli en başa koyar. `gemini-4-hydrogen` çalışıyor ama ~27 sn: kullanılmıyor.
  2.5 ailesi bu anahtarda 404. `client` nesnesini değişkende tut: `genai.Client(...).models.generate_content(...)` tek satırda istemci GC'lenip
  "client has been closed" verir.

## AI Shorts Studio (`studio/` paketi, bağımsız modül)
Uzun videodan (dosya ya da YouTube linki) otomatik, akıllı Shorts üretir. Girişler: alt çubuktaki **🎬 STUDIO**
düğmesi (pencere) ve sesli araçlar `studio_analyze / studio_make / studio_render / studio_captions /
studio_settings / studio_status / studio_cancel / studio_open / studio_open_folder` (`studio/voice.py`).
Eski `shorts.py` (make_shorts*) basit sürüm olarak duruyor; Studio varken Gemini'ye onu tercih ettiriyoruz.
| Dosya | Görev |
|---|---|
| `common.py` | yollar, ffmpeg, CUDA DLL yolu (pip `nvidia-*` tekerlekleri), önbellek (`%APPDATA%\JARVIS Temiz\studio_cache\<video>\`), `Progress` (iptal) |
| `asr.py` | faster-whisper (large-v3-turbo, GPU int8_float16; yoksa CPU). Kelime zamanlı. PyAV 19 ile kendi ses okuyucusu uyumsuz → WAV'ı biz okuyoruz |
| `signals.py` | saniye başı ses (rms, ton, kahkaha/alkış benzeri geniş bant, merkez) + görüntü (hareket, yüz, sahne kesimi; ffmpeg 2 kare/sn, `-hwaccel cuda`) |
| `vision.py` | OpenCV YuNet yüz tespiti (model `%APPDATA%\JARVIS Temiz\models\`, yoksa indirir; Haar yedeği) |
| `scoring.py` | cümle sınırlı aday üretimi → sezgisel puan (açılış, enerji, tepki, metin, yoğunluk, görsel, bütünlük, anlaşılırlık, tekrar cezası) → LLM puanı (yalnız Gemini; yoksa sezgisel) → birleşik puan |
| `llm.py` | **Yalnız Gemini** (kullanıcı kararı: beyin sadece Gemini; Ollama/yerel model koddan tamamen çıkarıldı, `tests/test_gemini_only.py` geri gelmesini engeller) |
| `meta.py` | başlık/açıklama/hashtag (başlık konuşmayla uyuşmuyorsa reddedilip konuşmadan türetilir), anlaşılmayan bölüm, kalite/öneri raporu |
| `edit.py` | sessizlik kırpma, konuşan kişi takibi (yüz + ağız hareketi), sanal kamera, akıllı zoom, 4:5-üstü-bulanık kadraj (`face`/`fit`/`fill`), loudnorm (-14 LUFS), NVENC |
| `captions.py` | kelime senkron altyazı (3 stil), düzenlenen metni zamanlara geri eşleme (`apply_text_edit`) |
| `pipeline.py` | `analyze()` / `render()` / `Studio` durum yöneticisi (tek iş, thread, düşük öncelik). Çıktı: `Masaüstü\shorts\<tarih> - <video>\short*.mp4 + ozet.txt` |
| `ui.py` | Studio penceresi: kaynak, ayarlar, ilerleme, an kartları, dikkat haritası, önizleme, altyazı düzenleme |
Bilinen noktalar / kararlar:
- PySceneDetect denendi, 12 dk videoda 14+ dk CPU harcadı → **kullanılmıyor**; sahne kesimini kendi hafif farkımız buluyor.
- Puanlar yalnızca videodaki klipleri karşılaştırır; izlenme garantisi verilmez (arayüzde/özette yazar). Hiçbir şey
  otomatik YouTube'a yüklenmez. Kaynağın telif/izin durumu kullanıcıda.
- Konuşan kişi kamerada değilse (ör. muhabir/koruma görüntüsü) sistem bunu ayırt edemez (dudak-ses eşleşmesi yok).
- 8 GB kartta başka uygulamalar belleği yiyor; whisper büyük modelden küçüğe düşer, işten sonra GPU belleği bırakılır.
- Lisanslar: faster-whisper/CTranslate2/Whisper (MIT), OpenCV (Apache-2.0), YuNet (MIT), yt-dlp (Unlicense).

### Studio: Restorasyon / ASMR modu (2026-11-23; konuşmasız işlem videoları, YEREL ve ücretsiz)
Eski Studio hattı konuşma (ASR) gerektirir: konuşmasız videoda `Videoda yeterli konuşma bulunamadı` ile durur (restorasyon/ASMR kaynağında hiç çıktı vermez). Yeni mod `studio/` içinde ayrı modüllerdir; eski hat ve `Settings` aynen çalışır.
Arayüz: 🎬 STUDIO penceresi sol üstte **MOD** (varsayılan "Restorasyon / ASMR", "Konuşma / röportaj" eski mod); sesli araç `studio_restore`. Çıktı: `Masaüstü\shorts\<tarih> - <video>\short_asmr.mp4` (+ `short_anlatim.mp4`), `plan.json`, `restorasyon_ozeti.txt`, `kontrol/` (açılış/orta/final kareleri + kontrol sayfası), `parcalar/` (kesit önbelleği).
| Dosya | Görev |
|---|---|
| `sahne.py` | 5 kare/sn × 320 px tarama: kamera kayması (faz korelasyonu) telafi edilince kalan fark = **eylem**, sarsıntı ≠ eylem (ivme medyanı); yerel netlik (komşuluğa göre; temizlik yüzeyi düzleştirdiği için global netlik KULLANILMAZ); sert kesim (nesne girmesi kesim sayılmaz: `resp<0.3 veya hist>0.3`); eylem/bekleme/bozuk aralıkları (histerezis, gürültü tabanı); aralık başına kadraj kutusu (eylem haritası), ilerleme ölçüsü, ses (10 Hz seviye, ani ses, tonallik). `Data` sınıfı dizileri `sahne_veri.npz` olarak önbelleğe yazar (plan yeniden kurulurken analiz tekrarlanmaz) |
| `kurgu.py` | Hikâye iskeleti AÇILIŞ (hasar → ilk temas) / SÜREÇ (zaman dilimi başına en iyi kesit, önceki kesitten görsel fark ≥2,5, kesim hareketin dip noktasında, uzunluk = vuruş periyodunun katı) / SONUÇ (kaynağın son kararlı bölümü, kuyruk payı). Aynı kaynak aralığı iki kez kullanılmaz, **malzeme kısaysa doldurma yok** (not + eksik çekim tarifi). `choose_layout`: eylem kutusunu sığdıran en dar kadraj (`fill` 9:16 → `wide` 4:5+bulanık → `fit`); zoom YOK. `plan_photos`: yalnız fotoğrafta dürüst kısa ÖNCE–SONRA (işlem uydurulmaz) |
| `montaj.py` | Plandan 1080×1920 H.264 (NVENC/x264) + AAC. Kesit başına ayrı parça (anahtar = kesit ayarlarının özeti → **tek kesit düzeltilince yalnız o parça yeniden üretilir**), concat `-c copy`. Kamera yolu yavaş/tek yönlü (smoothstep), geçiş/zoom/titreme yok. Ekran yazısı yalnız `text` doluysa, 64+ pt, eylem kutusuna binmeyen bantta |
| `sesmix.py` | ASMR sesi: kaynağın gerçek sesi; 60 Hz üstü; ani sıçramalar yerel-medyan sınırlayıcıyla (+9 dB üstü, yumuşak) bastırılır, sürekli doku bozulmaz; kesim tıkları ±30 ms eşit güçlü çapraz geçişle; kesit seviyeleri ±6 dB yaklaştırılır; ebur128 ile ölçülerek −16 LUFS, tepe −2,5 dBFS. Anlatımlı sürümde anlatım altında kaynak −11 dB kısılır (hızlı giriş/yavaş çıkış) |
| `anlatim.py` | Tek kısa İngilizce cümle: **kendi kaydını içe aktar (önerilen)**, Windows SAPI (yerel; bu makinede yalnız Zira var, robotik), Edge (çevrimiçi, varsayılan kapalı). Önce örnek dinletilir (`anlatim_ornek.wav`). Ticari kullanım koşulları DOĞRULANAMADI. Kokoro-82M ağırlıkları HF önbelleğinde var (Apache-2.0) ama `torch/kokoro` kurulu değil → eklenmedi |
| `kontrol.py` | Render sonrası: ffmpeg tam çözme, çözünürlük/kodek/ses, siyah kare, donmuş görüntü (tail_hold hariç), beklenmeyen sessizlik, kaynak çakışması/görsel tekrar, LUFS/tepe; açılış/orta/final kareleri `kontrol/`'a yazılır, 4 soru için ÖLÇÜLEBİLİR vekil değerler (gerçek cevap kareleri gözle incelemekle verilir) |
| `gozlem.py` | **İsteğe bağlı** Gemini görüntü denetimi (varsayılan KAPALI): 12 kesit × 3 kare tek istek, yalnız flash-lite, ≤2 deneme, 429/izin hatasında bırakır; plana yalnız "emin değilim" notu düşer. Ücretsiz olduğu API'den doğrulanamaz → arayüz uyarır |
| `restorasyon.py`, `ui_restore.py` | Orkestratör (`analyze/replan/apply_clip_edit/render`) ve arayüz karışımı (kesit kartları: başlangıç/bitiş/kadraj/merkez kaydırıcı/yazı/dahil, önizlemede Shorts'a girecek alan çerçevesi) |
### Studio: Konu seç → YouTube araştır → güçlü anları bul → 5 Shorts (2026-11-24)
Arayüzde MOD "Konu seç → YouTube araştır → 5 Shorts"; sesli: `studio_yt` (topic BOŞ → üç konu önerir ve sesli okunur; konu verilince araştırır + 5 Shorts üretir; `get='1,2'` onaylanan klibi indirir), `studio_yt_open(number)` (1-5 önizlemeyi açar). Bitince `STUDIO.notify` sesli "Beş Shorts hazır. Hangisini beğendin?" der (5 çıkmazsa kaç tane çıktığını söyler). `jarvis.py` değişmedi.
| Dosya | Görev |
|---|---|
| `konu.py` | 3 konu önerisi (ABD/İngilizce varsayımı; ilki otomotiv ASMR + önce–sonra: far parlatma, kirli jant, paslı parça), her biri için tek cümle neden + gereken görüntü; Türkçe ifade → İngilizce arama (`resolve`), `parse_count` ("beş"→5) |
| `yt_ara.py` | yt-dlp (anahtarsız): 3 arama (konu / before and after / shorts) → ~16 referansın metadatası (başlık, kanal, tarih, süre, Shorts mu, izlenme, lisans). **İzlenme yaşla değerlendirilir**: izlenme/gün + aynı yaş kuşağında yüzdelik dilim; <14 gün "çok yeni: hız tahmini zayıf"; veri yoksa "izlenme verisi yok"; kuşakta <3 video varsa kıyas yapılmaz. **Erişim durumu dürüst**: `başlık+kapak+metrikler` (içindeki anlar izlenmedi) / `transkript` (altyazı metni okundu, görüntü-ses analiz edilmedi) / `CC BY: indirilebilir`. Altyazı yalnız youtube.com sunucusundan. `title_vocab`: üst dilim başlıklarından ayırt edici kelimeler (başlık önerisine girer) |
| `kaynak.py` | **Kurguya alınabilecek (hakkı doğrulanmış) kaynak defteri** `%APPDATA%\JARVIS Temiz\studio_kaynaklar.json`: kullanıcının kendi videoları (`kind=user`), onayla indirilmiş CC BY (`cc-by`, atıf) ve Pixabay (`pixabay`) klipleri. YouTube'da yalnız bulunan lisanssız video buraya GİRMEZ (referans). `register_youtube_cc` lisansı platform metadatasından doğrular. `bul.download` indirileni otomatik deftere yazar |
| `bes.py` | Defterdeki (konuyla uyuşan: `relevant`) kaynakları sahne analizinden geçirir; aday pencereleri açıklanabilir bileşenlerle puanlar (açılış, önce–sonra farkı, temiz ses, bağlam; **yüksek ses/hareket tek başına yetmez**), ilk-2-sn açıklaması yalnız ÖLÇÜLEN ipuçlarından (nesne tanıma yok), "viral potansiyel" gerekçeli tahmin (kadraj sorunu varsa en çok "orta"). **5 farklı Short**: hikâye / kanca-önce / ASMR / yakın-plan (dikey pencereye sığan yakın plan yoksa ÜRETİLMEZ, yedek: işlem döngüsü) / hızlı; her biri öncekilerin kullanmadığı kaynak aralıklarından (aralıklar çakışmaz), zayıf kısa sonuç kesidi konmaz, başlık kaynağın gerçek içeriğiyle uyumlu (pense videosuna "car part" denmez). Çıktı `short1..5_*.mp4` + `bes_shorts.json` (başlık, kaynak bağlantısı/lisans, kullanılan zaman aralıkları, neden cümlesi, kalite kontrol) + `bes_ozet.txt` |
| `ui_bes.py` | Sol: 3 konu + alt konu düğmeleri + serbest konu + sayı + "Kendi videolarımı ekle" + kaynak listesi. Orta: 1-5 numaralı oynatılabilir kartlar (neden cümlesi, ilk 2 sn, kaynak, zamanlar, kontrol), YouTube referansları (erişim durumuyla), kaynak yoksa eksik çekim + serbest lisanslı klip listesi ve **indirme onay düğmesi** |
Kural: YouTube'da herkese açık olması izin sayılmaz; referanslar yalnız araştırma/başlık dili içindir, kurguya GİRMEZ. İndirme yalnız onayla. Bilinen sınırlar: kaynağın kendi yanık altyazısı/başlık kartı 4:5 pencerede yarım görünebilir (tüm 5 Short'ta gözlendi); otomotiv konularında bu makinede kullanılabilir görüntü yok (far/jant/paslı parça için kullanıcı videosu ya da onaylı CC klip gerekir); araştırmada "Shorts" olarak etiketli video çıkmayabilir (arama uzun videoları döndürdü). Testler `tests/test_studio_bes.py` (25).
**Videoya uyumlu altyazı (2026-11-24, `altyazi.py`):** anlatımlı sürümdeki cümle (ve kesit "Ekran yazısı"/açılış yazısı) artık sabit renk/konum değil: yazının düşeceği görüntü bölgesi ölçülür (`region_stats`: parlaklık + baskın ton). Açık zemin → koyu yazı + beyaz kontur, koyu zemin → beyaz yazı + siyah kontur, orta ton → yarı saydam koyu zemin; konuşulan kelimenin vurgu rengi sahnenin tamamlayıcı tonundan (pas/turuncu → mavi) ve WCAG kontrast ≥3 değilse altın/koyu turuncuya düşer. **Boyut SABİT 92 px** (kullanıcı "sadece rengi ve konumu ayarla" dedi; yalnız 880 px satır genişliğine sığmak için küçülür, en çok 2 satır). **Konum:** eylem kutusuna binmeyen bantlar arasında görüntüsü en sade (Laplace ayrıntısı en düşük) olan; bulanık şerit varsa orada; yer yoksa yazı ATLANIR. Hareket yok (pop/zoom yok; kelime vurgusu yalnız renk). Kelime zamanları sesin süresine karakter sayısıyla orantılı tahmindir (gerçek kelime zamanı için whisper yok). Anlatımlı sürümde `caption_pass` birleşik videoyu bir kez daha kodlar (yalnız bu sürüm); `RestoreSettings.narration_captions` (arayüzde "Cümleyi altyazı yaz") kapatılabilir. Parça önbellek sürümü 4.
**Yüz/kart dışlama + Kokoro + çıktı önizleme (2026-11-24 akşam):** `studio/dislama.py`: gerçek CC BY klipleri gözle incelerken bitiş reklam kartı SONUÇ, konuşan sunucu açılış/sonuç seçiliyordu. Videoyu ≤300 örnekle tarar (YuNet yüz alanı ≥%1,5; kenarda dar renk paleti ya da ≥2 satır iri yazı = kart), aralıkları `kurgu.StoryOptions.exclude` ile adaylardan çıkarır (`cut_candidates`), kısa boşlukları birleştirir, sondaki kartı sona uzatır; plana "Kurgudan çıkarıldı" notu düşer; `RestoreSettings.skip_faces` (varsayılan açık) ve arayüz kutusu. Sonuç `studio_cache/<anahtar>/dislama.json`. Yanık altyazı için ayrıca plana yalnız uyarı notu (`restorasyon._burned`; kadraj değişmez). Yerel doğal anlatım: `anlatim` motoru `kokoro` (kokoro-onnx + `models/kokoro/` iki dosya; env `JARVIS_KOKORO_DIR`). Kesit kartında "Çıktıyı göster" (`montaj.clip_span`). Gemini görüntü denetimi gerçek anahtarla denendi (çalışıyor, varsayılan kapalı). Testler `YuzVeKartDislama`, `KokoroYerelSes`, `YanikYaziNotu`, `KesitCiktiOnizleme`.
**Örnek video vermeden (2026-11-24, `bul.py`):** "ÜCRETSİZ KLİP BUL" düğmesi / `studio_restore(find=true)` serbest lisanslı klip arar: Pixabay Videoları (API sekmesindeki anahtar; "Pixabay Lisansı") + YouTube'da CC BY lisanslı videolar (yt-dlp `license` alanı). **Arama indirmez**; adaylar kaynak/lisans/boyutla listelenir ve **indirme yalnız kullanıcı "SEÇİLENLERİ İNDİR VE SHORTS YAP"a basınca / `get='1,2'` diye onaylayınca** başlar (indirilen dosya https + izinli sunucu + ffmpeg ile doğrulanır, 220 MB sınırı). CC BY atfı `kaynaklar.txt`'ye ve özete yazılır; lisansın doğruluğunu kaynak sayfasından kontrol etmek kullanıcıya aittir. Gerçek denemede (kullanıcı onayıyla) "Rusty Electric Pliers Restoration" (DIY ALL, CC BY, 7 dk) indirilip kurgulandı → pas→temizlik→sonuç hikâyesi çıktı. Gerçek görüntüde bulunan/düzeltilen: video sonu simsiyah kareler artık "bozuk" (`luma<14`), sonuç = sonda ≥2,5 sn kararlı en son bekleme (kısa outro kartı değil), yakın çekimde kadraj taşma uyarısı %25 toleranslı. **Bilinen sınırlar:** kaynağın kendi yanık altyazı/başlık kartı/müzik kredisi 4:5 pencerede kırpılıp yarım görünebilir; açılış kaynağın başlık kartına denk gelebilir (önizlemede başlangıcı düzelt); Pixabay'de süreç ASMR'ı nadir (kısa/alakasız çıkar), YouTube CC BY daha isabetli ama arama zaman zaman boş döner (bir kez yeniden denenir).
`Settings.zoom` varsayılanı **False** oldu (eski modda her kesim/cümle başında 1,0↔1,10 "nabız" zoom'u vardı). Testler `tests/test_studio_restorasyon.py` (40; `tests/sentetik_restorasyon.py` sentetik kaynak üretir: yapıyı sınar, GERÇEK restorasyon görüntüsünde kalite kanıtı DEĞİLDİR). Tuzaklar: `cv2.phaseCorrelate` girdisini yerinde pencereler (kopya ver); global Laplace netliği temizlik sırasında düşer (komşuluğa göre ölç).

## Haber, kur, günlük özet, pano, hafıza özeti (2026-11-21; GitHub'daki benzer JARVIS projelerinden esinlenildi)
| Dosya | Görev |
|---|---|
| `haber.py` | `get_news` (Google Haberler RSS, Türkçe manşet/konu) ve `get_rates` (Frankfurter = AB Merkez Bankası referans kuru; dolar/euro/sterlin/frank/yen/TL...). Anahtarsız, salt okunur, 5/15 dk önbellek, başlık ≤160 karakter, hata nazik mesaj. Altın/hisse yok (veri kaynağı yok; kripto için `crypto_lookup`) |
| `ozet.py` | `daily_brief`: tarih/saat + hava + hatırlatıcı + takvim + görev + kur + manşet; ek Gemini çağrısı YOK, paralel ve 14 sn sınırlı, ulaşılamayan parça atlanır (sesli hata okutulmaz). "Her gün 08:00 günlük özet" planlı otomasyonuyla da çalışır |
| `pc.py` → `pc_clipboard` | Pano: read (parola/anahtar/kart gibi hassas içerik okunmaz, ≤1500 karakter), write (≤5000), clear. İçerik günlüğe yazılmaz |
| `bellek.consolidate()` | 7 günden eski değil, en yeni 8'den sonraki konuşma özetlerini (≥6 birikince) tek "[Özet]" kaydında birleştirir; eskiler Çöp Kutusu'na gider (geri alınır); Gemini hata verirse hiçbir şey değişmez. Sessizken 6 saatte en fazla bir kez; `profile_text` "Eski konuşmaların özeti" olarak ekler |
`get_news/get_rates/daily_brief` `ajan.SAFE_STEPS`'e bilinçli eklendi (salt okunur). `pc_clipboard` eklenmedi (özel veri).
Bilerek YAPILMAYANLAR (diğer projelerde var): "Hey Jarvis" uyandırma kelimesi / bas-konuş tuşu (mikrofon akışı = korumalı ses altyapısı), kamerayla jest onayı
(yeni bağımlılık + kamera), Telegram uzaktan kumanda / Gmail / Takvim / akıllı ev (hesap girişi + mesaj gönderme = onay gerekir), kargo/uçuş/hisse (API anahtarı),
çalışma anında GitHub'dan beceri indirip çalıştırma (güvenlik), yüz tanıma, veri dışa aktarma (otomatik yedek zaten var).

## Kalıcı hafıza, bilgisayar kontrolü, yönlendirici (bağımsız modüller; Gemini konuşma kodu değişmedi)
Geri dönüş: git etiketi `geri-donus-hafiza-pc-oncesi` + zip `%APPDATA%\JARVIS Temiz\yedek\`.
| Dosya | Görev |
|---|---|
| `bellek.py` | SQLite hafıza (`bellek.db`, FTS5+bm25, Türkçe ek eşleşmesi: kelimeler ASCII'ye çevrilip ön ekle aranır). Türler: fact/preference/project/task/note/episode. Tekrar/yakın kopya birleştirme, gizli bilgi filtresi (şifre/anahtar/kart), çöp kutusu (geri al), 400 kayıt sınırı. `profile_text()` bağlantı anında sistem talimatına eklenir (gecikme yok); konuşma sırasında ağ çağrısı YOK. `note()/turn_end()` Core'dan konuşmayı kaydeder; 2 dk sessizlikte arka planda `extract()` (yalnız Gemini, kısa zaman aşımı) kalıcı bilgileri ve özeti çıkarır. Araçlar: memory_save/search/manage, task_manage, project_update. Eski `remember/forget` (hafiza.py, JSON) aynen çalışır ve DB'ye yansır |
| `bellek_ui.py` | 🧠 HAFIZA penceresi (ara, filtrele, ekle, düzenle, sil, geri al, görevi bitir) |
| `pc.py` | Windows kontrolü: pencere/uygulama, ses (tuşlarla), klavye/fare (ctypes), tarayıcı kısayolları, Spotify araması, dosya bulma/açma/Geri Dönüşüm'e silme, **klasör/metin dosyası oluşturma, kopyalama, taşıma, yeniden adlandırma** (`pc_files` create_folder/create_file/copy/move/rename; masaüstü/belgeler/indirilenler yer adları `place_dir` ile gerçek klasöre çözülür; hiçbir şey ezilmez, çakışmada "(2)" eklenir; yalnızca kullanıcı klasörleri, sistem/AppData/JARVIS proje/git yerleri reddedilir; yalnız metin uzantıları, çalıştırılabilir dosya oluşturulmaz), CPU/RAM/GPU, ekran görüntüsü, izinli komutlar. `route()` yerel (LLM'siz) cümle ayrıştırıcı → `pc_do` aracı |
| `router.py` | `dispatch()` her araç çağrısını sarar (hata yalıtımı, süre ölçümü → `performans.jsonl`), `gate()` onay/engel politikası, `pc_log.jsonl` eylem günlüğü (yazılan metin kaydedilmez), hız sınırı |
`araclar.py` yeni modülleri `_optional()` ile yükler: biri bozuksa yalnızca o özellik kapanır, JARVIS açılır (testli).
PC güvenliği: riskli her şey `onay.request` → `confirm_action` ister (silme=yalnız Geri Dönüşüm, zorla kapatma, program/betik
açma, keyfi komut, ağa bağlanan komut, alt+f4/win+r/delete). Her zaman engelli: sistem süreçleri, Claude, terminaller, JARVIS,
kalıcı silme, kayıt defteri/format/kullanıcı/kapatma komutları, indir-çalıştır, parola/ödeme penceresine yazma.
Claude ve terminallerin korunması bilinçli: kullanıcı telefondan uzaktan Claude Code'a bağlanıyor. `ayarlar.json` →
`"pc_control": false` modülü tamamen kapatır.
`screen_look` ("ekranıma bak"): Core özel işler (HANDLERS'ta yok). JARVIS penceresi kısa süre şeffaf yapılıp ekran alınır,
`ekran.py` kareyi AYRI bir `generate_content` görüntü çağrısıyla (ücretsiz katman) çözer, sonuç METİN olarak araç cevabında döner.
**Karar/öğrenilen:** canlı (Live) oturuma `send_realtime_input(video=...)` ile tek kare göndermek (üç farklı yöntem, metin ve ses
turlarıyla) güvenilmedi: model kareyi görmeden uyduruyor. Bu yüzden Live'a kare gönderme. Kare diske yazılmaz, yalnızca
kullanıcı isteyince gönderilir, parola/kart gibi hassas içerik okutulmaz.
Araç sayısı arttıkça Gemini bağlantı bağlamı büyür (≈ +3,7 bin karakter araç tanımı): açıklamaları kısa tut.
Testler: `TEST_CALISTIR.bat` (`tests/`: regresyon + Gemini kodu korunuyor mu + hafıza + PC; gerçek bilgisayarı etkilemez).
Gerçek mikrofon/ekran gerektirenler: `tests/EVDE_YAPILACAK_TESTLER.md`. Canlı gecikme: `tests/canli_gecikme_testi.py [klasör]`,
çevrimdışı maliyet: `tests/performans_olcumu.py [eski klasör]`.

## Kalıcı çalışma kuralları (otonom geliştirme; ayrıntı `JARVIS_MASTER_PLAN.md`)
- Oturum başında `JARVIS_NEXT_TASKS.md`, `JARVIS_PROGRESS.md`, `JARVIS_KNOWN_ISSUES.md` oku; biten işi tekrarlama; iş bitince bu belgeleri güncelle.
- Gemini Live ses kodu (`Speaker`, `BargeDetector`, `BargeGate`, `Core.live_config`, `Core._session`) `tests/test_sesler.py` hash testiyle korunur; değiştirmek bilinçli karardır (hash dosyasını güncelle, gerekçeyi yaz).
- Ana (kararlı) dal `fix/akici-konusma`. Yeni işler `gelistirme/<konu>` dalında yapılır, tam paket yeşil olunca kullanıcı onayıyla birleştirilir. Etiketler: `kararli-2026-11-19-holografik` (otonom işler öncesi), `kararli-2026-11-19-otonom` (kullanıcı denemesi sonrası birleşen sürüm, d2d8a81). Önce test, sonra commit; tam paket yeşil değilse commit yok.
- Onay gerektirenler (kalıcı silme, mesaj/e-posta/yayın, ödeme/finansal işlem, ücretli API, güvenlik ayarı) asla onaysız yapılmaz; `JARVIS_NEXT_TASKS.md`'ye "Onay bekliyor" yaz.
- Otonom görev motoru yalnız `ajan.SAFE_STEPS` beyaz listesini çalıştırır; listeye araç eklemek bilinçli kod değişikliği + test ister.
- Yeni bağımlılık eklenirse `tests/test_butunluk.py` bilinen paket listesine bilinçli ekle. Testlerde gerçek `%APPDATA%`, ses ve ağ kullanılmaz (env yalıtımı: `JARVIS_NO_SOUND`, `JARVIS_NO_ANIM`, `JARVIS_AJAN_FILE`...).

## Arayüz sesleri (`sesler.py`) ve otonom görev (`ajan.py`)
`sesler.py`: numpy ile üretilen 8 efekt (open, close, click, boot, shutdown, scan, ok, err); **boot/shutdown 2026-11-23'te ark reaktörü sesi oldu**: açılış (~3,6 sn) alçak vızıltı hızlanarak yükselir + elektrik çığlığı 420→3400 Hz tırmanır + kıvılcımlar sıklaşır, ~1,5 sn'de ateşleme (alçak vuruş + parlak akor + hava), sonra kararlı vızıltı; kapanış (~2,3 sn) çığlık 2600→90 Hz iner, vızıltı yavaşlayıp söner, sonda röle "tık" + alçak vuruş. `BOOST` ile aynı ses ayarında daha belirgin (tanh yumuşak sınır), `sesler.length()` kapanışta pencerenin sesi kesmeden beklemesi için (`App.quit`). Örnekler `ses_ornekleri/efektler/`; `winsound` ayrı iş parçacığında (PyAudio/Speaker/AEC'e dokunmaz);
`ayarlar.json` → `ui_sound` (varsayılan açık), `ui_sound_volume` (0-100, varsayılan 35); Gemini konuşurken (`status == "KONUŞUYOR"`) çalmaz; hız sınırı; panelde Ayarlar > Arayüz sesleri.
`ajan.py`: hedef → Gemini planı (katı JSON doğrulama) → `SAFE_STEPS` beyaz listesinden araç adımları (`router.dispatch`) → Gemini raporu; iptal/duraklat; `ajan_gecmisi.json`.
`zamanli.py`: planlı otomasyon (her gün/hafta içi/hafta sonu SS:DD, günde 1 kez, ajan beyaz listesi; `JARVIS_NO_SCHEDULER=1` ile kapanır). `panel.hud.decorate_window`: Studio/Hafıza ayrı pencerelerine holografik çerçeve.
`studio/dogrula.py`: Shorts çıktı denetimi (bilgilendirici). Testler: `test_butunluk`, `test_kaynak`, `test_sesler`, `test_studio_dogrula`, `test_ajan`.

## Holografik arayüz (2026-11-19; `panel/hud.py`, `panel/viz.py`)
Geri dönüş: git etiketi `geri-donus-holografik-oncesi` + zip `%APPDATA%\JARVIS Temiz\yedek\holografik-oncesi.zip`.
**Teknoloji kararı:** tkinter'da kalındı (canvas ile çizim). Three.js/WebGL/React'e geçmek ayrı bir web motoru + Python köprüsü ister; çalışan sesli
çekirdeği ve 245+ testi riske atar, yeni bağımlılık getirir. Gerçek saydamlık yok → "cam" his katmanlı koyu tonlar + ince çizgilerle verilir.
| Parça | Ne yapar |
|---|---|
| `hud.FX` | Efekt kalitesi (`ayarlar.json` → `fx_quality`: yüksek/orta/düşük; Ayarlar panelinde "Görsel efektler"). Düşük: animasyon yok, boşta hiçbir şey hareket etmez, ana ekranda yörünge/etiket çizilmez. Orta: etkileşim animasyonları var, boşta tarama çizgisi yok. Testler `JARVIS_NO_ANIM=1` ile animasyonu tek adıma indirir (`FX.forced` ile açılır) |
| `hud.anim()` | Kısa, iptal edilebilir animasyon (`after`, ≤50 kare/sn, ease-out). Kalite düşükse step(1.0)+done anında çağrılır |
| `hud.HoloWindow` | Sağdaki modül penceresinin kromu: pahlı çok katmanlı kenar, köşe parantezleri, cetvel çizgili başlık, küçült / geri al / kapat denetimleri (canvas hit-test), açılış (kenarlar çizilir, parantezler yerine oturur, içerik yukarıdan açılır ~360 ms), kapanış (~170 ms), modül geçişinde içerik "yüklenir" (~140 ms), başarı/hata/uyarı ışığı (`panel.message` kind), meşgul göstergesi (modül `is_busy`), yüksek kalitede 7 sn'de bir tarama çizgisi. `ControlPanel.host` artık bu; içerik `host.inner`'da |
| `panel/viz.py` | `GlowBar` (kit.progress), `LiveBar` (geçmişli canlı ölçüm: Sistem, Bilgisayar, Sohbet mikrofon), `NodeGraph` (Hafıza düğüm ağı: ortak kelimeli kayıtlar bağlanır, hover/tıkla listeyle senkron), `FlowChain` (Görevler: akış zinciri, çalışan görevde akan noktalar), `Timeline` (Shorts: dikkat eğrisi + anlar + cetvel, tıkla seç). Hepsi GERÇEK veriyle; veri yoksa boş durum yazısı. Kripto grafiği: ızgara, alan, SMA20/50, RSI(14) (gerçek seriden) |
| `kit` | Holografik `card` (köşe parantezleri, ▌ başlık çizgisi), `btn` hover/basma geçişi, onay penceresi (`confirm_dialog`) holografik çerçeveli ve animasyonlu açılır |
| `jarvis.py` | `panel()` pahlı/parantezli yüzey, `_draw_orbits` (3 eğik yavaş yörünge + dolanan nokta), `_draw_callouts` (MİKROFON seviyesi, MODEL, MESAJ sayısı, AÇIK KALMA: yalnız gerçek değerler; dar pencerede yan panellere binen etiket atlanır). Çekirdek çizimi (`_draw_film_core`, `_core_hud`) AYNEN korundu |
Ölçüm (1900x1000, ekran dışı gerçek pencere, `tests/holo_performans.py`): ana ekran çizimi eski 6,7 ms → yeni yüksek 8,3 / orta 8,5 / düşük 6,8 ms;
panel açılış animasyonu ≈55 kare/sn. Dikkat: Tk `Variable.__del__` iş parçacığında çalışırsa ana döngü yokken her biri ~1 sn takılır; testlerde
`gc.collect()` ana iş parçacığında yapılır (PanelTestBase.tearDown).
Yapılmayanlar / sınırlar: Studio (`studio/ui.py`) ve Hafıza (`bellek_ui.py`) AYRI pencereleri henüz eski görünümde (yalnız renk teması); Windows
başlık çubuğu olan alt pencereler holografik kromlu değil; gerçek GPU kullanımı ölçülmedi (tkinter yazılım çizimi, CPU).

## Atlas arayüzü (2026-11-23; `atlas_ui.py`, `atlas_cekirdek.py`) — kullanıcının ChatGPT'de tasarladığı "JARVIS Arayüz Atlası" (43 sayfa PDF)
**Geri dönüş (iki yol):** `ayarlar.json` → `"ui_theme": "klasik"` (ya da Ayarlar paneli > "Arayüz teması", yeniden açılışta geçerli) eski arayüzü açar; klasik çizim kodu `jarvis.py` içinde AYNEN duruyor
(`_draw_film_core`, `_draw_ring`... testle korunur). Tam kopya: `%APPDATA%\JARVIS Temiz\yedek\atlas-oncesi.zip` (atlas öncesi tüm kaynak). `atlas_ui` yüklenmezse/çizim hata verirse JARVIS kendiliğinden klasik arayüze döner.
**Üç tema (`ui_theme`):** `sade` (varsayılan; kullanıcının `JARVIS-Ana-Ekran.pdf` tasarımı: yalnız büyük halkalı çekirdek + sol üstte CPU/RAM halkaları + sağ üstte hava/şehir, kart yok; konuşma yazısı yalnız konuşma sürerken ~9 sn alt ortada; fare ikon üstündeyken üstte modül adı),
`atlas` (kartlı ana ekran), `klasik` (eski). Hava: `hava.current()` (wttr.in, `app._loc`/`konum.get_location()`, 15 dk önbellek, arka plan iş parçacığı, alınamazsa hiçbir şey çizilmez; testlerde `JARVIS_NO_WEATHER=1`), simge `atlas_cekirdek.weather_icon` (kodla çizilir).
Sade'de üst/alt tk çubukları (JARVIS durumu, Mikrofon/Kamera/Ayarlar/Kapat) AYNEN duruyor (PDF'te yoklar; otomatik gizleme istenirse ayrı iş). Panel açılınca sade de atlas'ın dar sol sütununa geçer. Çok büyük çekirdek 640 px çizilip büyütülür (CPU).
| Dosya | Görev |
|---|---|
| `atlas_cekirdek.py` | Halkalı çekirdek çizimi (PIL+numpy, ekransız test edilir): noktalı küre (dönen Fibonacci küresi + gezinen parlak şerit), ses çubukları, parlak iç halka + parlama, 14 modül kutucuğu (çizgi ikonlar kodla çizilir, yazı tipi/dosya yok), dönen yaylar + cetvel + 4 yönde artı işareti. Sabit katman (kutucuk/ikon/cetvel) boyut başına bir kez, kare başına yalnız hareketli kısım (≈20 ms @620 px; boşta 20 Hz, konuşurken 44 Hz). Hareket yalnız durum + ses seviyesinden gelir (veri uydurulmaz) |
| `atlas_foto.py` + `gorseller/cekirdek_taban.png` | **KULLANICI KARARI (2026-11-23): "çekirdeğin yapısını bozma, fotoğrafta neyse o olsun, yalnız içindeki parçacıklar JARVIS konuştukça sesine göre hareket etsin".** Çekirdek artık `JARVIS-Ana-Ekran.pdf`'in kendisi: PDF'in 6000 px çiziminden merkez (2992;1598,5), dış halka yarıçapı 1190 px, ±1320 px kesilip ortadaki küre siyaha boşaltılıp 1500 px PNG yapıldı (halka, kutucuk, ikon, yay, parlama DEĞİŞMEZ ve hareketsiz; testle: küre dışındaki her piksel her karede aynı). `PhotoCore` yalnız küreyi canlı çizer: enlem/boylam noktaları (yüzeyde dalgalanır, sese göre parlar, kürenin yarıçapı nefes alır), kıvrımlı parlak kurdele + kenar parlaması. Ses = `Speaker.level/2600` (yumuşatılmış `app._voice_level`); susunca küre yalnız çok yavaş döner. **Hover:** fare bir kutucuğun üstündeyken beyaz çerçeve YOK; kutucuk+ikon fotoğraftan kesilip ~%20 yumuşakça büyür ve ikon/çizgiler parlar (`_tile_patch`, yumuşak kenarlı maske, önbellekli; `Atlas._animate_hover` ~70 ms yumuşak geçiş, fare gidince geri döner; açık modülün kutucuğu %50 büyük kalır). Sade çekirdek yarıçapı `min(330, h*0.335, w*0.24)` (kullanıcı "arayüze göre çok büyük" dedi).
**Akıcılık:** iki katman: sabit taban (`base_image`, yalnız hover/ton/boyut değişince yenilenir, ≈1-7 ms) + her karede yalnız küçük daire biçimli RGBA küre (`sphere_rgba`, ≈6 ms; boştayken saniyede 20 kez, konuşurken/düşünürken her karede). Ölçüm (1920x1080): boşta ≈3 ms/kare, konuşurken ≈12 ms/kare (60 kare/sn yetişir); `App._frame_delay` hover/ton geçişinde 16 ms.
**Hata/uyarı rengi:** `Atlas.tone_target`: BAD (HATA, ANAHTAR GEÇERSİZ) → tüm çekirdek (halka, kutucuklar, ikonlar, küre) KIRMIZIYA, WARN (Yeniden bağlanıyor, Mikrofon sessiz/yok) → KEHRİBARA döner; ~0,5 sn yumuşak geçiş, durum düzelince maviye döner (`atlas_foto.tint_image`: camgöbeği/mavi → kırmızı/kehribar, beyaz/gümüş parlamalar beyaz kalır; tuval zemin rengi tondan SONRA eklenir, yoksa çekirdeğin etrafında kare görünür).
`ayarlar.json` → `"core_photo": false` ya da PNG yoksa kodla çizilen eski `CoreRenderer` (dönen yaylar vs.) kullanılır. ≈9 ms/kare. Küre görünümü fotoğraftan çıkarılan referansa göre elle ayarlandı (`kure_crop` karşılaştırması); birebir piksel kopyası değil |
| `atlas_ui.py` | `Atlas`: tam ekran düzeni (sol saat + Sistem + Ses bağlantısı kartları, orta çekirdek + durum + SİSTEM/SEN/JARVIS satırları, sağ Bağlantı + Mikrofon + Kamera kartları; kamera açıksa önizleme kartta), **panel açıkken** sol 470 px dar sütun (küçük çekirdek, durum, son satır, Sistem, Bağlantı) + sağda modül sayfası. Çekirdekteki kutucuğa **tıkla = modülü aç** (açık modüle tekrar tıkla = kapat), üzerine gelince alt yazı modül adını gösterir. Durum eşlemesi: Hazır/Dinliyor (mikrofon seviyesinden, 1 sn tutar)/Konuşuyor/Düşünüyor/Mikrofon sessiz (sarı)/Yeniden bağlanıyor (sarı)/Anahtar geçersiz (kırmızı)/Hata |
| `jarvis.py` | `App._atlas` (None = klasik), `_style_atlas_bars` (düz alt düğmeler "Mikrofon · Açık", halka simgeli üst çubuk, "GEMİNİ LIVE / saat"), `draw()` atlas çizimini dener, hata olursa klasiğe döner; `_draw_overlays` (büyük harita, kripto paneli, açılış animasyonu) iki arayüzde ortak; `mic_text/cam_text`; Motion/Click bağları |
| `panel/shell.py` | Atlas'ta panel `W - 470 - 14` genişlikte (`ATLAS_LEFT`), küçültülünce ≤460 px |
Bilinçli farklar / sınırlar: modül sayfalarının İÇİ (kartlar, düğmeler) henüz eski holografik `HoloWindow` çerçevesinde (atlas'ın düz başlıklı sayfa tasarımı için tek tek yeniden çizim gerekir); sağ alttaki küçük konum haritası atlas ana ekranında yok (büyük "neredeyim" haritası çalışır);
atlas'ın alt çubuğundaki orta "sayfa seçici" tasarım aracıdır, uygulanmadı. Bilimkurgu katmanı: dönen yaylar, gezinen parlak şerit, ses çubukları, yörünge noktası, köşe parantezleri. Testler `tests/test_atlas.py` (15). Önizleme araçları: `tasarim/ekran_al.py` benzeri betikle tam ekran görüntü alınabilir.

## Kontrol Paneli (`panel/` paketi; ana HUD'un üstüne, çekirdeğe dokunmadan)
Geri dönüş etiketi: `geri-donus-panel-oncesi`. **Arayüz düzeni (2026-11-19):** alt çubukta yalnızca MİKROFON, KAMERA, **⚙ AYARLAR (F2)**
ve KAPAT var. AYARLAR düğmesi (`panel.settings_btn`) bir **açılır menü** açar: 14 modül (durum noktalı) + Shorts Stüdyosu penceresi,
Hafıza penceresi, API anahtarı (`ControlPanel._make_action_row`, App'teki `open_studio/open_memory/change_key` çağrılır) + Pencere/Kapat.
Menü varsayılan kapalı (ekranda yer kaplamaz), modül seçilince/dışarı tıklanınca/F2 ile kapanır; seçilen modül **sağ panelde** açılır.
**F11** tam ekran ↔ pencere. Sol HUD panelinde (jarvis.py `draw`) CPU/RAM/DİSK/PİL **yuvarlak göstergeler** (`App._draw_ring`;
değerler `_sys_pct`, 2 sn'de bir okunur, `_ring_vals` ile yumuşak akar; ≥75 % sarı, ≥90 % kırmızı, pil <20 % kırmızı / şarjda yeşil ⚡,
masaüstünde "MASAÜSTÜ"). Çekirdek canvas ortada kalır. `jarvis.App.__init__` sonunda `ControlPanel(self)` oluşturulur
(yüklenemezse JARVIS yine açılır). Teknoloji: tkinter (mevcut arayüzle aynı; yeni bağımlılık yok).
| Dosya | Görev |
|---|---|
| `panel/shell.py` | `ControlPanel`: menü + panel yerleşimi (`metrics()`/`relayout()`: dar ekranda menü ikon olur, çekirdeğe ≥360 px bırakılır), pencere/tam ekran, durum döngüsü (panel kapalıyken CPU harcamaz), kapatılmış modül sayfası |
| `panel/base.py` | `Module` tabanı: `button()` (düğmeler anahtarla kayıtlı → testler `invoke`), `disabled_button()` ("Henüz kullanılamıyor"), `run()` (arka plan görevi + kilit + hata mesajı), `ask()` (onay) |
| `panel/tasks.py` | `TASKS`: iş parçacığı görev yöneticisi (ilerleme, **iptal**, hata→`friendly_error`, geri çağrılar UI iş parçacığında `pump()`) |
| `panel/kit.py`, `theme.py` | ortak bileşenler, onay penceresi (`confirm_dialog`), Türkçe hata çevirisi, renkler |
| `panel/registry.py` | modül sırası/kimlik; bir modül dosyası yüklenemezse yerine "hata" modülü konur |
| `panel/m_*.py` | home, chat, memory, pc, screen, research, tasks, shorts, crypto, reminders, system, settings, modules |
Yeni arka uç: `arastirma.py` (web araması DuckDuckGo→sayfa metni→Gemini, **atıflı**, iptal edilebilir; Google arama dayanağı ücretsiz
anahtarda kotasız (429) olduğu için kullanılmadı), `kripto_analiz.py` (SMA/EMA/RSI/MACD/volatilite/düşüş; yalnızca betimleyici),
`ekran.py`, `panel_arac.py` (sesle `panel_open`, `research_start`), `router.setting_get/set`, `screen_enabled()`,
`notlar.list_all/delete_item/update_reminder`, `Core.new_chat()/stop_speaking()` (watchdog `renew_request`, `silence_until`).
Ayar anahtarları (`ayarlar.json`): `pc_control`, `screen_access`, `idle_fps` (boşta animasyon, varsayılan 30), `disabled_modules`
(`panel.<id>` panel modülü; `bellek`/`pc`/`studio.voice` arka uç, yeniden açılışta geçerli).
Dikkat/öğrenilenler:
- `panel` modüllerinden `import jarvis` YAPMA: uygulama `__main__` olarak çalışır, ikinci kopya yüklenir. Core'a `self.app.core`, ayarlara `self.app.settings` ile eriş.
- Otonom görev motoru yok: "Otonom Görevler"de oluştur/başlat/duraklat devre dışı; yalnızca çalışan arka plan işleri izlenir/iptal edilir.
- tkinter parçalarda gerçek saydamlık yok; "saydam" görünüm koyu/ince kenarlıklarla sağlanır.
- HUD döngüsü eskiden 8 ms sabitti (boşta ~%40 çekirdek). Şimdi konuşurken ~60, boştayken `idle_fps` (30) kare/sn; simge durumunda çizilmez.
  Maliyetin asıl kaynağı çekirdeğin her karede ~75 canvas öğesini yeniden oluşturması (ileride öğe yeniden kullanımıyla azaltılabilir).
- Çekirdek: parçacık halkasına film-JARVIS HUD katmanı eklendi (`jarvis.App._core_hud`: dış çentikli kadran, ters dönen yaylar,
  iç ses çubukları, merkez nokta; `ayarlar.json` → `"core_hud": false` kapatır). Geri dönüş etiketi `geri-donus-cekirdek-oncesi`.
  Katman 2x çizilip küçültülür, saniyede ~20 kez yenilenir (maliyet ≈ +2,5 ms/kare). Değerlendirilen alternatif: cam küre
  (fresnel/mercek/şerit dalgaları, önizleme hazırdı) — kullanıcı HUD'lu parçacık halkasını seçti.
- **Otomatik yedek** (`yedek.py`): açılışta arka planda günde bir kez; `bellek.db` (SQLite backup API + bütünlük denetimi), hafiza.json,
  ayarlar.json, notlar.json, panel_durumu.json → `%APPDATA%\JARVIS Temiz\yedek\otomatik\<tarih>\`, son 7 gün. **API anahtarı yedeklenmez.**
  Ayarlar panelinde "Şimdi yedek al" / "Yedek klasörünü aç". Test ortamı: `JARVIS_YEDEK_DIR`. Geri yüklemek için dosyaları bir üst klasöre kopyala.
- Reels bitince/hata verince artık sesli de haber verilir (`Core.reels_notify`).
- Kayıt dosyası: `jarvis.LOG_FILE` `JARVIS_LOG_FILE` ortam değişkenini dikkate alır; tüm testler geçici kayda yazar (eskiden test hataları
  gerçek `jarvis.log`'a ve Sistem panelindeki hata listesine karışıyordu).
- Çekirdek CPU: taban (arka plan+ızgara+hale) önbellekte, parçacık maskesi `paste` ile, HUD RGB/toplamsal (RGBA `reduce` pahalıydı), boşta
  24 Hz yeniden hesap (konuşurken 48). Ölçüm (yalnız çekirdek çizimi, boşta 30 kare/sn): ≈%23 çekirdek HUD açıkken; 15 kare/sn ≈%14.
- Testler `tests/test_panel.py` (62) pencereleri ekran dışına (+6000) açar; `JARVIS_TEST_GUI=0` ile atlanır (panelin kendi "Testleri çalıştır"ı bunu kullanır).

## API Anahtarları sekmesi (2026-11-21; `anahtarlar.py`, `panel/m_api.py`)
AYARLAR menüsünde 🔑 "API'ler" (14. panel modülü). `anahtarlar.CATALOG` = servis listesi (22 servis, 7 grup: Gemini zorunlu; finans, haber/arama, hava/yol/kargo, ses/müzik/görüntü, Telegram/GitHub, eğlence servisleri isteğe bağlı ve ücretsiz katmanlı; LLM anahtarı bilerek yok,
`used: False` = henüz kullanan özellik yok, sadece yer ayrılmış). Şifreli depo `%APPDATA%\JARVIS Temiz\anahtarlar.dpapi` (DPAPI), ortam değişkeni önceliklidir,
`anahtarlar.get(id)` ile okunur. Gemini anahtarı hâlâ `anahtar.dpapi` + `jarvis.change_key` (sekmedeki düğme `app.change_key` çağırır; ses çekirdeği değişmedi).
Anahtar değerleri kayda/mesaja yazılmaz, yedeklenmez. Yeni servis eklemek: `CATALOG`'a kayıt + `tests/test_api_anahtar.py` (servis sayısı testleri bunu yakalar).
Test izolasyonu: `JARVIS_ANAHTAR_FILE`, `JARVIS_GEMINI_KEY_FILE`, `JARVIS_ANAHTAR_DURUM_FILE`.
**Canlı doğrulama (2026-11-23, `anahtar_dogrula.py`):** kaydetmek artık "tamam" demez. Her servise ucuz salt-okunur bir istek atılır (hepsi https; anahtar başlıkta, yoksa sorguda) ve sonuç 3 durumdan biri olur:
`gecerli` (✔ Doğrulandı), `gecersiz` (✘ GEÇERSİZ, kırmızı; servis açıkça reddetti), `dogrulanamadi` (? sarı; ağ yok/429/5xx/beklenmeyen yanıt). Kaydedince, "Doğrula"/"Tüm anahtarları doğrula" ile ve
sekme ilk açılınca (hiç doğrulanmamışlar) arka planda çalışır; sonuç `%APPDATA%\JARVIS Temiz\anahtar_durum.json`'a (anahtar DEĞİL, yalnız durum+tarih) yazılır, anahtar değişince/silinince silinir;
menüdeki noktası geçersiz anahtarda uyarır. Servise özel kurallar: OpenWeather yeni anahtarı 1-2 saat 401 verir (notu yazar); YouTube için "Data API v3 etkin değil" ayrı bildirilir; ElevenLabs'ta "izin yok" = geçerli;
GitHub jetonu yazma yetkisi içeriyorsa uyarır; Spotify Client ID+Secret birlikte sınanır; 17TRACK/AviationStack yanıt biçimi canlıda her zaman denenemedi (belirsizse "doğrulanamadı" der, yanlış onay vermez).
**Anahtarları kullanan kod (2026-11-23):** Gemini (`jarvis.load_key`), Pexels/Pixabay (`reels_foto`) ve finans/haber: `finans.py` (`get_stock` Finnhub, `get_gold` Alpha Vantage `GOLD_SILVER_SPOT` → ücretsiz `gold-api.com` yedeği;
gram TL = ons/31,1035 × USD/TRY, "ham spot, kuyumcu daha yüksek" notuyla), `tavily_ara.py` (`arastirma.lookup`=`web_lookup` önce Tavily: kısa hazır cevap + temiz sonuç, ≤6 sn; 401/403/429/432 sonrası 1 sa kapanır,
DuckDuckGo'ya düşer; 5 dk önbellek kredi harcamasın diye), `haber.gnews_items` (Google Haberler boş/hatalı olunca GNews yedeği; **ücretsiz plan haberleri birkaç gün gecikmeli** olduğu için birincil değil, yanıtta not düşülür).
Hepsi salt okunur; anahtar API sekmesinde "GEÇERSİZ" işaretliyse ya da çalışırken 401 verirse oturum boyunca kullanılmaz ve kullanıcı API sekmesine yönlendirilir. Alpha Vantage ücretsiz: 25 istek/gün, saniyede 1 (kod bekler);
Finnhub ücretsiz: yalnız ABD hisseleri (Borsa İstanbul 403 → açık mesaj). JARVIS bu verilerle al/sat önermez (araç çıktısı ve tanımı "yatırım tavsiyesi değildir" der). `get_stock/get_gold` `ajan.SAFE_STEPS`'e bilinçli eklendi
(salt okunur). Henüz bağlanmayanlar: AviationStack, ElevenLabs, Spotify, YouTube (geçersiz çıktı), Telegram, GitHub, NASA, TMDB, football-data. Testler `tests/test_finans.py` (ağsız; gerçek anahtara dokunan eski testler
`haber._gnews_key` / `tavily_ara.lookup_text` yamasıyla yalıtıldı).

## Dayanıklılık (telefon işletim sistemi gibi kararlı; `saglamlik.py`, `baslat.py`)
Hedef: çökmeyen, donmayan, bozulsa kendini toparlayan JARVIS. Katmanlar:
| Katman | Ne yapar |
|---|---|
| `baslat.py` (JARVIS.bat bunu açar) | Koruyucu başlatıcı: JARVIS beklenmedik kapanırsa (çıkış kodu ≠ 0, yerel çökme) 2/5/10/20/30 sn artan beklemeyle yeniden başlatır; normal kapanışta (kod 0) durur; 3 dk içinde 5 çökme → bırakır + mesaj. Kayıt `baslatici.log`. `JARVIS_KONSOL.bat` doğrudan `jarvis.py` açar (hata ayıklama) |
| Tek kopya | `saglamlik.tek_kopya()` Windows adlı mutex; ikinci JARVIS "zaten açık" der ve kapanır (mikrofon/hoparlör kavgası yok). Testler `JARVIS_COKLU=1` |
| Hata kancaları | `sys.excepthook`, `threading.excepthook`, Tk `report_callback_exception` → kayda yazar; aynı hata 30 sn içinde tekrar kaydedilmez (sel yok) |
| Donmayan ana döngü | `App.tick()` sarmalayıcı: `_tick_body`/`draw` hata verse bile bir sonraki kare planlanır (eskiden tek hata arayüzü kalıcı dondururdu); sürekli hata → 1 sn aralığa yavaşlar, durmaz |
| Çekirdek yeniden başlatma | `App._run_core`: mikrofon→Gemini→hoparlör dizisi çökerse 3→30 sn artan beklemeyle kendini yeniden kurar (anahtar hatası/kapatma hariç). Mikrofon yoksa/meşgulse `MİKROFON YOK` gösterir, 4 sn'de bir dener, takılınca devam eder |
| Dönen kayıt | `jarvis.log` 1,5 MB × 3 (eskiden sınırsız büyürdü) |
| Bozuk dosya kurtarma | `oku_json`: bozuk JSON → `.bozuk-<zaman>` karantina (veri silinmez, en çok 3) → son otomatik yedekten geri yükle → yoksa varsayılan. Geçici okuma hatası (kilit) karantinaya ALMAZ. Ayarlar, notlar, hafiza.json, panel durumu bunu kullanır; yazımlar atomik (`yaz_json`) |
| Bozuk veritabanı | `bellek._open_checked`: `PRAGMA quick_check` başarısızsa `bellek.db` karantinaya, son yedekten geri yükle, o da bozuksa temiz başla |
Doğrulama: `tests/test_saglamlik.py` (31 test; bozuk dosya/DB, çökme döngüsü, mikrofon yok, tick hatası, çok süreçli tek kopya),
uzun süre: `tests/dayaniklilik_soak.py` (4000 kare: RSS ≈87→91 MB, parçacık/tuval öğesi/liste sabit).
Dikkat: `genai.Client(...)` tek satırda `.models...` zinciri istemciyi GC'ler ("client has been closed"); değişkende tut.

## Eski projeler (dokunma, sadece referans)
`..\JARVIS V3 gelistirme` (Alp Ünlü'nün V3'ü + 18 özellik; tkinter, Gemini Live, `actions/` modülleri; bu
klasör onun `.venv`'ini kullanıyor). `..\OpenJarvis-gelistirilmis` (Stanford OpenJarvis tabanlı web arayüzlü
sürüm; kurulu kopya `%LOCALAPPDATA%\OpenJarvis`; yavaş yerel model yüzünden bırakıldı). Masaüstündeki `JARVIS.lnk`
ise MSI ile kurulu kapalı kaynak JARVIS V4. Kullanıcı eski sürümleri silmek isterse önce liste göster, onay al.

**Kanalı anlatarak kurma (2026-11-25):** API ile kanal OLUŞTURULAMAZ (Google kapalı). `yt_kanal_kur(brief/change/choice)` anlatımdan 3 ad, açıklama, slogan, renk, banner, profil hazırlar (`yt_kurulum.design`); `yt_kanal_olustur(step)` resmi `channel_switcher` ekranını açar, ad/kullanıcı adı/açıklamayı panoya koyar; "Oluştur"a kullanıcı basar. Sonra bağlantı + `yt_kanal_uygula` (onaylı). JARVIS Google hesabında tıklamaz.

**Tam kanal yönetimi (2026-11-25, kullanıcı isteği "istediğim her şeyi yapabilsin"):** `yt_yonet.py`: `yt_video_yonet` (edit/visibility/schedule/cover), `yt_video_sil` (kalıcı; "evet" yetmez, "sil" de duyulmalı: `onay.PHRASE`), `yt_liste`, `yt_yorum_yonet`. Hepsi `onay.STRICT`, yalnız bağlı kanalın videosu, onaydan sonra yeniden okur ve sonucu doğrular. Bağlanırken İndirilenler'deki `client_secret*.json` kendiliğinden bulunur. Kanal görselleri her taslakta yeni ad alır (görüntüleyicide açık dosya Errno 22 veriyordu). GERÇEK kanalla denenmedi. Bu bölüm, yukarıdaki "Bilerek YOK: silme/yayın/ayar" notunun yerini alır.

**Kulak bekçisi (2026-11-25, `kulak.py`):** bazen Live oturumu bağlanır, selam verir ama mikrofonu hiç duymaz (hata gelmez; 1/34 denemede yakalandı, asıl neden bilinmiyor). Yüksek sesle konuşulup oturum açıldığından beri hiç yazı gelmediyse `renew_request` ile yenilenir (en çok 3, 45 sn arayla; bir kez duyulmuş oturumda çalışmaz). `Core.emit` kayda içeriksiz `durum:` / `konusma:` izi yazar. Gerçek YouTube kanalı bağlandı (tam izin); yalnız okuma gerçek kanalda denendi. Testler `tests/test_kulak.py`.

**Çok kanallı YouTube projeleri (2026-11-25):** `proje.py` (proje klasörü `Videolar\JARVIS Kanallar\<UC kimliği>\`: gorseller, kaynaklar, arastirma, senaryolar, uretim, gecmis + proje.json, isler.json), `yt_envanter.py` (`yt_gorsel`, `yt_envanter`), `yt_ekran.py` (`yt_studio`), `kanal_uret` (studio/voice), `studio/ui_proje.py` (başlıkta aktif kanal).
- Kimlik bilgisi yalnız DPAPI'de: `youtube_kanal.dpapi` → `accounts{UC..}` + `active` (eski tek hesap otomatik taşınır, `.tekkanal.yedek`). `yk.on_channel(cid)` işlemi kanala sabitler; jeton başka kanalda kullanılmaz; `channel()` beklenmeyen kimliği reddeder.
- Studio işi BAŞLADIĞI andaki projeye bağlıdır (`proje.bound`, `_PerProject` alanları): iş parçacığında `STUDIO.byt/bes_result/...` o projenin durumudur. `out_root()` bağlı işte projenin `uretim`i. Reels Masaüstünde kalır, projeye BAĞLANIR (link).
- Taslak durumu yalnız kayıtlı video kimliğiyle: kanalda JARVIS'in yüklemediği video varsa kayıtsız taslak "doğrulanamadı". Eski paketler taşınmaz; kanıt (damga/defter) ya da kullanıcının sözü olmadan bağlanmaz.
- Onay (`onay`) alındığı kanala bağlı; kanal değişirse iptal. Üçüncü taraf engelli kaynak (`upload_block`) kanal üretiminde kullanılmaz.
- **Görsel okuma (`ekran.look`)**: önce AYRI, kısa, dış araçsız Live oturumu (`client_content` içinde görsel + cevap `sonuc` aracı argümanı, ≈2-3 sn, generate_content kotasından bağımsız), sonra lite/flash. Sesli cevap isterse 15+ sn sürer. "Live'a kare gönderme" uyarısı KULLANICININ oturumu içindir.
- **Kulak bekçisi düzeltmesi:** Google yavaşken yazı 18-26 sn gecikebiliyor; 6 sn'de yenilemek cevabı öldürüyordu → WAIT 25 sn, 8 sn'de yalnız "yavaş" bilgisi.
- Gerçek kanalda denenen: profil/banner, envanter, Studio açma/okuma (`tests/canli_kanal_senaryo.py`, elle). Denenmeyen: gerçek yükleme, ikinci gerçek kanal, Studio'da gerçek tıklama. Testler `tests/test_proje.py`; tüm testlerde `JARVIS_YT_FILE` + `JARVIS_PROJE_DIR` yalıtımı zorunlu.

**Günün videosu (2026-11-25): "Bu kanala bugün yeni bir video üret" → `kanal_uret` (count verilmezse/1) → `STUDIO.daily_async` → `studio/gunluk.py`.** TEK dikey Shorts, zirve toplam sürenin TAM ortasında. count≥2 ya da restorasyon konusu eski grup akışına gider.
- `konu_uyum.py`: konu öznesi cümleden çıkar ("GTA 6 en popüler anlar" → GTA 6), sürüm ayırt edicidir (GTA 5 uymaz, GTA VI uyar); `bes.relevant` da bunu kullanır. Konu kayıtlı değilse kanal açıklamasından (`infer_topic`) alınıp projeye yazılır.
- `an_ara.py`: 10-12 sorgu (yayın kaydı, kesit, tepki + CC BY filtresi; azsa genişler) → yt-dlp metadata + yorumlar (yalnız zaman damgası + beğeni okunur) + varsa tekrar izleme grafiği (yeni videolarda çoğunlukla yok) → aday pencereler. Toplam izlenme an puanına GİRMEZ.
- `izle.py`: pencereler Gemini'ye GÖRÜNTÜ+SES izletilir: herkese açık YouTube linki `file_data` + `video_metadata` başlangıç/bitiş ile İNDİRMEDEN (90 sn ≈4-8 bin jeton, flash-lite 3-6 sn; zamanlar kesit başından saniye, yerel ASR ile doğrulandı); yerel kesit inline. Hızlı model uzun kesitte olay karıştırabiliyor → söylemeden önce `confirm` ±9 sn'yi yeniden izler.
- Görüntü: kendi kaydın ya da CC BY + başlıkta/görüntüde başkasının yayını, fragman/TV, belirgin müzik YOK (`reuse_doubt`, `goruntu` enum; bool "kendi_yayini" yanlış alarm veriyordu). CC BY lisansı indirme anında yeniden okunur; yalnız anın çevresi (≤150 sn) ffmpeg ile alınır (`fetch`; yt-dlp `download_ranges` ffprobe istediği için kullanılamadı). KULLANICI KARARI (spec): bu komutta CC BY kesiti ayrıca onay sorulmadan alınır; diğer akışlarda indirme hâlâ onaylı. Hiçbir aday uymazsa MP4 üretilmez, en iyi referans ve eksik söylenir.
- `plan`: öncesi/sonrası aynı canlı uzunluk (kare hassasiyeti), ölü aralıklar iki yandan atılır, kelime ortasından kesilmez, kaynak sahne değiştirince uzatılmaz. Yazılar sürprizi (`gizli`) söyleyemez. `verify`: zirvenin son MP4'teki yeri ses çapraz korelasyonu + kare eşleşmesiyle ölçülür; tutmazsa dosya silinir. `second_look`: Gemini son videoyu bağımsız izler; yazı yanlış/ele veriyorsa nötr yazıyla yeniden render.
- Model bilgisi eski: GTA 6 görüntüsüne "GTA V" diyebiliyor → aynı serinin başka sürümünü söylemesi konu dışı sayılmaz (`off_topic`).
- Yeni kadrajlar `edit`: `kare` (1:1 oyun) ve `cam` (üstte yayıncı kamerası, altta oyun). Kayıt: `uretim/<tarih> - GTA 6 - Günün videosu` (tek MP4, gunluk.json, kaynaklar.txt), kullanılan anlar `gecmis/gunluk.json` (tekrar seçilmez). Studio önizleme yanında kaynak linki, zaman, zirve saniyesi. `say_text` mm:ss geçen bildirimde ad ve zamanı aynen söyletir.
- Gerçek kanalda denendi (`tests/canli_gunluk_video.py`, elle; tam JARVIS penceresi, sentetik ses): 6 çalıştırma, hepsi tek MP4, zirve sapması ≤0,01 sn; süre ≈6-12 dk (Gemini 503'lerine bağlı). Testler `tests/test_gunluk.py`.

**Onaylı yayın (2026-11-26, `yt_yayin.py`, `studio/ui_yayin.py`):** günün videosu bitince `prepare` paketi hazırlar (kanal dilinde açıklama, hashtag, CC BY kredisi, zirveden önceki 3 kapak adayı, kategori, beyanlar) → `gecmis/yayin.json`. Hiçbir şey yüklenmez. Akış: "videoyu aç" → izlenince (Studio oynatıcısı bir tur / süre+3 sn) onay ekranı + sesli soru → "beğendim" ekranda KALIR → "Onaylıyorum, yayınla" / "Özel yükle".
- Onay = DUYULAN söz (`yt_yayin.decision`; `onay.confirm` özel dalı): hangi işlemin onaylandığını model değil söz belirler; "evet/tamam/beğendim" yetmez, yanındaki olumsuz söz düşürür. Ekran düğmesi iki AYRI adım (seçim → başka yerde son onay, ≥1,5 sn, `takefocus=0`): tek düğme varken sahte denemede pencere ekrana açılınca fiziksel tıklamayla yayın başlamıştı.
- Onay `fp`'ye bağlı (dosya sha256 + kanal kimliği + başlık/açıklama/etiket/görünürlük/kategori/dil/beyan/kapak). Dosya, metin, video ya da kanal değişirse düşer, güncel ekran yeniden gösterilir; kanal değişince yükleme yok, yeni hedef söylenir.
- Yükleme hep ÖNCE özel (mevcut defter + kaldığı yerden sürdürme), hedef kanalda olduğu geri okunur, sonra istenen görünürlük uygulanıp yeniden okunur. İşleniyor / reddedildi / görünürlük uygulanamadı ayrı söylenir. Kimlik+bağlantı `gecmis/yuklemeler.json`. Kapak `thumbnails.set` ancak işleme bitince (resmi belge 2026-11-03: Shorts kapağı destekleniyor). Ücretli tanıtım beyanı 2026-11-16'dan beri açıkça gönderilmeli; doğrulanmamış projeler artık özele kilitlenmiyor (2026-11-02). Yaş sınırı API ile ayarlanamaz.
- Beyan belirsizse (oyun dışı konu) kısa soru sorulur, cevap projede hatırlanır. Bağlantı anında bekleyen video sistem talimatına yazılır (`prompt_line`).
- `studio/ui._poll` artık tek hatada durmaz (durunca onay ekranı hiç açılmazdı).
- Sesli senaryo gerçek JARVIS+Gemini ile, YouTube TAMAMEN SAHTE denendi (`tests/canli_yayin_senaryo.py`, elle; onay penceresi ekran dışında). **GERÇEK yükleme/yayın denenmedi** (kullanıcının açık onayı gerekir). Testler `tests/test_yt_yayin.py` (Tk kalıntıları ana iplikte toplanmalı).

**Yayın akışı v2 (gece 2026-11-26, KULLANICI KARARI; ayrıntı `JARVIS_GECE_RAPORU.md`):** üretim bitince önizleme + TEK soru "X kanalında herkese açık paylaşayım mı?" (`yt_yayin.offer/show`). "paylaş / evet / yayınla / onaylıyorum" yeter, ikinci onay ekranı YOK (Studio'da tek "PAYLAŞ" düğmesi, açılıştan sonraki 2 sn tıklama sayılmaz). "Beğendim/önizlet/taslak" yüklemez. Söz kendi içinde değerlendirilir (`onay.mark` JARVIS her konuştuğunda yeni söz başlatır).
- "Al bu videoyu direkt kanalda paylaş" = yetki (`yt_yayin.direct`, söz dökümden doğrulanır; `onay.recent`); hazır dosya (`prepare_file`, analiz önbellekli), söylenen görünürlük/plan uygulanır.
- Otomatik yayın kanal başına `proje.json → auto_publish` (varsayılan KAPALI, yalnız "otomatik yayını aç" sözüyle). Açıkken yayın amaçlı üretim QC'den `AUTO_DELAY` sonra yüklenir; kapatınca bekleyen durur. `kanal_uret(amac=taslak)` ve "taslak/önizlet" sözü yüklemez.
- Yetki = `fp` (dosya sha256 + kanal + metin/etiket/görünürlük/plan/beyan/kapak). Eksik alan doldurma (`fill_missing`) kanal yetkisiyle, yalnız BOŞ alanlar.
- Başlık 4-5 adaydan puanla (`pick_title`), kapak açılış yazıları bittikten sonraki zirve öncesi karelerden, altyazı bantları bulanık + kısa büyük yazı (`kapak.design`). Tek bildirim: işleme ≤90 sn biterse kanal+bağlantı+kapak durumu birlikte (`_settle`).
- Görev: aşama süreleri `isler.json → sureler` (`pipeline.phase`), "nerede kaldın" canlı aşamayı söyler, aynı günün araştırması ≤6 sa yeniden kullanılır (`gunluk.checkpoint`).
- Gece bakımı: `konum.py` önbellek (dakikalık ipapi/PowerShell çağrısı 429 veriyordu), `google.genai` ön yükleme (açılış ≈0,3 sn), `SES_TESTI.bat`/`ses_testi.py` cihaz yankı/araya girme ölçümü (güvenliyse `local_barge` açar). Testler `tests/test_yt_yayin.py`, `tests/test_gece.py`; ölçüm `tests/canli_acilis_olcum.py`.
