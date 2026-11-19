# JARVIS — Sıradaki İşler (öncelik sırasıyla)

Durum: `[ ]` bekliyor · `[~]` sürüyor · `[x]` bitti · `[!]` engelli/onay bekliyor. Bitenler `JARVIS_PROGRESS.md`'ye taşınır.

## Bu oturum (otonom geliştirme)
- [x] T1 Test: derleme/import/araç-işleyici/buton bağlantıları (`tests/test_butunluk.py`) + 43 kullanılmayan import temizlendi
- [x] T2 Arayüz ses efektleri (`sesler.py`, `tests/test_sesler.py`)
- [x] T3 Otomatik kaynak testi (`tests/test_kaynak.py`)
- [x] T4 Shorts çıktı doğrulama (`studio/dogrula.py`, `tests/test_studio_dogrula.py`)
- [x] T5 Kalite denetimi #1: güvenlik taraması temiz (shell=True/eval/pickle yok), gereksiz model yoklaması azaltıldı (15 dk'da 4 çağrı → yalnız sorunlu modeller), ölü importlar temizlendi
- [x] T8 (v1) Otonom görev motoru (`ajan.py`, panelde Otonom Görevler): hedef → Gemini planı → beyaz listeli güvenli araç adımları → rapor; iptal/duraklat; gerçek Gemini ile uçtan uca doğrulandı
- [ ] T6 Studio (`studio/ui.py`) ve Hafıza (`bellek_ui.py`) ayrı pencerelerine holografik tema (renk + kenar + açılış), işlevler aynen
- [ ] T7 Planlı otomasyonlar: hatırlatıcıların üstüne "her gün/hafta şu saatte şunu yap" (yalnız güvenli, onaylı eylemler); panelde Hatırlatıcılar altında
- [ ] T8b Otonom görev motoru v2: sesli komutla başlatma (`agent_run` aracı; araç tanımı boyutu artar → kısa tut), adım sonucuna göre yeniden planlama, beyaz listeye güvenli yeni araçlar (kripto okuma, ekran analizi)
- [ ] T9 Çok adımlı PC otomasyonu: adım sonrası doğrulama (pencere açıldı mı, ses değişti mi)
- [ ] T10 Kalite denetimi #2

## Onay / gerçek donanım bekleyenler
- [!] Gerçek mikrofon çıkarma, `pythonw` sonlandırma → otomatik yeniden başlatma, çift tıkla tek kopya (kullanıcı denemeli: `tests/EVDE_YAPILACAK_TESTLER.md` §3f)
- [!] Holografik arayüz ve ses efektlerinin gerçek ekranda/hoparlörde akıcılık ve ses dengesi kontrolü (§3g)
- [!] Anlamsal hafıza araması (embedding): ücretsiz katmanda ek API çağrısı/maliyet → kullanıcı kararı
- [!] Shorts'ların YouTube'a yüklenmesi: yapılmaz (kullanıcı onayı + hesap girişi gerekir)
- [!] Eski proje klasörleri ve `X jarvis.*` artıkları temizliği: silme onayı gerekir

## Fikirler (araştırma sonrası değerlendirilecek)
- Pipecat/OpenVoiceOS tarzı yerel VAD/turn-detection: Gemini Live'a dokunma kuralı nedeniyle yalnızca ölçüm amaçlı incelenir
- Playwright ile tarayıcı otomasyonu: PC kontrolü zaten Chrome kısayolları kullanıyor; yeni ağır bağımlılık → şimdilik yok
- LangGraph/Agent Zero: otonom görev motoru için mimari ilham (kendi küçük planlayıcımız; bağımlılık eklenmez)
