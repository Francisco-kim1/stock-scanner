"""성공률 최우선·손실 최소화 원칙 검증 (2026-12-24).

목표 +5% 1회 매수, 손절·보유기간 조합별로 성공률·최악 손실·연간 신호 주 수를 보고,
'한 번에 한 종목, 끝나면 다음 신호' 방식으로 실제 계좌 흐름(연 수익·최대 낙폭)을 계산.
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load, COST, ROOT

d = load()
C, O, H, L, r1, elig, dates = d["C"], d["O"], d["H"], d["L"], d["r1"], d["elig"], d["dates"]
Cv, Ov, Hv, Lv = (x.to_numpy() for x in (C, O, H, L)); T, N = Cv.shape; E = elig.to_numpy()
liq = d["val20"] >= 5e8
ret5 = C / C.shift(5) - 1; mr5 = ret5.where(liq).mean(axis=1)
gapn = O.shift(-1) / C - 1
cap = d["CAP"]
up = (r1 > 0).to_numpy(); st = np.zeros(up.shape, int)
for i in range(1, T): st[i] = np.where(up[i], st[i - 1] + 1, 0)
prev = np.vstack([np.zeros((1, N), int), st[:-1]])
rank5 = ret5.where(elig).rank(axis=1, pct=True)

def M(x): return x.fillna(False).to_numpy().astype(bool) if hasattr(x, "fillna") else x
sets = {
    "① 시장급락 반등(기존 규칙)": M(((ret5 <= -0.15) & (r1 >= 0.03) & (r1 < 0.15) & (gapn < 0)).mul(mr5 <= -0.05, axis=0)),
    "①' 시장 -5%↓ 날 낙폭 하위 10%": M((rank5 <= 0.10).mul(mr5 <= -0.05, axis=0)),
    "①'' 시장 -3%↓ 날 낙폭 하위 10%": M((rank5 <= 0.10).mul(mr5 <= -0.03, axis=0)),
    "①-대형 시장 -5%↓ 날 시총 1조↑ 낙폭 하위 30%": M(((rank5 <= 0.30) & (cap >= 1e12)).mul(mr5 <= -0.05, axis=0)),
    "② 8~12일 연속상승 첫날": (st >= 8) & (st <= 12) & (prev < 8),
}
rng = np.random.default_rng(3)
rnd = np.zeros((T, N), bool)
for t in range(130, T):
    p = np.where(E[t])[0]
    if len(p): rnd[t, rng.choice(p, min(3, len(p)), replace=False)] = True
sets["무작위(비교)"] = rnd

def trade(t, j, tp, sl, hold):
    e = Ov[t + 1, j]
    if not e > 0: return None
    for k in range(t + 1, min(T, t + 1 + hold)):
        o, h, l = Ov[k, j], Hv[k, j], Lv[k, j]
        if np.isnan(o): continue
        if k > t + 1 and sl is not None and o <= e * (1 - sl): return o / e - 1 - COST, k
        if k > t + 1 and o >= e * (1 + tp): return o / e - 1 - COST, k
        if sl is not None and l <= e * (1 - sl): return -sl - COST, k
        if h >= e * (1 + tp): return tp - COST, k
    k = min(T - 1, t + hold)
    if t + hold >= T: return None
    c = Cv[k, j]
    return (c / e - 1 - COST, k) if c > 0 else None

wk = pd.to_datetime(pd.Series(dates)).dt.to_period("W").to_numpy()
rows = []
for sname, sig in sets.items():
    ti, ji = np.where(sig & E); keep = ti < T - 2; ti, ji = ti[keep], ji[keep]
    for tp, sl, hold in ((0.05, None, 20), (0.05, None, 60), (0.05, 0.05, 20), (0.05, 0.10, 20), (0.05, 0.10, 40), (0.05, 0.15, 40)):
        res = [trade(t, j, tp, sl, hold) for t, j in zip(ti, ji)]
        ok = [i for i, r in enumerate(res) if r is not None]
        r = np.array([res[i][0] for i in ok]); tt = ti[ok]; jj = ji[ok]; ex = np.array([res[i][1] for i in ok])
        if len(r) == 0: continue
        yrs = np.array([int(dates[t][:4]) for t in tt])
        # 계좌: 한 번에 한 종목, 신호 순서대로(같은 날이면 낙폭/정렬 순서 무작위), 끝난 다음날부터 다음 신호
        order = np.lexsort((rng.random(len(tt)), tt))
        eq, free, curve, n_tr, wins = 1.0, -1, [], 0, 0
        for i in order:
            if tt[i] < free: continue
            eq *= 1 + r[i]; free = ex[i] + 1; n_tr += 1; wins += r[i] > 0; curve.append(eq)
        cv = np.array(curve); mdd = float((cv / np.maximum.accumulate(cv) - 1).min()) if len(cv) else 0
        years = (int(dates[-1][:4]) - 2015 + 1)
        cagr = eq ** (1 / years) - 1
        weeks_sig = len(set(wk[tt])); total_weeks = len(set(wk[130:]))
        row = dict(set=sname, rule=f"+{tp:.0%} / " + (f"-{sl:.0%}" if sl else "손절없음") + f" / {hold}일",
                   n=int(len(r)), win=float((r > 0).mean()), avg=float(r.mean()), p5=float(np.quantile(r, 0.05)),
                   worst=float(r.min()), loss_years=int((pd.Series(r).groupby(yrs).mean() < 0).sum()),
                   sig_weeks=weeks_sig / total_weeks, acct_trades=n_tr, acct_win=wins / max(n_tr, 1), cagr=cagr, mdd=mdd)
        rows.append(row)
        print(f"{sname[:26]:26s} {row['rule']:18s} n={row['n']:6d} 성공 {row['win']:.1%} 평균 {row['avg']:+.2%} "
              f"하위5% {row['p5']:+.1%} 최악 {row['worst']:+.0%} 손실연도 {row['loss_years']} | 신호있는 주 {row['sig_weeks']:.0%} | "
              f"계좌 {n_tr}회 성공 {row['acct_win']:.0%} 연 {cagr:+.1%} 최대낙폭 {mdd:+.0%}", flush=True)
json.dump(rows, open(os.path.join(ROOT, "research/winrate_first.json"), "w"), ensure_ascii=False, indent=1)
