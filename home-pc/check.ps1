# 상태 점검 (Claude가 원격 점검할 때 사용)
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
"PC: $env:COMPUTERNAME / 사용자: $env:USERNAME"
"python: " + (& .\.venv\Scripts\python.exe --version 2>&1)
"git: " + (git --version 2>&1) + " / remote: " + (git remote get-url origin 2>&1)
"gh: " + ((gh auth status 2>&1) -join " | ")
"KRX 키: " + $(if(Test-Path (Join-Path $env:LOCALAPPDATA "stock-scanner\krx_key.txt")){"등록됨"}else{"미등록"})
$t = Get-ScheduledTask -TaskName "StockScanner-Daily" -ErrorAction SilentlyContinue
if($t){ $i = $t | Get-ScheduledTaskInfo; "예약작업: $($t.State) / 최근 $($i.LastRunTime) 결과 $($i.LastTaskResult) / 다음 $($i.NextRunTime)" } else { "예약작업: 없음" }
"저장 거래일: " + (Get-ChildItem data\daily -Filter *.csv.gz -ErrorAction SilentlyContinue).Count
if(Test-Path docs\data.json){ $d = Get-Content docs\data.json -Raw -Encoding UTF8 | ConvertFrom-Json; "기준일 $($d.as_of) / 후보 $($d.candidates.Count) / 오류: $($d.status.error)" }
if(Test-Path home-pc\pages_url.txt){ "웹 주소: " + (Get-Content home-pc\pages_url.txt) }
$last = Get-ChildItem logs\run_*.log -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
if($last){ "--- 최근 로그 ($($last.Name)) ---"; Get-Content $last -Tail 15 }
