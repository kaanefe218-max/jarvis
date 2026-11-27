# JARVIS gelistirme gorev yurutucusu (Claude oturumundan bagimsiz).
# Kullanim:  .\gorev.ps1 baslat | durdur | durum | liste
# Kuyruk ve ilerleme: %APPDATA%\JARVIS Temiz\gelistirme\  (kuyruk.json, ilerleme.md)
# On kosul: claude CLI'da bir kez oturum acilmis olmali (claude -> /login). Ucretli API kullanilmaz.
param([Parameter(Mandatory = $true)][ValidateSet("baslat", "durdur", "durum", "liste")][string]$Komut)
$py = Join-Path $env:USERPROFILE "OneDrive\Belgeler\ChatGPT\son jarvis\JARVIS V3 gelistirme\sistem\.venv\Scripts\python.exe"
$pyw = $py -replace "python\.exe$", "pythonw.exe"
$script = Join-Path $PSScriptRoot "gorev_yurutucu.py"
if ($Komut -eq "baslat") {
    Start-Process -FilePath $pyw -ArgumentList "`"$script`" calis" -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    Write-Output "Yurutucu arka planda baslatildi. Durum: .\gorev.ps1 durum   Durdur: .\gorev.ps1 durdur"
} elseif ($Komut -eq "durdur") {
    & $py $script durdur
} else {
    & $py $script $Komut
}
