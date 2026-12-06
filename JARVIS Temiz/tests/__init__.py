"""Test paketi: ortak yalitim varsayilanlari (gercek %APPDATA% verisine yazilmasin)."""
import os
import tempfile

# sohbet_api.INFO_FILE import aninda okunur; yalitilmazsa gercek AppData yoluna baglaniyordu (test_butunluk.VeriYalitimi)
os.environ.setdefault("JARVIS_SOHBET_API_FILE", os.path.join(tempfile.gettempdir(), "jarvis_test_sohbet_api.json"))
os.environ.setdefault("JARVIS_OTONOM_YAMA", "0")      # sürücü testleri gerçek Gemini çağırmasın
