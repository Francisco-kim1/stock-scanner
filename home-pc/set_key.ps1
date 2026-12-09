# KRX 인증키를 이 PC에만 저장 (저장소·GitHub에는 올라가지 않음)
$dir = Join-Path $env:LOCALAPPDATA "stock-scanner"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$sec = Read-Host "KRX 인증키를 붙여넣고 Enter (화면에 표시되지 않음)" -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim()
if(-not $key){ Write-Host "입력이 비어 있습니다." -ForegroundColor Red; exit 1 }
$f = Join-Path $dir "krx_key.txt"
Set-Content -Path $f -Value $key -NoNewline -Encoding ASCII
icacls $f /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null   # 본인 계정만 읽기
Write-Host "저장 완료 ($f). 인증키 끝 4자리: ****$($key.Substring([Math]::Max(0,$key.Length-4)))" -ForegroundColor Green
