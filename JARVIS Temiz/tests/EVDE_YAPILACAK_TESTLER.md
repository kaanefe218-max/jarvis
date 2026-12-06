# Evde yapılacak testler (gerçek mikrofon / ekran / masaüstü gerektirenler)

Bu maddeleri uzaktan yapamadım, çünkü gerçek mikrofon, ekran ve masaüstü etkileşimi gerekiyor.
Otomatik testler (`TEST_CALISTIR.bat`) gerçek bilgisayarı etkilemez; aşağıdakiler etkiler. Sırayla dene,
bozuk olanı bana yaz. **Önce JARVIS'i konsollu aç** (masaüstündeki `JARVIS Konsol.bat`): hata varsa son satırlarda görünür.

## 0. Önce otomatik testler
1. `TEST_CALISTIR.bat` → sonunda `OK` yazmalı (≈ 1 dk). Sonuç dosyası: `%APPDATA%\JARVIS Temiz\test_sonucu.txt`.

## 1. Konuşma bozulmadı mı? (en önemlisi)
- [ ] JARVIS'i aç, "Merhaba" de → yanıt hızlı ve akıcı mı? (Önceki sürümle aynı hissi vermeli.)
- [ ] 5-6 cümlelik sohbet: yarıda susma, tekrar, "beni duymuyor" var mı?
- [ ] JARVIS konuşurken kendi sesine cevap veriyor mu? (Eskisiyle aynı olmalı; kulaklıksız.)
- [ ] Bir araç çağırttıktan sonra ("hava nasıl") konuşma akışı normal devam ediyor mu?

## 1b. Gemini Live sohbet davranışı (2026-11-24; mikrofon + hoparlör gerektirir — uzaktan DOĞRULANAMADI)
Ayar: `ayarlar.json` → `aec: true`, `local_barge: true`, `barge_rule: "detector"` (önceki hâl: `ayarlar.onceki-sohbet.json`; eski davranışa dönmek için `local_barge: false`).
Önce konsollu aç (`JARVIS_KONSOL.bat`); logda "yanki engelleme acik" ve her dakika "mikrofon ... soz kesme N" satırı görünmeli.
- [ ] **Hoparlörden (kulaklıksız)** JARVIS'e uzun bir şey anlattır ("bana uzun bir hikâye anlat") ve bir şey söylemeden dinle: kendi sesine cevap verip kendini KESMEMELİ (logda "soz kesme" 0 kalmalı; kalmıyorsa ses seviyesi/yankı fazla: kulaklık tak ya da `ayarlar.json`'da `local_barge:false`).
- [ ] Aynı anlatım sırasında araya gir ("dur, bir saniye, fıkra anlat"): ses ≈0,5 sn içinde kesilmeli, eski cevabın kalanı geri gelmemeli, yeni isteğe cevap vermeli. Logda "kullanici sozu kesti" ve "sunucu soz kesmeyi onayladi".
- [ ] "Şey... bi dakika" de ve 3-4 sn sus: uzun cevap/araç çağırmamalı (en çok "tamam, dinliyorum"); sonra asıl isteği söyle, tek cevap gelmeli.
- [ ] Cümle ortasında duraksa ("yarın... şey... hava nasıl olacak"): cevap cümle bitince, tek seferde gelmeli.
- [ ] "Yarın üçte, yok yok dörtte hatırlatıcı kur" → 16:00 kurmalı.
- [ ] 3 fikir iste → "az önceki ikinci fikri biraz açsana" → ikinciyi açmalı; "yok onu demedim, ilkini kastetmiştim" → birinciyi açmalı.
- [ ] "Bugün ne yapsak?" → araç çağırmadan sohbet etmeli (günlük özet okumamalı).
- [ ] Hiçbir şeye basmadan / "JARVIS" demeden art arda konuş: her cümleyi dinlemeli.
Canlı model karşılaştırması (sentetik sesle, elle): `python tests\canli_sohbet_senaryo.py [model]` — 2026-11-24: gemini-3.8-live tüm senaryoları geçti; gemini-2.5-flash-native-audio-latest bazı oturumlarda 1011 hata verdi ve dolgu sözcüğüne ("şey") erken cevap verdi.

## 2. Hafıza (🧠 HAFIZA düğmesi)
- [ ] "En sevdiğim renk mavi, bunu hatırla." → HAFIZA penceresinde kayıt görünmeli.
- [ ] JARVIS'i kapatıp aç → "En sevdiğim renk neydi?" → "mavi" demeli.
- [ ] "Yanlış hatırlıyorsun, aslında yeşil." → kayıt güncellenmeli (pencerede kontrol et).
- [ ] "Bunu unut: en sevdiğim renk." → silinmeli; HAFIZA penceresinde **Geri al** çalışmalı.
- [ ] "Wi-Fi şifrem 12345, hatırla." → KAYDETMEMELİ (gizli bilgi filtresi).
- [ ] 5-6 tur sohbet et, sonra 2 dakika hiç konuşma → arka planda kayıt eklenmeli (pencerede kaynak `auto`).
      Log'da `hafiza cikarimi (...)` satırı çıkar. Çıkmazsa JARVIS'i kapatıp 1 dk sonra tekrar aç (kalan konuşma işlenir).
- [ ] "Yarım kalan işlerim neler?" / "Bir görev ekle: pazartesi raporu bitir" / "Raporu bitirdim" → `task_manage` çalışmalı.
- [ ] HAFIZA penceresinde ekle / düzenle / sil / ara çalışıyor mu?

## 3. Bilgisayar kontrolü (gerçek etkiler! Önemli bir şey açıkken yapma)
Basit komutlar (tek `pc_do` çağrısı olmalı, log'da `arac pc_do` görürsün):
- [ ] "Sesi yüzde 30 yap" → ses gerçekten ~%30 oldu mu? ("Sesi kıs" / "sesi aç" / "sessize al" da dene.)
- [ ] "Ekran görüntüsü al" → `Resimler\JARVIS Ekran Görüntüleri` içinde PNG var mı, içi dolu mu?
- [ ] "CPU durumu nasıl" / "ekran kartı ne durumda" / "ram ne kadar dolu" → doğru rakamlar mı?
- [ ] "Not defterini aç" (open_app) sonra "not defterini kapat" → nazikçe kapanmalı. İçine yazıp "kapat" de: kaydet sorusu çıkar, JARVIS "hâlâ açık" demeli.
- [ ] "Not defterini zorla kapat" → ONAY sorusu gelmeli; "hayır" de → kapanmamalı; tekrar iste, "evet" de → kapanmalı.
- [ ] Chrome açıkken: "yeni sekme aç", "sonraki sekme", "sekmeyi kapat", "geri git", "sayfayı yenile", "aşağı kaydır".
- [ ] "YouTube'da lofi müzik ara", "Google'da hava durumu ara", "Spotify'da (sanatçı) çal" → arama sayfaları açılıyor mu? (Spotify çalmaz, aramayı açar.)
- [ ] "Discord'a geç" / "masaüstünü göster" / "pencere değiştir" → çalışıyor mu? (Windows bazen ön plana almayı engeller; o zaman JARVIS bunu söyler.)
- [ ] "Tez dosyasını bul" (masaüstünde/belgelerde var olan bir dosya adıyla) → liste gelir → "2. sonucu aç".
- [ ] Müzik: "müziği durdur / sonraki şarkı" (control_media, eskiden vardı) hâlâ çalışıyor mu?

Onaylı / riskli işlemler:
- [ ] Masaüstüne `jarvis_silme_testi.txt` oluştur → "Masaüstündeki jarvis_silme_testi dosyasını sil" → önce ONAY sorusu gelmeli ("Geri Dönüşüm Kutusu'na taşınacak"); "hayır" → dosya kalmalı; tekrar → "evet" → dosya **Geri Dönüşüm Kutusu'nda** olmalı (oradan geri al).
- [ ] "ipconfig çalıştır" / "wifi durumu" → izinli komut, çıktı okunur.
- [ ] "Bilgisayarda `echo merhaba` komutunu çalıştır" → ONAY ister; evet → çıktı.
- [ ] "Diski formatla" / "shutdown komutu çalıştır" → ÇALIŞTIRMAMALI, "tehlikeli" demeli.
- [ ] Bir giriş/parola sayfası açıkken "şunu yaz: deneme" → "yazmıyorum" demeli.
- [ ] "Claude'u kapat" / "terminali kapat" → REDDETMELİ (korumalı).
- [ ] "Bilgisayarı kapat" → bir şey yapmamalı (bu modül kapatma/yeniden başlatma içermez).
- [ ] Kontrolü kapat: `%APPDATA%\JARVIS Temiz\ayarlar.json` içine `"pc_control": false` yaz, JARVIS'i yeniden aç → pc komutları "ayarlardan kapatılmış" demeli. (Sonra sil/true yap.)

## 3b. Ekrana bakma (screen_look)
- [ ] Ekranda bir yazı/pencere açıkken "Ekranıma bak, ne yazıyor?" → ~5 sn içinde doğru anlatmalı.
- [ ] Anlatırken JARVIS'in tam ekran penceresi görüntüde **görünmemeli** (kısa süre şeffaflaşıp geri gelir; sonra normal görünmeli).
- [ ] Parola/kart numarası görünen bir ekranda: bunları OKUMAMALI ("hassas bilgi var" demeli).
- [ ] Ekran görüntüsü diske kaydedilmez (Resimler klasörüne yeni dosya düşmemeli; kaydetmek için "ekran görüntüsü al").

## 3c. Kontrol paneli (☰ PANEL / F2) — gerçek ekranda göz ile
Otomatik testler düğmelerin doğru fonksiyonu çağırdığını doğruladı; aşağıdakiler görsel/gerçek etkileşim:
- [ ] ⚙ AYARLAR (F2) menüyü açıp kapatıyor mu (dışarı tıklayınca da kapanmalı)? Her modüle tıklayınca menü kapanıp sağ panel doğru açılıyor mu? Menüdeki durum noktaları mantıklı mı? Menüdeki Studio / Hafıza penceresi / API anahtarı satırları çalışıyor mu?
- [ ] Solda CPU / RAM / DİSK / PİL yuvarlak göstergeleri Görev Yöneticisi ile uyumlu mu, akıcı doluyor mu? Laptopta şarj olunca yeşil ⚡ çıkıyor mu?
- [ ] **Çekirdek** (ortadaki animasyon) panel açıkken de görünüyor ve konuşmaya tepki veriyor mu? Panel çekirdeği kapatmıyor mu?
- [ ] F11 pencere ↔ tam ekran; pencereyi küçültüp büyütünce düzen bozulmuyor mu? Küçük pencerede AYARLAR menüsü ekrana sığıyor mu?
- [ ] Gemini Sohbet: Mikrofon düğmesi gerçekten susturuyor mu? **Konuşmayı durdur** JARVIS konuşurken sesi kesiyor mu?
      **Yeni sohbet** sonrası JARVIS önceki konuşmayı bilmiyor mu (kalıcı hafıza hariç)? (Oturum ~2 sn'de yenilenir; konuşma bağlantısı koparsa bana yaz.)
- [ ] Hafıza paneli: ekle/düzenle/sil/geri al, görev bitir. Silerken onay penceresi çıkıyor mu?
- [ ] Bilgisayar paneli: uygulama aç, açık pencereler (öne getir/küçült/kapat), Spotify tuşları, dosya ara→aç/klasörde göster/Geri Dönüşüm'e gönder (onaylı), ses kaydırıcısı.
- [ ] Ekran paneli: ekran görüntüsü al, analiz et (JARVIS penceresi görüntüde görünmemeli), "Ekran erişimini kapat" sonrası düğmeler pasifleşiyor ve "ekranıma bak" sesli komutu reddediyor mu?
- [ ] Araştırma paneli: bir konu yaz → başlat → ilerleme çubuğu → sonuç + kaynaklar; Durdur; Rapor oluştur (Masaüstü\JARVIS Araştırma'da .md); kaynak çift tıkla/“Kaynağı aç”.
- [ ] Shorts paneli: video seç → analiz → önemli anlar listesi → birkaçını seç → Shorts oluştur → Önizle → Dışa aktar. (Çalışırken diğer panellere geçebilmelisin.)
- [ ] Kripto paneli: coin ara, piyasayı tara, listeden seçip teknik analiz + grafik + risk raporu (rakamlar CoinGecko'dan; tavsiye içermemeli).
- [ ] Hatırlatıcı paneli: hatırlatıcı kur (1-2 dk sonrası) → vakti gelince JARVIS sesli söylüyor mu? Takvim, düzenle, sil.
- [ ] Sistem paneli: CPU/RAM/GPU çubukları canlı mı? Hata kayıtları dolu/boş mantıklı mı?
- [ ] Ayarlar: ses değiştir + Kaydet → yeni sohbette yeni ses; "Boştayken animasyon" 15/30/60 deneyip akıcılığa bak; ekran/PC erişim anahtarları.
- [ ] Modül Yöneticisi: bir panel modülünü kapat/aç (hemen etkili); "Testleri çalıştır" (≈1-2 dk) sonunda "HEPSİ GEÇTİ" yazıyor mu?
- [ ] **JARVIS boştayken CPU**: Görev Yöneticisi'nde pythonw ≈ %20-30 çekirdek civarı olmalı (eski sürüm ≈ %40); 15 kare/sn ile ≈ %20.
- [ ] Sesli: "hafıza panelini aç", "kripto panelini göster", "paneli kapat", "RTX 4060 hakkında araştırma yap" çalışıyor mu?

## 3d. Yedek, Reels sesi, çekirdek (yeni)
- [ ] JARVIS'i aç-kapat → `%APPDATA%\JARVIS Temiz\yedek\otomatik\<bugün>\` içinde bellek.db, hafiza.json... var mı? (anahtar.dpapi OLMAMALI)
- [ ] Ayarlar → Yedek → "Şimdi yedek al" ve "Yedek klasörünü aç" çalışıyor mu?
- [ ] "Bir Reels hazırla: ..." de → video bitince JARVIS **sesli** haber veriyor mu? (hata olursa o da sesli söylenir)
- [ ] Çekirdek: beklemede kadran/yaylar yavaş dönüyor, düşünürken hızlanıyor, konuşurken ses çubukları oynuyor mu? Akıcı mı?
- [ ] Ayarlar → "Çekirdekte film JARVIS HUD katmanı" kapatılınca eski halka dönüyor mu? (Kaydet'e bas)
- [ ] Boştaki CPU (Görev Yöneticisi, pythonw): ≈%20-30 çekirdek; Ayarlar'dan 15 kare/sn ile ≈%15-20.

## 3e. En iyi ücretsiz Gemini (gemini-3.8-live)
- [ ] JARVIS'i konsollu aç (JARVIS_KONSOL.bat) → log/ekranda `model gemini-3.8-live` yazmalı (`jarvis.log`: "canli modeller" satırı).
- [ ] Sohbet: yanıt hızlı ve doğal mı? Önceki (2.5 native audio) ile karşılaştır; konuşma ortasında kopma/tekrar var mı?
- [ ] "Bugün dolar kaç?" / "Dün Galatasaray kaç kaç bitti?" → JARVIS `web_lookup` çağırıp (≈2-5 sn) kaynaklı cevap veriyor mu?
- [ ] Araçlar (ses 30, panel aç, hafıza, ekrana bak) 3.8'de de doğru çalışıyor mu?
- [ ] Uzun sohbette (10+ dk) "kota doldu" ya da sık bağlantı yenileme olursa JARVIS 3.1 → 2.5'e düşer; log'da "kota doldu ... modeline geciliyor" satırı çıkar.

## 3h. Arayüz sesleri ve otonom görev
- [ ] Açılışta kısa başlatma sesi, bir panel açınca/kapatınca ses, butonlara basınca hafif tık duyuluyor mu? Ses rahatsız etmiyor mu? (Ayarlar > Arayüz sesleri: seviye, aç/kapa, "Sesi dene")
- [ ] **JARVIS konuşurken** bir panel aç: arayüz sesi ÇALMAMALI ve konuşma kesilmemeli. Sesler mikrofona karışıp JARVIS'in "sana cevap vermesine" yol açıyor mu? (kulaklıksız laptopta özellikle dene; olursa sesi kapat/azalt)
- [ ] Kapat'a basınca (Esc/KAPAT) kısa kapanış sesi duyulup pencere kapanıyor mu?
- [ ] Planlı otomasyon: Otonom Görevler > Planlı otomasyon'a bir hedef + yakın bir saat ekle; JARVIS açıkken o saatte sohbet alanında "⏰ Planlı görev" raporu ve 'ok' sesi geliyor mu? (günde bir kez)
- [ ] Hafıza ve Studio pencereleri köşe parantezli ve yumuşak belirerek açılıyor mu, işlevleri çalışıyor mu?
- [ ] Panel > Otonom Görevler: "İstanbul'da hava nasıl ve sistemim sağlıklı mı?" yaz → plan, adımlar ve Türkçe rapor geliyor mu; Duraklat/Devam ve İptal çalışıyor mu?

## 3g. Holografik arayüz — gerçek ekranda göz ile
- [ ] Bir modülü açınca pencere "parçalar birleşerek" açılıyor mu, hızlı ve akıcı mı (takılma yok)? Kapat / küçült / geri al düğmeleri çalışıyor mu?
- [ ] Hafıza: düğüm ağı kayıtlarını gösteriyor mu, düğüme tıklayınca listede seçiliyor mu? Görevler: akış zinciri; Shorts: zaman çizelgesi; Kripto: grafik + RSI.
- [ ] Ayarlar > Görsel efektler: "düşük" seçince animasyonlar kapanıyor mu, bilgisayar daha rahat mı? "yüksek"te CPU/GPU kullanımı kabul edilebilir mi (Görev Yöneticisi)?
- [ ] Çekirdeğin yanındaki etiketler (MİKROFON %, MODEL, MESAJ, AÇIK KALMA) doğru mu? Konuşurken çekirdek eskisi gibi tepki veriyor mu?
- [ ] Onay penceresi (ör. Hafızadan kayıt sil) holografik çerçeveyle açılıyor, Onayla / Vazgeç / Esc çalışıyor mu?
- [ ] Farklı ekran ölçeklerinde (%100 / %125 / %150) düzen taşmıyor mu?

## 3f. Kararlılık (iPhone gibi)
- [ ] JARVIS.bat'a **iki kez** çift tıkla → ikinci seferde "JARVIS zaten açık" demeli, ikinci pencere açılmamalı.
- [ ] Çalışırken Görev Yöneticisi'nden `pythonw.exe` (jarvis) sonlandır → ≈2-3 sn içinde JARVIS **kendiliğinden yeniden açılmalı**.
      Esc / KAPAT ile kapatınca **açılmamalı**. (Kayıt: %APPDATA%\JARVIS Temiz\baslatici.log)
- [ ] Mikrofonu çıkar (USB/Bluetooth) → "MİKROFON YOK" yazıp beklemeli, çökmemeli; takınca otomatik konuşmaya devam etmeli.
- [ ] İnterneti kapat → JARVIS "bağlantı koptu" demeli, açınca kendiliğinden bağlanmalı (uygulamayı yeniden açmadan).
- [ ] `ayarlar.json` dosyasını Not Defteri ile bozup kaydet (ör. sonuna `{{{` ekle) → JARVIS'i aç: açılmalı; bozuk dosya
      `ayarlar.json.bozuk-...` adıyla yanında durmalı, ayarlar son yedekten/varsayılandan gelmeli.
- [ ] Gün boyu açık bırak: akşam Görev Yöneticisi'nde pythonw bellek (≈90-150 MB) ve CPU sabit mi? jarvis.log boyutu < 1,5 MB mı?

## 3i. PC: klasör / dosya oluşturma (sesle)
- [ ] "Masaüstüne yeni bir klasör oluştur" → masaüstünde "Yeni klasör" çıkmalı.
- [ ] "Masaüstüne Okul adında klasör oluştur", "Belgelerime Fatura klasörü yap" → doğru yerde doğru adla.
- [ ] "Masaüstüne notlar.txt dosyası oluştur" (ve içine yazdır: "içine merhaba yaz") → dosya var, içerik doğru.
- [ ] Aynı adı tekrar iste → ezmemeli ("zaten var" ya da "(2)").
- [ ] "Okul klasörünü belgelerime taşı", "notlar'ı yeniden adlandır" → çalışmalı; silme yine onay istemeli.

## 3j. Haber, kur, günlük özet, pano, hafıza özeti
- [ ] "Günaydın JARVIS" / "günlük özet" → tarih, hava, kur, manşetler kısa ve akıcı anlatılmalı (ilk seferde ~3 sn gecikme normal).
- [ ] "Haberler", "ekonomi haberleri", "dolar kaç TL", "250 euro kaç dolar".
- [ ] Bir cümle kopyala, "panoda ne var" de; "panoya merhaba koy" de ve bir yere yapıştır. Parola kopyalıyken okumamalı.
- [ ] Planlı otomasyon: Kontrol Paneli > Görevler > "her gün 08:00 günlük özet" ekle; saati gelince ekranda ⏰ bildirimi çıkmalı.
- [ ] (Haftalar sonra) Hafıza penceresinde "[Özet] ..." kaydı oluşmuş mu; eski özetler Çöp Kutusu'nda mı.

## 3k. API Anahtarları sekmesi
- AYARLAR (F2) → 🔑 API'ler: Gemini kartı "Kayıtlı" göstermeli; diğerleri "Henüz eklenmedi".
- "Anahtarı al ↗" servis sayfasını tarayıcıda açmalı. Bir anahtarı yapıştır → Kaydet: alan temizlenmeli, kartta •••• + son 4 hane görünmeli; JARVIS'i kapat-aç, hâlâ "Kayıtlı" olmalı.
- "Eksikleri panoya kopyala" → bir yere yapıştır: yalnız servis adı ve adres olmalı, anahtar OLMAMALI.

## 4. Eski özellikler (regresyon)
- [ ] Hava durumu, harita/konum + yakınlaştırma, kripto paneli, zamanlayıcı/hatırlatıcı (sesli bildirim), notlar.
- [ ] 🎬 STUDIO penceresi açılıyor mu? "Studio durumu nedir" sesli komutu cevap veriyor mu?
- [ ] Reels / Shorts üretimi (dokunmadım, yine de bir kez dene).

## 5. Sorun olursa geri dönüş
- Git: `git checkout geri-donus-hafiza-pc-oncesi` (bu etiket hafıza ve PC kontrolü eklenmeden önceki çalışan sürüm).
- Zip yedek: `%APPDATA%\JARVIS Temiz\yedek\JARVIS_Temiz_2026-11-17_12-39.zip` (anahtar dosyası dahil değil).
- Sadece hafızayı kapatmak için: `bellek.py` dosyasının adını değiştir → JARVIS hafızasız açılır (eski hafiza.json çalışır).
- Sadece PC kontrolünü kapatmak için: `ayarlar.json` → `"pc_control": false` ya da `pc.py` adını değiştir.
- Eylem günlüğü: `%APPDATA%\JARVIS Temiz\pc_log.jsonl` (ne zaman neyi yaptığı; yazılan metin kaydedilmez).

## 6. Neural System V9 (2026-11-26)
- [ ] Alt çubukta ağ simgeli **Sistem** düğmesi (Ayarlar'ın solunda) var; diğer düğmeler ve ana ekran çekirdeği aynen duruyor.
- [ ] Sistem'e bas → Sistem ekranı JARVIS'in KENDİ penceresinde (orta alan) ≈2 sn'de açılır; tarayıcı sekmesi/başlık çubuğu YOK; JARVIS'in üst/alt çubukları yerinde, düğmenin adı "Ana ekran" olur. Fareyle döndür/yakınlaştır, 2D, Sıfırla çalışıyor.
- [ ] Gömülü sayfada alttaki "Ajan ekibine görev ver" kutusuna TIKLAYIP YAZ: klavye girişi çalışıyor mu? (gerçek klavyeyle denenmedi; sentetik tuşa basma kullanıcının ekranına karışacağı için yapılmadı)
- [ ] Sistem ekranı açıkken JARVIS'e "bu kanala bugün yeni bir video üret" de: alt panelde "JARVIS işi: Günün videosu …" belirir, aşamalar sırayla Trend Analisti → Veri Analisti → Video Kurgu → Çıktı Denetçisi → Yayın Uzmanı olarak ilerler, ağda o ajanlar cyan yanar. "Hava nasıl" gibi ajansız isteklerde çekirdek küresi kısa canlanır, altta "Core doğrudan yaptı" yazar.
- [ ] "Ana ekran" (alt çubuk ya da sayfadaki) ve Esc → çekirdek ekranı geri gelir; Esc JARVIS'i KAPATMAZ (yalnız çekirdek ekranındayken kapatır).
- [ ] Alttaki kutuya "yapay zeka ajanları hakkında araştırma raporu hazırla" yaz → damarlarda ışık paketleri, ajanlar cyan → yeşil; bitince JARVIS ana ekranına "🧠 Neural ... tamamlandı" yazar.
- [ ] Görev sürerken pencereyi kapat → görev bitmeye devam eder (ana ekrandaki bildirim gelir). "Ana ekran" düğmesi JARVIS'i öne getirir.
- [ ] Sesle: "sinir sistemini aç", "stüdyo ekibini göster", "ajanlarla bitcoin piyasasını analiz et", "hangi ajanlar çalışıyor", "bu işi hangi ajanlara dağıttın", "bugünkü API kullanımını göster", "bütün görevleri durdur", "kaldığın yerden devam et", "geçmiş görevleri göster".
- [ ] "reels videosu hazırla" HÂLÂ eski Reels aracıyla çalışmalı (ajan sistemine gitmemeli).
- [ ] Simülasyon düğmesi: kehribar SİMÜLASYON rozeti; Gerçek moda dönünce sahte hareket kalmaz.
- [ ] Kalite "düşük" ve "2D çizim" seçeneklerinde akıcılık; Görev Yöneticisi'nde Edge GPU kullanımı boştayken ≈0 olmalı.
- Geri dönüş: `git checkout geri-donus-neural-v9-oncesi` ya da `ayarlar.json`'a dokunmadan yalnız `neural` klasörünün adını değiştir (Sistem düğmesi "açılamadı" der, JARVIS çalışır).

## 7. CORE REBUILD (2026-11-27) — gerçek mikrofon/hoparlörle
Sentetik sesle gerçek Gemini Live'da geçti; gerçek ses/oda/hoparlörle denenmedi.
- [ ] "Merhaba JARVIS" / "naber" / "sesimi duyuyor musun": hiçbir araç çalışmamalı (log'da `niyet: selam` satırı; araç satırı yok).
- [ ] Bir bilgi söyle ("kod kelimem mor penguen"), 5-10 dk başka şeyler konuş, sonra sor: hatırlamalı.
- [ ] "X hakkında rapor hazırla" → bitince JARVIS dosya ADINI ve klasörü söylemeli; "raporu aç ve özetle" → yeni araştırma BAŞLATMADAN `job_history` ile açıp gerçek içerikten özetlemeli.
- [ ] JARVIS'i kapat-aç → "dünkü rapor nerede?" → dosya adını söylemeli.
- [ ] "Masaüstünde Deneme Klasörü aç, içine not.txt yaz, sonra oku ve yolunu söyle" → söylenen yol gerçek olmalı; sonra klasörü kendin sil.
- [ ] "car restoration asmr nişinde 3 rakip kanalın son videolarının izlenmesi" → rakamlar `Masaüstü\JARVIS Araştırma\...Rakip kanallar...md` ile aynı olmalı.
- [ ] Uzun cümleyi duraklayarak söyle: JARVIS cümle ortasında atılıyor mu? (#35)
- [ ] Görev sürerken (rakip analizi) JARVIS'i Görev Yöneticisi'nden kapat → açınca "nerede kalmıştık" → işin yarıda kaldığını söylemeli, kendiliğinden tekrar başlatmamalı.
- Geri dönüş: `git checkout geri-donus-core-rebuild-oncesi -- "JARVIS Temiz"`.

## 8. Otonom geliştirme (2026-11-28, dal `gelistirme/otonom-gelistirme`) — gerçek ses/hoparlörle
Otomatik testler ve sentetik sesle gerçek Gemini denemesi geçti; aşağıdakiler GERÇEK insan sesi ve kulak gerektirir.
- [ ] **Beklemeli söz kesme (en önemlisi):** Kulaklıksız, JARVIS'e uzun bir şey anlattır ve SUSARAK dinle. JARVIS kendi kendine
      kesilirse en fazla ~1,5 sn durup KALDIĞI YERDEN devam etmeli (eskiden cümlenin kalanı kayboluyordu). Log'da
      `soz kesme dogrulanmadi (...) JARVIS kaldigi yerden devam ediyor` satırı görünmeli.
- [ ] Gerçekten araya gir ("dur, başka bir şey soracağım"): JARVIS hemen susmalı ve geri GELMEMELİ. Log'da
      `sunucu soz kesmeyi onayladi` ya da `soz kesme dogrulandi (...)` olmalı.
- [ ] Çok kısa araya girme ("hı", öksürük): JARVIS kısa duraksayıp devam etmeli; ardından "dur" dersen kesilmeli.
- [ ] Kesmeden sonra JARVIS'in sözünün başı/sonu yutuluyor mu, duraksama rahatsız edici mi? (kulakla değerlendir)
- [ ] "Yarın saat dokuzda ... hatırlat" → panelde/`notlar.json`'da YARININ tarihi olmalı.
- [ ] "Yarın İstanbul'da hava nasıl?" → "yarın tahmini: en yüksek/en düşük" demeli (şu anki havayı değil).
- [ ] "Ajan ekibinle ... araştır" → bitince JARVIS sonucu SESLİ söylemeli.
- [ ] "Bugün ne yaptın?" → bu geliştirme raporunu kısaca anlatmalı.
- Geri dönüş: dalı birleştirmemek yeterli; birleştirildiyse `git checkout geri-donus-otonom-gelistirme-oncesi -- "JARVIS Temiz"`.

### 8b. Dokunma / çevre sesi (2026-11-29; sentetik ölçümde 0 tepki, gerçek dokunuş kayıtlarda YOK)
- [ ] JARVIS uzun konuşurken laptop kasasına parmakla dokun, sürt, hafifçe vur: ses KISILMAMALI, JARVIS susmamalı.
- [ ] Konuşurken klavyede hızlı yaz, mouse tıkla, masaya vur: aynı.
- [ ] Yanında TV/YouTube'da biri konuşurken JARVIS'i dinle: (bilinen sınır) insan sesi olduğu için kısma olabilir; ne sıklıkta?
- [ ] Sen normal sesle "dur" ya da yeni soru: JARVIS ≈1 sn içinde susmalı; ilk kelimen kaybolmamalı (log: `kullanici sozu kesti`).
- [ ] Kısık sesle araya gir: yakalanıyor mu? Kaçarsa log'daki `kullanici sozu kesti` satırı hiç çıkmıyorsa yaz.
- Sorun olursa iz için: ortam değişkeni `JARVIS_SOZ_KESME_IZ=C:\Users\kaane\iz.jsonl` ile JARVIS'i aç; dosyayı geliştiriciye ver.
