$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
$log = "logs\dart_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
L "=== DART 수집 시작 ==="
& .\.venv\Scripts\python.exe -u research\dart_collect.py list 20140901 20261215 2>&1 | ForEach-Object { L "$_" }
& .\.venv\Scripts\python.exe -u research\dart_collect.py major 2>&1 | ForEach-Object { L "$_" }
git add data/dart research/dart_collect.py home-pc/dart_collect.ps1
git commit -m "data: OpenDART ownership disclosures (D)" | Out-Null
git push 2>&1 | ForEach-Object { L "git: $_" }
L "=== 끝 ==="