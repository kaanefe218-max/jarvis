# Gece akıcılık raporu (2026-12-06)

Dal: `gelistirme/gece-akicilik` (ana dala BİRLEŞTİRİLMEDİ). Gece hoparlör çalınmadı, YouTube'a yükleme yok, dosya silinmedi, paket kurulmadı.

## Ne değişti
1. **Çekirdek yanıp sönmesi**: düzeltildi (commit f59eed5, PR #1).
2. **JARVIS cümlenin ortasında atlamıyor (daha az)**: sen düşünürken susunca Gemini cümleni bitti sanıp yarım isteğe cevap veriyordu.
   Gerçek Gemini Live ile ölçtüm (sentetik ses, 0,9 ve 1,4 sn duraklama):

   | Sessizlik beklemesi | Bölünen cümle | Cevap gecikmesi |
   |---|---|---|
   | 800 ms (eski) | 8/16 | 1,15 sn |
   | **1200 ms (yeni)** | 4/16 (doğrulama koşusunda yine 4/16) | 1,5-1,6 sn |
   | 1600 ms | 0/16 | 2,1 sn |

   Seçim 1200: bölünme yarıya iniyor, bedeli ~0,4 sn. Hiç bölünme istemezsen `ayarlar.json`'a `"vad_silence_ms": 1600` yaz; eskisi için 800.
3. **Yarım cümleyle video üretimi başlamıyor**: "YouTube kanalım için..." deyip düşünürken model kendiliğinden `kanal_uret` çağırıyordu
   (gerçek Gemini doğrulamasında 2 kez oldu). Yeni üretim kapısı ikisini de engelledi; model artık "hazırlayayım mı?" diye soruyor.
   "Fikir ver", "sence" gibi isteklerde de üretim başlamaz; "hazırla / yap / evet / sen seç" deyince başlar.
4. **"Ajan ekibiyle araştır"** artık her zaman Sistem ekranındaki ajan ekibine gidiyor (eskiden 5'te 2 eski araştırmaya gidiyordu).

## Testler
- Yeni: `tests/test_gece_akicilik.py` (12) yeşil; ses testleri (`test_sesler`, `test_sohbet`) yeşil, ses kodu hash'i bilinçli güncellendi.
- Tam paket: 56 test modülünün hepsi (1450 test) ayrı süreçte yeşil. Tek süreçte koşunca bir Tk kalıntısı süreci düşürüyor (bilinen sorun #56, test ortamı; JARVIS'in kendisini etkilemez).

## Senin denemen gerekenler (gerçek mikrofon)
- Konuşurken "şey..." diye 1-2 sn düşün; JARVIS araya giriyor mu? Giriyorsa `vad_silence_ms` 1600 yap.
- "YouTube kanalım için ... video fikri lazım" de: fikir vermeli, video üretmeye başlamamalı.

## Geri alma
`git checkout fix/akici-konusma` ya da yalnız VAD için `ayarlar.json` → `"vad_silence_ms": 800`.
