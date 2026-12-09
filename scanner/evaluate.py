"""백테스트 + 실제 신호 성과 추적.

가정(보수적): 신호 다음 거래일 시가 1회 매수 → 목표 / 손절 / 40거래일 만료 중 먼저 오는 것.
시가가 손절·목표를 이미 넘어 시작하면 시가로 체결. 같은 날 목표·손절이 모두 닿으면 손절로 처리.
거래비용(COST) 차감. 분할매수 효과는 반영하지 않음.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from .signals import stop_price


def simulate(w, sig, d_idx: int, code: str, stop_override: float | None = None) -> dict | None:
    O, H, L, Cl = w["open"][code].values, w["high"][code].values, w["low"][code].values, w["close"][code].values
    n = len(O)
    if d_idx + 1 >= n or np.isnan(O[d_idx + 1]) or O[d_idx + 1] <= 0:
        return None
    entry = float(O[d_idx + 1])
    stop = stop_override if stop_override else entry * (1 - C.STOP_LOSS)
    target = entry * (1 + C.TARGET_RETURN)
    max_gain = -1.0
    last = d_idx + 1
    for j in range(d_idx + 1, min(n, d_idx + 1 + C.MAX_HOLD_DAYS)):
        if np.isnan(H[j]):
            continue
        last = j
        max_gain = max(max_gain, H[j] / entry - 1)
        if j > d_idx + 1 and O[j] <= stop:      # 갭 하락으로 손절가 아래에서 시작
            return dict(result="손절", ret=O[j] / entry - 1 - C.COST, days=j - d_idx, max_gain=max_gain)
        if j > d_idx + 1 and O[j] >= target:    # 갭 상승으로 목표가 위에서 시작
            return dict(result="목표달성", ret=O[j] / entry - 1 - C.COST, days=j - d_idx, max_gain=max_gain)
        if L[j] <= stop:
            return dict(result="손절", ret=stop / entry - 1 - C.COST, days=j - d_idx, max_gain=max_gain)
        if H[j] >= target:
            return dict(result="목표달성", ret=C.TARGET_RETURN - C.COST, days=j - d_idx, max_gain=max_gain)
    finished = d_idx + C.MAX_HOLD_DAYS < n
    ret = float(Cl[last]) / entry - 1 - C.COST
    return dict(result="기간만료" if finished else "진행중", ret=ret, days=last - d_idx, max_gain=max_gain)


def backtest(w, sig) -> dict:
    score = sig["score"]
    dates = list(score.index)
    trades, last_sig = [], {}
    start = 130  # 지표 안정화 구간
    for i in range(start, len(dates) - 1):
        row = score.iloc[i].dropna()
        row = row[row >= C.MIN_SCORE].sort_values(ascending=False).head(C.MAX_CANDIDATES)
        for code, sc in row.items():
            if i - last_sig.get(code, -10**9) < C.SIGNAL_COOLDOWN:
                continue
            last_sig[code] = i
            r = simulate(w, sig, i, code)
            if r:
                r.update(date=dates[i], code=code, score=float(sc),
                         stage=str(sig["stage"].iat[i, score.columns.get_loc(code)]),
                         regime="상승국면" if sig["breadth"].iat[i] >= 0.5 else "하락국면")
                trades.append(r)
    df = pd.DataFrame(trades)
    return dict(
        period=[dates[start] if len(dates) > start else None, dates[-1] if dates else None],
        n_days=max(0, len(dates) - start),
        summary=_summ(df[df["result"] != "진행중"]) if not df.empty else None,
        by_score=_by(df, pd.cut(df["score"], [0, 70, 80, 90, 101], right=False,
                                labels=["60~69", "70~79", "80~89", "90+"])) if not df.empty else [],
        by_regime=_by(df, df["regime"]) if not df.empty else [],
        by_stage=_by(df, df["stage"]) if not df.empty else [],
        assumptions=f"신호 다음날 시가 1회 매수, 목표 +{C.TARGET_RETURN*100:g}% / 손절 -{C.STOP_LOSS*100:g}% / "
                    f"{C.MAX_HOLD_DAYS}거래일 만료. 갭 발생 시 시가 체결, 같은 날 목표·손절 동시 도달 시 손절 처리. "
                    f"거래비용 {C.COST*100:g}% 차감. 분할매수 미반영.",
    )


def _summ(df: pd.DataFrame) -> dict | None:
    if df is None or df.empty:
        return None
    return dict(
        trades=int(len(df)),
        hit_rate=round(float((df["result"] == "목표달성").mean()), 4),
        stop_rate=round(float((df["result"] == "손절").mean()), 4),
        expire_rate=round(float((df["result"] == "기간만료").mean()), 4),
        avg_ret=round(float(df["ret"].mean()), 4),
        median_days_to_target=(int(df.loc[df["result"] == "목표달성", "days"].median())
                               if (df["result"] == "목표달성").any() else None),
        avg_max_gain=round(float(df["max_gain"].mean()), 4),
    )


def _by(df, key) -> list[dict]:
    done = df[df["result"] != "진행중"]
    out = []
    for k, g in done.groupby(key.loc[done.index], observed=True):
        s = _summ(g)
        if s:
            out.append(dict(group=str(k), **s))
    return out


def track_picks(w, sig, picks_by_date: dict[str, list[dict]]) -> dict:
    """실제로 앱이 보여줬던 후보들의 이후 성과."""
    dates = list(w["close"].index)
    rows, last_seen = [], {}
    for d, picks in sorted(picks_by_date.items()):
        if d not in dates:
            continue
        i = dates.index(d)
        for p in picks:
            if p["code"] not in w["close"].columns:
                continue
            # 같은 종목이 연일 후보에 오르면 첫 신호만 성과로 집계
            prev = last_seen.get(p["code"])
            last_seen[p["code"]] = i
            if prev is not None and i - prev < C.SIGNAL_COOLDOWN:
                continue
            r = simulate(w, sig, i, p["code"])
            if r is None:
                r = dict(result="대기", ret=0.0, days=0, max_gain=0.0)
            rows.append(dict(date=d, code=p["code"], name=p["name"], score=p["score"],
                             stage=p.get("stage"), **{k: (round(v, 4) if isinstance(v, float) else v)
                                                       for k, v in r.items()}))
    df = pd.DataFrame(rows)
    return dict(
        summary=_summ(df[df["result"].isin(["목표달성", "손절", "기간만료"])]) if not df.empty else None,
        open_count=int((df["result"].isin(["진행중", "대기"])).sum()) if not df.empty else 0,
        rows=sorted(rows, key=lambda r: (r["date"], -r["score"]), reverse=True)[:200],
    )
