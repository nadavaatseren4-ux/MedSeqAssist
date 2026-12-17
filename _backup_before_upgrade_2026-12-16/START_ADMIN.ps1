Set-Location $PSScriptRoot
$secret = Read-Host 'New admin password (6+ characters; first run only)' -AsSecureString
$env:MEDSEG_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
if ($env:MEDSEG_ADMIN_PASSWORD.Length -lt 6) { throw 'Password too short' }
try { & .\START.bat } finally { Remove-Item Env:MEDSEG_ADMIN_PASSWORD -ErrorAction SilentlyContinue }
