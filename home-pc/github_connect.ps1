# GitHub 로그인 → 저장소 생성·업로드 → 모바일 웹페이지(GitHub Pages) 켜기
$ErrorActionPreference = "Continue"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
$Name = "stock-scanner"

gh auth status 2>$null
if($LASTEXITCODE -ne 0){
  Write-Host "GitHub 로그인: 브라우저가 열리면 화면의 8자리 코드를 입력하고 승인하세요." -ForegroundColor Yellow
  gh auth login --hostname github.com --git-protocol https --web
}
gh auth setup-git
$User = gh api user --jq .login

if(!(Test-Path ".git")){ git init -b main | Out-Null }
git config user.name  $User
git config user.email "$User@users.noreply.github.com"
git add -A
git diff --cached --quiet; if($LASTEXITCODE -ne 0){ git commit -m "scanner v0.2 (home PC)" | Out-Null }

if(-not ((git remote) -contains "origin")){
  gh repo view "$User/$Name" 2>$null
  if($LASTEXITCODE -eq 0){ git remote add origin "https://github.com/$User/$Name.git"; git push -u origin main --force-with-lease }
  else { gh repo create $Name --public --source . --remote origin --push }
} else { git push -u origin main }

# Pages: main 브랜치의 /docs 폴더를 웹으로 게시
gh api "repos/$User/$Name/pages" 2>$null | Out-Null
if($LASTEXITCODE -ne 0){
  gh api -X POST "repos/$User/$Name/pages" -f "source[branch]=main" -f "source[path]=/docs" | Out-Null
}
$url = "https://$($User.ToLower()).github.io/$Name/"
Set-Content -Path (Join-Path $Repo "home-pc\pages_url.txt") -Value $url
Write-Host "`n완료. 휴대폰 크롬 주소: $url  (첫 게시까지 1~3분)" -ForegroundColor Green
