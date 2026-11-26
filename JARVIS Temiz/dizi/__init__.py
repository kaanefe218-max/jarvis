"""JARVIS AI Film Stüdyosu: özgün animasyon dizisi üretimi (Story Intelligence Engine + yerel 2D animasyon motoru).

Katmanlar:
  hikaye   : Story Intelligence Engine (fikir → seçim → evren/karakter → sezon → bölüm senaryosu → psikoloji denetimi → düzeltme)
  bible    : kalıcı Series Bible (karakter görünüşü/sesi/kişiliği, evren, mekân, zaman çizelgesi, sırlar, ipuçları) + tutarlılık denetimi
  promptlar: dinamik prompt kütüphanesi (türe göre uyarlanır, başarı/başarısızlık istatistiği tutar)
  kukla, mekan, render : kodla çizilen karakterler (bölümler arası birebir aynı), parallax mekânlar, kamera, ışık, dudak senkronu
  sesler   : Kokoro (yerel, Apache-2.0) çok sesli İngilizce diyalog + kodla üretilen müzik/efekt + miks
  dikkat   : yayın öncesi TAHMİNİ dikkat puanları, zayıf sahneyi sınırlı sayıda yeniden üretme
  yapim    : yapımcı (kuyruk, kaldığı yerden devam, iptal, Neural ajan ağına canlı bildirim)
  ogren    : YouTube'daki GERÇEK analiz verisinden ders çıkarma (veri yoksa uydurmaz)
Hiçbir şey onaysız yayınlanmaz: yayın mevcut `yt_yayin` onay akışına devredilir.
"""
