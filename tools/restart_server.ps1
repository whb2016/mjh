$ErrorActionPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*server/main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Milliseconds 600
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = 'D:\Programs\python\Scripts\python.exe' }
Start-Process -FilePath $py -ArgumentList 'server/main.py' -WorkingDirectory $root -RedirectStandardOutput (Join-Path $root 'server\server.log') -RedirectStandardError (Join-Path $root 'server\server.err.log') -WindowStyle Hidden
Start-Sleep -Seconds 3
Get-Content (Join-Path $root 'server\server.err.log') -Tail 4
