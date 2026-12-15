$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
$log = "logs\minute_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
L "=== 분봉 수집 시작 ==="
& .\.venv\Scripts\python.exe -u research\kis_minute_collect.py 2>&1 | ForEach-Object { L "$_" }
git add data/minute research/kis_client.py research/kis_minute_collect.py research/kis_candidates.txt home-pc/minute_collect.ps1
git commit -m "data: KIS 1-minute bars for scalp validation (quotes only)" | Out-Null
git pull --rebase --autostash 2>&1 | ForEach-Object { L "git: $_" }
git push 2>&1 | ForEach-Object { L "git: $_" }
L "=== 끝 ==="