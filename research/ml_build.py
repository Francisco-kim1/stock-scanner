"""머신러닝 1차 실험용 학습 자료 생성.

- 입력: data/daily/*.csv.gz (3,000거래일, 코스피+코스닥)
- 결과(라벨): t일 종가 기준 신호 → t+1일 시가 매수 → +12% 목표 / -5% 손절 / 10거래일 정리, 비용 0.3%
  (갭으로 목표·손절을 넘어 시작하면 시가 체결, 같은 날 둘 다 닿으면 손절)
- 지표: t일 종가까지 알 수 있는 값만 사용 (미래 정보 없음)
- 출력: research/ml_panel.npz
"""
from __future__ import annotations
import glob, os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TG, SL, HOLD, COST = 0.12, 0.05, 10, 0.003

files = sorted(glob.glob(os.path.join(ROOT, "data/daily/*.csv.gz")))
frames = [pd.read_csv(f, dtype={"code": str, "date": str},
                      usecols=["date", "code", "name", "open", "high", "low", "close", "volume", "value", "mktcap"])
          for f in files]
h = pd.concat(frames, ignore_index=True)
h = h[~h["name"].astype(str).str.contains("스팩")]
dates = sorted(h["date"].unique())
codes = sorted(h["code"].unique())
di = {d: i for i, d in enumerate(dates)}; ci = {c: i for i, c in enumerate(codes)}
T, N = len(dates), len(codes)
r_i = h["date"].map(di).to_numpy(); c_i = h["code"].map(ci).to_numpy()
def mat(col):
    m = np.full((T, N), np.nan, dtype=np.float64)
    m[r_i, c_i] = pd.to_numeric(h[col], errors="coerce").to_numpy(dtype=float)
    return m
C = mat("close"); C[C <= 0] = np.nan
O, H, L = mat("open"), mat("high"), mat("low")
for M in (O, H, L):
    bad = ~(M > 0); M[bad] = C[bad]
V = np.nan_to_num(mat("volume")); VAL = np.nan_to_num(mat("value")); CAP = mat("mktcap")
del h, frames
print("panel", T, N, flush=True)

dfC = pd.DataFrame(C)
def roll(M, n, fn, mp=None):
    return getattr(pd.DataFrame(M).rolling(n, min_periods=mp or n), fn)().to_numpy()
def shift(M, k):
    out = np.full_like(M, np.nan, dtype=np.float64)
    if k > 0: out[k:] = M[:-k]
    elif k < 0: out[:k] = M[-k:]
    else: out[:] = M
    return out

ret1 = C / shift(C, 1) - 1
disc = np.abs(ret1) > 0.30                                    # 분할·병합 등 가격 불연속
disc_past = roll(disc.astype(float), 130, "max", 1) > 0
disc_fut = shift(roll(disc.astype(float), HOLD + 1, "max", 1), -(HOLD + 1)) > 0   # 라벨 왜곡 방지용(평가 공통 적용)
avgval20 = roll(VAL, 20, "mean", 15)
listed = np.cumsum(~np.isnan(C), axis=0)
elig = (avgval20 >= 5e8) & (V > 0) & ~disc_past & ~disc_fut & (listed >= 130) & ~np.isnan(C)

# ── 라벨: 실현 수익률 ──
R = np.full((T, N), np.nan, dtype=np.float32)
for t in range(T - 1 - HOLD):
    e = O[t + 1]; ok = (e > 0) & ~np.isnan(e)
    out = np.full(N, np.nan); done = ~ok
    for j in range(t + 1, t + 1 + HOLD):
        if j > t + 1:
            g = ~done & (O[j] <= e * (1 - SL)); out[g] = O[j][g] / e[g] - 1; done |= g
            g = ~done & (O[j] >= e * (1 + TG)); out[g] = O[j][g] / e[g] - 1; done |= g
        g = ~done & (L[j] <= e * (1 - SL)); out[g] = -SL; done |= g
        g = ~done & (H[j] >= e * (1 + TG)); out[g] = TG; done |= g
    rest = ~done & ok; out[rest] = C[t + HOLD][rest] / e[rest] - 1
    R[t] = out - COST
gap_next = shift(O, -1) / C - 1               # 다음날 시가 갭: 규칙 비교용(진입 시점에 알 수 있음), 모델 입력 아님
print("labels done", flush=True)

# ── 지표 ── (메모리 절약: 저장 시 float32)
class F32(dict):
    def __setitem__(self, k, v):
        super().__setitem__(k, np.asarray(v, dtype=np.float32))
F = F32()
for n in (1, 3, 5, 10, 20, 60, 120):
    F[f"ret{n}"] = C / shift(C, n) - 1
F["gap_today"] = O / shift(C, 1) - 1
F["range_today"] = (H - L) / C
F["close_pos"] = (C - L) / np.where(H - L > 0, H - L, np.nan)
v20 = roll(V, 20, "mean", 15); v60 = roll(V, 60, "mean", 40)
F["vol_r1_20"] = V / np.where(shift(v20, 1) > 0, shift(v20, 1), np.nan)
F["vol_r5_60"] = roll(V, 5, "mean") / np.where(shift(v60, 1) > 0, shift(v60, 1), np.nan)
F["vol_r20_60"] = v20 / np.where(v60 > 0, v60, np.nan)
F["log_value20"] = np.log10(np.where(avgval20 > 0, avgval20, np.nan))
F["log_cap"] = np.log10(np.where(CAP > 0, CAP, np.nan))
for n in (5, 20, 60):
    F[f"volat{n}"] = roll(ret1, n, "std", max(3, n * 3 // 4))
for n in (5, 20, 60, 120):
    ma = roll(C, n, "mean"); F[f"dist_ma{n}"] = C / ma - 1
    if n in (20, 60): F[f"slope_ma{n}"] = ma / shift(ma, 5) - 1
for n in (20, 60, 250):
    F[f"near_hi{n}"] = C / roll(H, n, "max", n * 2 // 3) - 1
    F[f"above_lo{n}"] = C / roll(L, n, "min", n * 2 // 3) - 1
up = (ret1 > 0).astype(np.int16); dn = (ret1 < 0).astype(np.int16)
su = np.zeros((T, N), np.int16); sd = np.zeros((T, N), np.int16)
for t in range(1, T):
    su[t] = np.where(up[t] == 1, su[t - 1] + 1, 0); sd[t] = np.where(dn[t] == 1, sd[t - 1] + 1, 0)
F["streak_up"] = su.astype(float); F["streak_dn"] = sd.astype(float)
F["updays20"] = roll(up.astype(float), 20, "sum")
F["maxret20"] = roll(ret1, 20, "max"); F["minret20"] = roll(ret1, 20, "min")
F["limitup_prev"] = (shift(ret1, 1) >= 0.29).astype(float)
F["bigmove5"] = roll((np.abs(ret1) >= 0.04).astype(float), 5, "sum")
F["listed_days"] = np.minimum(listed, 3000).astype(float)
# 시장 전체 (거래대금 5억↑ 종목 평균)
liq = (avgval20 >= 5e8) & ~np.isnan(C)
def xs_mean(M):
    X = np.where(liq, M, np.nan); return np.nanmean(X, axis=1)
mk = {"mkt_ret1": xs_mean(ret1), "mkt_ret5": xs_mean(F["ret5"]), "mkt_ret20": xs_mean(F["ret20"]),
      "mkt_breadth60": xs_mean((F["dist_ma60"] > 0).astype(float)), "mkt_volat20": xs_mean(F["volat20"])}
for k, v in mk.items():
    F[k] = np.repeat(v[:, None], N, axis=1)
# 단면 순위 (그날 종목들 사이 백분위)
for k in ("ret5", "ret20", "vol_r5_60", "volat20"):
    X = np.where(elig, F[k], np.nan)
    F[f"rank_{k}"] = pd.DataFrame(X).rank(axis=1, pct=True).to_numpy()
# 희석 공시 (최근 60거래일 내 유상증자·CB·BW·EB·전환·신주인수권 행사·감자)
dl = pd.read_csv(os.path.join(ROOT, "data/dart/dilute_list.csv"), dtype=str)
dil = np.zeros((T, N), np.float32)
darr = np.array(dates)
for sc, dt in zip(dl["stock_code"], dl["rcept_dt"]):
    if sc in ci and isinstance(dt, str):
        k = np.searchsorted(darr, dt)
        if k < T: dil[k, ci[sc]] = 1
F["dilute60"] = (roll(dil.astype(float), 60, "max", 1) > 0).astype(float)
print("features", len(F), flush=True)

# ── 시장급락 반등 규칙 (기존 주력 후보) ──
crash_rule = (mk["mkt_ret5"][:, None] <= -0.05) & (F["ret5"] <= -0.15) & (ret1 >= 0.03) & (ret1 < 0.15) \
             & (avgval20 >= 5e8) & (gap_next < 0)
streak_rule = (su >= 8) & (su <= 12) & (shift(su, 1) < 8)   # 8~12일 연속상승 첫날 (보조 규칙과 진입 기준만 같음, 청산은 이번 실험 기준)

ti, ni = np.where(elig & ~np.isnan(R))
names = list(F.keys())
X = np.empty((len(ti), len(names)), np.float32)
for j, k in enumerate(names):
    X[:, j] = F[k][ti, ni]
np.savez_compressed(os.path.join(ROOT, "research/ml_panel.npz"), X=X, y=R[ti, ni], t=ti.astype(np.int32),
                    n=ni.astype(np.int32), names=np.array(names), dates=np.array(dates), codes=np.array(codes),
                    crash=crash_rule[ti, ni], streak=streak_rule[ti, ni], dil=F["dilute60"][ti, ni] > 0)
print("rows", len(ti), "saved", flush=True)
