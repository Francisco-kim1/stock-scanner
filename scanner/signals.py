"""매집 신호 엔진 v0.1 — 전 종목·전 일자를 표(날짜×종목)로 한 번에 계산.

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
    Cl, H, L, V, VAL = w["close"], w["high"], w["low"], w["volume"].fillna(0), w["value"].fillna(0)
    ma = {n: Cl.rolling(n, min_periods=n).mean() for n in (5, 20, 60, 120)}
    v60prev = V.shift(1).rolling(60, min_periods=40).mean()
    v20prev = V.shift(1).rolling(20, min_periods=15).mean()

    # ① 매집 거래량일: 평균 3배 이상 + 상승 마감
    mult = V / v60prev.replace(0, np.nan)
    accum = (mult >= C.ACCUM_VOL_MULT) & (Cl > Cl.shift(1))

    # 최근 20일 내 '가장 최근' 매집일 찾기 + 그 이후 저가 유지 여부
    ref_k = pd.DataFrame(np.nan, index=Cl.index, columns=Cl.columns)
    ref_mult, ref_low, hold = ref_k.copy(), ref_k.copy(), pd.DataFrame(False, index=Cl.index, columns=Cl.columns)
    for k in range(C.ACCUM_LOOKBACK - 1, -1, -1):           # 먼 날 → 가까운 날 순으로 덮어씀
        a_k = accum.shift(k).fillna(False).astype(bool)
        low_k = L.shift(k)
        after_min = L.rolling(k, min_periods=1).min() if k > 0 else low_k
        held = (after_min >= low_k) if k > 0 else pd.DataFrame(True, index=Cl.index, columns=Cl.columns)
        ref_k = ref_k.mask(a_k, k)
        ref_mult = ref_mult.mask(a_k, mult.shift(k))
        ref_low = ref_low.mask(a_k, low_k)
        hold = hold.mask(a_k, held)
    has_accum = ref_k.notna()

    # ② 횡보, ③ 이평 수렴
    range20 = H.rolling(20, min_periods=20).max() / L.rolling(20, min_periods=20).min() - 1
    mx = np.maximum(np.maximum(ma[5], ma[20]), ma[60])
    mn = np.minimum(np.minimum(ma[5], ma[20]), ma[60])
    conv = mx / mn - 1

    # ④ OBV 다이버전스 (주가는 제자리인데 거래량 기준 매수세 누적)
    obv = (np.sign(Cl.diff()).fillna(0) * V).cumsum()
    obv_rise = (obv - obv.shift(20)) / V.rolling(20, min_periods=20).sum().replace(0, np.nan)
    pchg20 = Cl / Cl.shift(20) - 1
    obv_div = (obv_rise >= C.OBV_RISE_MIN) & (pchg20 <= C.OBV_PRICE_FLAT_MAX)

    # ⑤ 돌파: 20일 신고가 + 거래량 + 정배열
    hh20 = H.shift(1).rolling(20, min_periods=20).max()
    breakout = (Cl >= hh20) & (V >= C.BREAKOUT_VOL_MULT * v20prev) & (Cl > ma[20]) & (ma[20] > ma[60])

    liquid = VAL.rolling(20, min_periods=15).mean() >= C.MIN_AVG_VALUE_20D
    trading = V > 0
    ma60_up = ma[60] >= ma[60].shift(5)
    overheat = pchg20 > C.OVERHEAT_20D

    # 점수 (0~100)
    s = pd.DataFrame(0.0, index=Cl.index, columns=Cl.columns)
    s += has_accum * (20 + (ref_mult.clip(upper=8) - C.ACCUM_VOL_MULT).fillna(0) * 2)   # 최대 30
    s += (has_accum & hold) * 10
    s += (range20 <= C.RANGE_MAX_20D) * 15
    s += (conv <= C.MA_CONVERGENCE_MAX) * 15
    s += obv_div * 15
    s += breakout * 15
    s += ma60_up.fillna(False) * 5
    s -= overheat.fillna(False) * 25
    s = s.clip(0, 100)

    eligible = liquid & trading & (has_accum | obv_div)
    score = s.where(eligible)

    return dict(score=score, ref_k=ref_k, ref_mult=ref_mult, ref_low=ref_low, hold=hold,
                range20=range20, conv=conv, obv_rise=obv_rise, obv_div=obv_div, pchg20=pchg20,
                breakout=breakout, hh20=hh20, ma5=ma[5], ma20=ma[20], ma60=ma[60], ma60_up=ma60_up,
                overheat=overheat, avgval20=VAL.rolling(20, min_periods=15).mean())


def _stage(breakout: bool, has_accum: bool, hold: bool) -> str:
    if breakout:
        return "돌파"
    if has_accum and hold:
        return "매집 관찰"
    return "초기 징후"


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
        k = g("ref_k")
        has_acc = not pd.isna(k)
        hold = bool(g("hold")) if has_acc else False
        brk = bool(g("breakout"))
        reasons = []
        if has_acc:
            acc_date = dates[i_now - int(k)]
            reasons.append(f"{_fmt_date(acc_date)} 거래량이 직전 60일 평균의 {g('ref_mult'):.1f}배로 급증하며 상승 마감 (매집 추정일)")
            reasons.append("이후 매집일 저가를 깨지 않고 유지 → 물량을 털지 않은 흔적" if hold
                           else "⚠ 이후 매집일 저가를 한 차례 이탈 — 매집 가설 약화")
        if g("range20") <= C.RANGE_MAX_20D:
            reasons.append(f"최근 20일 고저폭 {g('range20')*100:.1f}% — 좁은 박스권 횡보 (가격 관리 구간)")
        if g("conv") <= C.MA_CONVERGENCE_MAX:
            reasons.append(f"5·20·60일선 간격 {g('conv')*100:.1f}% — 이동평균선 수렴 (방향 전환 임박)")
        if bool(g("obv_div")):
            reasons.append(f"주가 20일 변동 {g('pchg20')*100:+.1f}%인데 OBV는 거래량의 {g('obv_rise')*100:.0f}%만큼 순증 — 숨은 매수세")
        if brk:
            reasons.append("거래량 동반 20일 신고가 돌파 + 정배열(종가>20일선>60일선)")
        if bool(g("overheat")):
            reasons.append(f"⚠ 20일 상승률 {g('pchg20')*100:.0f}% — 이미 급등, 추격 주의")
        stop = _stop_price(close, g("ref_low"))
        out.append(dict(
            code=code, name=str(meta.at[code, "name"]), market=str(meta.at[code, "market"]),
            score=round(float(sc), 1), stage=_stage(brk, has_acc, hold), close=close,
            chg20=_r(g("pchg20")), avgval20=_r(g("avgval20")),
            mktcap=_r(w["mktcap"].at[idx, code]), reasons=reasons,
            levels=dict(entry=close, breakout=_r(g("hh20")), ma20=_r(g("ma20")),
                        stop=stop, target=round(close * (1 + C.TARGET_RETURN))),
            spark=_spark(w, code, i_now),
        ))
    return out


def _stop_price(entry: float, ref_low) -> float:
    floor = entry * (1 - C.STOP_FLOOR)
    if ref_low is None or pd.isna(ref_low):
        return round(floor)
    return round(max(float(ref_low) * 0.99, floor))


def _spark(w, code, i_now, n=60):
    sl = slice(max(0, i_now - n + 1), i_now + 1)
    c = w["close"][code].iloc[sl].ffill().fillna(0).round(0).astype(int).tolist()
    v = w["volume"][code].iloc[sl].fillna(0).astype(int).tolist()
    return dict(c=c, v=v)


def _r(x):
    return None if x is None or pd.isna(x) else round(float(x), 4)


def _fmt_date(s: str) -> str:
    return f"{s[4:6]}/{s[6:8]}"
