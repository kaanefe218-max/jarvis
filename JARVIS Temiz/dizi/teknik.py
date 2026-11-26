"""Hikâye anlatım teknikleri kütüphanesi (Story Intelligence Engine'in "zanaat bilgisi").

Bunlar başarılı dizilerde (Breaking Bad, Squid Game, Lost, Dark...) GÖZLENEN genel anlatım teknikleridir; hiçbir yapımın karakteri,
olay örgüsü ya da diyaloğu kopyalanmaz. Kaynaklar senaryo zanaatının yaygın, kamuya açık ilkeleridir (aşağıda `kaynak`):
  - Hitchcock'un "masanın altındaki bomba" (sürpriz ↔ gerilim, dramatik ironi) açıklaması (Truffaut röportajları, 1966)
  - Trey Parker & Matt Stone'un "ama / bu yüzden" nedensellik kuralı (NYU konuşması, 2011)
  - J.J. Abrams'ın "gizem kutusu" konuşması (TED, 2007)
  - Çehov'un tüfeği (yerleştir → karşılığını ver)
  - Zeigarnik etkisi (bitmemiş iş akılda kalır → açık döngü, bölüm sonu)
  - Breaking Bad pilotu: zaman atlamalı soğuk açılış (sonuçtan başla, "buraya nasıl geldi?"), sıradan insanın ahlaki çöküşü
  - Squid Game: borç baskısıyla gönüllü seçim, kuralları sonradan anlaşılan oyun, masumiyetten hayatta kalmaya geçiş, yükselen bedel
Teknikler veri olarak durur: istemlere (promptlar) eklenir ve denetim (dikkat/psikoloji) bunları ölçülebilir kurallara çevirir.
"""
from __future__ import annotations

TECHNIQUES: list[dict] = [
    {"id": "soguk_acilis", "ad": "Zaman atlamalı soğuk açılış",
     "uygulama": "Open on a striking moment from LATER in the story (danger, aftermath, a choice) before any context; the episode "
                 "then shows how we got here.",
     "kontrol": "İlk sahne bağlamsız, güçlü bir an (tehdit/sonuç/soru) mi?", "kaynak": "Breaking Bad pilot yapısı (genel teknik)"},
    {"id": "uc_saniye", "ad": "İlk 3 saniyede merak",
     "uygulama": "The very first line or image (<= 3 s, <= 10 words) must pose a concrete question, threat or impossible image. "
                 "No greetings, no intros, no names first.",
     "kontrol": "İlk replik ≤10 kelime, soru/tehdit/garip görüntü içeriyor mu?", "kaynak": "Kısa video izlenme araştırmaları (viral.py)"},
    {"id": "sir_tehdit_secim", "ad": "Sır + tehdit + seçim",
     "uygulama": "Every episode: a SECRET someone keeps, a THREAT closing in, and a CHOICE the protagonist must make with a cost.",
     "kontrol": "Bölümde bir sır, bir tehdit ve bedeli olan bir seçim var mı?", "kaynak": "Genel dram yapısı"},
    {"id": "gizem_kutusu", "ad": "Gizem kutusu",
     "uygulama": "Introduce one tangible mystery object/question whose contents stay unknown; reveal only part of it.",
     "kontrol": "Somut ve açıklanmamış bir gizem nesnesi/sorusu var mı?", "kaynak": "J.J. Abrams, TED 2007"},
    {"id": "ama_bu_yuzden", "ad": "Ama / bu yüzden nedenselliği",
     "uygulama": "Scenes must connect with BUT or THEREFORE, never AND THEN. Each scene changes the situation.",
     "kontrol": "Her sahne bir öncekinin sonucu ya da ona engel mi? (\"sonra da\" bağlantısı yok)", "kaynak": "Parker & Stone, NYU 2011"},
    {"id": "masa_alti_bomba", "ad": "Masanın altındaki bomba (dramatik ironi)",
     "uygulama": "Let the audience know a danger the character does not, then hold the moment.",
     "kontrol": "İzleyicinin karakterden fazlasını bildiği bir an var mı?", "kaynak": "Hitchcock / Truffaut 1966"},
    {"id": "yerlestir_karsilik", "ad": "Yerleştir → karşılık ver",
     "uygulama": "Plant small details (an object, a line, a scar) that pay off later in this or a future episode. Record them.",
     "kontrol": "Yeni ipucu kaydedildi mi, eski ipuçlarından biri karşılık buldu mu?", "kaynak": "Çehov'un tüfeği"},
    {"id": "ters_kose", "ad": "Adil ters köşe",
     "uygulama": "A reversal that recontextualises earlier scenes, prepared by at least one earlier clue (no cheating).",
     "kontrol": "Ters köşe önceden bir ipucuyla hazırlandı mı?", "kaynak": "Genel senaryo zanaatı"},
    {"id": "ahlaki_ikilem", "ad": "Ahlaki ikilem",
     "uygulama": "Force a choice between two things the character values (loyalty vs survival, truth vs safety).",
     "kontrol": "İki iyi (ya da iki kötü) arasında seçim var mı?", "kaynak": "Squid Game / Breaking Bad (genel tema)"},
    {"id": "kademeli_gerilim", "ad": "Kademeli yükselen gerilim",
     "uygulama": "Tension must rise scene to scene (stakes, time pressure, proximity of threat); small dip allowed before the peak.",
     "kontrol": "Gerilim eğrisi genel olarak yükseliyor mu, son sahne zirvede mi?", "kaynak": "Freytag / üç perde"},
    {"id": "duygusal_bag", "ad": "Duygusal bağ (kedi kurtarma)",
     "uygulama": "Early on, show the protagonist doing something kind or vulnerable so the audience cares.",
     "kontrol": "İlk yarıda kahramanı sevdiren/kırılgan bir an var mı?", "kaynak": "Blake Snyder, Save the Cat (genel ilke)"},
    {"id": "karakter_gelisimi", "ad": "Karakter gelişimi (istek ↔ ihtiyaç)",
     "uygulama": "The protagonist WANTS something external but NEEDS an inner change; each episode moves them one step.",
     "kontrol": "Kahramanın bu bölümde bir adım değiştiği görülüyor mu?", "kaynak": "Genel karakter arkı"},
    {"id": "beklenti", "ad": "Beklenti yönetimi",
     "uygulama": "Set up an expectation, then deliver it in an unexpected way (subvert the HOW, keep the promise).",
     "kontrol": "Kurulan beklenti beklenmedik biçimde karşılandı mı?", "kaynak": "Genel senaryo zanaatı"},
    {"id": "acik_dongu", "ad": "Açık döngü ve bölüm sonu",
     "uygulama": "End on an unanswered question or a new danger (cliffhanger). The last line should make 'next episode' necessary.",
     "kontrol": "Son sahne cevapsız bir soru/tehlikeyle mi bitiyor?", "kaynak": "Zeigarnik etkisi"},
    {"id": "sezon_gizemi", "ad": "Sezon boyu ana gizem",
     "uygulama": "One central season mystery advances a little every episode; its answer is planned up front but revealed late.",
     "kontrol": "Ana gizem bu bölümde ilerledi ama çözülmedi mi?", "kaynak": "Lost / Dark yapısı (genel)"},
    {"id": "geri_anlam", "ad": "Geçmiş detayın sonradan anlam kazanması",
     "uygulama": "Reuse a detail from a previous episode so it gains new meaning now.",
     "kontrol": "Önceki bölümden bir detay yeniden ve yeni anlamla kullanıldı mı? (B01 hariç)", "kaynak": "Dizi yazımı (genel)"},
]

BY_ID = {t["id"]: t for t in TECHNIQUES}

# Sıkıcı/zayıf sahne işaretleri (psikoloji denetimi): metin üzerinden ölçülür, uydurma değildir.
WEAK_SIGNS = {
    "selamlama": ("hello", "hi everyone", "welcome", "hey guys", "good morning"),
    "dolgu": ("um,", " um ", "uh,", " uh ", "you know,", "so yeah", "anyway,", "like, like"),
    "aciklama_yigini": ("as you know", "let me explain", "as i said", "you remember that"),
}


def prompt_block(ids: list[str] | None = None) -> str:
    """Senaristin istemine eklenecek teknik maddeleri (İngilizce, kısa)."""
    sel = [BY_ID[i] for i in (ids or [t["id"] for t in TECHNIQUES]) if i in BY_ID]
    return "\n".join(f"- {t['ad']}: {t['uygulama']}" for t in sel)
