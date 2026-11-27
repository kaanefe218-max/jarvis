# JARVIS — Geri Alma Rehberi

Kural: kararlı sürüm asla kaybolmaz. Her büyük iş öncesi bir `geri-donus-*` etiketi atılır. Komutlar PowerShell'de, proje klasöründe
(`...\son jarvis\JARVIS Temiz`) çalıştırılır. Geri almadan ÖNCE `git status` ile kaydedilmemiş değişikliklere bak; başka bir
oturumun yarım işi varsa onu kaybetmemek için önce kullanıcıya sor.

## 1. Etiketler (en yeniden eskiye)
| Etiket | Ne zaman | Ne içerir |
|---|---|---|
| `geri-donus-master-v9-oncesi` | 2026-11-27 | MASTER V9 (API ağı, 22 ajan hizalama, Self-Evolution döngüsü, kalite kapısı) ÖNCESİ = `36cb74b` (dizi stüdyosu dahil; 1119 test yeşil) |
| `geri-donus-dizi-studyo-oncesi` | 2026-11-26 | AI Film Stüdyosu (`dizi/`) öncesi |
| `geri-donus-neural-v9-oncesi` | 2026-11-26 | Neural System V9 öncesi (`a25c85b`) |
| `kararli-2026-11-19-otonom` | 2026-11-19 | kullanıcı denemesinden sonraki kararlı sürüm |

Bir dosyayı eski hâline döndürmek (yalnız o dosya):
```powershell
git checkout geri-donus-master-v9-oncesi -- neural/kayit.py
```
Tüm çalışma ağacını o sürüme döndürmeden incelemek (yeni dal; mevcut dal bozulmaz):
```powershell
git switch -c inceleme-v9-oncesi geri-donus-master-v9-oncesi
```

## 2. Özelliği kapatmak (kod geri almadan)
`%APPDATA%\JARVIS Temiz\ayarlar.json` içinde `"neural"` sözlüğü (BOM'suz UTF-8 yaz):
- `"api_ag": false` → Evrensel API Ağı hiç ağa çıkmaz (ajanlar mevcut araçlarla sürer).
- `"kalite_kapisi": false` → Reels/Studio/Dizi bitince Neural kalite kapısı + stüdyo hafızası adımı çalışmaz.
- `"oto_onarim": false` → kod hatasında izole onarım görevi açılmaz.
- Neural sisteminin tamamı: ortam değişkeni `JARVIS_NO_NEURAL=1`.

## 3. Self-Evolution'ın uyguladığı bir düzeltmeyi geri almak
- **Otomatik:** onaydan sonra ana sistemde entegrasyon testi başarısız olursa yama kendiliğinden `git apply -R` ile geri alınır
  (hata kaydı durumu `geri_alindi`, denetim günlüğünde kayıt, deneyim hafızasına "geri_alindi").
- **Sesle:** "son düzeltmeyi geri al" → `neural_kontrol islem=geri_al` → JARVIS onay sorar → "evet" duyulursa geri alır.
- **Elle:** yama dosyası `%APPDATA%\JARVIS Temiz\neural\onarim\<hata-id>.patch`:
```powershell
git apply -R --check "$env:APPDATA\JARVIS Temiz\neural\onarim\hata-XXXXXXXX.patch"
```
```powershell
git apply -R "$env:APPDATA\JARVIS Temiz\neural\onarim\hata-XXXXXXXX.patch"
```
- İzole çalışma kopyaları: `%APPDATA%\JARVIS Temiz\neural\onarim\hata-*` (dal `onarim/hata-*`). Temizlik: `git worktree list`, sonra
  `git worktree remove <yol>` (kalıcı silme sayılır; önce listeyi kontrol et).

## 4. Denetim günlüğünü doğrulamak
`%APPDATA%\JARVIS Temiz\neural\denetim.jsonl` ekle-yalnız ve zincirlidir. Sistem ekranı → Sağlık sekmesinde "Denetim günlüğü: zincir
sağlam" görünür; kopuksa satır numarası yazılır (biri dosyayı elle değiştirmiştir).

## 5. Veri yedekleri
Otomatik günlük yedek: `%APPDATA%\JARVIS Temiz\yedek\otomatik\<tarih>\` (bellek.db, ayarlar, notlar...; API anahtarı yedeklenmez).
Bozuk JSON/DB otomatik karantina + son yedekten geri yükleme (`saglamlik.py`).

## CORE REBUILD (2026-11-27)
- Etiket `geri-donus-core-rebuild-oncesi` (= 877521d): `git checkout geri-donus-core-rebuild-oncesi -- "JARVIS Temiz"`.
- Parça parça: bağlam → `ayarlar.json` `context_trigger_tokens`/`context_target_tokens`; niyet kapısı → `niyet.py` adını değiştir; iş defteri → `isdefteri.py` adını değiştir; rakip aracı → `rakip.py` adını değiştir (hepsi opsiyonel modül, JARVIS açılır).
- `bellek.db` içindeki `jobs` tablosu eski sürümle zararsızdır (eski kod okumaz).
