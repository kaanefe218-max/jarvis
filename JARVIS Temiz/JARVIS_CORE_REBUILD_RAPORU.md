# JARVIS CORE REBUILD — Temel Altyapı Onarım Raporu (2026-11-27)

Dal `gelistirme/yeni-ozellikler`, başlangıç `877521d`, geri dönüş etiketi **`geri-donus-core-rebuild-oncesi`** (= 877521d).
Yeni özellik değil: canlı sesli testteki belirtilerin **gerçek nedenleri** bulunup düzeltildi. Ses altyapısı (`Speaker`, `BargeDetector`,
`BargeGate`, `Core.live_config`, `Core._session`) **DEĞİŞMEDİ** (hash testi yeşil).

## 1. Belirtiler → gerçek nedenler (log + ölçümle doğrulandı)

| Belirti (14:45-14:50 canlı test) | Gerçek neden | Kanıt |
|---|---|---|
| Birkaç saniye önceki cevabını / verilen bilgiyi unutuyor | **Bağlam penceresi.** Sistem talimatı + ~110 araç tanımı tek başına ≈15 bin token. Sıkıştırma eşiği 16 bin olduğu için konuşma her turda birkaç yüz tokene budanıyordu. | `tests/canli_baglam_olcum.py`: sunucunun saydığı bağlam her turda 15.0-15.2 bin'de sabit; 16k'da kod kelime 0/3, önceki cevap 0/3 hatırlandı |
| Sohbette/selamda görev başlatıyor, bazen İngilizce cevap | Aynı budama sistem talimatının kurallarını da zayıflatıyor | 16k ölçümünde model iki kez kendiliğinden `make_reels` çağırdı ve "How can I help you today?" dedi; 48k'da 0 |
| "Raporu kaydettim" dedi, sonra "kayıt yok" dedi (**uydurma başarı sanıldı**) | Rapor **gerçekten vardı** (`OneDrive\Desktop\JARVIS Araştırma\2026-11-27_14-46 - restorasyon...md`, 5 kaynak). Ama: (1) bildirim dosya adını/yolunu taşımıyordu, (2) 60 sn sonra konuşma budanmıştı, (3) geçmiş işleri sorgulayacak yer yoktu, (4) dosya adında "rapor" geçmediği için `find rapor` bulamadı, (5) `pc_files` "Masaüstü/JarvisAraştırma" yolunu çözemedi, ada göre açamadı, metin okuyamadı | `jarvis.log` 14:46-14:50, `bellek_bekleyen.json` dökümü |
| "3 rakip kanalın son video izlenmeleri" verisi gelmedi | Genel web araması (research_start) YouTube kanal verisi veremez; böyle bir araç yoktu | rapor metni: "kaynaklarda doğrudan izlenme rakamı yer almamakla birlikte" |
| Canlı testte bulunan yeni hata | Model `create_file` adına TAM YOL koyunca ters bölüler silinip masaüstüne `CUserskaane...txt` açılıyordu; araç cevabı tam yolu vermediği için model yolu uyduruyordu | `tests/canli_core_senaryo.py dosya` ilk koşu |
| Basit işte onay istiyor | Araçlar onay istemiyor (yalnız silme/kapatma/komut); model kendisi "ne dersiniz?" diye soruyordu | log: 14:45:24 "Ne dersiniz" |
| Yanlış zamanda söz kesme | Sunucu VAD'ı cümleyi ortadan bölüyor ("…YouTube Shorts" + "Tamam.") ve model yarım cümleye araç çağırdı | 14:45:05 `studio_yt {}`; VAD ayarı korunan `live_config` içinde → değiştirilmedi |

## 2. Yapılanlar (tek merkez, yeni sistem kurulmadı)
- **Bağlam:** `jarvis.DEFAULTS` `context_trigger_tokens` 48000 / `context_target_tokens` 32000 (değer `live_config`'e ayardan gider; korunan kod değişmedi). Test: önek (talimat+araçlar) hedefin ≥12 bin altında kalmalı (`BaglamPenceresi`).
- **İş defteri** (`isdefteri.py`, `bellek.db` içinde `jobs` tablosu): kimlik, tür, amaç, zaman, durum geçmişi (bekliyor/planlanıyor/çalışıyor/onay bekliyor/doğrulanıyor/tamamlandı/başarısız/iptal/yarıda kaldı), sonuç, gerçek dosya yolları, gerçek URL kaynakları, hata. `finish()` çıktıyı **diskten doğrular** (var mı, boş mu, okunuyor mu, MP4 başlığı); doğrulanmazsa "başarısız". Yeniden başlatmada yarım işler "yarıda kaldı" olur, **hiçbiri kendiliğinden tekrar çalışmaz**. Son 5 iş gerçek yollarıyla sistem talimatına eklenir (yeni oturumda bilinir). Sesli araç `job_history` (list/last/find/read/open). Reels/Studio/Dizi bitişleri gözlemciyle deftere yazılır (hatlar değişmedi).
- **Araştırma bildirimi:** gerçek dosya adı + klasör + doğrulanmış kaynak sayısı + iş no; dosya yoksa "doğrulanamadı, kaydettim deme". Başlatma cevabı "henüz BİTMEDİ" der.
- **Bildirim kaybolmaz:** oturum yokken (yeniden bağlanma) gelen bildirim 2 dk bekletilip oturum gelince söylenir; metin "SİSTEM BİLDİRİMİ (kullanıcı söylemedi)" diye işaretli.
- **Dosya aracı:** "Masaüstü/X" ve boşluk/harf farklı adlar (JarvisAraştırma ~ JARVIS Araştırma), ada göre açma/okuma, `read` (metin dosyası ≤6000 karakter, veri olarak), `recent` (son N dakikada değişenler), listeler en yeni önce + numaralı, oluşturma cevapları **tam yol + geri okuyarak doğrulama**, tam yollu adlar doğru klasöre yazılır, yok olan yolda "BAŞARISIZ … uydurma".
- **Rakip kanal** (`rakip.py`, `rakip_kanal`): yt-dlp ile YouTube'dan doğrudan (anahtarsız, salt okunur, indirme yok): kanal, abone, son video, tarih, izlenme; okunamayan kanal "erişilemedi" + neden; rapor dosyası + iş defteri; arka planda.
- **Niyet kapısı** (`niyet.py`): son söz yalnız selam/hal hatır/ses denemesiyse iş başlatan araç çalışmaz (emin değilse engellemez); her canlı araç çağrısında niyet günlüğe yazılır.
- **Döngü koruması:** canlı yolda aynı araç + aynı argüman 60 sn'de 3 kez AYNI sonucu verdiyse 4.'sü çalışmaz (ilerleyen işler serbest). Niyet kapısı ve döngü koruması yalnız canlı sesli yolda (`araclar.LIVE`), ajan motoru/panel/testler etkilenmez.
- **Hata metni:** `router.dispatch` hataları "BAŞARISIZ (işlem yapılmadı…; yapıldı deme)" ile başlar (`ajan.py` bunu tanır).
- **Talimat:** `DURUSTLUK_KURALI` (araç sonucu söylemeden "yaptım" yok, sayı/yol yalnız araç sonucundan, geçmiş iş için önce `job_history`, düşük riskli işte onay isteme ve kendin seç, selamda araç yok). REELS_RULE hâlâ en sonda.
- Onay politikası (silme/para/hesap/yayın/mesaj, STRICT) **aynen**.

## 3. Önce / sonra ölçümler (gerçek Gemini Live, gemini-3.8-live, sentetik Edge TTS sesi)
| Ölçüm | Önce (16k / 877521d) | Sonra (48k) |
|---|---|---|
| Kod kelimeyi 4 tur sonra hatırlama | 0/3 koşu | 2/2 koşu |
| İki cevap önceki konuyu hatırlama | 0/3 | 2/2 (biri "ondan bir önceki"yi farklı yorumladı, makul) |
| Kendiliğinden iş başlatma (`make_reels`) | 2 kez / 1 koşu | 0 |
| Konuşma bitişi → ilk ses (bağlam testi) | 1,2-3,0 sn | 1,0-1,8 sn |
| Metin turu ilk yanıt medyanı (`canli_gecikme_testi.py`, eski klasör vs yeni) | 0,93 sn (106 araç) | 0,89 sn (108 araç) |
| Sunucu bağlam tokeni | ~15,0-15,2 bin (sürekli budama) | 17-19 bin (büyüyor, 48k'da budanır) |

## 4. Test senaryoları (12)
| # | Senaryo | Nasıl | Sonuç |
|---|---|---|---|
| 1 | "Merhaba / sesimi duyuyor musun" → araç yok | canlı (`canli_core_senaryo selam`) | ✅ 0 araç |
| 2 | Hafıza (kardeşin adı, 2 tur sonra) | canlı `hafiza` + `canli_baglam_olcum` | ✅ |
| 3 | "Raporu aç ve özetle" → yeni araştırma YOK | canlı `rapor_ozet` (gerçek masaüstü raporu) | ✅ `job_history` read, "5 kaynak", research_start yok |
| 4 | Masaüstünde geçici klasör + dosya, oku, gerçek yol | canlı `dosya` | ✅ (düzeltmeden sonra; önce ❌ "CUsers..." hatası bulundu). Test kalıntıları silindi |
| 5 | 3 İngilizce rakip YouTube kanalı gerçek veri | canlı `rakip` (gerçek YouTube) | ✅ Cleaning The Dirtiest 7.273 / Rustborn Garage 1.394 / RESTORATION KAMASUTRA 2.153.160 izlenme, tarihlerle; raporla birebir. Erişilemeyen yoktu; erişilemeyen durumu birim testte (HTTP 429) |
| 6 | Yeni oturumda eski raporu açma + yarıda kalan iş | canlı `yeni_oturum` (yeni süreç benzetimi) | ✅ dosya yerini ve yarım kalan "vintage tool restoration" işini söyledi |
| 7 | 3 seçenekten kendi seçmesi | canlı `secim` | ✅ sormadan seçti — ama ardından kendiliğinden `kanal_uret` (video üretimi) çağırdı (testte çalıştırılmadı) → açık sorun #36 |
| 8 | Kontrollü araç hatası (hava servisi zaman aşımı) | canlı `arac_hatasi` | ✅ derece uydurmadı, hatayı söyledi |
| 9 | Araya girme / sessizlik / arka plan sesi | canlı: `canli_sohbet_senaryo araya_girme` (sunucu `interrupted` geldi, yeni isteğe cevap), `gurultu` (6 sn fan gürültüsü → 0 tur), `serbest`, `duzeltme` (16:00 doğru) | ✅ sentetik; **gerçek mikrofon/hoparlör** EVDE (§7) |
| 10 | Görev sırasında yeniden başlatma | birim (`yarida_kaldi`) + canlı #6 | ✅ benzetim; gerçek `pythonw` öldürme EVDE |
| 11 | Tüm regresyon | `unittest discover -s tests` | §5 |
| 12 | Onay + kota aşımı | canlı `kota` (429 benzetimi) + mevcut onay testleri | ✅ "kota dolmuş" dedi, iş "başarısız"; onay akışı birim testlerde yeşil (canlıda sesli onay denenmedi) |

## 5. Regresyon
- Yeni: `tests/test_core_rebuild.py` (25). Güncellenen: `test_arka_uc` (rapor mesajı artık gerçek dosya ister), `test_regresyon` (bellek bozukken `job_history` de kapanır: 5→6).
- İlk tam koşu: 1211 test, 21 kırmızı → nedeni yeni tekrar koruması (`test_yt_yayin` aynı çağrıyı çok kez yapar) ve `ajan.py`'nin hata önekini tanımaması. Düzeltildi (koruma yalnız canlı yolda + yalnız aynı sonuç; `ajan.py` "BAŞARISIZ" tanır).
- İkinci tam koşu: **1213/1213 OK** (19 dk 17 sn). `neural/kopru.py` eşleme eklemesinden sonra `test_neural` ayrıca 54/54 OK.

## 6. Kalan problemler / sınırlar
- Sunucu VAD'ı uzun cümleyi bölebiliyor (korunan `live_config`: `silence_duration_ms=800`). Değiştirmek ses altyapısı kararıdır; önce gerçek mikrofonla ölçülmeli.
- "Sen karar ver" denince model seçimi yapıp üretimi de başlatabiliyor (#36).
- `local_barge:false` (kullanıcı kararı): JARVIS konuşurken araya girilemez; kulaklıkla açılabilir.
- Araç tanımları ≈12 bin token: ileride kısaltmak bağlamı ve gecikmeyi daha da iyileştirir (araç seçimini bozma riski → ayrı, ölçümlü iş).
- `job_history` / `rakip_kanal` gerçek mikrofonla denenmedi (sentetik sesle gerçek Gemini Live'da denendi).

## 7. Geri alma
- Tamamı: `git checkout geri-donus-core-rebuild-oncesi -- "JARVIS Temiz"` (ya da commit'i geri al).
- Yalnız bağlam ayarı: `ayarlar.json` → `"context_trigger_tokens": 16000, "context_target_tokens": 8000` (önerilmez, ölçüldü).
- Yalnız niyet kapısı: `niyet.py` adını değiştir (opsiyonel modül; JARVIS açılır). Yalnız iş defteri: `isdefteri.py` adını değiştir (araştırma yine çalışır, `job_history` kaybolur).

## 8. Sonraki aşamaya hazırlık (otonom araştırma)
İş defteri kalıcı arka plan görev altyapısının çekirdeği: her uzun iş kimlikli, durumlu, doğrulamalı ve yeniden başlatmaya dayanıklı. Neural motor (`neural/motor.py`) zaten kalıcı kuyruk/checkpoint/onay/kota beklemesi sağlıyor; otonom araştırma görevleri bu motorla çalışıp sonucunu `isdefteri.finish` ile doğrulayarak yazmalı (ikinci motor kurulmamalı).
