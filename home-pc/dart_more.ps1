param([switch]$DocsOnly)
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
$log = "logs\dart_more_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
if(-not $DocsOnly){
  L "=== 희석 공시 목록 수집 ==="
  & .\.venv\Scripts\python.exe -u research\dart_collect.py types 20141101 20261215 2>&1 | ForEach-Object { L "$_" }
}
L "=== 대량보유 첫 보고 원문 수집 ==="
& .\.venv\Scripts\python.exe -u research\dart_collect.py docs 2>&1 | ForEach-Object { L "$_" }
git add data/dart research/dart_collect.py home-pc/dart_more.ps1
git commit -m "data: DART dilution list + first 5% report texts" | Out-Null
git pull --rebase --autostash 2>&1 | ForEach-Object { L "git: $_" }
git push 2>&1 | ForEach-Object { L "git: $_" }
L "=== 끝 ==="