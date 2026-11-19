# JARVIS — Sıradaki İşler (öncelik sırasıyla)

Durum: `[ ]` bekliyor · `[~]` sürüyor · `[x]` bitti · `[!]` engelli/onay bekliyor. Bitenler `JARVIS_PROGRESS.md`'ye taşınır.

## Bu oturum (otonom geliştirme)
- [ ] T1 Test: tüm modüllerin derleme/import testi + modül başına "ölü/işlevsiz buton" denetimi (her buton gerçek komuta bağlı, pasifse "Henüz kullanılamıyor")
- [ ] T2 Arayüz ses efektleri (`sesler.py`): panel aç/kapa, buton, başlatma/kapanış, tarama, başarı, hata; ses seviyesi + aç/kapa ayarı; Gemini konuşurken çalmaz
- [ ] T3 Otomatik kaynak testi: kısa soak (bellek/iş parçacığı/tuval öğesi sınırsız büyümüyor mu) `tests/`e al
- [ ] T4 Shorts çıktı doğrulama testi (video dosyası var mı, 9:16, süre sınırı, ses var mı — ffprobe/ffmpeg ile) — ağır kısım yoksa sentetik klip
- [ ] T5 Kalite denetimi #1 (T1-T3 sonrası): ölü kod/kopya, gereksiz Gemini çağrıları, bloke işlem, güvenlik taraması
- [ ] T6 Studio (`studio/ui.py`) ve Hafıza (`bellek_ui.py`) ayrı pencerelerine holografik tema (renk + kenar + açılış), işlevler aynen
- [ ] T7 Planlı otomasyonlar: hatırlatıcıların üstüne "her gün/hafta şu saatte şunu yap" (yalnız güvenli, onaylı eylemler); panelde Hatırlatıcılar altında
- [ ] T8 Otonom görev motoru tasarımı ve güvenli ilk sürüm (hedef → Gemini planı → izinli araç adımları → her adımda doğrulama + iptal + onay kapısı); panelde "Otonom Görevler" açılır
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
