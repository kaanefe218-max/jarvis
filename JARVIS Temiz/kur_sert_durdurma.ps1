# JARVIS otonom SERT DURDURMA kurulumu. YÖNETİCİ PowerShell'de çalıştır:  powershell -ExecutionPolicy Bypass -File kur_sert_durdurma.ps1 [-Durdur | -Kaldir]
# Klasör: %ProgramData%\JARVIS Otonom  (normal kullanıcı yalnız OKUR; dosya yazamaz/silemez).
# -Durdur : içinde DUR dosyası oluşturur -> otonom çalışma durur; normal hesap (ve JARVIS) bunu SİLEMEZ.
# -Kaldir : DUR dosyasını siler (yalnız yönetici).
param([switch]$Durdur, [switch]$Kaldir)
$ErrorActionPreference = 'Stop'
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Yönetici PowerShell gerekli.' }
$d = Join-Path $env:ProgramData 'JARVIS Otonom'
New-Item -ItemType Directory -Force -Path $d | Out-Null
icacls $d /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'Users:(OI)(CI)RX' | Out-Null
$f = Join-Path $d 'DUR'
if ($Durdur) { Set-Content -Path $f -Value ("{0} sert durdurma (yonetici)" -f (Get-Date -Format s)); "SERT DURDURMA AKTIF: $f" }
elseif ($Kaldir) { Remove-Item -Force -ErrorAction SilentlyContinue $f; "Sert durdurma kaldirildi." }
else { "Klasor hazir: $d  (durdurmak icin -Durdur, kaldirmak icin -Kaldir)" }
