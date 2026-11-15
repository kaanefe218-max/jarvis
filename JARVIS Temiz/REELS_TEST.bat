@echo off
chcp 65001 >nul
setlocal
title JARVIS Reels testi
set "ENV=%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts"
set "NEED="
"%ENV%\python.exe" -c "import edge_tts" >nul 2>nul || set "NEED=%NEED% edge-tts"
"%ENV%\python.exe" -c "import imageio_ffmpeg" >nul 2>nul || set "NEED=%NEED% imageio-ffmpeg"
"%ENV%\python.exe" -c "import livekit.rtc" >nul 2>nul || set "NEED=%NEED% livekit==1.2.0"
if defined NEED (
  echo Eksik paketler kuruluyor:%NEED%
  "%ENV%\python.exe" -m pip install --disable-pip-version-check -q%NEED%
)
echo Reels hazirlaniyor, 1-3 dakika surebilir...
"%ENV%\python.exe" "%~dp0reels_test.py"
echo.
echo Pencereyi kapatabilirsin.
timeout /t 30
