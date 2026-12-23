"""연구 공통: 3,000거래일 일봉 행렬 + 전 종목·전 일자 청산 결과 미리 계산."""
from __future__ import annotations
import glob, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COST = 0.003


def load():
    fs = sorted(glob.glob(os.path.join(ROOT, "data/daily/*.csv.gz")))
    h = pd.concat([pd.read_csv(f, dtype={"code": str, "date": str},
                               usecols=["date", "code", "name", "open", "high", "low", "close", "volume", "value", "mktcap"])
                   for f in fs])
    h = h[~h.name.astype(str).str.contains("스팩")]
    P = {c: h.pivot_table(index="date", columns="code", values=c, aggfunc="last").sort_index()
         for c in ["open", "high", "low", "close", "volume", "value", "mktcap"]}
    C = P["close"].where(P["close"] > 0)
    O = P["open"].where(P["open"] > 0, C); H = P["high"].where(P["high"] > 0, C); L = P["low"].where(P["low"] > 0, C)
    V = P["volume"].fillna(0); VAL = P["value"].fillna(0)
    r1 = C.pct_change(fill_method=None)
    val20 = VAL.rolling(20, min_periods=15).mean()
    disc = r1.abs() > 0.30
    dpast = disc.rolling(130, min_periods=1).max().astype(bool)
    dfut = disc[::-1].rolling(42, min_periods=1).max()[::-1].shift(-1).fillna(0).astype(bool)
    listed = C.notna().cumsum()
    elig = (val20 >= 5e8) & (V > 0) & ~dpast & ~dfut & (listed >= 130) & C.notna()
    return dict(C=C, O=O, H=H, L=L, V=V, VAL=VAL, CAP=P["mktcap"], r1=r1, val20=val20, elig=elig,
                dates=list(C.index), codes=list(C.columns))


def sim_fixed(d, tg=0.12, sl=0.05, hold=10):
    """t일 신호 → t+1 시가 매수, 목표/손절/보유기간. 갭은 시가 체결, 동시 도달은 손절."""
    O, H, L, C = (d[k].to_numpy() for k in "OHLC")
    T, N = O.shape; R = np.full((T, N), np.nan, np.float32)
    for t in range(T - 1 - hold):
        e = O[t + 1]; ok = e > 0; out = np.full(N, np.nan); done = ~ok
        for j in range(t + 1, t + 1 + hold):
            if j > t + 1:
                g = ~done & (O[j] <= e * (1 - sl)); out[g] = O[j][g] / e[g] - 1; done |= g
                g = ~done & (O[j] >= e * (1 + tg)); out[g] = O[j][g] / e[g] - 1; done |= g
            g = ~done & (L[j] <= e * (1 - sl)); out[g] = -sl; done |= g
            g = ~done & (H[j] >= e * (1 + tg)); out[g] = tg; done |= g
        rest = ~done & ok; out[rest] = C[t + hold][rest] / e[rest] - 1
        R[t] = out - COST
    return R


def sim_trail(d, sl=0.10, trail=0.20, hold=40):
    """t+1 시가 매수, 매수가 -sl 손절 + 보유 중 최고가 대비 -trail 추적손절, 최대 hold일."""
    O, H, L, C = (d[k].to_numpy() for k in "OHLC")
    T, N = O.shape; R = np.full((T, N), np.nan, np.float32)
    for t in range(T - 1 - hold):
        e = O[t + 1]; ok = e > 0; out = np.full(N, np.nan); done = ~ok; peak = e.copy()
        for j in range(t + 1, t + 1 + hold):
            stop = np.maximum(e * (1 - sl), peak * (1 - trail))
            if j > t + 1:
                g = ~done & (O[j] <= stop); out[g] = O[j][g] / e[g] - 1; done |= g
            g = ~done & (L[j] <= stop); out[g] = stop[g] / e[g] - 1; done |= g
            peak = np.where(done, peak, np.fmax(peak, H[j]))
        rest = ~done & ok; out[rest] = C[t + hold][rest] / e[rest] - 1
        R[t] = out - COST
    return R


def evaluate(name, sig, R, elig, dates, min_n=30):
    """신호(bool 행렬)의 실현수익을 같은 날 전체(무작위 기대값)와 비교."""
    Rm = np.where(elig, R, np.nan)
    daymean = np.nanmean(Rm, axis=1)
    ti, ji = np.where(sig & elig & ~np.isnan(R))
    if len(ti) < min_n:
        return dict(name=name, n=int(len(ti)))
    r = R[ti, ji].astype(float); b = daymean[ti]
    yr = np.array([int(dates[t][:4]) for t in ti])
    df = pd.DataFrame(dict(y=yr, r=r, b=b, e=r - b))
    g = df.groupby("y").e.mean()
    per = lambda a, z: df[(df.y >= a) & (df.y <= z)]
    out = dict(name=name, n=int(len(df)), avg=df.r.mean(), base=df.b.mean(), edge=df.e.mean(),
               win=(df.r > 0).mean(), years_beat=int((g > 0).sum()), years=int(len(g)))
    for lab, a, z in (("p1", 2014, 2020), ("p2", 2021, 2024), ("p3", 2025, 2026)):
        s = per(a, z); out[lab] = s.e.mean() if len(s) else np.nan; out[lab + "_avg"] = s.r.mean() if len(s) else np.nan
    return out
