"""전략·운영 설정값 (v0.1). 숫자만 바꾸면 규칙이 바뀝니다."""

# ── 데이터 ────────────────────────────────────────────
KRX_BASE_URL = "https://data-dbg.krx.co.kr/svc/apis"
KRX_SAMPLE_URL = "https://data-dbg.krx.co.kr/svc/sample/apis"
KRX_SAMPLE_KEY = "74D1B99DFBF345BBA3FB4476510A4BED4C78D13A"  # KRX가 공개한 테스트용 키
KRX_SAMPLE_DATE = "20200414"
ENDPOINTS = {"KOSPI": "sto/stk_bydd_trd", "KOSDAQ": "sto/ksq_bydd_trd"}
REQUEST_PAUSE_SEC = 0.25          # 호출 간 대기 (하루 1만 건 한도 보호)
HISTORY_TRADING_DAYS = 1100       # 분석에 불러올 최대 거래일 수
BACKFILL_TARGET = 1000            # 목표 보유 거래일 수 (부족하면 매일 실행 끝에 조금씩 채움)
BACKFILL_PER_RUN = 150            # 하루 실행당 추가로 채울 과거 거래일 수 (약 15분)

# ── 종목 필터 ─────────────────────────────────────────
MIN_AVG_VALUE_20D = 5e8           # 20일 평균 거래대금 5억원 이상
EXCLUDE_SPAC = True               # 스팩 제외 (가격이 거의 안 움직임)

# ── 신호 규칙 ─────────────────────────────────────────
ACCUM_VOL_MULT = 3.0              # 매집 거래량: 직전 60일 평균의 3배 이상
ACCUM_LOOKBACK = 20               # 최근 20거래일 안에서 찾음
RANGE_MAX_20D = 0.15              # 횡보: 20일 고저폭 15% 이하
MA_CONVERGENCE_MAX = 0.05         # 이평 수렴: 5·20·60일선 간격 5% 이하
OBV_RISE_MIN = 0.20               # OBV 상승: 20일 OBV 증가분 ≥ 20일 거래량 합의 20%
OBV_PRICE_FLAT_MAX = 0.03         # ...그동안 주가 상승률 3% 이하 (숨은 매수)
BREAKOUT_VOL_MULT = 1.5           # 돌파: 거래량이 20일 평균의 1.5배 이상
OVERHEAT_20D = 0.40               # 20일 상승률 40% 초과 = 추격 주의
MIN_SCORE = 50                    # 후보 최소 점수
MAX_CANDIDATES = 30

# ── 매매 가정 (백테스트·성과추적) ─────────────────────
TARGET_RETURN = 0.20              # 목표 +20%
MAX_HOLD_DAYS = 40                # 시간 손절 40거래일 (약 2개월)
STOP_FLOOR = 0.12                 # 손절선은 진입가 대비 최대 -12%
SIGNAL_COOLDOWN = 20              # 같은 종목 재신호는 20거래일 후부터 집계
