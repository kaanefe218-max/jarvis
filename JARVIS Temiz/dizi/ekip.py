"""Otonom yapım ekibi: 12 uzmanlık, MEVCUT Neural ajanlarına "şapka" olarak eklenir (yeni, çakışan ajan açılmaz).

Ajanlar ortak proje hafızası üzerinden haberleşir: Series Bible (bible.json), bölüm senaryosu, denetim raporu ve kalite raporu dosyaları.
Bir uzmanın çıktısını bir sonraki değerlendirir (senarist → psikoloji uzmanı → senarist düzeltir → yönetmen → ... → kalite → YouTube).
"""
ROLES = {
    "yapimci": ("a05", "Yapımcı (tüm proje)"),
    "trend": ("a02", "Trend analisti"),
    "senarist": ("a06", "Baş senarist"),
    "psikoloji": ("a17", "Hikâye psikolojisi uzmanı (sonuç/kalite doğrulama)"),
    "yonetmen": ("a09", "Yönetmen (sahne planı, anlatım)"),
    "goruntu": ("a09", "Görüntü yönetmeni (kamera, ışık, kompozisyon)"),
    "karakter": ("a09", "Karakter tasarımcısı"),
    "animasyon": ("a07", "Animasyon uzmanı"),
    "ses": ("a08", "Ses yönetmeni"),
    "kurgu": ("a08", "Kurgu/montaj uzmanı"),
    "kalite": ("a17", "Kalite kontrol uzmanı"),
    "youtube": ("a05", "YouTube uzmanı"),
}

FLOW = ["trend", "senarist", "yapimci", "karakter", "senarist", "psikoloji", "senarist", "yonetmen", "ses", "animasyon", "kurgu",
        "kalite", "youtube"]


def describe() -> list[dict]:
    return [{"rol": k, "ajan": v[0], "ad": v[1]} for k, v in ROLES.items()]
