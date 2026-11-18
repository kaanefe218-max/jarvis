@echo off
setlocal
rem JARVIS (temiz surum). Python ortami JARVIS V3 klasorundeki hazir ortamdir.
set "ENV=%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts"
if not exist "%ENV%\pythonw.exe" (
  echo Python ortami bulunamadi: %ENV%
  pause
  exit /b 1
)
rem Eksik paketleri bir kereligine kur (yanki engelleyici, Reels icin ses ve video). Kurulamazsa JARVIS yine acilir.
set "NEED="
"%ENV%\python.exe" -c "import livekit.rtc" >nul 2>nul || set "NEED=%NEED% livekit==1.2.0"
"%ENV%\python.exe" -c "import edge_tts" >nul 2>nul || set "NEED=%NEED% edge-tts"
"%ENV%\python.exe" -c "import imageio_ffmpeg" >nul 2>nul || set "NEED=%NEED% imageio-ffmpeg"
"%ENV%\python.exe" -c "import webrtcvad" >nul 2>nul || set "NEED=%NEED% webrtcvad-wheels==2.0.14.post1"
rem AI Shorts Studio: konusma tanima (GPU icin CUDA kutuphaneleri), YouTube indirme
"%ENV%\python.exe" -c "import faster_whisper" >nul 2>nul || set "NEED=%NEED% faster-whisper"
"%ENV%\python.exe" -c "import yt_dlp" >nul 2>nul || set "NEED=%NEED% yt-dlp"
"%ENV%\python.exe" -c "import nvidia.cublas, nvidia.cudnn" >nul 2>nul || set "NEED=%NEED% nvidia-cublas-cu12 nvidia-cudnn-cu12"
if defined NEED (
  echo Eksik paketler bir kereligine kuruluyor:%NEED%
  echo 1-2 dakika surebilir, pencereyi kapatma...
  "%ENV%\python.exe" -m pip install --disable-pip-version-check -q%NEED%
  if errorlevel 1 echo Bazi paketler kurulamadi; JARVIS yine de acilacak.
)
rem Koruyucu baslatici: JARVIS beklenmedik sekilde kapanirsa kendini yeniden baslatir (normal kapatmada durur).
start "" "%ENV%\pythonw.exe" "%~dp0baslat.py"
