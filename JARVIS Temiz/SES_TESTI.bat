@echo off
setlocal
rem Hoparlor + mikrofon testi (~25 sn): yanki gecikmesi, yanki silme ve araya girme olculur. JARVIS KAPALIYKEN calistir.
set "ENV=%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts"
cd /d "%~dp0"
"%ENV%\python.exe" ses_testi.py
pause
