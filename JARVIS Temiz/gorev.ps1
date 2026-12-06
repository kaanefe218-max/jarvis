# JARVIS gelistirme gorev yurutucusu (Claude oturumundan bagimsiz, Claude + EVREN hibrit).
# Kullanim:  .\gorev.ps1 baslat | durdur | durum | liste | birlestir <id>
# Gorev ekleme: python gorev_yurutucu.py ekle "baslik" "istem" [--dogrulama "...python.exe -m unittest ..."] [--olcum "..."]
# Kuyruk ve ilerleme: %APPDATA%\JARVIS Temiz\gelistirme\  (kuyruk.json, ilerleme.md, calisma\gorev-<id> izole worktree'ler)
# Saglayici: once Claude (kendi aboneliginiz; CLI'da bir kez /login). Claude limitindeyse ve EVREN UCRETSIZ dogrulanirsa EVREN surer,
# Claude yenilenince geri doner. Ucretli API'ye otomatik gecis YOK. Birlestirme yalniz 'birlestir <id>' ile.
param([Parameter(Mandatory = $true)][ValidateSet("baslat", "durdur", "durum", "liste", "birlestir")][string]$Komut,
      [int]$Id = 0)
$py = Join-Path $env:USERPROFILE "OneDrive\Belgeler\ChatGPT\son jarvis\JARVIS V3 gelistirme\sistem\.venv\Scripts\python.exe"
$pyw = $py -replace "python\.exe$", "pythonw.exe"
$script = Join-Path $PSScriptRoot "gorev_yurutucu.py"
if ($Komut -eq "baslat") {
    Start-Process -FilePath $pyw -ArgumentList "`"$script`" calis" -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    Write-Output "Yurutucu arka planda baslatildi. Durum: .\gorev.ps1 durum   Durdur: .\gorev.ps1 durdur"
} elseif ($Komut -eq "durdur") {
    & $py $script durdur
} elseif ($Komut -eq "birlestir") {
    if ($Id -le 0) { Write-Output "Kullanim: .\gorev.ps1 birlestir <id>"; exit 1 }
    & $py $script birlestir $Id
} else {
    & $py $script $Komut
}
