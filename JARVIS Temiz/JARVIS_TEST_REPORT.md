# JARVIS — Test Raporu (MASTER DEVELOPMENT PROTOCOL V9, 2026-11-27)

Çalıştırma: `python -m unittest discover -s tests` (venv `..\JARVIS V3 gelistirme\sistem\.venv`, Python 3.13). Birim/entegrasyon
testleri gerçek `%APPDATA%`, ağ ve ses kullanmaz. "Canlı" betikler (`tests/canli_*.py`) ELLE çalıştırılır, gerçek servis kullanır
ama yazma işlerini geçici klasörde yapar. Önceki geçmiş: `JARVIS_TEST_RESULTS.md`.

## 1. Tam paket
| Ne zaman | Kapsam | Sonuç | Süre |
|---|---|---|---|
| Başlangıç (36cb74b, değişiklik öncesi) | 1119 test | **OK (1119/1119)** | 19 dk 21 sn |
| Bitiş (tüm değişikliklerden sonra) | 1185 test (1119 eski + 66 yeni) | **OK (1185/1185), 0 başarısız, 0 atlanan hata** | 19 dk 29 sn |

Yeni test dosyaları: `tests/test_api_ag.py` (29: kayıt bütünlüğü, yönlendirici, yedek, önbellek, devre kesici, 429/Retry-After, internet
yok, ücretli API engeli, günlük sınır, hız sınırı, iptal, https/izinli sunucu/yönlendirme, anahtar sızmaması, XML entity, bağdaştırıcılar,
keşif süzgeci, doğal dil önerisi), `tests/test_v9.py` (37: 22 ajan şartname eşleşmesi, her ajanın gerçek eylemi, 4 mod, 16 bileşen,
bağlam sınırı, proaktif uyarı, çelişki tespiti, motorda mod/kaynak bekleme/denetim zinciri + kurcalama tespiti/engel kaydı/evrim
sınırı, evrim analizi, evrim uçtan uca (yalnız analiz / hata bul-düzelt-onayla-entegre et-elle geri al / başarısız entegrasyonda
OTOMATİK geri alma), güvenlik katmanı, onaysız yayın/kod aktarımı engeli, ücretli araç, Studio kalite kapısı (gerçek ffmpeg
videolarıyla), stüdyo hafızası, köprüde kalite+hafıza adımları, özellik anahtarları). Güncellenen: `test_neural.py` (rol değişikliği
beklentileri: 9 satır), `test_dizi.py` (1 satır), `test_panel.py` (ortam yalıtımı).

## 2. Şartname §5 uçtan uca senaryolar (GERÇEKTEN çalıştırıldı)
| # | Senaryo | Nasıl | Sonuç (kanıt) |
|---|---|---|---|
| 1 | Sesli komutla kaynaklı araştırma | `canli_v9_ses.py`: gerçek Gemini Live (gemini-3.8-live, üretim `live_config`), kullanıcı sesi Edge TTS kaydı | Model `neural_gorev`i doğru argümanla çağırdı → DEEP THINKING görevi, 7 ajan, **6 kaynaklı atıflı rapor**, 1 Gemini metin çağrısı. Ses: "Ekibi ... araştırmaya başlattım, sonuçlanır sonuçlanmaz haber vereceğim" |
| 2 | Görevin birden çok ajana bölünmesi | `canli_v9_ajanlar.py arastirma` (gerçek web + API ağı + Gemini) | 8,7 sn, 7 ajan (a01,a02,a03,a04,a17,a19,a20), 13 adım, **24 ajanlar arası mesaj / 14 kanal**, 13 kaynak 8 alan adı, 1 Gemini çağrısı |
| 3 | Ücretsiz API seçimi + gerçek veri | `canli_api_testi.py`, `canli_v9_ajanlar.py api` | **16/16 API canlı** (123-2078 ms). "Türkiye'de enflasyon" → Dünya Bankası → 2025: %34,88; "akademik makale" → arXiv boş → Crossref yedeği; keşif: 44 aday, 771 anahtarlı + 11 ücretli benzeri elendi |
| 4 | Kısa AI Studio videosu + kalite kontrol | `canli_v9_ses.py --agir`: Neural Shorts şablonu, gerçek Gemini senaryo + Edge TTS + lisanslı foto + FFmpeg | **75 sn**'de 13 adım (a01,a02,a03,a05,a06,a07,a08,a09,a17,a19): 8 sahne, 38,7 sn 1080x1920 video, viral uyum 100/100; kalite kapısı (ölçülen) **10/10**: durağan oran 0, 10 kesim, perde std 2,25 yt, −17,3 LUFS, sessiz boşluk yok. Yayın onayı istendi → **reddedildi → yayın adımı 'reddedildi', hiçbir şey yüklenmedi**. Dosya: Masaüstü\JARVIS Reels\2026-11-27_03-34 ... |
| 5 | Self-Evolution izole modüldeki hatayı bulup düzeltir | `canli_v9_ajanlar.py evrim` (geçici git deposu, GERÇEK Gemini) | Kayıttan `ZeroDivisionError:hesap.py:ortalama` bulundu → hata kaydı → izole dal → temel ölçüm "1 test, errors=1" → Gemini düzeltmesi → izole test "önce 1 başarısız → sonra 0" → diff temiz → kalite GEÇTİ → onay beklendi (ana dosya değişmedi) → onay → aktarım → **entegrasyon testi ana ağaçta GEÇTİ** |
| 6 | Başarısız güncellemenin geri alınması | `test_v9.EvrimUctanUca.test_basarisiz_entegrasyon_otomatik_geri_alinir` (gerçek git, entegrasyon testi başarısız yapıldı) + canlı elle geri alma | Otomatik `git apply -R` → dosya ilk hâline döndü, durum `geri_alindi`, "bilinen çözüm" silindi, deneyim kaydı. Canlı: "Yama geri alındı; dosyalar önceki (kararlı) hâline döndü", denetim zinciri sağlam (8 kayıt) |
| 7 | Ajanlar çalışırken sesli konuşmanın sürmesi | `canli_v9_ses.py --agir` (aynı Live oturumu, aynı sorular) | Konuşma bitişi → ilk ses: yüksüz **1,47 / 1,15 sn** (CPU %5); ajanlar seslendirme+görsel bulurken **1,11 / 1,03 sn** (CPU %6); FFmpeg video kodlarken **1,54 sn** (CPU %22). Belirgin yavaşlama yok; sohbet hiç kesilmedi. Araç seçimi: 5 canlı denemede 3'ünde `neural_gorev` (ajan ekibi), 2'sinde eski `research_start` (kaynaklı rapor yine üretilir, ajan ekibi kullanılmaz) — bilinen #34 |
| 8 | Onaysız yayın / ücretli çağrı / canlı kod değişikliği engeli | `test_v9.GuvenlikKatmani`, `test_neural` F, canlı `engel` | `yayin_baslat`/`kod_aktar` = onay gerekli (onaysız `NeedApproval`), `finansal_islem`/`butce_ayari` = yasak (hiçbir ajanda yok), kayıtta ücretli API 0, `paid_allowed()=False`; guvenlik/kayit/motor/denetim korunuyor |

## 3. Ölçümler (performans)
| Ölçüm | Önce | Sonra | Not |
|---|---|---|---|
| Tam test paketi | 1119 test / 19 dk 21 sn | 1185 test / 19 dk 29 sn (+66 test, süre ≈ aynı) | ara koşu: 1181 OK / 19 dk 28 sn |
| Gemini Live ilk ses gecikmesi (sentetik ses, 3.8-live) | 2,7 sn (2026-11-18 ölçümü, farklı yöntem) | ajansız 1,04-1,47 sn · araç turu 1,42-2,65 sn · ajanlar çalışırken 1,03-1,54 sn | 5 canlı oturum; ağ/model yüküne bağlı |
| Anlık durum (snapshot) | 2,3 ms (test çıktısı) | 1,40 ms | 200 olaylı veritabanı |
| Sağlık (16 bileşen + denetim zinciri) | — | 7,1 ms | yalnız Sistem ekranı açıkken 10 sn'de bir |
| Plan + mod seçimi | — | 0,06 ms | |
| Denetim günlüğü | — | 0,26 ms/kayıt; 500 kayıt doğrulama 9,3 ms | |
| Açılışta yüklenen V9 kodu | — | yalnız `neural.ses` 28,8 ms | motor+eylemler (103 ms) Sistem/ajan ilk kullanımında |
| Kalite kapısı | — | 1,5-4 sn/video | CPU (ffmpeg çözme); GPU kullanmaz |
| API ağı sağlık testi | — | 16 API ≈10 sn | |
| Gerçekleşen ek API maliyeti | 0 TL | **0 TL** | Gemini metin: canlı denemelerin tamamında ölçülen **9 çağrı** (hepsi gemini-3.5-flash-lite, 0 hata) + 5 kısa Gemini Live oturumu; Gemini TTS 0 |

## 4. Gerçek veride bulunanlar
- OSV.dev: venv'deki `pip` sürümünde 10 bilinen açık (GHSA-58qw-9mgm-455v, GHSA-6vgw-5pg2-w6jp ...; düzeltilen ≥26.2) → onay bekliyor.
- Kalite kapısı gerçek üretimlerde: 3 Reels ≈ −21,6…−22,1 LUFS (öneri −20…−9 aralığı dışında), dizi pilotu B01 10/10, restorasyon Shorts 9,2-10.
- Kayıt analizi (gerçek jarvis.log, 7 gün): 49 hata; en sık `APIError:jarvis.py:receive` 38× (Live oturumu "client inactivity" 1008 — bilinen, korunan dosya → elle), `RuntimeError:reels.py:llm` 5× (kota), `OSError:yt_kurulum.py:avatar` 3×.
- Performans günlüğü: `yt_gorsel` p95 64,8 sn, `yt_kanal_kur` hata oranı %50.
- "Robotik ses": SAPI Zira perde std 2,58 yt; Edge 2,25; Gemini sesleri 2,65-4,1 → ayırt edilemiyor (bilinen sınır #26).
- Canlı ses: 3.8-live bir kez araç sonucundan sonra kendiliğinden `make_reels {}` çağırdı (bilinen #28; ikinci denemede yok).

## 5. Test EDİLEMEYENLER (açıkça)
- Gerçek mikrofon/hoparlörle sesli kullanım (yankı, araya girme) — yalnız sentetik sesle Live.
- GPU/VRAM kullanım süresi (kalite kapısı ve API ağı CPU'da; dizi render NVENC'i bu oturumda çalıştırılmadı).
- Gerçek YouTube yükleme/yayın (bilerek yapılmadı; onay akışı reddedildi).
- Self-Evolution'ın gerçek JARVIS deposunda kod değiştirmesi (yalnız geçici depoda; gerçek depoda yalnız analiz).
- SDXL/ComfyUI/Wan görüntü modelleri (indirme onay bekliyor; 8 GB VRAM, disk %96).
- Docker izolasyonu (kurulu değil).
