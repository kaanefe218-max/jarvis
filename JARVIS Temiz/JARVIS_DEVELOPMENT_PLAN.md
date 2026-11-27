# JARVIS — Geliştirme Planı ve Boşluk Analizi (MASTER DEVELOPMENT PROTOCOL V9)

Tarih: 2026-11-27 · dal `gelistirme/yeni-ozellikler` · başlangıç commit `36cb74b` · geri dönüş etiketi `geri-donus-master-v9-oncesi`.
Başlangıç durumu: tam test paketi **1119 test, hepsi geçti (19 dk 21 sn)**. Donanım: 12 çekirdek CPU, NVIDIA 8 GB VRAM (paylaşımlı),
disk %96 dolu (≈19 GB boş). Python 3.13 (`..\JARVIS V3 gelistirme\sistem\.venv`).

Kural: çalışan sistemi yeniden yazma; yalnız eksikleri tamamla. Gemini Live ses kodu (`Speaker`, `BargeDetector`, `BargeGate`,
`Core.live_config`, `Core._session`), ana ekran ve çekirdek DEĞİŞMEDİ (hash testi yeşil). Ek bütçe 0 TL, ağır bağımlılık yok.

## 1. Boşluk analizi (şartname maddesi → başlangıçta → bu oturumda)

Durum: **VAR** (kanıtıyla mevcut) · **KISMEN** · **YOK**.

### Özellik 1 — Neural System (22 ajan + Core)
| Madde | Başlangıç | Kanıt | Bu oturumda |
|---|---|---|---|
| 23 birim, 6 departman, sayılar 4/5/3/4/3/3 | VAR | `neural/kayit.py` | — |
| Roller şartnameyle birebir | **KISMEN** | Teknoloji araştırma, YouTube yönetim (Stüdyo'da), sistem optimizasyonu, yazılım test (Kalite'de), bilgisayar/araç kontrol, hafıza/deneyim yönetim YOKTU; yerlerinde Veri Analisti, Yayın/İşlem (Operasyon'da), Test (Yazılım'da), Raporlama vardı | Roller şartnameye hizalandı (ID ve ekran yerleşimi aynı); `kayit.SPEC_ROLES/ROLE_OF` + test `AjanListesiSartname` |
| Her ajanın gerçek görevi | KISMEN | a04/a16/a21/a22'nin şartnamedeki işi yoktu | 22 ajanın her birinin en az bir GERÇEK eylemi var (test), Operasyon ajanları Live araçlarına bağlandı (pc_* → a21, hafıza → a22) |
| Görev motoru, DAG, paralel, checkpoint, onay/kota/iptal/acil durdurma | VAR | `motor.py`, `test_neural` | — |
| 3B arayüz, gerçek olaylı damarlar, ajan/damar kartı, geçmiş/tekrar oynatma | VAR | `neural/web/`, `kopru.py` | Görev kartı ve geçmişte V9 modu; Sağlık sekmesinde 16 bileşen, API ağı, denetim zinciri, proaktif uyarılar |
| Çelişki değerlendirme | **YOK** | yalnız ortak öğe sayımı | `ajanlar.contradictions` (aynı bağlam + birim, farklı alan adlarında belirgin farklı sayı) → güveni düşürür, uyarı |

### Özellik 2 — Universal API Network
| Madde | Başlangıç | Bu oturumda |
|---|---|---|
| Anahtar kataloğu (DPAPI), doğrulama | VAR (`anahtarlar.py`, `anahtar_dogrula.py`) | — |
| Merkezi API Registry | **YOK** | `api_ag.py`: 16 API, her birinde resmi belge, lisans, ticari kullanım, kota, kimlik doğrulama, belgenin nasıl doğrulandığı |
| Tool Router (yetenek → uygun API, yedek) | **YOK** (her modül kendi servisini çağırıyordu) | `api_ag.call(yetenek)` + `suggest(metin)`; 15 yetenek; ajanlara araç grubu olarak (api_bilgi/bilim/teknoloji/ekonomi/guvenlik/kesif/saglik) |
| Önbellek, yeniden deneme, kota, devre kesici, internet kesintisi | KISMEN (modül bazında) | Router'da merkezî: TTL önbellek, 0,6/1,5 sn yeniden deneme, 429/401/art arda hata devre kesici, en az istek aralığı, kalıcı günlük sayaç, "bağlantı yok" güvenli durma |
| public-apis'ten seçim + gerçek bağlantı testi | **YOK** | 13 yeni API seçildi (hepsi public-apis listesinde), 16/16 canlı test geçti; `api_kesif`: listeyi okuyup anahtarsız+https adayları süzer, otomatik EKLEMEZ |
| Ücretli API otomatik devreye girmez | VAR (butce) | Router da 0 TL bütçede ücretli kaydı atlar (test) |

### Özellik 3 — Autonomous AI Studio
| Madde | Başlangıç | Bu oturumda |
|---|---|---|
| Shorts/Reels/günün videosu, onaylı yayın, dizi stüdyosu, Series Bible (karakter kilidi), izleyici dersleri | VAR (`studio/`, `reels*.py`, `dizi/`, `yt_yayin.py`) | Video motoru yeniden YAZILMADI |
| Neural Stüdyo departmanına bağlılık | KISMEN (aşamalar izleniyordu) | Rol eşlemesi şartnameye göre (a05 YouTube, a06 senaryo, a07 video/animasyon, a08 ses/montaj, a09 görsel); Live `dizi_*`/`yt_*` → a05 |
| Kalite kapısı: slayt gibi video, robotik ses, karakter tutarlılığı, montaj | KISMEN (teknik doğrulama + dizide dikkat puanı) | `studyo_kalite.check_video` (ölçerek): hareket enerjisi, perde oynaklığı, LUFS, ortada sessizlik, Bible kilidi; Reels/Studio/Dizi bitince Neural'da a17 adımı olarak çalışır |
| Kalıcı stüdyo hafızası (başarılı/başarısız içerik) | KISMEN (dizi başına Bible) | `studyo_hafiza.py`: tüm üretimlerin ölçülmüş sonucu + dersler; dizi senarist istemine "STUDIO QC LESSONS" olarak girer; a22 ortak hafızaya "deneyim" yazar |
| SDXL/ComfyUI/Wan | YOK (onay bekliyor; 8 GB VRAM, disk %96) | Değişmedi: indirme kullanıcı onayı ister |

### Özellik 4 — Self-Evolution
| Madde | Başlangıç | Bu oturumda |
|---|---|---|
| Hata → izole git kopyası → test → diff denetimi → onay → `git apply` | VAR (`onarim.py`) | — |
| Kaynak kodu / kayıt / performans / bağımlılık analizi, önceliklendirme | **YOK** | `neural/evrim.py` (kod ÇALIŞTIRMADAN AST analizi, jarvis.log imzaları, performans.jsonl p95/hata oranı, OSV ile paket açığı) + `prioritize` |
| Güvenilir kaynaklardan çözüm araştırma | **YOK** | Stack Overflow / GitHub (API ağı; yalnız başlık+bağlantı, kod çalıştırılmaz) |
| Başlangıç vs yeni performans | **YOK** | `temel_olcum` (yamadan önce aynı testler) → `izole_test` önce/sonra hata sayısı + süre |
| Entegrasyon sonrası test + güvenli geri dönüş | **YOK** | `entegrasyon_testi`: ana ağaçta test, başarısızsa OTOMATİK `git apply -R`; elle geri alma `neural_kontrol geri_al` (onaylı) |
| Deneyim hafızası | KISMEN (yalnız başarılı çözüm) | Başarısız/geri alınan denemeler "deneyim" kaydı; aynı hatalı öneri tekrarlanmaz (istemine eklenir) |
| Doğal dil → yazılım görevi, yetenek envanteri | **YOK** | `evrim.instruction_to_task`, `zeka.capabilities` (+ `JARVIS_CAPABILITY_REGISTRY.md`) |
| Güvenlik katmanı ayrı, Self-Evolution değiştiremez | KISMEN | Korunan dosyalar genişletildi: motor (acil durdurma), kayit (izinler), ajanlar (Ctx.tool), denetim, evrim, plan, ses, zeka, api_ag, yt_yayin + mevcutlar; günde ≤4 evrim görevi |

### Özellik 5 — Advanced Intelligence Engine V9
| Madde | Başlangıç | Bu oturumda |
|---|---|---|
| Dört mod (FAST/DEEP/MULTI/EVOLUTION) + otomatik seçim | **YOK** (11 ince muhakeme modu vardı) | `zeka.select_mode` her plana gerekçesiyle; olay/rapor/arayüz/sesli cevapta görünür |
| 16 bileşen | KISMEN (çoğu vardı, adsız) | `zeka.COMPONENTS` + öz denetim; eksik olanlar eklendi: **Tool Router + API Registry** (`api_ag`), **Audit Logger** (`denetim.py`, zincirli), **Resource Manager** (ağır adım RAM/disk kapısı), **Context Manager** (ajan istemi sınırı), **Evaluation Engine** (video) |
| Proaktif uyarı | YOK | `zeka.warnings` (disk, bellek, kota, bekleyen onay, açık hata, devre dışı API) |
| LangGraph/MCP/Playwright/Qdrant/Docker/OpenTelemetry/Ollama | Değerlendirildi (CLAUDE.md) | Yine EKLENMEDİ (ağır/gereksiz; Ollama "yalnız Gemini" kararına aykırı); Docker Windows'ta kurulu değil → izolasyon git çalışma kopyası + ayrı süreç |

## 2. Entegrasyon sırası (uygulanan)
1. Analiz + yedek etiketi + başlangıç testleri (1119 OK).
2. V9 ortak katman: modlar, bileşenler, denetim günlüğü, kaynak yöneticisi, bağlam sınırı, çelişki tespiti, korunan dosyalar.
3. 22 ajanın şartnameye hizalanması + eylemlerin taşınması + Live araç eşlemesi.
4. API Ağı (kayıt, yönlendirici, 16 API canlı test, keşif) → ajan araçları ve şablonlar.
5. AI Studio: kalite kapısı + stüdyo hafızası + üretim bitiş bildirimi → Neural adımları.
6. Self-Evolution tam döngü.
7. Arayüz (mod, Sağlık sekmesi) + sesli araçlar (gelişim/uyarı/apiler, geri al).
8. Testler (birim + entegrasyon + canlı) → düzeltmeler → belgeler.

## 3. Özellik anahtarları (her biri bağımsız kapatılır — `ayarlar.json` → `"neural"`)
`api_ag` (API ağı), `kalite_kapisi` (üretim sonrası kalite kapısı + stüdyo hafızası), `oto_onarim` (kod hatasında izole onarım),
mevcut: `gunluk_llm`, `gorev_llm`, `paralel`, `ucretli_tl` (0). Neural tümü: ortam `JARVIS_NO_NEURAL=1`. Hiçbir ajan aracı ayar yazamaz.

## 4. Sıradaki (öncelik sırasıyla)
- Gerçek mikrofonla sesli deneme (kulaklık/hoparlör) — `tests/EVDE_YAPILACAK_TESTLER.md` §6.
- `pip` güncellemesi (OSV: kurulu pip sürümünde 10 bilinen açık; düzeltilen sürüm ≥26.2) — bağımlılık değişikliği, **onay bekliyor**.
- Reels ses seviyesi ≈ −22 LUFS ölçüldü (önerilen −14…−16): Reels kodlamasına loudnorm — ayrı iş (video motoruna dokunur).
- Self-Evolution'da çok dosyalı/özellik ekleme kodu otomatik üretilmez (yalnız görev planı); tek fonksiyon düzeltmesi.
- SDXL/Wan görüntü modeli — onaylı indirme + VRAM ölçümü.
