# JARVIS — Sıradaki İşler (öncelik sırasıyla)

Durum: `[ ]` bekliyor · `[~]` sürüyor · `[x]` bitti · `[!]` engelli/onay bekliyor. Bitenler `JARVIS_PROGRESS.md`'ye taşınır.

## Bu oturum (otonom geliştirme)
- [x] T1 Test: derleme/import/araç-işleyici/buton bağlantıları (`tests/test_butunluk.py`) + 43 kullanılmayan import temizlendi
- [x] T2 Arayüz ses efektleri (`sesler.py`, `tests/test_sesler.py`)
- [x] T3 Otomatik kaynak testi (`tests/test_kaynak.py`)
- [x] T4 Shorts çıktı doğrulama (`studio/dogrula.py`, `tests/test_studio_dogrula.py`)
- [x] T5 Kalite denetimi #1: güvenlik taraması temiz (shell=True/eval/pickle yok), gereksiz model yoklaması azaltıldı (15 dk'da 4 çağrı → yalnız sorunlu modeller), ölü importlar temizlendi
- [x] T8 (v1) Otonom görev motoru (`ajan.py`, panelde Otonom Görevler): hedef → Gemini planı → beyaz listeli güvenli araç adımları → rapor; iptal/duraklat; gerçek Gemini ile uçtan uca doğrulandı
- [x] T6 Studio ve Hafıza ayrı pencerelerine holografik çerçeve (`hud.decorate_window`: köşe parantezleri, ince ışık çizgisi, belirme animasyonu); işlevler aynen
- [x] T7 Planlı otomasyonlar (`zamanli.py`): her gün / hafta içi / hafta sonu SS:DD'de güvenli otonom görev; günde 1 kez, en fazla 6, kaçan zaman 3 saate kadar telafi; panelde Otonom Görevler altında
- [ ] T8b Otonom görev motoru v2: sesli komutla başlatma (`agent_run` aracı; araç tanımı boyutu artar → kısa tut), adım sonucuna göre yeniden planlama, beyaz listeye güvenli yeni araçlar (kripto okuma, ekran analizi)
- [!] T9 Çok adımlı PC otomasyonu + adım sonrası doğrulama: gerçek masaüstü olmadan güvenle test edilemez (pencere/ses/fare); kullanıcı bilgisayar başındayken yapılmalı
- [x] T10 Kalite denetimi #2: test verisi sızıntısı bulundu ve kapatıldı (konuşma kuyruğu gerçek AppData'ya yazılıyordu → yedekten geri yüklendi; `VeriYalitimi` testi eklendi), Canvas.lift hatası yakalandı

## Onay / gerçek donanım bekleyenler
- [!] Gerçek mikrofon çıkarma, `pythonw` sonlandırma → otomatik yeniden başlatma, çift tıkla tek kopya (kullanıcı denemeli: `tests/EVDE_YAPILACAK_TESTLER.md` §3f)
- [!] Holografik arayüz ve ses efektlerinin gerçek ekranda/hoparlörde akıcılık ve ses dengesi kontrolü (§3g)
- [!] Anlamsal hafıza araması (embedding): ücretsiz katmanda ek API çağrısı/maliyet → kullanıcı kararı
- [!] Shorts'ların YouTube'a yüklenmesi: yapılmaz (kullanıcı onayı + hesap girişi gerekir)
- [!] Eski proje klasörleri ve `X jarvis.*` artıkları temizliği: silme onayı gerekir

## Araştırma notları (2026-11-19) ve kararlar
- **Gemini Live oturum yönetimi** ([docs](https://ai.google.dev/gemini-api/docs/live-api/session-management)): bağlantı ömrü ≈10 dk, `GoAway` uyarısı, oturum sürdürme tokenı, bağlam sıkıştırma (sliding window) önerilir.
  JARVIS bunların hepsini zaten yapıyor (`session_resumption`, `context_window_compression` 16k→8k, `go_away` günlüğü + yeniden bağlanma). **Karar: değişiklik yok.**
- **Pipecat** ([konuşma girişi](https://docs.pipecat.ai/pipecat/learn/speech-input)): Silero VAD + yerel "Smart Turn" modeli (konuşmanın bitip bitmediğini sesten tahmin eder) ile sessizlik süresi 0,2 sn'ye inebiliyor; hedef ses-ses gecikmesi ≈800 ms.
  JARVIS'te ölçülen gecikme ≈2,7 sn (sunucu VAD 800 ms + model). Yerel smart-turn + elle `activity_start/end` ≈0,6 sn kazandırır ama yankı/söz kesme mantığını karıştırır ve **ses altyapısına dokunma kuralına aykırı** → ertelendi (ayrı onaylı deney olarak yapılabilir).
- **Mem0 vs SQLite FTS5** ([karşılaştırma](https://zby.github.io/commonplace/sources/mem0-memory-layer)): Mem0 vektör+LLM birleştirme (ek bağımlılık, yazma başına LLM çağrısı); FTS5 tabanlı tasarım hafif ve deterministik. JARVIS zaten FTS5 + LLM çıkarımı + yakın kopya birleştirme kullanıyor.
  **Karar: Mem0/ChromaDB eklenmeyecek.** İleride gerekirse FTS5 ön süzgeç + isteğe bağlı gömme (embedding) hibriti (kullanıcı onayı: ek API maliyeti).
- Leon AI / OpenVoiceOS / Agent Zero / LangGraph: bu oturumda ayrıntılı incelenmedi (yalnız tasarım ilhamı; otonom görev motoru kendi küçük planlayıcısıyla yapıldı, bağımlılık eklenmedi).

## Fikirler (araştırma sonrası değerlendirilecek)
- [x] OpenJarvis uyumluluk katmanı: mevcut araştırma, hafıza, zamanlama, ajan, kod asistani, ozet ve denetim modüllerini tek yetenek haritasında birleştir; ses/Gemini Live korunur (`openjarvis_entegrasyon.py`, panelde OpenJarvis)
- Pipecat/OpenVoiceOS tarzı yerel VAD/turn-detection: Gemini Live'a dokunma kuralı nedeniyle yalnızca ölçüm amaçlı incelenir
- Playwright ile tarayıcı otomasyonu: PC kontrolü zaten Chrome kısayolları kullanıyor; yeni ağır bağımlılık → şimdilik yok
- LangGraph/Agent Zero: otonom görev motoru için mimari ilham (kendi küçük planlayıcımız; bağımlılık eklenmez)

## Studio Restorasyon / ASMR (2026-11-23) — açık işler
- [~] **Gerçek restorasyon videosuyla doğrulama**: 5 gerçek CC BY klip denendi (pliers, DRX pas giderici, bozuk para temizliği, Prentiss mengene, araç vlog'u). Bulunan sorunlar düzeltildi: bitiş reklam kartı SONUÇ seçiliyordu, konuşan sunucu açılış/sonuç oluyordu → `studio/dislama.py`. Hâlâ açık: logo/afiş açılışı (ör. Chris Anderson afişi) ve kaynağın yanık yazıları; 1-2 klip daha gerekir (kullanım hakkı olan 1-2 klip): sahne ayrımı, kadraj kutusu, açılış/sonuç seçimi ve ASMR ses işleme ancak gerçek görüntüde kanıtlanır; eşikler (`sahne.derive`: `act_thr`, `jitter_thr`, `blur_rel<0.45`) buna göre ayarlanır
- [x] Doğal İngilizce yerel TTS: Kokoro-82M ONNX motoru (`anlatim.tts_kokoro`, motor adı `kokoro`; `pip install kokoro-onnx` + %APPDATA%\JARVIS Temiz\models\kokoro\ içinde kokoro-v1.0.onnx ve voices-v1.0.bin, torch gerekmez). whisper ile anlaşılırlığı ölçüldü. Kulakla doğallık yargısı kullanıcıya ait
- [x] Gemini görüntü denetimi gerçek anahtarla denendi (2026-11-24): pliers kaynağında 9 kesit tek istekle okundu (gemini-3.5-flash-lite), aşamalar (hasar→süreç→sonuç) doğru; varsayılan yine KAPALI (faturalı projede ücretli olabilir, açmak kullanıcı kararı)
- [x] Kesit kartında "Çıktıyı göster": hazır Shorts videosunda yalnız o kesitin aralığı önizlenir (`montaj.clip_span`)
- [x] `test_panel.Esdeger.test_arka_planda_cok_gorev` düzeltildi: sahte görev 1 sn'de kendiliğinden bitiyordu; artık kapı açılana kadar sürer. Tam paket 840 test, hepsi yeşil

## Studio: Konu → 5 Shorts (2026-11-24) — açık işler
- [ ] Kullanıcı videolarıyla (far parlatma, jant temizliği, paslı parça) gerçek doğrulama: kaynak yoksa uygulama eksik çekimi tarif ediyor
- [~] Yanık altyazı: restorasyon modunda `restorasyon._burned` (bes.burned_text) kaynakta alt bant yazısını ölçüp plana UYARI NOTU düşer (kadraj/görüntü değişmez: kullanıcı "hiçbir şeye dokunma" dedi). Gerçek videolarda doğru: oKuB3zm-Hwk ve y9_RCWY01pw yazılı, _AY5krZErfg ve g6cDeB24gmY temiz. Henüz yok: yazıyı otomatik kadraj dışına çıkarmak, açılıştaki başlık kartını atlamak
- [ ] Canlı Gemini ile sesli akış denemesi ("Shorts hazırlayalım" → konu seç → "beşinci" demek) — gerçek mikrofonlu oturum gerekir
- [ ] Referans videoların görüntü/ses analizi: yalnız hakkı doğrulanmış kaynaklarda yapılıyor; lisanssız videoyu indirip analiz etmek bilinçli olarak YAPILMIYOR (kullanıcı kararı gerekir)

## Neural System V9 (2026-11-26) — açık işler
- [!] Canlı sesli deneme: "sinir sistemini aç", "stüdyo ekibini göster", "ajanlarla yapay zeka hakkında araştır", "bugünkü API kullanımını söyle", "bütün görevleri durdur", "kaldığın yerden devam et" (gerçek mikrofon; `tests/EVDE_YAPILACAK_TESTLER.md` §6)
- [ ] Ajanlarla gerçek Shorts üretimi baştan sona (Edge TTS + Reels kodlayıcı; ≈3-5 dk) ve onay sonrası `yt_yayin` devri — YouTube yükleme yine ayrı "paylaş" onayı ister
- [ ] MCP istemcisi (harici MCP sunucularındaki araçları ajanlara bağlama): şu an yok; eklenirse yeni bağımlılık (mcp SDK) → kullanıcı onayı
- [ ] OTLP dışa aktarım (olaylar zaten trace/span kimlikli): istenirse opentelemetry-exporter → onay
- [ ] Ajan sistemi + Studio/kanal üretimi: `kanal_uret` gibi uzun akışları ajan adımlarına bağlamak (şimdilik Reels hattı bağlı)
- [ ] Kendini onarma düzeltmesinin yalnız fonksiyon değiştirmesi: çok dosyalı hatalar kapsam dışı (elle)

## AI Film Stüdyosu (2026-11-26) — açık işler
- [x] Story Intelligence Engine, Series Bible, prompt kütüphanesi, yerel animasyon, Kokoro çok ses, dikkat analizi, yapım kuyruğu, Neural ajan eşlemesi, Dizi Stüdyosu penceresi, sesli araçlar. Pilot gerçek üretimde kalite kapısını geçti ("The Smiling Woods", B01)
- [!] Görüntü kalitesini artırmak için SDXL (+IP-Adapter) / ComfyUI / Wan 2.2 indirmesi (≈10+ GB, disk ~19 GB boş). Kullanıcı onayı bekliyor
- [ ] Pilotu kullanıcı izlesin; beğenirse B02-B09 (`dizi_bolum`). Sezon üretimi pilot onayından sonra
- [ ] Gerçek YouTube'da yayın + `dizi_ogren` (yayın onayı + veri oluşması gerekir)
- [ ] Fonem tabanlı dudak senkronu (yerel ASR hizalaması), karakter yürüme/el hareketi zenginliği, iç mekân dekorunu çeşitlendirmek
- [ ] Uzun (16:9) bölüm denemesi; şu an yalnız Shorts denendi

## MASTER V9 (2026-11-27) — açık işler
- [x] Boşluk analizi + 22 ajan hizalama + V9 modları/bileşenleri + API ağı + kalite kapısı/stüdyo hafızası + Self-Evolution tam döngü (ayrıntı `JARVIS_DEVELOPMENT_PLAN.md`)
- [!] `pip` yükseltmesi (OSV: 10 bilinen açık) — bağımlılık değişikliği, kullanıcı onayı bekliyor
- [ ] Reels ses seviyesi (≈ −22 LUFS → −14…−16): Reels kodlayıcısına loudnorm (video motoru; ayrı iş, Reels testleriyle)
- [ ] Gerçek mikrofonla V9 sesli komutlar: "kendini analiz et", "sistemindeki hataları tespit et ve çözüm geliştir", "yeni ücretsiz API'ler araştır", "geliştirme sonuçlarını raporla", "son düzeltmeyi geri al" (EVDE §6)
- [ ] Gemini Live'ın kendiliğinden `make_reels` çağırması (1 kez görüldü): birkaç canlı denemeyle tekrar ölç; sürerse REELS_RULE'a "yalnız kullanıcı açıkça video isterse" şartı (ses talimatı → kullanıcı kararı)
- [ ] Araştırmada konu uygunluğu denetimi (konu dışı kaynakları ayıklama) ve Wikipedia için anahtar kelime çıkarımı
- [ ] Self-Evolution: çok dosyalı değişiklik/özellik ekleme için kod üretimi (şimdilik yalnız görev planı)

## CORE REBUILD sonrası (2026-11-27)
- [ ] Gerçek mikrofonla: selam → araç yok, "raporu aç ve özetle", masaüstü dosya oluştur/oku, rakip kanal, 10 dk konuşup ilk söylenen bilgiyi sorma (EVDE §7)
- [ ] VAD cümle bölme (#35): gerçek mikrofonla ölç; gerekirse ses altyapısı kararıyla `silence_duration_ms`
- [ ] "Sen karar ver" sonrası kendiliğinden üretim (#36): kullanıcı kararı
- [ ] Araç tanımlarını kısaltma (≈12 bin token): ölçümlü, araç seçimi canlı testle doğrulanarak
- [ ] Otonom araştırma: Neural motorla çalıştır, sonucu `isdefteri.finish` ile doğrula (ikinci motor kurma)
