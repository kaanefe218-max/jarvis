@echo off
setlocal
rem JARVIS otomatik testleri (gercek mikrofon/ekran gerektirmez). Sonuc: ekranda ve %APPDATA%\JARVIS Temiz\test_sonucu.txt
set "ENV=%~dp0..\JARVIS V3 gelistirme\sistem\.venv\Scripts"
cd /d "%~dp0"
"%ENV%\python.exe" -m unittest discover -s tests -v 2>&1 | "%ENV%\python.exe" -c "import sys,os;d=sys.stdin.read();print(d);open(os.path.join(os.environ['APPDATA'],'JARVIS Temiz','test_sonucu.txt'),'w',encoding='utf-8').write(d)"
pause
