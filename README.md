# 매집 스캐너 (집 PC 실행판) — 규칙 v0.2 모멘텀형

한국거래소(KRX) 공식 일별 시세로 코스피·코스닥 전 종목을 매일 아침 분석해,
거래량 기반 매집 흔적이 있는 종목·근거·분할매수 참고가를 휴대폰 웹으로 보여줍니다.
주문 기능은 없습니다.

## 구조
```
집 PC (24시간, 평일 08:20 자동)          GitHub (무료)              휴대폰 크롬
 KRX 수집 → 분석 → docs/ 갱신  ──push──▶  Pages가 docs/ 게시  ──▶  https://아이디.github.io/stock-scanner/
```

## 폴더
| 경로 | 역할 |
|---|---|
| `home-pc/0_START_HERE.bat` | 더블클릭 1회 설치 (setup.ps1 실행) |
| `home-pc/setup.ps1` | Python·Git·GitHub CLI 설치, 절전 해제, 예약작업 등록, KRX 접속 테스트 |
| `home-pc/set_key.ps1` | KRX 인증키를 이 PC에만 저장 (`%LOCALAPPDATA%\stock-scanner\krx_key.txt`) |
| `home-pc/github_connect.ps1` | GitHub 로그인·저장소 생성·웹페이지 켜기 |
| `home-pc/run_daily.ps1` | 매일 실행 (`-Backfill 300` 으로 과거 채우기) |
| `home-pc/check.ps1` | 상태 점검 |
| `scanner/config.py` | 규칙 숫자 — 여기만 바꾸면 규칙 변경 |
| `docs/` | 웹페이지 (자동 갱신) |
| `data/` | 수집 데이터·과거 후보 기록 |

## 처음 설치 순서
1. `home-pc\0_START_HERE.bat` 더블클릭
2. `home-pc\set_key.ps1` 우클릭 → PowerShell로 실행 → KRX 인증키 붙여넣기
3. `home-pc\github_connect.ps1` 실행 → 브라우저에서 GitHub 승인
4. 과거 데이터: PowerShell에서 `home-pc\run_daily.ps1 -Backfill 300`
5. 휴대폰 크롬에서 `home-pc\pages_url.txt` 주소 열기 → 홈 화면에 추가

## 규칙 v0.2 (모멘텀형, 2026-12-10)
- v0.1(매집·횡보형)은 538거래일 검증에서 평균보다 나쁜 결과(배수 0.88)로 폐기
- 점수: 정배열 20 / 60일 고가권 10~20 / 20일 추세 10~15 / 변동성 15 / 당일 강세 5~15 / 거래량 돌파 10 / 5일 거래량 5 (60점 이상 후보)
- 매도: 목표 +20% / 손절 -10% / 40거래일 정리 (538일 검증 결과 v0.1 대비 달성률 17.7% → 32.0%)

## 판정 가정
신호 다음날 시가 1회 매수, 갭 발생 시 시가 체결, 같은 날 목표·손절 동시 도달 시 손절 처리, 거래비용 0.3% 차감. 분할매수 효과 미반영.
