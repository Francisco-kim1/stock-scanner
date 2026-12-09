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

    # ── 일목균형표 (9·26·52) ──
    L = w["low"]
    mid = lambda n: (H.rolling(n, min_periods=n).max() + L.rolling(n, min_periods=n).min()) / 2
    tenkan, kijun = mid(9), mid(26)
    span1_raw, span2_raw = (tenkan + kijun) / 2, mid(52)
    span1, span2 = span1_raw.shift(26), span2_raw.shift(26)      # 오늘 위치의 구름
    ctop = np.maximum(span1, span2)
    above_cloud = Cl > ctop
    cloud_break = above_cloud & ~above_cloud.shift(1, fill_value=False)
    cloud_break3 = cloud_break.rolling(3, min_periods=1).max().astype(bool)   # 최근 3일 내 구름 돌파
    chikou_up = Cl > Cl.shift(26)                                 # 후행스팬이 26일 전 주가 위
    tk_up = tenkan > kijun
    future_bull = span1_raw > span2_raw                           # 26일 뒤 구름 양운
    sanyaku = above_cloud & tk_up & chikou_up                     # 삼역호전

    # ── 연속 상승 ──
    upd = (Cl > Cl.shift(1)).to_numpy()
    st = np.zeros(upd.shape, dtype=int)
    for i in range(1, len(upd)):
        st[i] = np.where(upd[i], st[i - 1] + 1, 0)
    streak = pd.DataFrame(st, index=Cl.index, columns=Cl.columns)
    streak7 = (streak >= C.STREAK_MIN) & (streak <= C.STREAK_MIN + 2)   # 7~9일째 연속 상승

    chase = (near60 >= 0.95) & volatile                           # 고점 + 고변동성 (검증상 불리)

    s = pd.DataFrame(0.0, index=Cl.index, columns=Cl.columns)
    s += cloud_break3.astype(float) * C.W_CLOUD_BREAK
    s += above_cloud.astype(float) * C.W_ABOVE_CLOUD
    s += chikou_up.astype(float) * C.W_CHIKOU
    s += tk_up.astype(float) * C.W_TENKAN
    s += future_bull.astype(float) * C.W_FUTURE_CLOUD
    s += streak7.astype(float) * C.W_STREAK
    s += align.astype(float) * C.W_ALIGN
    s += breakout.astype(float) * C.W_BREAKOUT
    s -= chase.astype(float) * C.W_CHASE_PENALTY
    s = s.clip(0, 100)

    liquid = VAL.rolling(20, min_periods=15).mean() >= C.MIN_AVG_VALUE_20D
    eligible = liquid & (V > 0) & ~discont & ~(ret1 >= C.DAY_POP_MAX)
    score = s.where(eligible)

    stage = pd.DataFrame("추세 지속", index=Cl.index, columns=Cl.columns)
    stage = stage.mask(sanyaku, "삼역호전").mask(streak7, "연속 상승").mask(cloud_break3, "구름 돌파")

    # 시장 국면: 60일선 위에 있는 (거래대금 기준 통과) 종목 비율
    breadth = (Cl > ma[60]).where(liquid).mean(axis=1)

    return dict(score=score, stage=stage, align=align, cloud_break3=cloud_break3, above_cloud=above_cloud,
                chikou_up=chikou_up, tk_up=tk_up, future_bull=future_bull, sanyaku=sanyaku, streak=streak,
                streak7=streak7, chase=chase, tenkan=tenkan, kijun=kijun, ctop=ctop, near60=near60, ret1=ret1, ret20=ret20,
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
        if bool(g("cloud_break3")):
            reasons.append("일목: 최근 3일 내 구름대 상향 돌파 (일목 신호 중 검증 성과가 가장 나았음)")
        elif bool(g("above_cloud")):
            reasons.append("일목: 종가가 구름 위")
        if bool(g("chikou_up")):
            reasons.append("일목: 후행스팬이 26일 전 주가 위")
        if bool(g("tk_up")):
            reasons.append("일목: 전환선 > 기준선")
        if bool(g("future_bull")):
            reasons.append("일목: 26일 뒤 구름이 양운 (선행스팬1 > 선행스팬2)")
        if bool(g("streak7")):
            reasons.append(f"{int(g('streak'))}거래일 연속 상승 (7일 연속 상승 단독 검증: 기준보다 우위)")
        if bool(g("align")):
            reasons.append("정배열 (5일선 > 20일선 > 60일선)")
        if bool(g("breakout")):
            reasons.append("거래량 동반 20일 신고가 돌파")
        if bool(g("chase")):
            reasons.append(f"⚠ 60일 고점 근처({(g('near60')-1)*100:+.1f}%) + 변동성 큼 — 고점 추격은 검증상 불리 (감점)")
        r20 = g("ret20")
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
