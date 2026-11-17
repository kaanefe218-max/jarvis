"""JARVIS Kontrol Paneli: tum ozellikleri butonlarla yoneten arayuz katmani (tkinter, mevcut HUD'un uzerine).

shell.ControlPanel  sol modul menusu + sag kontrol paneli, pencere/tam ekran, durum gostergeleri
base.Module         her modulun taban sinifi (butonlar gercek JARVIS fonksiyonlarina baglanir)
tasks.TASKS         uzun isleri arayuzu dondurmadan calistirir, ilerleme/iptal/hata yonetir
kit                 ortak bilesenler (buton, kart, tablo, onay penceresi)
Moduller m_*.py dosyalarindadir; biri yuklenemezse yalnizca o modul 'hata' durumuna duser, panel ve JARVIS calisir.
"""
