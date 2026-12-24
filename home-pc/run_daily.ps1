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
# 희석 공시 목록 갱신 (최근 14일, OpenDART 키가 있을 때만)
# 최대 5분만 기다리고, 넘으면 건너뜀(기존 목록으로 분석 계속)
if(Test-Path (Join-Path $env:LOCALAPPDATA "stock-scanner\dart_key.txt")){
  L "dart: 희석 공시 갱신 시작 (최대 5분)"
  $p = Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-u","research\dart_collect.py","update" `
       -NoNewWindow -PassThru -RedirectStandardOutput "logs\dart_out.txt" -RedirectStandardError "logs\dart_err.txt"
  if(-not $p.WaitForExit(300000)){ $p.Kill(); L "dart: 5분 초과 — 이번에는 건너뜀" }
  Get-Content logs\dart_out.txt, logs\dart_err.txt -ErrorAction SilentlyContinue | Select-Object -Last 5 | ForEach-Object { L "dart: $_" }
} else { L "dart: 키 없음 — 희석 공시 갱신 건너뜀" }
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
