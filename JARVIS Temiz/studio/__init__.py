"""JARVIS AI Shorts Studio: uzun videodan otomatik, akilli Shorts uretimi.

Mevcut JARVIS'ten bagimsiz bir paket. Hatlar:
  asr      konusma -> kelime zamanli metin (faster-whisper, GPU varsa CUDA)
  signals  ses/goruntu sinyalleri (enerji, ton, sahne, hareket, yuz)
  scoring  an puanlama (Gemini -> sezgisel yedek) ve klip secimi
  edit     yuz takipli 9:16 kadraj, akilli zoom, sessizlik kirpma, ses dengeleme
  captions kelime senkron animasyonlu altyazi
  meta     baslik / aciklama / hashtag + kalite kontrol
  pipeline hepsini baglayan is akisi (JARVIS ve arayuz buradan cagirir)

Restorasyon / ASMR modu (konusmasiz, yerel, LLM'siz):
  sahne    hareket/sarsinti/netlik/kesim/kadraj/ses taramasi -> eylem, bekleme, bozuk araliklari
  kurgu    acilis -> surec -> sonuc hikaye plani, kadraj secimi
  montaj   plandan 1080x1920 H.264+AAC (kesit basina onbellekli parca)
  sesmix   ASMR ses isleme, anlatim ducking
  anlatim  tek kisa Ingilizce cumle (kendi kaydi / yerel TTS)
  kontrol  render sonrasi kalite kontrol
  gozlem   istege bagli Gemini goruntu denetimi (varsayilan kapali)
  restorasyon  akis + ui_restore  arayuz
"""
