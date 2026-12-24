"""전략·운영 설정값 (v0.1). 숫자만 바꾸면 규칙이 바뀝니다."""

# ── 데이터 ────────────────────────────────────────────
KRX_BASE_URL = "https://data-dbg.krx.co.kr/svc/apis"
KRX_SAMPLE_URL = "https://data-dbg.krx.co.kr/svc/sample/apis"
KRX_SAMPLE_KEY = "74D1B99DFBF345BBA3FB4476510A4BED4C78D13A"  # KRX가 공개한 테스트용 키
KRX_SAMPLE_DATE = "20200414"
ENDPOINTS = {"KOSPI": "sto/stk_bydd_trd", "KOSDAQ": "sto/ksq_bydd_trd"}
REQUEST_PAUSE_SEC = 0.25          # 호출 간 대기 (하루 1만 건 한도 보호)
HISTORY_TRADING_DAYS = 1100       # 분석에 불러올 최대 거래일 수
BACKFILL_TARGET = 3000            # 목표 보유 거래일 수 (부족하면 매일 실행 끝에 조금씩 채움) — 2026-12-11 1000→3000
BACKFILL_PER_RUN = 150            # 하루 실행당 추가로 채울 과거 거래일 수 (약 15분)

# ── 종목 필터 ─────────────────────────────────────────
MIN_AVG_VALUE_20D = 5e8           # 20일 평균 거래대금 5억원 이상
EXCLUDE_SPAC = True               # 스팩 제외 (가격이 거의 안 움직임)

# ── 신호 규칙 v0.2 (모멘텀형) ─────────────────────────
DAY_POP_MIN = 0.08                # 강세 출발: 당일 +8% 이상
DAY_POP_MAX = 0.15                # ...+15% 미만 (그 이상은 추격 위험으로 후보 제외)
TREND20_MIN = 0.15                # 추세 형성: 20일 상승률 15% 초과
TREND20_MAX = 0.40                # ...40% 초과는 급등 구간 (점수는 낮춰 부여)
VOLATILITY_MIN = 0.04             # 변동성: 일간 수익률 표준편차 4% 이상
BREAKOUT_VOL_MULT = 1.5           # 돌파: 거래량이 20일 평균의 1.5배 이상
VOL5_MULT = 2.0                   # 최근 5일 거래량이 60일 평균의 2배 이상
STREAK_MIN = 7                    # 연속 상승 기준일 수
# 점수 가중치 v0.3 (일목균형표 + 연속 상승, 최대 100)
W_CLOUD_BREAK = 25                # 최근 3일 내 구름대 상향 돌파
W_ABOVE_CLOUD = 10                # 종가가 구름 위
W_CHIKOU = 15                     # 후행스팬이 26일 전 주가 위
W_TENKAN = 10                     # 전환선 > 기준선
W_FUTURE_CLOUD = 5                # 26일 뒤 구름 양운
W_STREAK = 20                     # 7~9일째 연속 상승
W_ALIGN = 5                       # 정배열
W_BREAKOUT = 10                   # 거래량 동반 20일 신고가
W_CHASE_PENALTY = 20              # 감점: 60일 고점 -5% 이내 + 변동성 4% 이상 (고점 추격)
MIN_SCORE = 60                    # 후보 최소 점수
MAX_CANDIDATES = 30

# ── 매매 가정 (백테스트·성과추적) ─────────────────────
TARGET_RETURN = 0.20              # 목표 +20% (538일 검증: +15·20·25% 중 균형)
STOP_LOSS = 0.10                  # 손절 -10% 고정 (v0.1: 매집일 저가, 평균 -3.6%로 너무 가까움)
MAX_HOLD_DAYS = 40                # 시간 손절 40거래일 (약 2개월)
SIGNAL_COOLDOWN = 20              # 같은 종목 재신호는 20거래일 후부터 집계
COST = 0.003                      # 왕복 거래비용 가정 (수수료+세금 약 0.3%)

# ── v1.0 검증된 규칙 (2026-12 연구) ─────────────────────
CRASH_MARKET_RET5 = -0.05         # 시장 전체 직전 5일 평균 수익률 이하
CRASH_STOCK_RET5 = -0.15          # 종목 직전 5일 수익률 이하
CRASH_MAX_PER_DAY = 10            # 하루 표시 최대 종목 수 (낙폭 큰 순; 검증은 5~10종목)
STREAK_MAX_LIST = 20              # 연속상승 목록 최대 표시 수

# ── v1.1 (2026-12-24): 성공률 우선 원칙 — ① 청산 +5% / -10% / 20거래일 ──
CRASH_TP = 0.05
CRASH_SL = 0.10
CRASH_HOLD = 20
CRASH_BREAKEVEN = (CRASH_SL + 0.003) / (CRASH_TP + CRASH_SL)   # 비용 0.3% 포함 손익분기 성공률 ≈ 68.7%
FORWARD_START = "20261224"   # 모의(전진) 검증 시작: 이 날짜 이후 신호부터 기록
