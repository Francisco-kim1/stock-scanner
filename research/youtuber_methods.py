"""유튜버·전문가 매집/눌림 기법 일봉 검증 (2026-12-24).

출처(요약): 매집봉(거래량 2~5배+짧은 몸통), 바닥권 거래량 장대양봉과 이후 거래량 급감 눌림,
남석관 기준봉 후 5일선 눌림, 급등 후 2~3일 쉬어가는 엔형 눌림, 서희파더 상한가 다음날 -5% 매수,
세력선(120일선) 돌파, 120일 VWAP(세력 평단) 지지, 적삼병(3양봉), 이평선 밀집 후 돌파, 상한가 다음날 매수.
청산 두 방식: (a) +12%/-5%/10일, (b) -10% 손절+고점 -20% 추적손절/40일. 비교: 같은 날 거래 가능 종목 전체 평균.
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load, sim_fixed, sim_trail, evaluate, COST, ROOT

d = load()
C, O, H, L, V, r1, elig, dates = d["C"], d["O"], d["H"], d["L"], d["V"], d["r1"], d["elig"], d["dates"]
cache = os.path.join(ROOT, "research/_R_cache.npz")
if os.path.exists(cache):
    z = np.load(cache); Ra, Rb = z["Ra"], z["Rb"]
else:
    Ra = sim_fixed(d); Rb = sim_trail(d); np.savez(cache, Ra=Ra, Rb=Rb)
print("청산 계산 완료", flush=True)

v20p = V.shift(1).rolling(20, min_periods=15).mean()
ma = {n: C.rolling(n, min_periods=n).mean() for n in (5, 10, 20, 60, 120)}
body = (C - O).abs() / O
low250 = L.rolling(250, min_periods=120).min(); high250 = H.rolling(250, min_periods=120).max()
def first(sig, gap=10):           # 같은 종목 연속 신호는 첫날만
    return sig & ~(sig.shift(1).rolling(gap, min_periods=1).max().fillna(0).astype(bool))

S = {}
S["① 매집봉: 거래량 3배↑ + 몸통 2% 이내"] = first((V >= 3 * v20p) & (body <= 0.02))
big_bottom = (r1 >= 0.10) & (V >= 5 * v20p) & (C / low250 <= 1.30)
S["② 바닥권 거래량 장대양봉(+10%↑, 거래량 5배↑, 1년 저점 +30% 이내)"] = first(big_bottom)
# ②-b: 장대양봉 후 1~5일 내 거래량 급감(기준봉의 50% 이하) + 기준봉 몸통 중간 위 유지
ev_v = V.where(big_bottom).ffill(limit=5); ev_mid = ((O + C) / 2).where(big_bottom).ffill(limit=5)
recent_bb = big_bottom.shift(1).rolling(5, min_periods=1).max().fillna(0).astype(bool)
S["②-b 바닥 장대양봉 후 거래량 급감 눌림"] = first(recent_bb & ~big_bottom & (V <= 0.5 * ev_v) & (C >= ev_mid))
ref = (r1 >= 0.15) & (V >= 3 * v20p)
ref_recent = ref.shift(2).rolling(9, min_periods=1).max().fillna(0).astype(bool)      # 2~10일 전 기준봉
ref_open = O.where(ref).ffill(limit=10); ref_v = V.where(ref).ffill(limit=10)
S["③ 기준봉(+15%↑) 후 5일선 눌림 (남석관)"] = first(ref_recent & (L <= ma[5]) & (C >= ref_open) & (V <= 0.5 * ref_v))
jump3 = (C / C.shift(3) - 1 >= 0.20) & (C >= C.rolling(20).max())
pk = jump3.shift(2) | jump3.shift(3)
pk_close = C.where(jump3).ffill(limit=3)
S["④ 급등(3일 +20%) 후 2~3일 휴식, 10일선 위 (엔형)"] = first(pk.fillna(False).astype(bool) & (C < pk_close) & (L >= ma[10]))
below = (C < ma[120]).astype(float).shift(1).rolling(60, min_periods=60).sum()
S["⑥ 세력선 돌파: 120일선 아래 50일↑ 후 거래량 2배 돌파"] = first((C > ma[120]) & (C.shift(1) <= ma[120].shift(1)) & (below >= 50) & (V >= 2 * v20p))
vwap = d["VAL"].rolling(120, min_periods=100).sum() / V.rolling(120, min_periods=100).sum().replace(0, np.nan)
S["⑦ 120일 VWAP(세력 평단) 지지"] = first((C >= vwap) & (C <= vwap * 1.03) & (L <= vwap * 1.01) & (vwap > vwap.shift(20)))
bull = C > O
S["⑧ 적삼병: 20일 -10% 하락 후 3양봉 연속"] = first(bull & bull.shift(1) & bull.shift(2) & (C > C.shift(1)) & (C.shift(1) > C.shift(2))
                                          & (C.shift(3) / C.shift(23) - 1 <= -0.10))
mx = np.maximum(np.maximum(ma[5], ma[20]), np.maximum(ma[60], ma[120])); mn = np.minimum(np.minimum(ma[5], ma[20]), np.minimum(ma[60], ma[120]))
S["⑨ 이평선 밀집(5·20·60·120 3% 이내) 후 +5% 거래량 돌파"] = first((mx.shift(1) / mn.shift(1) <= 1.03) & (r1 >= 0.05) & (V >= 2 * v20p))
lu = r1 >= 0.29
S["⑩ 상한가 다음날 시가 매수"] = lu
up = (r1 > 0).to_numpy(); st = np.zeros(up.shape, int)
for i in range(1, len(up)): st[i] = np.where(up[i], st[i - 1] + 1, 0)
stk = pd.DataFrame(st, index=C.index, columns=C.columns)
S["(참고) 8~12일 연속상승 첫날"] = (stk >= 8) & (stk <= 12) & (stk.shift(1) < 8)

E = elig.to_numpy()
rows = []
for name, sig in S.items():
    sg = sig.fillna(False).to_numpy().astype(bool)
    for lab, R in (("a 단기 +12/-5/10일", Ra), ("b 추적손절 40일", Rb)):
        r = evaluate(name, sg, R, E, dates); r["exit"] = lab; rows.append(r)
        if "edge" in r:
            print(f"{name[:34]:34s} {lab:16s} n={r['n']:6d} 평균 {r['avg']:+.2%} 차이 {r['edge']:+.2%}p "
                  f"연도 {r['years_beat']}/{r['years']} | {r['p1']:+.2%} / {r['p2']:+.2%} / {r['p3']:+.2%}", flush=True)
        else:
            print(name, lab, "표본 부족", r["n"])

# ⑤ 서희파더: 상한가 다음날 상한가 종가 -5%에 지정가 매수 (다음날 저가가 닿을 때만)
Cv, Ov, Hv, Lv = C.to_numpy(), O.to_numpy(), H.to_numpy(), L.to_numpy()
T = len(dates)
def trade(t, j, entry_day, e, mode):
    peak = e
    hold = 10 if mode == "a" else 40
    for k in range(entry_day, min(T, entry_day + hold)):
        # 매수 당일은 장중 순서를 알 수 없으므로 목표 도달은 인정하지 않고 손절만 확인 (보수적)
        if mode == "a":
            if k > entry_day and Ov[k, j] <= e * 0.95: return Ov[k, j] / e - 1 - COST
            if k > entry_day and Ov[k, j] >= e * 1.12: return Ov[k, j] / e - 1 - COST
            if Lv[k, j] <= e * 0.95: return -0.05 - COST
            if k > entry_day and Hv[k, j] >= e * 1.12: return 0.12 - COST
        else:
            stop = max(e * 0.9, peak * 0.8)
            if k > entry_day and Ov[k, j] <= stop: return Ov[k, j] / e - 1 - COST
            if Lv[k, j] <= stop: return stop / e - 1 - COST
            if k > entry_day: peak = max(peak, Hv[k, j])
    if entry_day + hold - 1 >= T: return np.nan
    return Cv[entry_day + hold - 1, j] / e - 1 - COST
ti, ji = np.where(lu.to_numpy() & E)
for mode, R in (("a", Ra), ("b", Rb)):
    res = []
    daymean = np.nanmean(np.where(E, R, np.nan), axis=1)
    for t, j in zip(ti, ji):
        if t + 1 >= T: continue
        lvl = Cv[t, j] * 0.95
        if not (Lv[t + 1, j] <= lvl): continue
        e = min(Ov[t + 1, j], lvl)
        r = trade(t, j, t + 1, e, mode)
        if not np.isnan(r): res.append((int(dates[t][:4]), r, daymean[t]))
    df = pd.DataFrame(res, columns=["y", "r", "b"]); df["e"] = df.r - df.b; g = df.groupby("y").e.mean()
    p = lambda a, z: df[(df.y >= a) & (df.y <= z)].e.mean()
    rr = dict(name="⑤ 상한가 다음날 상한가 종가 -5% 지정가 매수 (서희파더)", exit="a 단기 +12/-5/10일" if mode == "a" else "b 추적손절 40일",
              n=len(df), avg=df.r.mean(), base=df.b.mean(), edge=df.e.mean(), win=(df.r > 0).mean(),
              years_beat=int((g > 0).sum()), years=int(len(g)), p1=p(2014, 2020), p2=p(2021, 2024), p3=p(2025, 2026))
    rows.append(rr)
    print(f"{rr['name'][:34]:34s} {rr['exit']:16s} n={rr['n']:6d} 평균 {rr['avg']:+.2%} 차이 {rr['edge']:+.2%}p "
          f"연도 {rr['years_beat']}/{rr['years']} | {rr['p1']:+.2%} / {rr['p2']:+.2%} / {rr['p3']:+.2%}")
json.dump(rows, open(os.path.join(ROOT, "research/youtuber_methods.json"), "w"), ensure_ascii=False, indent=1, default=float)
