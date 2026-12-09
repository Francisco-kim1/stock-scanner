# 매집 스캐너 — 집 PC 1회 설치 스크립트
# 실행: 이 폴더에서 우클릭 > PowerShell로 실행  (또는 Claude가 원격으로 실행)
# 하는 일: Python·Git·GitHub CLI 설치 → 가상환경 → 절전 해제 → 평일 08:20/08:50 자동실행 등록 → KRX 접속 테스트
$ErrorActionPreference = "Continue"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
function Step($m){ Write-Host "`n▶ $m" -ForegroundColor Cyan }
function RefreshPath { $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User") }

Step "1/6 프로그램 설치 확인 (Python, Git, GitHub CLI)"
$need = @(
  @{id="Python.Python.3.12"; cmd="python"},
  @{id="Git.Git";            cmd="git"},
  @{id="GitHub.cli";         cmd="gh"}
)
foreach($p in $need){
  RefreshPath
  $ok = Get-Command $p.cmd -ErrorAction SilentlyContinue
  if($p.cmd -eq "python" -and $ok -and $ok.Source -like "*WindowsApps*"){ $ok = $null }  # MS스토어 바로가기 제외
  if($ok){ Write-Host "  이미 있음: $($p.cmd)" }
  else {
    Write-Host "  설치 중: $($p.id)"
    winget install --id $p.id -e --silent --accept-package-agreements --accept-source-agreements --scope user
  }
}
RefreshPath

Step "2/6 파이썬 가상환경·패키지"
if(!(Test-Path ".venv")){ python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -q --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -q -r requirements.txt

Step "3/6 전원 설정 (전원 연결 시 절전·최대절전 끔)"
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0

Step "4/6 자동 실행 등록 (평일 08:20, 08:50 재시도)"
$ps = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$act = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Repo\home-pc\run_daily.ps1`"" -WorkingDirectory $Repo
$days = "Monday","Tuesday","Wednesday","Thursday","Friday"
$trg = @(
  (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At "08:20"),
  (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At "08:50")
)
$set = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$pri = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "StockScanner-Daily" -Action $act -Trigger $trg -Settings $set -Principal $pri -Force | Out-Null
Write-Host "  등록 완료: 작업 스케줄러 > StockScanner-Daily"

Step "5/6 KRX 접속 테스트 (공개 샘플키, 인증키 불필요)"
& .\.venv\Scripts\python.exe -m scanner.run --test

Step "6/6 남은 단계"
$keyFile = Join-Path $env:LOCALAPPDATA "stock-scanner\krx_key.txt"
if(Test-Path $keyFile){ Write-Host "  KRX 인증키: 등록됨" } else { Write-Host "  KRX 인증키: 미등록 → home-pc\set_key.ps1 실행" -ForegroundColor Yellow }
if((git remote 2>$null) -contains "origin"){ Write-Host "  GitHub: 연결됨" } else { Write-Host "  GitHub: 미연결 → home-pc\github_connect.ps1 실행" -ForegroundColor Yellow }
Write-Host "`n설치 끝." -ForegroundColor Green
