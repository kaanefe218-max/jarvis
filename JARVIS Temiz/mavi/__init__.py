"""JARVIS Electric Blue OS — Fluid Genesis arayüzü (2026-12-02).

Yeni ana arayüz bir web sayfasıdır (WebGL, 40.000 parçacık); mevcut JARVIS'e ADAPTÖRLER ve tek ortak durum deposu
(`durum.State`) üzerinden bağlanır. Gemini Live ses kodu, ajanlar, hafıza, Studio/Reels, EVREN ve araçlar DEĞİŞMEZ:
bu paket onları yalnızca dinler (olay kancaları) ve arayüzden gelen komutları mevcut işlevlere iletir.

| Dosya | Görev |
|---|---|
| `durum.py`  | Ortak arayüz durumu: Gemini/JARVIS olayları → 13 çekirdek durumu, geçici konuşma satırları, paneller, odak, uyku |
| `halka.py`  | Pure Ring Progress: görev olaylarından toplu halka ilerlemesi (yüzde yazısı YOK, sahte yüzde YOK) |
| `sistem.py` | CPU/RAM/disk/pil ölçümü ve gerçek hava durumu (arka plan iş parçacığı) |
| `tanilama.py` | Açılış tanılaması: paralel, zaman aşımı kontrollü gerçek kontroller |
| `ayarlar_api.py` | Ayarlar: beyaz listeli okuma/yazma, API anahtarları maskeli |
| `sunucu.py` | 127.0.0.1 HTTP + SSE köprüsü (jetonlu), `web/` dosyalarını sunar |
| `komutlar.py` | Arayüz komutları → mevcut işlevler (adaptör) |
| `ses_fx.py` | Özgün arayüz sesleri (enerji uğultusu + kristal çing) — numpy sentezi; web tarafı aynı parametreleri kullanır |
| `pencere.py`| Arayüz sayfasını JARVIS penceresine gömme (Edge/Chrome --app + SetParent) |
| `mini.py`   | Gerçek mini masaüstü çekirdeği (çerçevesiz tkinter penceresi) |
| `uyku.py`   | Uyku modu: düşük kaynaklı uyandırma dinleyicisi mantığı |
"""
