# AI Film Stüdyosu — araç araştırması ve kararlar (2026-11-26)

Donanım (ölçüldü): RTX 4060 Laptop **8 GB VRAM**, 15,7 GB RAM, 12 çekirdek, C: diskinde **~19,7 GB boş**.
Python ortamında torch/diffusers **yok**; onnxruntime yalnız CPU sağlayıcısıyla kurulu.

| Araç | Sürüm/lisans | Bu bilgisayarda | Karar |
|---|---|---|---|
| **Gemini (metin)** | ücretsiz anahtar | flash modeller sık 429/503, `gemini-3.5-flash-lite` cevap veriyor | Hikâye beyni (kullanıcı kararı: tek beyin Gemini). JSON kipinde çağrılıyor. |
| **Gemini (görüntü)** `gemini-*-image` | — | Ücretsiz anahtarda **429 kota = 0** (3 model denendi) | Kullanılamıyor. |
| **Kokoro-82M** (kokoro-onnx) | Apache-2.0 | Kurulu, CPU'da çalışıyor, 54 ses (22'si İngilizce) | **Entegre**: karakter başına kilitli ses. Duygu kontrolü yok (yalnız hız). |
| **FFmpeg** (imageio-ffmpeg) + NVENC | LGPL/GPL derlemesi | Var, NVENC var | **Entegre**: bölüt kodlama, birleştirme, loudnorm, ölçüm. |
| **ComfyUI** | GPL-3.0 (araç); üretilen görüntünün lisansı modele bağlı | Kurulu değil | Henüz eklenmedi: torch (~2,5 GB) + model indirmesi gerekiyor → kullanıcı onayı. |
| **SDXL 1.0** | CreativeML Open RAIL++-M (ticari kullanım serbest, kullanım kısıtlarıyla; model kartından doğrulanmalı) | Model ~6,9 GB; 8 GB VRAM'de fp16 + offload ile çalışabilir (ölçülmedi) | Karakter tutarlılığı için ek olarak IP-Adapter/LoRA gerekir. Disk payı dar. **Onay bekliyor.** |
| **Wan 2.2 TI2V-5B** | Apache-2.0 | Resmi rehber 720p için **24 GB VRAM** diyor; ComfyUI belgeleri ve topluluk 8 GB'ta offload/nicemleme ile çalıştığını söylüyor (resmi değil) | 8 GB dizüstünde 5 sn'lik klip başına çok dakika beklenir. 45 sn'lik bölüm için saatler sürer. Şimdilik **yok**. Gece işi olarak denenebilir (onaylı indirme). |
| **Blender** | GPL | Kurulu değil | 2D cut-out stilimiz için gereksiz. Yok. |

**Seçilen yol (çalışan, 0 TL, yerel):** kodla çizilen 2D cut-out animasyon.
- Karakterler Bible parametrelerinden birebir aynı çizilir, yani karakter tutarlılığı garanti.
- Parallax mekânlar, kamera hareketleri, dudak senkronu (ses zarfı), ışık ve hava efektleri, renk düzenleme var.
- Müzik ve efektler sentezle üretilir. Telif ya da indirme yok.
- Ölçüm: kare başına ≈0,09-0,25 sn, 45 sn'lik bölüm ≈3-5 dk (CPU + NVENC).

**Yapılamayan, gizlenmeyen:**
- Fotogerçekçi ya da difüzyon kalitesinde görüntü yok.
- Fonem tabanlı dudak senkronu yok (sesin enerjisi ve parlaklığından ağız açıklığı ve şekli çıkarılıyor).
- Kokoro'da duygu kontrolü yok.
- "Sonraki bölüme geçiş" YouTube API'de doğrudan metrik değil.

Kaynaklar:
- https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B
- https://docs.comfy.org/tutorials/video/wan/wan2_2
- https://computingforgeeks.com/run-wan-video-generation-locally/
- https://sourceforge.net/mirror/comfyui
- https://tilnote.io/pages/69ecc74f3f95b06dbd908f91
