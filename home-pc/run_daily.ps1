# 매일 실행: 최신 코드 받기 → KRX 수집·분석 → 결과 업로드(GitHub Pages 자동 갱신)
param([int]$Backfill = 0)
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = "logs\run_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Tee-Object -FilePath $log -Append }

L "=== 시작 (backfill=$Backfill) ==="
# 오늘 이미 성공했으면 08:50 재시도는 건너뜀
if($Backfill -eq 0 -and (Test-Path "logs\ok_$(Get-Date -Format yyyyMMdd)")){ L "오늘 이미 완료 — 건너뜀"; exit 0 }

git pull --rebase --autostash 2>&1 | ForEach-Object { L "git: $_" }
$args2 = @("-m","scanner.run"); if($Backfill -gt 0){ $args2 += @("--backfill",$Backfill) }
& .\.venv\Scripts\python.exe @args2 2>&1 | ForEach-Object { L "$_" }

git add data docs
git diff --cached --quiet
if($LASTEXITCODE -ne 0){
  git commit -m "data: $(Get-Date -Format yyyy-MM-dd)" | Out-Null
  git push 2>&1 | ForEach-Object { L "git: $_" }
}
$err = (Get-Content docs\data.json -Raw -Encoding UTF8 | ConvertFrom-Json).status.error
if($err){ L "⚠ 오류: $err"; exit 1 }
New-Item -ItemType File -Force -Path "logs\ok_$(Get-Date -Format yyyyMMdd)" | Out-Null
L "=== 정상 종료 ==="
