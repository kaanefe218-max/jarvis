@echo off
chcp 65001 >nul
setlocal
title JARVIS - uyandirici kalibrasyonu
rem Cift cirpmani, 'JARVIS' soyleyisini ve klavye/fare seslerini olcer. Ses kaydedilmez.
cd /d "%~dp0"
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName 'JARVIS Uyandirici' -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'uyandirici\.py' -and $_.CommandLine -notmatch 'kalibre' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
"%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts\python.exe" "%~dp0uyandirici.py" --kalibre
powershell -NoProfile -Command "Start-ScheduledTask -TaskName 'JARVIS Uyandirici' -ErrorAction SilentlyContinue"
echo.
echo Uyandirici yeniden baslatildi.
pause
