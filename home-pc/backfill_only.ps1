# 과거 데이터만 받기 (분석·화면 갱신 없음) → data 폴더 업로드
# 실행: powershell -File home-pc\backfill_only.ps1 -Target 3000
# KRX 하루 호출 한도(1만 건) 안에서 동작: 1거래일 = 2건(코스피·코스닥)
param([int]$Target = 3000)
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$env:PYTHONIOENCODING = "utf-8"
New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = "logs\backfill_$(Get-Date -Format yyyyMMdd).log"
function L($m){ "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }

L "=== 과거 데이터 받기 시작 (목표 $Target 거래일) ==="
git pull --rebase --autostash 2>&1 | ForEach-Object { L "git: $_" }
$py = "from scanner import krx; got = krx.update(backfill_trading_days=$Target); print(f'추가 {len(got)}일 / 보유 {len(krx.stored_dates())}일 / 가장 오래된 날 {min(krx.stored_dates())}')"
# KRX 일시 지연으로 멈추면 2분 쉬고 이어 받기 (최대 5회). 이미 받은 날은 건너뜀.
for($round = 1; $round -le 5; $round++){
  & .\.venv\Scripts\python.exe -u -c $py 2>&1 | ForEach-Object { L "$_" }
  if($LASTEXITCODE -eq 0){ break }
  L "중단됨 (시도 $round/5) — 2분 후 이어 받기"
  Start-Sleep -Seconds 120
}

# 중간에 멈춰도 받은 만큼은 업로드 (500일씩 나눠 커밋 → 한 번에 너무 큰 push 방지)
$files = @(git ls-files --others --exclude-standard data\daily)
$batch = 500
for($i = 0; $i -lt $files.Count; $i += $batch){
  $chunk = $files[$i..([Math]::Min($i + $batch, $files.Count) - 1)]
  git add -- $chunk
  git commit -m "data: backfill $($chunk[0].Substring(11,8))~$($chunk[-1].Substring(11,8))" | Out-Null
  git push 2>&1 | ForEach-Object { L "git: $_" }
}
L "=== 끝: 보유 $((Get-ChildItem data\daily\*.csv.gz).Count)거래일 ==="
