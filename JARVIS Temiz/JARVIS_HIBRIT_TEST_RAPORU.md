# Hibrit Claude + EVREN geliştirme sistemi — test raporu (2026-11-28)

Dal: `gelistirme/evren-hibrit` (worktree `C:\Users\kaane\jarvis-calisma\wt-evren`). Geri dönüş etiketi: `geri-donus-evren-hibrit-oncesi` (= 3aadec7).
Ana dala BİRLEŞTİRİLMEDİ (kullanıcı onayı bekliyor).

## 1. Ne kuruldu

| Parça | Yer | Görev |
|---|---|---|
| `evren_api.py` | `%LOCALAPPDATA%\EVREN-Claude\` | EVREN istemcisi. Anahtar DPAPI'den çözülür, hiçbir yere yazılmaz. `free_ok()`: canlı `/v1/models` fiyatı 0 ve `free_until` geçmemişse True, doğrulanamazsa False. |
| `evren_mcp.py` | aynı | MCP sunucusu (stdio, ek paket yok). Araçlar: `evren_sor`, `evren_ajan_baslat`, `evren_ajan_durum`, `evren_kota`, `evren_modeller`. Kayıt: `claude mcp add -s user evren` → `claude mcp list`: **Connected**. |
| `ajan_isci.py` | aynı | Bir EVREN ajanını izole git worktree'de (`evren/<id>` dalı) Claude Code + EVREN modeliyle çalıştırır. En çok 2 ajan aynı anda çalışır. Yoğunluk hatasında, ajan henüz bir şey değiştirmediyse iş 2 kez yeniden denenir. Model dolu olunca `--fallback-model` ikinci modele geçer. |
| `kiyasla.py` → `modeller.json` | aynı | Modelleri gerçek görevlerle kıyaslar, rolleri yazar. MCP, yürütücü ve masaüstü kısayolu aynı rolleri kullanır. |
| `gorev_yurutucu.py` (genişletildi) | JARVIS deposu | Claude limiti → EVREN (yalnız ücretsiz doğrulanırsa) → Claude yenilenince geri dönüş. İzole worktree, doğrulama ve performans kapısı, karar kaydı, `birlestir <id>` (yedek etiketi + merge + başarısızsa `git revert`). |

JARVIS'in arayüzü, çekirdeği, Gemini ses kodu ve çalışan özellikleri DEĞİŞMEDİ: `jarvis.py` ve ses modüllerine dokunulmadı, ses hash testi yeşil.

## 2. Model seçimi (gerçek görevler)

4 sohbet modeli × 9 görev × 1 tekrar, 29 dk. Görevler:
- 6 kodlama görevi: süre ayrıştırma, LRU, topolojik sıralama, eval'siz ifade çözücü, hata düzeltme (satır sarma), Roma rakamları. Her biri gizli testlerle ayrı süreçte sınandı.
- 2 analiz görevi: kayıt analizi ve metin soruları, kesin cevaplı.
- 1 araç seçme görevi.

| Model | Kod | Analiz | Araç | Toplam | Medyan | API/kapasite hatası |
|---|---|---|---|---|---|---|
| **deepseek-v4.1-flash** | 6/6 | 2/2 | 1/1 | **9/9** | **41 sn** | 0 |
| glm-5.3 | 5/5 | 2/2 | 1/1 | 8/8 | 52 sn | 1 (503 "model dolu") |
| qwen3.8-flash-next | 5/5 | 2/2 | 1/1 | 8/8 | 220 sn | 1 (zaman aşımı) |
| gemma-4-31b | 5/6 | 2/2 | 1/1 | 8/9 | 68 sn | 0 |

Roller: ajan, kod ve araştırma için **deepseek-v4.1-flash**, yedek için **glm-5.3**, hızlı arka plan işi için **gemma-4-31b**.

**Sınır:** her görev 1 kez çalıştı (model başına 9 ölçüm), yani istatistiksel güç düşük. API hataları başarı oranına sayılmadı, ayrı sütunda gösterildi.

## 3. Testler ve sonuçları

| # | Test | Nasıl | Sonuç |
|---|---|---|---|
| 1 | Yürütücü birim testleri | `tests/test_gorev_yurutucu.py`. Sahte CLI kullanılıyor; eski 8 test EVREN kapalıyken birebir eski davranışı sınıyor. | **18/18 geçti** |
| 2 | Kota dolması → EVREN → Claude'a dönüş, gerçek EVREN | `tests/canli_hibrit_gecis.py`. Claude simüle, EVREN gerçek: gerçek model, gerçek Claude Code, gerçek kod ve testler. | **Geçti** (2. koşu): `claude:devam → claude:limit → evren(slugify'ı gerçekten düzeltip commit etti) → evren:yoğunluk → claude(devir notunu aldı, README):tamam` → izole worktree'de 4/4 test geçti, durum `dogrulandi`, ana kopya değişmedi, devir notu Claude'a ulaştı. 271 sn. |
| 3 | Yanlış "TAMAM" engeli | 1. canlı koşu | Model "TAMAM" dedi ama testler kırmızıydı. Doğrulama kapısı bunu yakaladı ve görev bitmiş sayılmadı. |
| 4 | MCP sunucusu, gerçek istemci gibi | `mcp_test.py` (JSON-RPC) | initialize, tools/list (5 araç), kota, modeller: **geçti**. Tehlikeli doğrulama komutu: **reddedildi**. |
| 5 | MCP üzerinden ajan görevi | `evren_ajan_baslat` + `evren_ajan_durum` | 1. koşu: **429** (benim paralel testlerim EVREN'in yoğunluktaki 4 eşzamanlı istek sınırını aştı). Ajan dürüstçe "hata" bildirdi, hiçbir şey değiştirmedi. Düzeltmeden sonra 2. koşu: **geçti**. deepseek 91 sn'de `hesap.py`'yi düzeltti; doğrulama GEÇTİ, bağımsız test GEÇTİ, ana kopya değişmedi. |
| 6 | Ücret koruması | Birim testleri + canlı denetim | Ücretsiz doğrulanamazsa EVREN'e **hiç istek gitmiyor**, kuyruk bekliyor. Bu, geçiş anında ücretsiz dönem bitmiş olsa da geçerli. Canlıda: tüm modeller 0 CR, `free_until 2026-12-01`, bakiye 1010 CR (hiç harcanmadı). |
| 7 | Performans kapısı ve geri alma | Birim testleri | Ölçüm kötüleşince → `reddedildi`, birleştirilmez. Birleşme sonrası ana dalda test bozulursa → `git revert` + `birlesme_geri_alindi`. |
| 8 | JARVIS ile doğrudan konuşma, önce/sonra | `tests/canli_yazili_sohbet.py` (gerçek JARVIS + Gemini Live) | Önce: 6/6, ilk cevap 0,60–1,78 sn. Sonra (dal): **6/6**, 0,74–1,13 sn. **Gerileme yok.** |
| 9 | Tüm JARVIS test paketi | `unittest discover` | Ana kopya: 1247/1247. Dal, 1. koşu: 1256 testte 1 hata (`test_yazili_sohbet`, yük altında bağlantı kesilmesi; tek başına 4/4 koşuda geçti, ana kopyada da geçti). Dal, 2. koşu: **1257/1257 geçti** |
| 10 | Anahtar sızıntısı | 2092 dosya taraması (EVREN klasörü, `~/.claude` oturumları, worktree'ler, test klasörleri) | Düz metin anahtar: **0** |

## 4. Testlerde bulunup düzeltilen hatalar

1. **`rtk` kancası:** genel `rtk hook claude` kancası Bash komutlarını `rtk git ...` biçimine çeviriyordu, bu biçim izin listesine uymuyordu. Bu yüzden yürütücüdeki ajanlar git komutlarını **hiç** çalıştıramıyordu. Bu, EVREN'den bağımsız, yürütücüde zaten var olan bir sorundu. Çözüm: komutların `rtk` önekli hali de izinli.
2. **Yoğunluk:** EVREN yoğun saatte bir hesaba toplam 4 eşzamanlı istek tanıyor (2026-11-28'de ölçüldü). glm-5.3 sık sık 503 "model dolu" veriyor. Çözüm: aynı anda en çok 2 ajan, yeniden deneme ve `--fallback-model`.
3. **Sessiz doğrulama hatası:** çıktı vermeden başarısız olan doğrulama bir sonraki tura aktarılmıyordu. Artık çıkış kodu ve "(çıktı yok)" notu aktarılıyor.
4. **BOM:** MCP sunucusu PowerShell'in eklediği BOM'u ilk mesajda okuyamıyordu. Düzeltildi.

## 5. Desteklenmeyen / doğrulanamayan (gizlenmedi)

- **Claude'un gerçek kotasıyla geçiş test edilmedi.** Bu bilgisayardaki Claude Code CLI'de giriş yok (`claude auth status` → `loggedIn: false`). Yürütücünün Claude tarafı şu an her denemede "giriş yok" görüp görevi **EVREN'e veriyor**. Gerçek Claude'un limit mesajı biçimi de doğrulanmadı. Gerekli: bir kez `claude` → `/login`.
- **Masaüstü uygulamasındaki Opus sohbeti otomatik olarak EVREN'e geçmez.** Claude Code'da desteklenen bir sağlayıcı değiştirme yok. Otomatik geçiş yalnız `gorev_yurutucu` kuyruğuna verilen görevlerde çalışıyor. Etkileşimli oturum için yol: masaüstündeki "EVREN ile devam et" kısayolu.
- **Opus'un MCP araçlarını gerçekten çağırması bu oturumda denenmedi.** MCP sunucusu kayıtlı ve bağlı, ama bu oturum açıldığında yoktu. Yeni bir oturumda görünecek. Araçlar, Opus'un yapacağı çağrıların aynısıyla JSON-RPC üzerinden sınandı.
- **"Claude token tüketimini azaltma" sınırlı ölçüldü.** Bir ajan görevinde EVREN yaklaşık 97 bin token işledi. Claude'a düşen maliyet araç çağrısı ve kısa özet (birkaç KB) oldu. Bunun ne kadar tasarruf ettiği, Claude'un aynı işi kendisi yapsaydı ne harcayacağına bağlı; bu karşılaştırma ölçülmedi. Devretme kuralı CLAUDE.md'de, ama Opus'un bunu ne sıklıkla uygulayacağı garanti değil.
- **Ücretsiz dönem 1 Aralık 2026'da bitiyor.** Sonrasında tüm EVREN yolları kendiliğinden durur. Ücretli kullanım ancak siz `EVREN_PAID_OK=1` ayarlarsanız açılır.
- Kıyaslamada tekrar sayısı 1.

## 6. Kullanım

- Görev ekle: `python gorev_yurutucu.py ekle "başlık" "istem" --dogrulama "<venv python> -m unittest ..."` (git deposunda varsayılan olarak izole çalışır).
- Başlat, izle, durdur: `.\gorev.ps1 baslat | durum | durdur`.
- Birleştir (yalnız siz): `.\gorev.ps1 birlestir -Id <id>`.
- EVREN geçişini kapatmak: `JARVIS_GOREV_EVREN=0`. MCP'yi kaldırmak: `claude mcp remove -s user evren`.
- Yedekler: `%LOCALAPPDATA%\EVREN-Claude-yedek\20261128-0252\` (`.claude.json`, `settings.json`, EVREN klasörü).
