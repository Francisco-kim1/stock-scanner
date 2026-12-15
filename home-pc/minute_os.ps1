$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
$log = "logs\minute_os_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
L "=== 급락반등 분봉 수집 시작 ==="
& .\.venv\Scripts\python.exe -u research\kis_minute_collect.py os_candidates.txt minute_os norandom 2>&1 | ForEach-Object { L "$_" }
git add data/minute_os research/os_candidates.txt research/kis_minute_collect.py home-pc/minute_os.ps1
git commit -m "data: 1-minute bars for oversold-rebound signals (quotes only)" | Out-Null
git pull --rebase --autostash 2>&1 | ForEach-Object { L "git: $_" }
git push 2>&1 | ForEach-Object { L "git: $_" }
L "=== 끝 ==="