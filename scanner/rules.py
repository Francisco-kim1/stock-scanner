"""검증된 두 규칙 (2026-12 연구 결과, research/ 참조).

① 주력: 시장급락 반등 단기매매
   - 시장 전체(20일 평균 거래대금 5억↑ 종목) 직전 5일 수익률 평균 -5% 이하
   - 종목 직전 5일 -15% 이하(가급적 -20% 이하) + 당일 +3~15% 반등 + 20일 평균 거래대금 5억↑
   - 최근 60거래일 내 희석 공시(유상증자·CB·BW·EB·전환/행사·감자) 없는 종목
   - 다음날 시가가 전날 종가보다 낮게 출발할 때만 시가 매수 (+3% 이상 갭상승이면 매수 안 함)
   - (v1.1) +5% 목표 / -10% 손절 / 20거래일 내 정리, 분할매수 안 함, 하루 최대 10종목(낙폭 큰 순)
     성공률 우선 원칙(결과 15·16): 12년 성공 88.8%, 최근 1년 분봉 67%, 손익분기 성공률 약 68.7%
② 보조: 8~12일 연속상승 첫날 → 다음날 시가 매수, -10% 손절 + 고점 대비 -20% 추적손절, 최대 40거래일
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C

ROOT = Path(__file__).resolve().parents[1]


def dilution_codes(as_of: str, dates: list[str]) -> set[str]:
    """최근 60거래일 안에 희석 공시가 있었던 종목코드 (data/dart/dilute_list.csv 기준)."""
    f = ROOT / "data" / "dart" / "dilute_list.csv"
    if not f.exists():
        return set()
    dl = pd.read_csv(f, dtype=str, usecols=["stock_code", "rcept_dt"]).dropna()
    i = dates.index(as_of)
    start = dates[max(0, i - 59)]
    return set(dl.loc[(dl.rcept_dt >= start) & (dl.rcept_dt <= as_of), "stock_code"])


def compute(w: dict[str, pd.DataFrame]) -> dict:
    Cl, H, V, VAL = w["close"], w["high"], w["volume"].fillna(0), w["value"].fillna(0)
    ret1 = Cl.pct_change(fill_method=None)
    ret5 = Cl / Cl.shift(5) - 1
    avgval20 = VAL.rolling(20, min_periods=15).mean()
    liquid = avgval20 >= C.MIN_AVG_VALUE_20D
    discont = (ret1.abs() > 0.30).rolling(130, min_periods=1).max().astype(bool)
    mkt_ret5 = ret5.where(liquid).mean(axis=1)
    breadth = (Cl > Cl.rolling(60, min_periods=60).mean()).where(liquid).mean(axis=1)

    up = (ret1 > 0).to_numpy()
    st = np.zeros(up.shape, dtype=int)
    for i in range(1, len(up)):
        st[i] = np.where(up[i], st[i - 1] + 1, 0)
    streak = pd.DataFrame(st, index=Cl.index, columns=Cl.columns)

    base = liquid & (V > 0) & ~discont
    crash = base & (ret5 <= C.CRASH_STOCK_RET5) & (ret1 >= 0.03) & (ret1 < 0.15)
    crash = crash.mul(mkt_ret5 <= C.CRASH_MARKET_RET5, axis=0).astype(bool)
    streak_first = base & (streak >= 8) & (streak <= 12) & (streak.shift(1) < 8)
    return dict(ret1=ret1, ret5=ret5, avgval20=avgval20, mkt_ret5=mkt_ret5, breadth=breadth,
                streak=streak, crash=crash, streak_first=streak_first)


def _spark(w, code, i_now, n=60):
    sl = slice(max(0, i_now - n + 1), i_now + 1)
    return dict(c=w["close"][code].iloc[sl].ffill().fillna(0).round(0).astype(int).tolist(),
                v=w["volume"][code].iloc[sl].fillna(0).astype(int).tolist())


def candidates(w, s, as_of: str) -> dict:
    dates = list(w["close"].index)
    i = dates.index(as_of)
    meta = w["meta"]
    dil = dilution_codes(as_of, dates)
    mk = float(s["mkt_ret5"].iloc[i])
    out = dict(market=dict(ret5=round(mk, 4), crash=bool(mk <= C.CRASH_MARKET_RET5),
                           breadth=round(float(s["breadth"].iloc[i]), 4),
                           ret5_20d=[round(float(x), 4) for x in s["mkt_ret5"].iloc[max(0, i - 19):i + 1].fillna(0)]))

    def card(code, rule, reasons, lv, howto, score):
        close = float(w["close"].at[as_of, code])
        return dict(code=code, name=str(meta.at[code, "name"]), market=str(meta.at[code, "market"]), rule=rule,
                    stage=rule, score=round(float(score), 1), close=close,
                    chg5=round(float(s["ret5"].at[as_of, code]), 4),
                    avgval20=round(float(s["avgval20"].at[as_of, code]), 0),
                    reasons=reasons, lv=lv, howto=howto, spark=_spark(w, code, i))

    # ① 시장급락 반등
    row = s["crash"].loc[as_of]
    codes = [c for c in row[row].index]
    ranked = sorted(codes, key=lambda c: s["ret5"].at[as_of, c])     # 낙폭 큰 순
    crash_list, excluded = [], []
    for c in ranked:
        if c in dil:
            excluded.append(str(meta.at[c, "name"]))
            continue
        close = float(w["close"].at[as_of, c]); r5 = float(s["ret5"].at[as_of, c]); r1 = float(s["ret1"].at[as_of, c])
        reasons = [f"시장 전체 직전 5일 평균 {mk*100:+.1f}% (기준 {C.CRASH_MARKET_RET5*100:g}% 이하) — 시장 급락 국면",
                   f"종목 직전 5일 {r5*100:+.1f}%" + (" (낙폭 -20% 이하: 더 양호했던 구간)" if r5 <= -0.20 else ""),
                   f"오늘 {r1*100:+.1f}% 반등 마감",
                   "최근 60거래일 희석 공시(유상증자·CB 등) 없음"]
        lv = [["매수 조건", f"{close:,.0f}원 미만 시가", "다음날 갭하락 출발 시"],
              ["목표", f"{close*(1+C.CRASH_TP):,.0f}원 안팎", f"매수가 +{C.CRASH_TP*100:g}%"],
              ["손절", f"{close*(1-C.CRASH_SL):,.0f}원 안팎", f"매수가 -{C.CRASH_SL*100:g}%"]]
        howto = ("다음 거래일 시가가 오늘 종가보다 <b>낮게</b> 시작하면 시가에 1회 매수합니다 (분할매수 안 함). "
                 "같거나 높게 시작하면 매수하지 않습니다. 매수가 기준 +5% 도달 시 매도(지정가 매도 주문 권장), -10% 하락 시 손절, "
                 "20거래일이 지나면 정리합니다. 목표·손절가는 실제 매수가로 다시 계산하세요. "
                 "본전이 되려면 성공률이 약 69% 이상이어야 하므로, 손절 규칙을 반드시 지켜야 합니다.")
        crash_list.append(card(c, "시장급락 반등", reasons, lv, howto, -r5 * 100))
    out["crash"] = dict(items=crash_list[:C.CRASH_MAX_PER_DAY], total=len(codes), excluded_dilution=excluded,
                        cut=max(0, len(crash_list) - C.CRASH_MAX_PER_DAY))

    # ② 8~12일 연속상승 첫날
    row = s["streak_first"].loc[as_of]
    st_list = []
    for c in sorted(row[row].index, key=lambda c: -s["avgval20"].at[as_of, c]):
        close = float(w["close"].at[as_of, c]); n = int(s["streak"].at[as_of, c])
        reasons = [f"{n}거래일 연속 상승 (8~12일 구간 첫날)",
                   "검증: 다음날 시가 매수 후 추적손절로 보유 시 거래당 +2.4% (무작위 대비 +1.4%p)"]
        if c in dil:
            reasons.append("⚠ 최근 60거래일 희석 공시 있음")
        lv = [["매수", "다음날 시가", "1회"], ["손절", f"{close*0.90:,.0f}원 안팎", "매수가 -10%"],
              ["추적손절", "고점 대비 -20%", "최대 40거래일"]]
        howto = ("다음 거래일 시가에 매수합니다. 매수가 -10%에서 손절하고, 오르면 보유 중 최고가에서 -20% 떨어질 때 "
                 "매도합니다(추적손절). 최대 40거래일 보유합니다. 수익 거래 비율은 약 37%로 낮고, 소수의 큰 수익으로 "
                 "평균을 만드는 방식입니다.")
        st_list.append(card(c, "연속 상승", reasons, lv, howto, n))
    out["streak"] = dict(items=st_list[:C.STREAK_MAX_LIST], total=len(st_list))
    return out


RESEARCH = dict(
    basis="KRX 일봉 3,000거래일(2014.09~2026.12, 상장폐지 종목 포함) · 다음날 시가 매수 · 거래비용 0.3% · "
          "같은 날 무작위 종목 1,000회와 비교 · 2015~2021 / 2022~2026 분리 검증",
    rows=[
        dict(name="① 시장급락 반등 · +5%/-10%/20일 (현재 규칙)", trades="12년 61회(한 종목씩)",
             avg="성공 88.8% · 거래당 +3.2%", edge="계좌 연 +14% · 최대낙폭 -16%",
             note="최근 1년 1분봉 재검증: 성공 67%·거래당 -0.1% (손익분기 68.7%) → 모의 검증 중"),
        dict(name="① 시장급락 반등 · +12%/-5%/10일 (v1.0)", trades="연 약 12일 신호",
             avg="+1.4~1.75%", edge="+0.7~0.9%p", note="2025년 -5.3%, 2026년 -0.4%로 최근 2년 부진"),
        dict(name="② 8~12일 연속상승 + 추적손절", trades="—", avg="+2.4%", edge="+1.4%p", note="수익 거래 37%, 큰 수익 소수로 평균 형성"),
        dict(name="우위 없음 (사용 안 함)", trades="—", avg="—", edge="0 또는 마이너스",
             note="v0.1~v0.3, 일목 구름 돌파, 거래량 급증, 신고가·당일 급등·갭상승, 분할매수, 당일 단타(+7/-3·+5%), 유튜버 기법 10종, 7회 물타기, 머신러닝(2025~26 우위 소멸)"),
        dict(name="피할 것", trades="—", avg="—", edge="공시 후 60일 시장 대비 -5.7%",
             note="전환사채 전환·제3자배정 증자로 생긴 5% 대량보유 공시 종목"),
    ])


def rules_text() -> list[dict]:
    return [
        dict(name="① 시장급락 반등", w="주력",
             d=f"시장 5일 평균 {C.CRASH_MARKET_RET5*100:g}% 이하 + 종목 5일 {C.CRASH_STOCK_RET5*100:g}% 이하 + 당일 +3~15% 반등 + "
               f"거래대금 5억↑ + 희석공시 없음 → 다음날 갭하락 출발 시 시가 매수 / +{C.CRASH_TP*100:g}% / -{C.CRASH_SL*100:g}% / {C.CRASH_HOLD}거래일"),
        dict(name="② 연속 상승", w="보조",
             d="8~12일 연속 상승 첫날 → 다음날 시가 매수 / -10% 손절 / 고점 대비 -20% 추적손절 / 최대 40거래일"),
        dict(name="공통 제외", w="필수", d="스팩, 최근 130일 내 분할·병합 등 가격 불연속 종목"),
        dict(name="성공률 기준", w="원칙", d=f"① 규칙은 목표 +{C.CRASH_TP*100:g}% · 손절 -{C.CRASH_SL*100:g}%라서 "
             f"성공률이 약 {C.CRASH_BREAKEVEN*100:.1f}% 이상이어야 본전입니다. 성공률만이 아니라 이 기준을 넘는지로 판단합니다."),
    ]
