# JARVIS uyandırıcı kurulumu (yönetici GEREKMEZ): oturum açılınca arka planda başlar, iki el çırpınca JARVIS açılır.
# Kullanım:  powershell -ExecutionPolicy Bypass -File kur_uyandirici.ps1            (kur + başlat)
#            powershell -ExecutionPolicy Bypass -File kur_uyandirici.ps1 -Kaldir    (kaldır + durdur)
param([switch]$Kaldir)
$ad = "JARVIS Uyandirici"
$kok = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($Kaldir) {
    Unregister-ScheduledTask -TaskName $ad -Confirm:$false -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'uyandirici\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Write-Host "Uyandırıcı kaldırıldı."
    exit 0
}
$py = Join-Path $kok "..\JARVIS V3 gelistirme\sistem\.venv\Scripts\pythonw.exe"
if (-not (Test-Path $py)) { Write-Host "Python ortami bulunamadi: $py"; exit 1 }
$py = (Resolve-Path $py).Path
$eylem = New-ScheduledTaskAction -Execute $py -Argument "`"$kok\uyandirici.py`"" -WorkingDirectory $kok
$tetik = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ayar = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $ad -Action $eylem -Trigger $tetik -Settings $ayar -Description "JARVIS: iki el cirpinca JARVIS'i acar (yerel ses duzeyi, kayit yok)" -Force | Out-Null
Start-ScheduledTask -TaskName $ad
Write-Host "Uyandırıcı kuruldu ve başlatıldı. Kaldırmak için -Kaldir."
