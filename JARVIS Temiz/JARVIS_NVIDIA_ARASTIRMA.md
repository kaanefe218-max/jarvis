# NVIDIA Nemotron entegrasyonu — araştırma raporu (2026-12-05)

Durum: **yalnız araştırma**. Kod değişikliği yok. Aşağıdakilerin çoğu ikincil kaynaktır (forum, blog); kesin karar öncesi NVIDIA'nın kendi güncel sayfalarından doğrulanmalıdır.

## Modeller
| Model | Bulgu | Güven |
|---|---|---|
| Nemotron 3.5 Super VL 120B (120B toplam / ~12B aktif MoE, görüntü+metin) | 15 Ekim 2026'da yayımlandı; Hugging Face, OpenRouter, NIM'de; OCR/tablo/grafik güçlü; lisans "OpenMDW" (ticari kullanıma izin veriliyor deniyor) | NVIDIA blogu + ikincil kaynaklar |
| Nemotron 3 Ultra (550B toplam / 55B aktif, hibrit Mamba-Attention, 1M bağlam) | Uzun süreli ajan işleri için; NVIDIA geliştirici blogu ve teknik rapor var; vLLM/Fireworks'te dağıtım var | **build.nvidia.com'da ücretsiz barındırıldığı doğrulanamadı** |
| Nemotron 3 Super 120B-A12B | build.nvidia.com model sayfası ve API referansı var | NVIDIA sayfası |

## Ücretsiz katman (build.nvidia.com)
- Yaklaşık **40 istek/dk** (kullanıcı bildirimi; model ve yoğunluğa göre değişebilir). Kotası dolan kullanıcılar Nemotron'da 429 bildiriyor.
- Kredi sistemi: forumlarda 1000/5000 kredi anlatılıyor, ama NVIDIA personeli kredi sisteminin kalktığını söylemiş. Güncel sınır hesap ayarlarında görünür.
- **Kullanım şartı (kritik):** "API Trial Terms of Service" ikincil kaynaklarda şöyle aktarılıyor: deneme yalnız sınırlı amaçlar içindir, **üretimde kullanılamaz**; üretim için NVIDIA AI Enterprise lisansı gerekir. NVIDIA'nın kendi şart metniyle doğrulanamadı.
- Veri: şartlara göre içerik yalnız hizmeti sunmak için oturum boyunca kullanılır (ikincil kaynak).

## Sonuçlar
1. Modeller gerçek; ama istenen "ücretsiz ve sürekli" kullanım **şartlarca garanti değil**. JARVIS'in kişisel masaüstü kullanımı "üretim" sayılır mı, karar sende; şartları sen okuyup kabul etmelisin.
2. Hesap açma, şartları kabul etme ve API anahtarı almak kullanıcı adımıdır; anahtar API sekmesine girilir (DPAPI).
3. Ücretsiz kota düşük (≈40 RPM) ve değişken: yalnız **yedek sağlayıcı** olarak güvenli; birincil yol yapılmamalı.
4. Ultra için ücretsiz API erişimi doğrulanmadan ona dayalı tasarım yapılmaz; entegrasyon, anahtar alınınca `/v1/models` listesinden gerçekten erişilebilen modellerle yapılmalı.

## Kaynaklar
- https://blogs.nvidia.com/blog/nemotron-3-5-super-vl/
- https://developer.nvidia.com/blog/nvidia-nemotron-3-ultra-powers-faster-more-efficient-reasoning-for-long-running-agents/
- https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3-super-120b-a12b
- https://forums.developer.nvidia.com/t/clarification-on-trial-api-use/334275
- https://forums.developer.nvidia.com/t/api-rate-limit/377629
- https://forums.developer.nvidia.com/t/nvidia-nim-faq/300317

## Karar bekleyenler
- Trial şartlarını okuyup kabul ediyor musun (kişisel kullanım)? Kabul etmezsen entegrasyon yapılmaz.
- NVIDIA hesabı + anahtar: sen alıp API sekmesine girersin.
- Kapsam: yalnız arka plan işleri (canlı ses Gemini'de kalır) ve veri beyaz listesi.
