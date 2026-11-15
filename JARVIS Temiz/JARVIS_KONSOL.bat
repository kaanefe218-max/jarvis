@echo off
chcp 65001 >nul
setlocal
title JARVIS - hata ayiklama
rem JARVIS'i konsolla acar; bir hata olursa burada gorunur. Kayit: %APPDATA%\JARVIS Temiz\jarvis.log
set "PY=%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts\python.exe"
"%PY%" "%~dp0jarvis.py"
echo.
echo ---- son kayitlar ----
powershell -NoProfile -Command "Get-Content -Tail 25 -Encoding UTF8 \"$env:APPDATA\JARVIS Temiz\jarvis.log\""
pause
