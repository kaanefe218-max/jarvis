"""JARVIS AI Shorts Studio: uzun videodan otomatik, akilli Shorts uretimi.

Mevcut JARVIS'ten bagimsiz bir paket. Hatlar:
  asr      konusma -> kelime zamanli metin (faster-whisper, GPU varsa CUDA)
  signals  ses/goruntu sinyalleri (enerji, ton, sahne, hareket, yuz)
  scoring  an puanlama (Gemini -> Ollama -> sezgisel yedek) ve klip secimi
  edit     yuz takipli 9:16 kadraj, akilli zoom, sessizlik kirpma, ses dengeleme
  captions kelime senkron animasyonlu altyazi
  meta     baslik / aciklama / hashtag + kalite kontrol
  pipeline hepsini baglayan is akisi (JARVIS ve arayuz buradan cagirir)
"""
