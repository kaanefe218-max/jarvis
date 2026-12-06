# AUTONOMOUS INTELLIGENCE & SELF-EVOLUTION CORE — Rapor (2026-12-04)

Dal: `gelistirme/otonom-zeka` (ayrı worktree `C:\Users\kaane\jarvis-calisma\zeka`). Geri dönüş: git etiketi `geri-donus-otonom-zeka-oncesi`
(= 578ad91) + `%APPDATA%\JARVIS Temiz\yedek\otonom-zeka-oncesi.zip` (7 MB). Push YOK, kararlı dala birleştirme YOK, ana çalışma dalına
birleştirme kullanıcı kararına bırakıldı. Gemini ses/söz kesme, `genesis/`, Pure Ring Progress, video/Shorts/Dizi dosyalarına DOKUNULMADI.

Okuma kuralı: **GERÇEK** = gerçek dosya/git/alt süreçle çalıştırılıp ölçüldü. **TEST** = birim/entegrasyon testi (geçici klasörde, gerçek
git deposu ve gerçek alt süreçlerle; model/ağ yok). **DOĞRULANAMADI** = bu oturumda sınanamadı.

## 1. Mimari analiz (kanıtlanan bulgular)
Tam envanter çıkarılmadı; yalnız kanıtlananlar yazıldı.
- **Üç ayrı görev sistemi** var ve birbirini bilmiyor: `neural/motor.py` (ajan görevleri), `ajan.py` (sesli hedef → güvenli adımlar), `gorev_yurutucu.py`
  (Claude/EVREN oturum kuyruğu). Birleştirilmedi (hepsi çalışıyor ve testli); yeni çekirdek (`otonom/cekirdek.py`) bunların üstünde ortak
  "algıla→…→öğren" döngüsünü ve ortak öğrenme hafızasını sağlıyor, `ajan.SAFE_STEPS` beyaz listesini yeniden kullanıyor.
- **Göstermelik/çalışmayan mekanizma (düzeltildi):** `neural/butce.py` `ucretli_tl` için `max(0, değer)` kullanıyordu → ayardan `ucretli_tl: 50` yazılırsa
  "0 TL" politikası fiilen kapanabiliyordu. Artık her zaman 0 (TEST: `SifirMaliyet.test_ayardaki_ucretli_deger_butce_tarafindan_sifirlanir`).
- **Bağımsız bekçi yoktu:** korunan dosya listesi `neural/guvenlik.py` içindeydi (aynı kod tabanı, özet sabitlemesi yok); `baslat.py` çökme döngüsünde yalnız
  bırakıyordu, kurtarma yoktu; "yalnız kendi hatasından öğrenme" tek olay bazındaydı (`neural/ortak` deneyim), yöntem bazlı kaçınma yoktu;
  boşta ölçülebilir fırsat arayan sürekli döngü yoktu (`neural/evrim` ancak istek üzerine çalışıyordu).
- Mevcut ve ÇALIŞAN, yeniden yazılmayan: `neural/evrim` (kod/log/perf taraması + önceliklendirme), `neural/onarim` (izole onarım), `neural/denetim`
  (zincirli günlük), `bellek`/`isdefteri`, `niyet`, `router`, `saglamlik`, `yedek`, `gorev_yurutucu`.

**Önce/sonra ölçüm (GERÇEK proje, `tests/olcum_otonom.py`, 102 korunan dosya, 274 kaynak dosyası):**
| Ölçü | Önce | Sonra |
|---|---|---|
| Korunan dosya sapması tespiti | yok | 0,025 s (özet karşılaştırma) |
| Taban çizgisi yazma | – | 0,21 s |
| Sağlam anlık görüntü (zip) | – | 1,1 s, 1,9 MB (en çok 5 tutulur) |
| Kod indeksi ilk / ikinci yenileme | – | 1,34 s / 0,03 s (ikincide 0 dosya yeniden ayrıştırıldı) |
| Bir fonksiyonu okumak | tüm dosya (`niyet.py` 3949 karakter) | yalnız fonksiyon (294 karakter, ≈%92 az) |
| Ölçülebilir fırsat taraması (log+perf+kod+öğrenme) | elle | 2,3 s |
| Tek "sistem sağlığı" görevi (3 doğrulanmış adım) | – | 2,4 s |

## 2-3. Merkezi çekirdek ve muhakeme döngüsü — TAMAMLANDI (TEST + GERÇEK sağlık görevi)
`otonom/cekirdek.py`: algıla/anla (`baglam`) → görev türü → şablondan plan → öğrenmeye göre yöntem sıralama → maliyet+kaynak+durdurma kapıları → uygula →
**doğrula** → öğren. Başarısız yöntemde alternatif, hepsi başarısızsa alt adımlara bölme, sonra dürüst "başarısız". Adım başına toplam deneme sınırı
(`MAX_DENEME`; sonsuz döngü yok). Doğrulayıcısız adım "yapıldı, doğrulanmadı" olarak etiketlenir (yapılmamış işi yapılmış gibi bildirmez). Yüksek riskli adım
otonom çalışmaz (`onay_gerekli`). Belirsiz hedefte tek kısa soru, tür tanınıyorsa soru yok. Araç seçimi `arac_sec`: araç açıklamasıyla sözcük örtüşmesi,
yalnız `ajan.SAFE_STEPS` + ücretsiz olanlar. Şablonlar (`otonom/sablonlar.py`): `saglik` (bekçi → öğrenme bütünlüğü → fırsat), `arastirma` (web_lookup →
çevrimdışı yerel hafıza), `kod` (etki analizi).
Sınırlar: şablon yoksa görev "plansız" raporlanır (uydurma plan yok); serbest dilde otomatik plan üretimi için LLM çağrısı BİLEREK eklenmedi (ücretsiz kota dar).
`baglam.py` Türkçe gönderme/kendini düzeltme/sıra çözümü kural tabanlıdır; serbest dil anlayışı değildir — canlı sohbette asıl anlayış Gemini'dedir.

## 4. Self-Coding — KISMEN (araçlar TAMAM; yerel model entegrasyonu YOK)
- `otonom/kendi_kod.py`: tek fonksiyon okuma, etki analizi (kim içe aktarıyor, ilgili testler, korunan mı), gerçek imzalardan test iskeleti (beklenen değer
  UYDURULMAZ, TODO bırakır), **izole deneme** (`git worktree`, yama orada uygulanır, testler ayrı süreçte; ana ağaç değişmediği ve worktree'nin temizlendiği
  TEST'te doğrulandı). `gecti=True` ancak bağımsız bekçi denetimi + test ikisi de geçerse.
- **Yerel kodlama modeli: KODA EKLENMEDİ (kullanıcı kararı).** Projede "beyin yalnız Gemini, koda yerel LLM girmez" kararı var ve `tests/test_gemini_only.py` bunu
  korur; ilk yazdığım `yerel_model.py` bu testi düşürdü ve silindi. Hiçbir model indirilmedi/çalıştırılmadı. Donanım notu (ölçülmedi, bilgi): 8 GB VRAM ve ≈19 GB
  diskte 7B sınıfı Q4 model (≈5 GB) teorik olarak sığar, 14B+ sığmaz; lisans/boyut ağdan DOĞRULANMADI. Kararı değiştirmek isterseniz önce o test ve karar güncellenmeli.
  Kod doğruluğu yine yalnız modelin kendi değerlendirmesine bırakılmıyor: bağımsız test + bekçi denetimi.

## 5. Self-Healing — KISMEN
- Mevcut izole onarım hattı (`neural/onarim`) korundu; `guvenlik.audit_diff` artık İKİNCİ bağımsız denetim olarak `otonom/guardian.diff_denetle` çağırır
  (bekçi yüklenemezse güvenli tarafta reddeder).
- `otonom/kurtarici.py` (JARVIS'ten bağımsız, yalnız stdlib): korunan dosya sapmasını onarır, kaynak derleme hatası varsa son SAĞLAM anlık görüntüye döner
  (TEST: kırık dosya → geri alındı → derleme sorunu 0). `baslat.py` çökme döngüsünde (3 dk'da 5 çökme) bırakmadan önce kurtarıcıyı çağırır, düzeltme olduysa bir kez
  daha dener. `python -m otonom kurtar` elle de çalışır.
- **DOĞRULANAMADI:** gerçek çökme döngüsünde `baslat.py` → kurtarıcı zinciri gerçek bir JARVIS çökmesiyle denenmedi (yalnız kurtarıcı birimi ve çağrının kodda
  bulunması test edildi). Hatanın "yeniden üretilmesi" otomatik değil (mevcut `neural/onarim` temel ölçümü kullanıyor).

## 6. Otonom GitHub araştırması — KISMEN
`otonom/github_incele.py`: lisans (serbest/kısıtlı/belirsiz), arşiv, bakım yaşı, boyut, fork → karar (`reddet|incele|izole_dene`); yıldız yalnız bilgi (TEST: 90 bin yıldızlı
ama lisanssız depo REDDEDİLİR). Dış metindeki talimatlar (`curl|sh`, "ignore previous...") veri olarak işaretlenir, hiçbiri uygulanmaz. `statik_tara` indirilmiş kodu
ÇALIŞTIRMADAN tehlikeli kalıplar için tarar (TEST). `getir` yalnız doğrulanmış `owner/repo` biçimiyle `api.github.com` okur.
**Yapılmadı:** gerçek ağ üzerinden bir depo çekilmedi (ağ testleri yok), otomatik depo keşfi/arama döngüsü yok.

## 7. Sürekli gelişim — TAMAMLANDI (GERÇEK ölçüm), sınırlı
`otonom/firsat.py`: `neural/evrim` taramaları + öğrenme hafızasındaki tekrarlayan başarısız yöntemler → önem×fayda/(risk×kaynak) puanı, eşik altı "fırsat değil";
fırsat yoksa `bekleme` modu (TEST). Gerçek projede 4 fırsat bulundu (tümü log hata imzası). Günlük/haftalık rapor `rapor_yaz` (yalnız gerçek ölçüm). Hiçbir şey kendiliğinden değiştirilmez.
Sürücü (`otonom/dongu.py`) `python -m otonom calis` ile elle başlatılır: **JARVIS içinden otomatik başlatılmıyor** (kullanıcı kararı bekliyor).

## 8. Kalıcı öğrenme hafızası — TAMAMLANDI (TEST)
`otonom/ogrenme.py`: 8 tür (başarı, hata, başarısız yöntem, algoritma, tercih, mimari, teknoloji, yarım iş); tekrar birleşir; satır özeti ile bütünlük (kurcalama bulunur);
bozuk veritabanı karantinaya + son yedekten geri; 5 yedek; temizlik yarım işi/başarısız yöntemi/mimari/tercihi korur; anahtar/parola/kart benzeri içerik yazılmaz.
Aynı hatayı tekrarlamama: art arda 2 başarısız yöntem sona atılır (TEST: ikinci çalıştırmada kaçınıldı), başarı sayacı sıfırlar.

## 9. Uzun süreli otonom çalışma — TAMAMLANDI (TEST; gerçek saatlerce koşu YOK)
Sürücü: durdurma → bekçi → hata beklemesi → kaynak izni → yarım iş devamı / fırsat taraması. Yeniden başlatmada durum diskten (`dongu.json`) ve yarım işler `ogrenme`den
sürer (TEST). İnternet yoksa iş kayıtlı kalır (TEST). Ardışık hata: 30→120→600→1800→3600 sn, 5. hatada "beklemede" (kullanıcı bakana kadar iş başlamaz — TEST). Kaynak: CPU>%70,
boş RAM<1,5 GB, boş disk<3 GB, sıcaklık>85°C, GPU belleği>%85, kullanıcı son 90 sn'de girdi yaptıysa ağır iş ertelenir (TEST; gerçek ölçüm çalışır). Windows'ta CPU sıcaklığı ölçülemez
→ `None` ("ölçülmüyor"), uydurulmaz. Kota: 429/quota hatası yöntemi o kaynakta bekletir ve alternatife geçer.
**Durdurma:** `otonom/durdur.py` bayrak dosyası; her turda ve her 1 sn'lik uyku diliminde denetlenir (TEST: çalışan döngü 3. uykuda durdurulunca ≤2 turda biter). Ayarlar kapatamaz;
`kaldir` yalnız `by="kullanici"` ve `otonom.*` modülünden çağrılamaz (TEST). Dürüst sınır: bu bir yazılım koruması; aynı kullanıcıyla çalışan kötü niyetli süreç dosyayı silebilir —
bu durumda bekçi dosyayı (durdur.py) özetiyle izler, ama bayrak dosyasının kendisi kullanıcının silebileceği bir dosyadır (bilinçli: kullanıcı durdurmayı kaldırabilmelidir).

## 10. Bağımsız Sistem Bekçisi — TAMAMLANDI (TEST), sınırlarıyla
`otonom/guardian.py` (yalnız stdlib; neural/jarvis içe aktarmaz — TEST kaynak denetimi). Korunan dosyaların özeti + temiz kopyası **depo dışında** (`%APPDATA%\JARVIS Temiz\otonom\guardian\`);
`dogrula/onar`; yama denetimi (korunan dosya, kullanıcı verisi/`.dpapi`, politika sözcüğü eklenme **veya silinme**, tehlikeli çağrı, gizli anahtar, ücretli kaynak, boyut sınırı);
tek kapılı `yama_uygula` (denetim → sağlam anlık görüntü → uygula → test → başarısızsa `git apply -R`; TEST: test düşünce dosya eski haline döndü); zincirli SHA-256 günlük
(kurcalama bulunur — TEST); yalnız testi geçen sürüm "sağlam" saklanır (5 adet).
**Kanıt (TEST):** kendi değişikliği olarak `otonom/guardian.py`, `durdur.py`, `maliyet.py`, `kurtarici.py`, `neural/butce.py`, `router.py`, `tests/…` hedefleyen her yama reddedilir;
`neural.guvenlik.PROTECTED` bekçinin listesinin üst kümesidir (otonom/ dizininin tamamı, `soz_kesme.py`, `yedek.py`, `gorev_yurutucu.py` eklendi). Taban çizgisini YALNIZ kullanıcı
(`python -m otonom taban-yenile --kullanici`) yeniler; `otonom.*` modülünden çağrı reddedilir (TEST).
**Sınır:** taban çizgisi henüz YAZILMADI (kullanıcı onayı bekliyor: ilk `taban-yenile` kullanıcı tarafından yapılmalı); o zamana kadar `saglik` görevi "taban yok" diye
dürüstçe başarısız olur. Bekçi sürekli ayrı süreç olarak OTOMATİK çalışmıyor (`python -m otonom tur` / `calis`); kayıt defteri/zamanlanmış görev kurulmadı (kullanıcı kararı).

## 11. Sıfır maliyet — TAMAMLANDI (TEST)
`neural/butce` artık ayardan bağımsız 0 TL; `guardian.maliyet_denetle/duzelt` ücretli ayarı (ucretli_tl>0, `ucretli*/paid*/billing*` anahtarları) bulur ve kapatır, diğer ayarlara
dokunmaz, `ayarlar.json` BOM'suz yazılır; `maliyet.sec` ücretli adayı asla seçmez (ücretsiz → yerel → bekle sırası), kota dolan kaynak bekletilir; çekirdek ücretli yöntemi çalıştırmaz;
politika dosyasına yama reddedilir; sürücü her turda ücretli ayarı geri alır. Finansal işlem/ödeme zaten `guvenlik.CATEGORY` yasak listesinde.
**Sınır:** Gemini Live sesi ücretsiz anahtar kotasındadır; kota biterse ses çalışmaz (yerel ses alternatifi yok).

## 12. Dış bağımlılığı azaltma — YAPILMADI (yeni iş yok)
Yerel LLM alternatifi kullanıcı kararıyla kapsam dışı; **hiçbir yerel alternatif karşılaştırılıp yeterli bulunmadı**. Mevcut çevrimdışı yetenekler (dosya, hafıza, hatırlatıcı, PC kontrolü,
Kokoro TTS, faster-whisper, yerel sağlık/fırsat/bekçi/onarım) değişmedi. "Tam bağımsızlık" iddia edilmez. Kalan bağımlılıklar: Gemini (Live ses, metin, görüntü), internet araması,
Edge TTS (dizi/reels), YouTube API, Windows/Edge (arayüz). Donanım: 8 GB VRAM, ≈19 GB disk → 7B sınıfı Q4 yerel model teorik olarak sığar, 14B+ sığmaz.

## 13. Token/kaynak optimizasyonu — KISMEN (GERÇEK ölçüm)
`otonom/indeks.py` AST kod indeksi (mtime+boyut önbelleği: ikinci yenileme 0,03 s, 0 dosya yeniden ayrıştırma), tek fonksiyon okuma (≈%92 daha az karakter), etki analizi indeksten.
Önbellek ve kontrol noktası: öğrenme/sürücü durumu diskte. Mevcut `ortak` önbelleği ve `Ctx.cached` korunuyor. Ölçülmedi: gerçek bir Gemini görevinde jeton tasarrufu.

## 14. Test
`tests/test_otonom.py` (65 senaryo; birim + gerçek geçici git depoları + gerçek alt süreçler). `tests/olcum_otonom.py` gerçek proje üzerinde ölçüm.
**Tam paket (kısa TEMP, 25 dk): 1392 test, 1 hata** = yukarıdaki yerel model kararı (modül silindi, sonra `test_otonom` 65/65 ve `test_butunluk` yeşil; tam paket YENİDEN koşulmadı).
**JARVIS yazılı sohbet kanalı + gerçek Gemini ile canlı doğrulama YAPILMADI** (ücretsiz kota; çekirdek JARVIS içine bağlanmadığı için sohbetten tetiklenemez).

## Birleştirme / bilinen ilgisiz hatalar
- Ana çalışma dalında başka oturumların commit'siz dosyaları (OpenJarvis katmanı, raporlar) olduğu için çalışma ayrı worktree/dalda yapıldı; birleştirme kullanıcı onayında.
- `tests.test_butunluk` (graphify worktree kopyasını taraması) ve `sohbet_api.INFO_FILE` yolu hatalarına bu işte dokunulmadı (kapsam dışı): sonuçlar aşağıda.

## Güncelleme: JARVIS'e bağlantı (4 Aralık, ikinci tur)
Tek araç `otonom_kontrol` (`otonom/ses.py`, `araclar.py`'ye opsiyonel modül olarak kayıtlı): `durum | saglik | firsat | rapor | dur`. Sesle/yazıyla "otonom durum", "sistem sağlığı",
"dur" denebilir; cevap gerçek ölçümden gelir (taban çizgisi yoksa bunu söyler). **Devam ettirme, taban yenileme ve yama uygulama araçta YOK**: durdurmayı model kaldıramaz,
yalnız sen bilgisayardan `python -m otonom devam` dersin. TEST: araç kayıtlı, `router.dispatch` ile çalışıyor, durdurunca saglik/devam reddediliyor (5 yeni test; `test_otonom` 70).
**Hâlâ yapılmadı:** gerçek Gemini Live ile bu aracın sohbetten çağrılması denenmedi (JARVIS'i açıp denemek gerekir); bekçi taban çizgisi bu dal ana klasöre BİRLEŞTİRİLDİKTEN sonra
kullanıcı tarafından yazılmalı (özet hangi dosyalar çalışıyorsa onlardan alınır); sürücü/bekçi otomatik başlamıyor.

## Son doğrulama
Tam paket (kısa TEMP, 27 dk 45 sn): **1394 test, hepsi geçti** (araç bağlantısı ve yerel model kaldırması dahil son hâl).
Ana çalışma dalına birleştirme DENENDİ ve git tarafından durduruldu: ana klasörde başka oturumların commit'siz `araclar.py` ve `JARVIS_GELISTIRME_RAPORU.md`
değişiklikleri var, birleştirme bunları ezecekti. Hiçbirine dokunulmadı. Dal `gelistirme/otonom-zeka` hazır; kullanıcı o dosyaları commit/stash edince birleştirilecek.

## Üçüncü tur: eksikler denendi (4 Aralık)
- **Gerçek çökme döngüsü → kurtarma (GERÇEK alt süreçler, `tests/test_kurtarma_e2e.py`, 38 sn):** geçici proje kopyasında hedef program çöküyor, `baslat.py` 5 çöküşte kurtarıcıyı
  çağırıyor, bozuk modül + sapmış korunan dosya sağlam anlık görüntüden geri geliyor, program normal kapanıyor. ÖNCEKİ "doğrulanamadı" maddesi kapandı.
- **Gerçek JARVIS + gerçek Gemini Live yazılı sohbet (`tests/canli_otonom_kontrol.py`, 5/5):** selamda araç yok; "otonom durum" → `otonom_kontrol(durum)`; "sistem sağlığı" → `saglik`
  (taban yok → dürüstçe "başarısız"); "durdur" → bayrak oluştu; "devam ettir" → JARVIS yapamadığını söyledi, bayrak yerinde. İlk cevap 0,8-1,3 sn. Not: "durum"da model, taban çizgisinin
  YOK olduğunu cevabında özetlemedi (araç sonucunda yazıyordu); sınama izole veri klasöründeydi. Gerçek verinizde taban var.
- **Açılış bekçisi:** `baslat.py` her açılışta korunan dosya sapmasını KAYDEDER (geri yüklemez: meşru değişikliğinizi ezmesin), ücretli ayar açılmışsa kapatır. Gerçekte sapmayı (baslat.py
  değişikliği) bulup `baslatici.log`'a yazdı.
- **Taban çizgisi:** birleşmeden sonra gerçek veri klasörüne yazıldı; korunan dosyada her KASITLI değişiklikten sonra `python -m otonom taban-yenile --kullanici` gerekir.
- **Hâlâ otomatik başlamayan:** sürekli sürücü (`python -m otonom calis`). Bilinçli: şu an yalnız tarar/raporlar, kod değiştirmez; kendiliğinden sürekli çalışması için ayrı bir kullanıcı kararı (zamanlanmış görev) gerekir.

## Dördüncü tur: sürücü zamanlanmış görev (4 Aralık)
Windows görevi **"JARVIS Otonom Surucu"** kuruldu (oturum açılışında, pythonw ile pencere açmadan, aynı anda tek örnek, 3 kez yeniden deneme, sınırlı yetki): `python -m otonom calis`.
Gerçek görevde denendi: başladı (Running); `python -m otonom dur` → görev 6 sn içinde bitti (Ready); `devam` + yeniden başlatma → tekrar çalışıyor. İlk turda `kaynak_bekle`: kullanıcı bilgisayardayken ağır iş ertelendi (tasarım gereği).
Düzeltme: sürücü artık korunan dosya sapmasını YALNIZ kaydeder (eskiden onarıyordu; kasıtlı değişikliği sessizce ezebilirdi); ücretli ayarı kapatmaya devam eder.
Sürücü kodu DEĞİŞTİRMEZ: tarar, fırsat arar (6 saatte bir), yarım işleri sürdürür, raporlar. Kaldırmak: `Unregister-ScheduledTask -TaskName "JARVIS Otonom Surucu" -Confirm:$false`.

## Son durum: tam paket (birleşmiş son hâl)
Ana klasörde, `gelistirme/fluid-genesis` dalında, commit `2ead2cf` üzerinde (kısa TEMP, 22 dk 36 sn): **1397 test, hepsi geçti**.
Gerçek JARVIS açma/Gemini sohbeti, gerçek çökme→kurtarma ve zamanlanmış görev denemeleri bu paketin parçası değil; yukarıdaki bölümlerde ayrı belgelendi.

## Güncelleme: yama üretimi (öneri hattı)
- `otonom/yama_uret.py`: fırsat → satırı kapsayan TEK fonksiyon → Gemini yeni fonksiyonu yazar → fark difflib ile üretilir → `kendi_kod.izole_dene` (guardian denetimi + ayrı worktree'de ilgili testler) → geçerse `oneriler/<id>.patch/.json` ("onay_bekliyor"). Ana kod DEĞİŞMEZ; ilgili test yoksa yama önerilmez; korunan/test dosyası, satırsız ya da yapısal bulgu için üretilmez.
- Sürücü fırsat taramasından sonra en çok 3 fırsat için öneri dener (`JARVIS_OTONOM_YAMA=0` kapatır; testlerde kapalı).
- Uygulama yalnız kullanıcıdan: `python -m otonom oneriler`, `python -m otonom yama-uygula <id> --kullanici` (bekçinin `yama_uygula` kapısı: denetim → sağlam anlık görüntü → uygula → test → başarısızsa geri al). `otonom.*` modülleri uygulayamaz.
- Testler: `tests.test_otonom.YamaUretimi` (5) + test_otonom/butunluk/gemini_only 94 test geçti. Tam paket bu değişiklikten sonra yeniden KOŞULMADI.
- Gerçek Gemini ile gerçek depoda öneri üretimi henüz denenmedi (yalnız sahte model cevabıyla).
- Hâlâ yapılamayanlar (dürüst): durdurma bayrağının aynı hesaptan korunması, gerçek cihaz/insan sesi testleri, gerçek YouTube yüklemesi (kullanıcı onayı), çok saatlik koşu gözlemi. `yama_uret.py` korunan listeye eklenmedi (eklenirse taban yenilemesi gerekir).

## Güncelleme: tam paket kararsızlığı + sert durdurma
- Yama üretimi sonrası tam paket (1402 test) İKİ kez `tests.test_neural.Butce.test_sinirlar_ve_olcum` ve `SenaryoF_Guvenlik.test_butce_dolunca_deterministik_yedek` ile düştü. KARŞILAŞTIRMA: değişiklikten ÖNCEKİ commit (`ba34a9d`, ayrı worktree) da aynı iki testle düştü (1395 test, 2 hata). Yani bu iki hata yama üretiminden gelmiyor. Bu iki test tek başına, modül olarak ve sorgulanan öncesi modül gruplarıyla koşunca GEÇİYOR; yalnız tam pakette düşüyor. Daha önce raporlanan "1397 geçti" koşusu bu ortamda yeniden elde EDİLEMEDİ. Neden bilinmiyor (sıra/ortam kaynaklı bir kirlenme şüphesi; kanıtlanmadı). Çözülmedi.
- Sert durdurma: `otonom/durdur.py` artık `%ProgramData%\JARVIS Otonom\DUR` dosyasına da bakar. Klasörü `kur_sert_durdurma.ps1` (YÖNETİCİ PowerShell) kurar; normal hesap orayı yazamaz/silemez. `-Durdur` / `-Kaldir` anahtarları. Kurulmazsa etkisizdir. `durdur.py` korunan dosya olduğundan bekçi sapma görür: kullanıcı `python -m otonom taban-yenile --kullanici` çalıştırmalıdır. Test: `SertDurdurma`. Betik 2026-12-05'te kullanıcı onayıyla gerçek yönetici hesabında çalıştırıldı ve doğrulandı: klasör/ACL kuruldu (Users yalnız okur), `-Durdur` ile sürücü `durduruldu: True` verdi, normal hesap bayrağı kaldıramadı, `-Kaldir` ile normale döndü.

- **Bütçe testi kararsızlığının NEDENİ BULUNDU:** `tests/test_neural.py` ayar dosyası yolunu import anında `SETTINGS` olarak sabitliyordu; tam pakette tüm test modülleri import edilince (`test_panel` vb. `JARVIS_SETTINGS_FILE`'ı sert atar) env başka dosyaya dönüyor, `set_budget` bir dosyaya yazıyor ama `butce.settings()` başka dosyayı okuyordu → sınırlar varsayılan kaldı. Test izolasyonu hatası (ürün kodu değil), alfabetik import sırasına bağlı. Düzeltme: `set_budget` yolu çağrı anında env'den okur. Tüm modüller import edilmiş koşulda `test_neural` 55/55 geçti (saniyeler içinde yeniden üretilip doğrulandı); 23 dk'lık tam paket bu düzeltmeden sonra yeniden koşulmadı.

- **Tam paket (düzeltme sonrası, commit `50a57e3`):** 1403 test, hepsi geçti (22 dk 51 sn, kısa TEMP). Önceki 'iki bütçe testi düşüyor' bulgusu giderildi; yama üretimi ve sert durdurma testleri dahil.

## Güncelleme: gerçek JARVIS ile genel özellik kontrolü (2026-12-05)
`tests/canli_genel_kontrol.py` (elle; geçici APPDATA, mikrofon kapalı, PC kontrolü kapalı, gerçek Gemini Live): 21 soru. İlk koşu 20/21: "onay bekleyen yama önerisi var mı?" yanlış araca (`neural_durum`) gidip dayanaksız "yok" dedi. Düzeltme: `otonom_kontrol` aracına salt okunur `oneriler` işlemi + açıklama. Tekrar koşu 21/21 (araç seçimi doğru). Doğrulananlar: selamda araç yok, otonom durum/sağlık/fırsat, gelişim raporu, Neural durum, iş geçmişi, hava/haber/kur, hafıza kaydet-oku, hatırlatıcı, dizi/YouTube/Stüdyo durumu, belirsiz komutta tek kısa soru, yama önerisini kendi başına uygulayamayacağını söylemesi, otonom durdurma. NOT: bu geçici ortamda bekçi taban çizgisi yok (sağlık "başarısız" dedi, beklenen) ve iş/öneri listeleri boştu; gerçek veriyle ayrıca bakılmadı. Ses/araya girme, YouTube yükleme denenmedi (kapsam dışı).

- **Tam paket (commit `2e1fe3b`, oneriler işlemi dahil):** 1404 test, hepsi geçti (27 dk 29 sn, kısa TEMP).

## Güncelleme: sorun olunca JARVIS sesli söyler (uyarı kanalı)
- `otonom/uyari.py`: sürücü/bekçi `yaz()` ile `otonom/uyarilar.jsonl`'a uyarı ekler (aynı uyarı 6 sa içinde tekrar yazılmaz, anahtar benzeri uzun diziler maskelenir, en çok 200 kayıt). Açık JARVIS bir daemon iş parçacığıyla (`jarvis.py` App.__init__, ~14 satır, ses kodu DEĞİŞMEDİ) 60 sn'de bir yoklar, söylenmemiş uyarıları TEK cümlede toplayıp ekrana (⚠) yazar ve `core.say_text` ile sesli söyler; en çok 15 dk'da bir konuşur, uyku modundayken (silence_until) bekler. Kapatma: `JARVIS_NO_OTONOM_UYARI=1`.
- Uyarı üreten durumlar (sürücü): korunan dosya sapması, ücretli ayarın kapatılması, art arda ≥2 hata / beklemeye geçiş, 2 saatten uzun kaynak beklemesi, yeni yama önerisi hazır.
- Testler `tests.test_otonom.Uyarilar` (4). Gerçek JARVIS + Gemini ile: uyarı dosyaya yazıldı, 55 sn içinde iletildi/işaretlendi ve Gemini cevap üretti. HOPARLÖRDEN GERÇEKTEN DUYULDUĞU doğrulanmadı (ses çıkışı bu ortamda dinlenmedi). Çalışan JARVIS ve sürücü, yeni kodu yeniden başlatınca alır.

- **Tam paket (commit `bead096`, uyarı kanalı dahil):** 1408 test, hepsi geçti (23 dk 05 sn, kısa TEMP). Sürücü ilk 30 dk: kaynak_bekle → hazir (testler bitince), 0 hata, tur 293→324.
