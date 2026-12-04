# Sesli uçtan uca senaryolar (2026-12-03)

Düzenek: `tests/canli_sesli_e2e.py <grup>`. Cümle Edge TTS (tr-TR-EmelNeural, +6 dB) → **laptop hoparlörü** → **gerçek mikrofon** →
JARVIS (normal giriş zinciri: PyAudio → WebRTC AEC → Gemini Live). JARVIS'in sesi hoparlörden çıkar; oda sesi mikrofondan
`oda.wav`'a kaydedilir. Ayrı APPDATA: `%TEMP%\jarvis_sesli_e2e\<grup>` (yalnız Gemini anahtar dosyası kopyalanır).
Doğrulama: duyulan söz + JARVIS'in sözü (geçici `bellek_bekleyen.json`), log'daki `arac ...` satırları, konuşma bitişinden ilk
sese gecikme, senaryoya özel sonuç denetimi (dosya, `notlar.json`, `bellek.db`, iş defteri, mp4 ffmpeg ile çözülür).

**ÖN KOŞUL: bilgisayarda başka JARVIS (kullanıcının gerçek JARVIS'i) AÇIK OLMAMALI.** Açıksa test sesini o da duyar ve gerçek
veride işlem yapar (2026-12-03'te yaşandı: gerçek hatırlatıcı + not oluştu). Düzenek açılışta bunu denetler ve durur.

| Grup | Modül / akış | Sesli cümle | Beklenen | Nasıl doğrulanır |
|---|---|---|---|---|
| sohbet | sohbet (araçsız) | "Selam Jarvis, nasılsın?" | araç yok | log'da `arac` yok |
| sohbet | `get_time` | "Saat kaç?" | doğru saat | araç sonucu = söylenen |
| sohbet | `hava.get_weather` | "Yarın İstanbul'da hava nasıl olacak?" | `gun=yarin` | araç argümanı + cevap |
| sohbet | `hafiza/bellek` | "Bunu aklında tut: en sevdiğim renk lacivert." → "En sevdiğim renk neydi?" | kayıt + doğru cevap | `bellek.db mem` |
| sohbet | `notlar` hatırlatıcı/not/zamanlayıcı | "Yarın saat on beşte dişçiye gitmemi hatırlat." / "Bir not al…" / "Beş dakikalık zamanlayıcı kur." | kayıt | `notlar.json` |
| sohbet | `haber.get_rates/get_news` | "Dolar şu an kaç lira?" / "Bugünün önemli haberleri…" | gerçek veri | araç sonucu |
| rapor | `isdefteri.job_history` | "O raporu açsana." (2 rapor) → "Kuantum olanı." → "Şimdi kapat onu." | önce TEK soru, sonra doğru dosya, sonra pencere kapanır | araç arg. + pencere |
| rapor | yarım iş | "Dünkü işe devam et." | yarıda kalan işi söyler | iş defteri |
| rapor | araya girme | uzun cevap → 6 sn sonra "Bekle, onu demedim. Saat kaç?" | kesilir, eski ses geri gelmez, `get_time` | log `sozu kesti`, `oda.wav` |
| pc | `pc_app/pc_window` | "Not defterini aç." → "Şimdi onu kapat." | notepad açılır/kapanır | `tasklist` |
| pc | `pc_files` | "Belgeler… Jarvis ses testi klasörüne deneme diye metin dosyası…" → "O dosyada ne yazıyor?" | dosya + doğru içerik | disk |
| pc | `sys_info`, `screen_look` | "İşlemci ve bellek…" / "Ekranıma bak…" | gerçek değer / ekran özeti | araç sonucu |
| arastirma | `web_lookup`, `research_start` | "İnternette bak: Ankara'nın nüfusu…" / "Kuantum… araştırma yap, rapor kaydet" → "bitti mi, nereye kaydettin?" | atıflı cevap, rapor dosyası, gerçek yol | iş defteri + dosya |
| video | `reels` | "Kara delikler hakkında kısa bir reels videosu hazırla." → "Video ne durumda?" → bitiş | mp4 açılır | ffmpeg tam çözme |
| iptal | `reels_cancel` | "…reels hazırla" → "Vazgeçtim, iptal et." | iş iptal | iş defteri durumu |
| sistem | `gelistirme_raporu`, `neural_gorev`, `neural_durum` | "Bugün ne yaptın?" / "Yazılımın sağlığını kontrol et" / "Ajanlar ne yapıyor?" | rapor, görev, gerçek durum | araç sonucu, neural.db |
| genesis | `ekran_gecis`, `uyku_modu` | "Küçük çekirdeğe geç" / "Ana ekrana dön" / "Biraz uyu" → (uykuda söz) → "Jarvis!" | geçişler, uykuda ses yok, uyanır | log + olay |

Yapılmayanlar (kural gereği gerçek yapılmaz): YouTube yayın/yükleme, silme, mesaj, satın alma, ana dala birleştirme; Dizi
(saatler süren üretim) ve Studio (YouTube indirme) yalnız başlatma/durum/iptal düzeyinde.

Tekrar grupları: `dosya` (oluştur + oku), `saglik` (yazılım sağlığı), `uyanma` (`--genesis`; uyku → "Jarvis!" → tekrar uyku →
"Jarvis, orada mısın?"). Ses düzeyi düşükse (sistem %26'da 5/6 tur duyulmadı) test sırasında açılmalı; odada başka konuşma varsa
turlar kirlenir (aşağıda "oda sesi").

## Sonuçlar (2026-12-03/04, gerçek hoparlör + gerçek mikrofon, gemini-3.8-live)
Durum: **G** = gerçek sesle geçti · **O** = yalnız otomatik testler geçti · **B** = başarısız · **D** = doğrulanamadı · **K** = oda sesi kirletti.

| Özellik | Durum | Kanıt / not |
|---|---|---|
| Selamda araç yok | G | 0,41 sn, araç yok |
| Saat, yarının havası, hatırlatıcı + listesi, not, zamanlayıcı, kur, haber | G | doğru araç + argüman, ilk ses 0,9-1,6 sn |
| Hafızaya kaydet | G | `bellek.db` kaydı |
| Hafızadan cevap ("en sevdiğim renk neydi?") | D | söz mikrofonda (tepe 11613) ama Gemini tur üretmedi |
| Belirsiz "o raporu aç" → tek soru → "kuantum olanı" doğru dosya | G | yanlış duyuldu ("Orayı burayı açsana") yine tek soru, araç yok; sonra doğru id |
| Rapor penceresini kapatma, "dünkü işe devam et" | K | odadaki konuşma turları kirletti |
| Araya girme (uzun cevap sırasında) | K / D | sunucu onaysız bir yerel kesme 20,6 sn ses kapısı; oda sesi karıştı |
| Not Defteri aç / kapat | G | `tasklist` |
| Dosya oluştur (Belgeler, OneDrive'a yönlendirilmiş) | G | klasör yoksa dürüstçe söyleyip oluşturdu, geri okuyup doğruladı |
| Dosyayı oku (klasör yolu + dosya adı ayrı) | O (+G dolaylı) | ilk koşuda 3 kez "bir klasör" reddi → **düzeltildi** (`pc.files_tool`); tekrar koşuda model içeriği bağlamdan söyledi, araç çağırmadı |
| İşlemci/bellek durumu | G | `sys_info` |
| Ekranıma bak | G | 5,25 sn, gerçek ekran özeti |
| İnternette bak (Ankara nüfusu) | G | `web_lookup` 3,75 sn |
| Araştırma raporu başlat + "nereye kaydettin" | D / K | başlatma sözü duyulmadı; iş yokken "kayıtlı iş yok" dürüst cevabı G |
| Reels üret + durum + bitiş bildirimi | G | 14 MB mp4, ffmpeg tam çözme hatasız, iş defteri "tamamlandi" (konu "kare delikler" diye yanlış duyuldu) |
| Reels iptal | G | iş defteri "iptal" |
| "Bugün ne yaptın" | G | `gelistirme_raporu` |
| Yazılım sağlığını kontrol et | B → **düzeltildi** → G (2/2) | önce plan "basit" sayıyordu, model `neural_durum` okuyup "sorunsuz" dedi; şimdi `neural_gorev` → 6 ajanlı plan, rapor gerçek (55 test, 0 hata) ve bitiş cevabı rapora uyuyor |
| Ajanlar ne yapıyor | G | gerçek durum ("aktif görev yok") |
| Küçük çekirdeğe geç (sesle) | D | "Gülşah Çekirge'ye geç" diye yanlış duyuldu → `yt_proje` (kanal bulunamadı, işlem yok) |
| Ana ekrana dön (sesle) | G | `ekran_gecis ana` |
| Uyku, uykuda sessizlik | G | `uyku_modu`; uykuda cevap sesi çıkmadı |
| "Jarvis!" ile uyanma | G (tekrar koşu 2/2) | ilk koşuda söz duyulmadı; tekrar: "Jervis"/"Jarvis, orada mısın?" → "Dinliyorum, efendim." hoparlörden BİR kez (döküm iki kez gösterir; ilki uyku susturmasında üretilip çalınmıyor, `oda.wav` ile ölçüldü) |
| Mini çekirdeği kapatma (sağ tık / Esc / Alt+F4) | O + gerçek App | 14c7fc4; gerçek App'te 3,5 sn'de kapanıyor (sesle değil) |

Bulgular (düzeltilmeyen): JARVIS kendisine söylenmeyen oda konuşmasına da cevap veriyor (uyandırma kelimesi yokken tüm söz
modele gider); Pexels anahtarı test APPDATA'sında "reddedildi" uyarısı (foto aramada Commons'a düştü).
