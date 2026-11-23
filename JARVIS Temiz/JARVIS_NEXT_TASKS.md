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
- Pipecat/OpenVoiceOS tarzı yerel VAD/turn-detection: Gemini Live'a dokunma kuralı nedeniyle yalnızca ölçüm amaçlı incelenir
- Playwright ile tarayıcı otomasyonu: PC kontrolü zaten Chrome kısayolları kullanıyor; yeni ağır bağımlılık → şimdilik yok
- LangGraph/Agent Zero: otonom görev motoru için mimari ilham (kendi küçük planlayıcımız; bağımlılık eklenmez)

## Studio Restorasyon / ASMR (2026-11-23) — açık işler
- [~] **Gerçek restorasyon videosuyla doğrulama**: 1 klip (CC BY pliers) denendi, hikâye doğru çıktı; açılışta başlık kartı / kırpılan yanık altyazı sorunları açık, daha fazla klip gerekir (kullanım hakkı olan 1-2 klip): sahne ayrımı, kadraj kutusu, açılış/sonuç seçimi ve ASMR ses işleme ancak gerçek görüntüde kanıtlanır; eşikler (`sahne.derive`: `act_thr`, `jitter_thr`, `blur_rel<0.45`) buna göre ayarlanır
- [ ] Doğal İngilizce yerel TTS: Kokoro-82M ağırlıkları HF önbelleğinde (Apache-2.0) ama `torch`/`kokoro` kurulu değil; kurulum onayı gerekir. O zamana kadar anlatım için kendi kaydını kullan (Windows SAPI/Zira robotik)
- [!] Gemini görüntü denetimi (`gozlem.py`) varsayılan kapalı: ücretsiz olup olmadığı API'den doğrulanamıyor; açmak kullanıcı kararı
- [ ] Önizlemede kesit oynatma (sessiz kaynak aralığı + kadraj çerçevesi var; Shorts çıktısını kesit kesit oynatma yok)
- [ ] Önceki test kırığı: `test_panel.Esdeger.test_arka_planda_cok_gorev` (zamanlama; HEAD'de de kırmızı) — görev süresi/panel açılış süresi dengesi

## Studio: Konu → 5 Shorts (2026-11-24) — açık işler
- [ ] Kullanıcı videolarıyla (far parlatma, jant temizliği, paslı parça) gerçek doğrulama: kaynak yoksa uygulama eksik çekimi tarif ediyor
- [ ] Kaynağın yanık altyazısı/başlık kartı tespiti (kırpılan yarım yazılar tüm Shortlarda görüldü): sabit alt bant yazısı algılanıp kadrajdan çıkarılmalı
- [ ] Canlı Gemini ile sesli akış denemesi ("Shorts hazırlayalım" → konu seç → "beşinci" demek) — gerçek mikrofonlu oturum gerekir
- [ ] Referans videoların görüntü/ses analizi: yalnız hakkı doğrulanmış kaynaklarda yapılıyor; lisanssız videoyu indirip analiz etmek bilinçli olarak YAPILMIYOR (kullanıcı kararı gerekir)

