Set-Location $PSScriptRoot
$secret = Read-Host 'Doctor password (6+ characters; first run or reset)' -AsSecureString
$env:MEDSEG_DOCTOR_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
if ($env:MEDSEG_DOCTOR_PASSWORD.Length -lt 6) { throw 'Password too short' }
try { & .\START.bat } finally { Remove-Item Env:MEDSEG_DOCTOR_PASSWORD -ErrorAction SilentlyContinue }
