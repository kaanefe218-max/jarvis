# JARVIS — Yetenek Envanteri (otomatik üretildi: `python -m neural.zeka`)

Ölçüm: 2026-11-27 03:38. Ajan eylemi: 52, sesli araç: 106, ücretsiz API: 16.

## Çalışma modları (otomatik seçilir)

- **FAST**: basit istek, ajan sistemi çalışmaz, Gemini Live doğrudan cevaplar
- **DEEP THINKING**: planlama, paralel araştırma, çapraz doğrulama, alternatif kaynak, atıflı sentez
- **MULTI-AGENT**: birden çok departman koordineli/paralel çalışır
- **AUTONOMOUS EVOLUTION**: kendi yazılımını analiz eder, izole geliştirir, test eder, onaya sunar

## V9 bileşenleri

| Bileşen | Uygulama | Durum |
|---|---|---|
| Agent Orchestrator | `neural.motor.Engine` — Görev DAG'ı, ajan seçimi, paralel/sıralı yürütme, ajanlar arası aktarım | çalışıyor |
| Task Manager | `neural.motor.Task` — Kalıcı görev kuyruğu, öncelik, duraklat/devam/iptal/acil durdurma | çalışıyor |
| Tool Router | `api_ag.call` — Yetenek → uygun API seçimi, yedek kaynak; Gemini Live araçları router.dispatch | çalışıyor |
| Model Router | `modeller.text_models` — Gemini metin modelleri: en iyi → hızlı yedek, hata veren model soğuması | çalışıyor |
| Memory Manager | `neural.ortak.Memory` — Ajan ortak hafızası (kapsamlı); kullanıcı hafızası bellek.db (FTS5) | çalışıyor |
| Context Manager | `neural.zeka.fit_context` — Ajan istemlerinde bağlam sınırı; sesli oturumda Live bağlam sıkıştırma | çalışıyor |
| Permission Manager | `neural.guvenlik.check` — BACKEND izin politikası, onay kuyruğu, korunan dosyalar | çalışıyor |
| Event Bus | `neural.olay.Bus` — Gerçek olaylar (SQLite + canlı abonelik), trace/span kimlikleri | çalışıyor |
| API Registry | `api_ag.REGISTRY` — Ücretsiz API kaydı: belge, lisans, kota, kimlik doğrulama, sağlık | çalışıyor |
| Knowledge Base | `neural.ortak.KINDS` — Doğrulanmış bilgi, çözüm, deneyim kayıtları (kaynak + güncellik) | çalışıyor |
| Evaluation Engine | `studyo_kalite.check_video` — Çıktı/kalite denetimi: video teknik + slayt + monoton ses/robotik motor + montaj + karakter kilidi | çalışıyor |
| Error Recovery Engine | `neural.onarim.Incidents` — Yeniden deneme, alternatif yöntem, kendini onarma, geri alma | çalışıyor |
| Budget Manager | `neural.butce.Budget` — 0 TL ücretli bütçe, Gemini günlük/görev sınırı, kota beklemesi | çalışıyor |
| Resource Manager | `neural.zeka.resources_ok` — Ağır adımdan önce RAM/disk denetimi; yetmezse sıraya alır | çalışıyor |
| Audit Logger | `neural.denetim.Audit` — Ekle-yalnız, zincirli denetim günlüğü (onay, engel, kod aktarımı, acil durdurma) | çalışıyor |
| Checkpoint Manager | `neural.motor.Engine.resume` — Adım çıktıları diske; yeniden başlatmada kaldığı yerden | çalışıyor |

## Ajanlar (23 birim)

| No | Ajan | Departman | Eylemler | Araç yetkileri |
|---|---|---|---|---|
| core | JARVIS Core | Core | — | gemini, ortak_hafiza, hafiza_ara |
| a01 | İnternet Araştırma Uzmanı | arastirma | arastirma_plani, kaynak_topla, sentez | web_ara, gemini, ortak_hafiza, hafiza_ara |
| a02 | Trend Analiz Uzmanı | arastirma | trend_tara, viral_brief | haber, viral_analiz, yt_referans, api_teknoloji, ortak_hafiza |
| a03 | Bilgi ve Kaynak Doğrulama Uzmanı | arastirma | ansiklopedi_tara, ek_dogrulama, kaynak_dogrula, veri_cikar | api_bilgi, ortak_hafiza |
| a04 | Teknoloji Araştırma Uzmanı | arastirma | api_kesif, api_ozeti, cozum_arastir, cozum_arastirma, teknoloji_tara | api_teknoloji, api_bilim, api_kesif, ortak_hafiza |
| a05 | YouTube Yönetim Uzmanı | studyo | dizi_baslat, uretim_plani, yayin_hazirligi | ortak_hafiza, reels_durum, yayin_paketi, yayin_baslat, dizi_uretim |
| a06 | Hikâye ve Senaryo Uzmanı | studyo | senaryo | senaryo_yaz, viral_analiz, ortak_hafiza |
| a07 | Video ve Animasyon Uzmanı | studyo | video_kurgu | video_kodla, cikti_dogrula |
| a08 | Seslendirme ve Montaj Uzmanı | studyo | seslendirme | seslendir, cikti_dogrula |
| a09 | Görsel Tasarım Uzmanı | studyo | gorsel_bul | foto_bul |
| a10 | Piyasa ve Ekonomi Analisti | finans | finans_ozeti, finans_plani, piyasa_verisi | kur, hisse, altin, api_ekonomi, ortak_hafiza |
| a11 | Kripto Analiz Uzmanı | finans | kripto_verisi | kripto_veri, kur, altin, api_ekonomi |
| a12 | Finansal Risk Analisti | finans | risk_analizi | kripto_veri |
| a13 | Hata Tespit ve Onarım Uzmanı | yazilim | evrim_oncelik, gelistirme_plani, kayit_taramasi, log_analizi, onarim_ozeti, onarim_plani, saglik_ozeti | log_oku, kod_oku, ortak_hafiza |
| a14 | Kod Geliştirme Uzmanı | yazilim | aktarim, calisma_kopyasi, duzeltme | git_calisma_kopyasi, gemini, kod_aktar |
| a15 | Yazılım Mimarı | yazilim | kod_analizi, kok_neden | log_oku, kod_oku |
| a16 | Sistem Optimizasyon Uzmanı | yazilim | performans_analizi, temel_olcum | log_oku, test_calistir, pc_durum |
| a17 | Sonuç ve Kalite Doğrulama Uzmanı | kalite | cikti_denetimi, kalite_karari | cikti_dogrula, ortak_hafiza |
| a18 | Yazılım Test Uzmanı | kalite | api_testi, entegrasyon_testi, hizli_test, izole_test | test_calistir, kod_geri_al, api_saglik |
| a19 | Güvenlik Denetim Uzmanı | kalite | bagimlilik_denetimi, diff_denetimi | kod_oku, api_guvenlik |
| a20 | Görev Yönetim Uzmanı | operasyon | rapor | ortak_hafiza, rapor_yaz |
| a21 | Bilgisayar ve Araç Kontrol Uzmanı | operasyon | pc_durumu | pc_durum, api_saglik |
| a22 | Hafıza ve Deneyim Yönetim Uzmanı | operasyon | deneyim_kaydi, deneyim_oku | ortak_hafiza, hafiza_ara, deneyim_yaz |

## Ücretsiz API ağı

| API | Kategori | Yetenek | Lisans / ticari | Kota | Kimlik |
|---|---|---|---|---|---|
| [Wikipedia (MediaWiki + REST)](https://www.mediawiki.org/wiki/API:Main_page) | arastirma | ansiklopedi | İçerik CC BY-SA 4.0 (atıf + aynı lisans) / Serbest (CC BY-SA koşullarıyla) | Kibar kullanım; uygulamayı tanıtan User-Agent; ≤200 istek/sn (REST) | yok |
| [Hacker News (Algolia arama + resmî Firebase API)](https://github.com/HackerNews/API) | haber | teknoloji_haber | Kullanıcı içeriği; bağlantı ve başlık gösterimi / Belirtilmemiş (yalnız başlık+bağlantı kullanılır) | Resmî API: 'şu an hız sınırı yok'; Algolia arama ≈10.000 istek/saat/IP | yok |
| [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | bilim | bilim_makale | Üst veri CC0 1.0 (makalelerin kendi lisansı ayrı) / Serbest; 'arXiv'e teşekkür' atfı istenir | 3 saniyede en fazla 1 istek, tek bağlantı | yok |
| [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | bilim | bilim_makale | Üst veri büyük ölçüde serbest (gerçekler) / Serbest | Genel havuz; 429 görülürse geri çekil | yok |
| [OpenAlex](https://docs.openalex.org/) | bilim | bilim_makale | Veri CC0 / Serbest | Anahtarsız: IP başına PAYLAŞILAN küçük günlük bütçe (canlı cevap 'notice' alanında söylüyor) | yok |
| [GitHub REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) | yazilim | kod_deposu, kod_sorun | Depo içerikleri kendi lisanslarında / GitHub Hizmet Şartları | Anahtarsız 60 istek/saat/IP (arama ayrıca dakikada 10); jetonla 5000/saat | istege_bagli:github |
| [Stack Exchange API (Stack Overflow)](https://api.stackexchange.com/docs/throttle) | yazilim | hata_cozumu | İçerik CC BY-SA (2018 sonrası 4.0) / Serbest (CC BY-SA koşullarıyla) | Anahtarsız IP başına günlük 300 istek; 'backoff' alanına uyulmalı | yok |
| [OSV.dev (açık kaynak güvenlik açığı veritabanı)](https://google.github.io/osv.dev/api/) | yazilim | guvenlik_acigi | Kayıtlar CC-BY 4.0 / CC0 / MIT (kaynağa göre) / Serbest | SSS: 'şu an API'de sınır yok'; cevap ≤32 MiB | yok |
| [Dünya Bankası Göstergeler API](https://datahelpdesk.worldbank.org/knowledgebase/topics/125589) | veri | ekonomi_gosterge | CC BY 4.0 (ticari kullanım serbest, atıf) / Serbest (atıf) | Belgelenmiş sınır yok; kibar kullanım | yok |
| [Frankfurter (merkez bankası kurları)](https://frankfurter.dev/) | finans | doviz | Açık kaynak; kaynak merkez bankaları / Serbest | Anahtar gerekmez, belgelenmiş sınır yok | yok |
| [CoinGecko (anahtarsız genel API)](https://docs.coingecko.com/) | finans | kripto_fiyat | Atıf zorunlu: 'Data provided by CoinGecko' / Genel API ticari olmayan kullanım | Anahtarsız ≈5-15 istek/dk (yoğunluğa göre) | istege_bagli:coingecko |
| [Open-Meteo (hava tahmini)](https://open-meteo.com/en/terms) | hava | hava | Veri CC BY 4.0 / YALNIZ ticari olmayan kullanım (ticari = ücretli plan) | Günde <10.000, saatte 5.000, dakikada 600 | yok |
| [Nominatim (OpenStreetMap yer arama)](https://operations.osmfoundation.org/policies/nominatim/) | harita | geokod | ODbL 1.0 (© OpenStreetMap katkıcıları) / Yoğun/ticari kullanım yasak; uygulamayı tanıtan User-Agent şart | Mutlak üst sınır saniyede 1 istek | yok |
| [Nager.Date (resmî tatiller)](https://date.nager.at/Api) | otomasyon | tatil | MIT (açık kaynak) / Serbest | Belge: 'hız sınırı yok, sınırsız sorgu' | yok |
| [Open Library (kitap/eğitim)](https://openlibrary.org/developers/api) | egitim | kitap | Üst veri büyük ölçüde açık / Toplu/yüksek trafikli ticari kullanım için döküm | Uygulamayı tanıtan User-Agent ile 3 kat sınır; toplu erişim için döküm | yok |
| [public-apis listesi (GitHub)](https://github.com/public-apis/public-apis) | otomasyon | api_kesif | MIT / Serbest | Ham dosya; günde birkaç okuma yeter | yok |

## Sesli araçlar (Gemini Live)

`add_event`, `add_note`, `center_map`, `confirm_action`, `control_media`, `crypto_lookup`, `daily_brief`, `delete_note`, `dizi_ac`, `dizi_bolum`, `dizi_devam`, `dizi_durum`, `dizi_iptal`, `dizi_ogren`, `dizi_olustur`, `dizi_yayinla`, `forget`, `get_gold`, `get_news`, `get_rates`, `get_stock`, `get_weather`, `kanal_uret`, `list_events`, `list_notes`, `list_reminders`, `list_timers`, `make_reels`, `make_shorts`, `make_shorts_from_file`, `memory_manage`, `memory_save`, `memory_search`, `neural_ac`, `neural_durum`, `neural_gorev`, `neural_kontrol`, `open_app`, `open_map`, `open_website`, `panel_open`, `pc_app`, `pc_browser`, `pc_clipboard`, `pc_command`, `pc_do`, `pc_files`, `pc_input`, `pc_screenshot`, `pc_spotify`, `pc_status`, `pc_volume`, `pc_window`, `project_update`, `reels_cancel`, `reels_open_folder`, `reels_status`, `remember`, `research_start`, `screen_look`, `set_reminder`, `set_timer`, `shorts_cancel`, `shorts_status`, `studio_analyze`, `studio_cancel`, `studio_captions`, `studio_make`, `studio_open`, `studio_open_folder`, `studio_render`, `studio_restore`, `studio_settings`, `studio_status`, `studio_yt`, `studio_yt_open`, `sys_info`, `task_manage`, `viral_analyze`, `where_am_i`, `yt_altyazi_yukle`, `yt_analitik`, `yt_baglan`, `yt_en_iyi`, `yt_envanter`, `yt_gorsel`, `yt_kanal_durum`, `yt_kanal_kur`, `yt_kanal_olustur`, `yt_kanal_uygula`, `yt_liste`, `yt_oneri`, `yt_panel`, `yt_proje`, `yt_studio`, `yt_video_sil`, `yt_video_yonet`, `yt_videolar`, `yt_yayin`, `yt_yayinla`, `yt_yorum_cevapla`, `yt_yorum_taslak`, `yt_yorum_yonet`, `yt_yorumlar`, `yt_yukle`, `zoom_map`
