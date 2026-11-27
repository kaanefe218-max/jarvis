# JARVIS — Test Sonuçları

Çalıştırma: `python -m unittest discover -s tests` (venv: `..\JARVIS V3 gelistirme\sistem\.venv`). GUI testleri ekran dışında açılır; gerçek `%APPDATA%` verisine dokunmaz.

| Tarih | Kapsam | Sonuç | Not |
|---|---|---|---|
| 2026-11-19 | Tam paket (otonom oturum başlangıcı) | 279 test OK (~95 sn) | `c2c16a8` |
| 2026-11-19 | T1 sonrası | 290 test OK | `2313833` |
| 2026-11-19 | T2-T5 sonrası | 326 test OK (~120 sn) | `c4460b8` |
| 2026-11-19 | T8 (v1) + yalıtım düzeltmeleri | 357 test OK (~123 sn) | `390db2f` |
| 2026-11-19 | T6+T7 (+ veri yalıtımı denetimi) | **378 test OK (~125 sn)**; gerçek AppData dizin farkı: değişmedi | son commit |

Elle ölçümler: `tests/holo_performans.py` (ana ekran çizimi eski 6,7 ms → yeni 8,3 ms yüksek / 6,8 ms düşük; panel açılışı ≈55 kare/sn),
`tests/dayaniklilik_soak.py` (4000 kare: RSS 87→91 MB, iş parçacığı/tuval öğesi sabit), `tests/canli_sesli_olcum.py` (canlı model gecikmesi).

Gerçek donanım gerektirip DOĞRULANMAMIŞ olanlar: bkz. `JARVIS_KNOWN_ISSUES.md` ve `tests/EVDE_YAPILACAK_TESTLER.md`.
| 2026-11-27 | MASTER V9 öncesi (36cb74b) | 1119 test OK (19 dk 21 sn) | etiket geri-donus-master-v9-oncesi |
| 2026-11-27 | MASTER V9 sonrası | **1185 test OK (19 dk 29 sn)** | ayrıntı ve canlı senaryolar: JARVIS_TEST_REPORT.md |
