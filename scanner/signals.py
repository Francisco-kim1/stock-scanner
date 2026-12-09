"""모멘텀 신호 엔진 v0.2 — 전 종목·전 일자를 표(날짜×종목)로 한 번에 계산.

v0.1(매집·횡보형)은 538거래일 검증에서 평균보다 나쁜 결과(배수 0.88)를 보여 폐기.
v0.2는 '급등 전 공통점' 분석에서 두 기간 모두 우위였던 강세·추세 특징으로 점수를 매김.
같은 계산을 '오늘 후보 찾기'와 '백테스트'가 함께 씁니다 (규칙 불일치 방지).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C


def to_wide(hist: pd.DataFrame) -> dict[str, pd.DataFrame]:
    h = hist.copy()
    if C.EXCLUDE_SPAC:
        h = h[~h["name"].astype(str).str.contains("스팩")]
    w = {}
    for col in ["open", "high", "low", "close", "volume", "value", "mktcap"]:
        w[col] = h.pivot_table(index="date", columns="code", values=col, aggfunc="last").sort_index()
    w["close"] = w["close"].replace(0, np.nan)
    for col in ["open", "high", "low"]:  # 거래정지 등으로 0이면 종가로 대체
        w[col] = w[col].where(w[col] > 0, w["close"])
    meta = h.sort_values("date").groupby("code").last()[["name", "market"]]
    w["meta"] = meta
    return w


def compute(w: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    Cl, H, V, VAL = w["close"], w["high"], w["volume"].fillna(0), w["value"].fillna(0)
    ma = {n: Cl.rolling(n, min_periods=n).mean() for n in (5, 20, 60)}
    v60prev = V.shift(1).rolling(60, min_periods=40).mean().replace(0, np.nan)
    v20prev = V.shift(1).rolling(20, min_periods=15).mean()
    ret1 = Cl.pct_change(fill_method=None)
    ret20 = Cl / Cl.shift(20) - 1
    vol20 = ret1.rolling(20, min_periods=15).std()
    hh60 = H.rolling(60, min_periods=40).max()
    near60 = Cl / hh60
    hh20 = H.shift(1).rolling(20, min_periods=20).max()
    vmult5 = V.rolling(5).mean() / v60prev
    vmult1 = V / v60prev

    # 가격 불연속(분할·병합·감자 등, 하루 ±30% 초과)이 최근 130일 안에 있으면 지표가 왜곡되므로 제외
    discont = (ret1.abs() > 0.30).rolling(130, min_periods=1).max().astype(bool)

    align = (ma[5] > ma[20]) & (ma[20] > ma[60])
    day_pop = (ret1 >= C.DAY_POP_MIN) & (ret1 < C.DAY_POP_MAX)
    day_up = (ret1 >= 0.03) & (ret1 < C.DAY_POP_MIN)
    trend20 = (ret20 > C.TREND20_MIN) & (ret20 <= C.TREND20_MAX)
    hot20 = ret20 > C.TREND20_MAX
    volatile = vol20 >= C.VOLATILITY_MIN
    breakout = (Cl >= hh20) & (V >= C.BREAKOUT_VOL_MULT * v20prev) & (Cl > ma[20]) & (ma[20] > ma[60])
    vol_surge = vmult5 >= C.VOL5_MULT

    s = pd.DataFrame(0.0, index=Cl.index, columns=Cl.columns)
    s += align.astype(float) * 20
    s += (near60 >= 0.95).astype(float) * 20 + ((near60 >= 0.90) & (near60 < 0.95)).astype(float) * 10
    s += trend20.astype(float) * 15 + hot20.astype(float) * 10
    s += volatile.astype(float) * 15
    s += day_pop.astype(float) * 15 + day_up.astype(float) * 5
    s += breakout.astype(float) * 10
    s += vol_surge.astype(float) * 5
    s = s.clip(0, 100)

    liquid = VAL.rolling(20, min_periods=15).mean() >= C.MIN_AVG_VALUE_20D
    eligible = liquid & (V > 0) & ~discont & (near60 >= 0.90) & ~(ret1 >= C.DAY_POP_MAX)
    score = s.where(eligible)

    stage = pd.DataFrame("추세 지속", index=Cl.index, columns=Cl.columns)
    stage = stage.mask(breakout, "돌파").mask(day_pop, "강세 출발")

    # 시장 국면: 60일선 위에 있는 (거래대금 기준 통과) 종목 비율
    breadth = (Cl > ma[60]).where(liquid).mean(axis=1)

    return dict(score=score, stage=stage, align=align, near60=near60, ret1=ret1, ret20=ret20,
                vol20=vol20, vmult5=vmult5, vmult1=vmult1, breakout=breakout, day_pop=day_pop,
                hh20=hh20, hh60=hh60, ma5=ma[5], ma20=ma[20], ma60=ma[60], breadth=breadth,
                avgval20=VAL.rolling(20, min_periods=15).mean())


def stop_price(entry: float) -> float:
    return round(entry * (1 - C.STOP_LOSS))


def today_candidates(w, sig, as_of: str | None = None) -> list[dict]:
    idx = as_of or sig["score"].index[-1]
    row = sig["score"].loc[idx].dropna()
    row = row[row >= C.MIN_SCORE].sort_values(ascending=False).head(C.MAX_CANDIDATES)
    meta, dates = w["meta"], list(w["close"].index)
    i_now = dates.index(idx)
    out = []
    for code, sc in row.items():
        g = lambda k: sig[k].at[idx, code]
        close = float(w["close"].at[idx, code])
        reasons = []
        if bool(g("day_pop")):
            reasons.append(f"당일 {g('ret1')*100:+.1f}% 강세 마감 (거래량 60일 평균의 {g('vmult1'):.1f}배) — 검증에서 가장 일관된 우위 특징")
        if bool(g("align")):
            reasons.append("정배열 (5일선 > 20일선 > 60일선) — 상승 추세 유지")
        nh = g("near60")
        reasons.append(f"60일 최고가 대비 {(nh-1)*100:+.1f}% — " + ("신고가권" if nh >= 0.95 else "고가권 근접"))
        r20 = g("ret20")
        if r20 > C.TREND20_MIN:
            reasons.append(f"최근 20일 {r20*100:+.0f}% 상승" + (" (급등 구간 — 변동성 큼, 손절 엄수)" if r20 > C.TREND20_MAX else " (추세 형성)"))
        if g("vol20") >= C.VOLATILITY_MIN:
            reasons.append(f"일간 변동성 {g('vol20')*100:.1f}% — 움직임이 큰 종목 (목표·손절 도달이 빠름)")
        if bool(g("breakout")):
            reasons.append("거래량 동반 20일 신고가 돌파")
        if g("vmult5") >= C.VOL5_MULT:
            reasons.append(f"최근 5일 거래량이 60일 평균의 {g('vmult5'):.1f}배")
        out.append(dict(
            code=code, name=str(meta.at[code, "name"]), market=str(meta.at[code, "market"]),
            score=round(float(sc), 1), stage=str(g("stage")), close=close,
            chg20=_r(r20), avgval20=_r(g("avgval20")),
            mktcap=_r(w["mktcap"].at[idx, code]), reasons=reasons,
            levels=dict(entry=close, breakout=_r(g("hh20")), ma20=_r(g("ma20")), hh60=_r(g("hh60")),
                        stop=stop_price(close), target=round(close * (1 + C.TARGET_RETURN)),
                        target_pct=C.TARGET_RETURN, stop_pct=C.STOP_LOSS),
            spark=_spark(w, code, i_now),
        ))
    return out


def _spark(w, code, i_now, n=60):
    sl = slice(max(0, i_now - n + 1), i_now + 1)
    c = w["close"][code].iloc[sl].ffill().fillna(0).round(0).astype(int).tolist()
    v = w["volume"][code].iloc[sl].fillna(0).astype(int).tolist()
    return dict(c=c, v=v)


def _r(x):
    return None if x is None or pd.isna(x) else round(float(x), 4)
