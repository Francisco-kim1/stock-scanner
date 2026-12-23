"""최대 7회 분할 물타기(평균단가 낮추기) 검증 (2026-12-24).

- 예산 1을 7등분, 첫 매수는 신호 다음날 시가
- 직전 매수가 대비 step% 하락하면 1회 추가 매수(하루 1회, 최대 7회; 갭이면 시가)
- 평균단가 대비 +tp% 도달 시 전량 매도(갭 상승이면 시가), 같은 날은 목표 확인 후 추가 매수
- 7회 다 산 뒤 평균단가 대비 -fsl% 이면 전량 손절(선택), 최대 60거래일 후 종가 정리
- 비용 0.3%(매도 1회 기준 전체 금액에 부과)
- 비교: 같은 진입에서 예산 전부를 첫날 1회 매수(같은 목표·기간, 손절 없음 / -10% 손절)
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load, COST, ROOT

HOLD = 60
d = load()
C, O, H, L, V, r1, elig, dates = d["C"], d["O"], d["H"], d["L"], d["V"], d["r1"], d["elig"], d["dates"]
Cv, Ov, Hv, Lv = (x.to_numpy() for x in (C, O, H, L))
T, N = Cv.shape
E = elig.to_numpy()
disc = (r1.abs() > 0.30).to_numpy()

# ── 진입 집합 ──
rng = np.random.default_rng(7)
liq = (d["val20"] >= 5e8)
ret5 = C / C.shift(5) - 1
mr5 = ret5.where(liq).mean(axis=1)
gap_next = O.shift(-1) / C - 1
crash = ((ret5 <= -0.15) & (r1 >= 0.03) & (r1 < 0.15) & (gap_next < 0)).mul(mr5 <= -0.05, axis=0).to_numpy()
up = (r1 > 0).to_numpy(); st = np.zeros(up.shape, int)
for i in range(1, T): st[i] = np.where(up[i], st[i - 1] + 1, 0)
streak = (st >= 8) & (st <= 12) & (np.vstack([np.zeros((1, N), int), st[:-1]]) < 8)
sets = {}
rand_t, rand_j = [], []
for t in range(130, T - HOLD - 2):
    pool = np.where(E[t])[0]
    if len(pool):
        pick = rng.choice(pool, min(15, len(pool)), replace=False); rand_t += [t] * len(pick); rand_j += list(pick)
sets["무작위 진입(하루 15종목)"] = (np.array(rand_t), np.array(rand_j))
for nm, m in (("① 시장급락 반등 신호", crash), ("② 8~12일 연속상승 첫날", streak)):
    ti, ji = np.where(m & E); k = ti < T - HOLD - 2; sets[nm] = (ti[k], ji[k])

def windows(ti, ji):
    idx = ti[:, None] + 1 + np.arange(HOLD)[None, :]
    w = {k: M[idx, ji[:, None]] for k, M in (("O", Ov), ("H", Hv), ("L", Lv), ("C", Cv))}
    bad = disc[idx, ji[:, None]].any(axis=1) | np.isnan(w["O"][:, 0]) | ~(w["O"][:, 0] > 0)
    return w, ~bad

def ladder(w, step, tp, fsl):
    O_, H_, L_, C_ = w["O"], w["H"], w["L"], w["C"]
    n = len(O_); unit = 1 / 7
    nb = np.ones(n); cost = unit * np.ones(n); sh = unit / O_[:, 0]; last = O_[:, 0].copy()
    done = np.zeros(n, bool); proceeds = np.zeros(n); days = np.full(n, HOLD)
    for k in range(HOLD):
        o, h, l, c = O_[:, k], H_[:, k], L_[:, k], C_[:, k]
        ok = ~done & ~np.isnan(o)
        avg = cost / sh; tgt = avg * (1 + tp)
        if k > 0:
            g = ok & (o >= tgt); proceeds[g] = sh[g] * o[g]; done |= g; days[g] = k
            ok = ~done & ~np.isnan(o)
        if fsl is not None:
            stp = avg * (1 - fsl)
            if k > 0:
                g = ok & (nb >= 7) & (o <= stp); proceeds[g] = sh[g] * o[g]; done |= g; days[g] = k
                ok = ~done & ~np.isnan(o)
            g = ok & (nb >= 7) & (l <= stp); proceeds[g] = sh[g] * stp[g]; done |= g; days[g] = k
            ok = ~done & ~np.isnan(o)
        g = ok & (h >= tgt); proceeds[g] = sh[g] * tgt[g]; done |= g; days[g] = k
        ok = ~done & ~np.isnan(o)
        lvl = last * (1 - step)
        g = ok & (nb < 7) & (l <= lvl)
        px = np.where((o <= lvl) & (k > 0), o, lvl)
        sh[g] += unit / px[g]; cost[g] += unit; nb[g] += 1; last[g] = px[g]
    rest = ~done
    lastc = pd.DataFrame(C_).ffill(axis=1).to_numpy()[:, -1]
    proceeds[rest] = sh[rest] * lastc[rest]
    pnl = proceeds - cost - COST * cost
    return dict(pnl=pnl, cost=cost, nb=nb, days=days, hit=~rest)

def single(w, tp, sl):
    O_, H_, L_, C_ = w["O"], w["H"], w["L"], w["C"]
    e = O_[:, 0]; n = len(e); out = np.full(n, np.nan); done = np.zeros(n, bool)
    for k in range(HOLD):
        o, h, l = O_[:, k], H_[:, k], L_[:, k]; ok = ~done & ~np.isnan(o)
        if k > 0:
            g = ok & (o >= e * (1 + tp)); out[g] = o[g] / e[g] - 1; done |= g; ok = ~done & ~np.isnan(o)
            if sl is not None:
                g = ok & (o <= e * (1 - sl)); out[g] = o[g] / e[g] - 1; done |= g; ok = ~done & ~np.isnan(o)
        if sl is not None:
            g = ok & (l <= e * (1 - sl)); out[g] = -sl; done |= g; ok = ~done & ~np.isnan(o)
        g = ok & (h >= e * (1 + tp)); out[g] = tp; done |= g
    lastc = pd.DataFrame(C_).ffill(axis=1).to_numpy()[:, -1]
    rest = ~done; out[rest] = lastc[rest] / e[rest] - 1
    return out - COST

rows = []
for sname, (ti, ji) in sets.items():
    w, ok = windows(ti, ji)
    w = {k: v[ok] for k, v in w.items()}; yr = np.array([int(dates[t][:4]) for t in ti[ok]])
    def summ(label, pnl, extra=None):
        df = pd.DataFrame(dict(y=yr, r=pnl)); g = df.groupby("y").r.mean()
        p = lambda a, z: df[(df.y >= a) & (df.y <= z)].r.mean()
        r = dict(set=sname, method=label, n=int(len(df)), avg=float(df.r.mean()), win=float((df.r > 0).mean()),
                 worst=float(df.r.min()), p5=float(df.r.quantile(0.05)), pos_years=int((g > 0).sum()), years=int(len(g)),
                 p1=float(p(2014, 2020)), p2=float(p(2021, 2024)), p3=float(p(2025, 2026)))
        if extra: r.update(extra)
        rows.append(r)
        print(f"{sname[:16]:16s} {label:34s} n={r['n']:6d} 예산대비 {r['avg']:+.2%} 수익거래 {r['win']:.0%} "
              f"하위5% {r['p5']:+.1%} 최악 {r['worst']:+.0%} | {r['p1']:+.2%} / {r['p2']:+.2%} / {r['p3']:+.2%}"
              + (f" | 평균 {extra['avg_buys']:.1f}회, 7회 도달 {extra['full7']:.0%}, 투입 {extra['avg_cost']:.0%}" if extra else ""), flush=True)
    for tp in (0.05, 0.10):
        summ(f"1회 매수 목표+{tp:.0%} 60일(손절 없음)", single(w, tp, None))
        summ(f"1회 매수 목표+{tp:.0%} 손절-10%", single(w, tp, 0.10))
        for step in (0.03, 0.05, 0.07):
            for fsl in (None, 0.15):
                res = ladder(w, step, tp, fsl)
                summ(f"7회 물타기 {step:.0%}간격 목표+{tp:.0%}" + (" 최종손절-15%" if fsl else ""), res["pnl"],
                     dict(avg_buys=float(res["nb"].mean()), full7=float((res["nb"] >= 7).mean()), avg_cost=float(res["cost"].mean())))
json.dump(rows, open(os.path.join(ROOT, "research/averaging_down.json"), "w"), ensure_ascii=False, indent=1)
