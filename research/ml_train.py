"""머신러닝 1차 실험: LightGBM 연도별 재학습(walk-forward) 검증.

검증 연도 Y마다 Y 이전 자료(라벨 겹침 방지 15거래일 간격)로만 학습 → Y년 매일 예측 상위 종목 성과를
같은 날 무작위(그날 전체 평균)·기존 규칙과 비교. 모든 수익률은 +12%/-5%/10일, 다음날 시가, 비용 0.3% 기준.
"""
import json, os
import numpy as np
import pandas as pd
import lightgbm as lgb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
z = np.load(os.path.join(ROOT, "research/ml_panel.npz"), allow_pickle=False)
X, y, t, names, dates = z["X"], z["y"].astype(np.float64), z["t"], list(z["names"]), z["dates"]
crash, streak, dil = z["crash"], z["streak"], z["dil"]
year = np.array([int(d[:4]) for d in dates])[t]
rng = np.random.default_rng(0)
params = dict(objective="regression", learning_rate=0.05, num_leaves=63, min_data_in_leaf=500,
              feature_fraction=0.8, bagging_fraction=0.7, bagging_freq=1, lambda_l2=1.0,
              num_threads=2, verbose=-1, seed=0)
yc = np.clip(y, -0.10, 0.15)   # 이상값 영향 완화(학습용)

pred = np.full(len(y), np.nan)
imp = None
for Y in range(2018, 2027):
    test = year == Y
    if not test.any():
        continue
    first_t = t[test].min()
    tr = np.where(t < first_t - 15)[0]
    if len(tr) > 1_500_000:
        tr = rng.choice(tr, 1_500_000, replace=False)
    m = lgb.train(params, lgb.Dataset(X[tr], yc[tr], feature_name=names), num_boost_round=400)
    pred[test] = m.predict(X[test], num_threads=2)
    imp = m.feature_importance("gain")
    print(f"{Y}: train {len(tr):,} test {test.sum():,}", flush=True)

df = pd.DataFrame(dict(t=t, year=year, y=y, p=pred, crash=crash, streak=streak, dil=dil))
df = df[df.p.notna()]
def daily_top(k, sub=None):
    d = df if sub is None else df[sub(df)]
    top = d.sort_values(["t", "p"], ascending=[True, False]).groupby("t").head(k)
    return top
out = {}
day_mean = df.groupby("t").y.mean()                       # 무작위 선택의 기대값(그날 전체 평균)
rows = []
def summarize(name, trades, compare_daymean=True):
    g = trades.copy(); g["base"] = g.t.map(day_mean)
    r = dict(name=name, n=len(g), avg=g.y.mean(), base=g.base.mean(), edge=(g.y - g.base).mean(),
             win=(g.y > 0).mean(), hit=(g.y >= 0.12 - 0.003 - 1e-9).mean())
    yr = g.groupby("year").apply(lambda x: pd.Series(dict(n=len(x), avg=x.y.mean(), edge=(x.y - x.base).mean())),
                                 include_groups=False)
    r["years_beat"] = int((yr.edge > 0).sum()); r["years"] = int(len(yr))
    r["by_year"] = {int(k): dict(n=int(v.n), avg=round(float(v.avg), 4), edge=round(float(v.edge), 4)) for k, v in yr.iterrows()}
    rows.append(r)
for k in (5, 10, 20):
    summarize(f"모델 상위 {k}", daily_top(k))
summarize("모델 상위 5 (희석공시 제외)", daily_top(5, lambda d: ~d.dil))
summarize("모델 하위 5 (참고: 가장 나쁘다고 본 종목)", df.sort_values(["t", "p"]).groupby("t").head(5))
summarize("기존 규칙: 시장급락 반등(전체 신호)", df[df.crash])
summarize("기존 규칙: 8~12일 연속상승 첫날", df[df.streak])
crash_top = df[df.crash].sort_values(["t", "p"], ascending=[True, False]).groupby("t").head(5)
summarize("시장급락 반등 + 모델 상위 5", crash_top)
# 예측 10분위
df["dec"] = df.groupby("t").p.rank(pct=True).mul(10).clip(upper=9.999).astype(int)
dec = df.groupby("dec").y.mean()
res = dict(rows=rows, decile={int(k): round(float(v), 4) for k, v in dec.items()},
           importance=sorted([(n, float(g)) for n, g in zip(names, imp)], key=lambda x: -x[1])[:15],
           period=[str(dates[df.t.min()]), str(dates[df.t.max()])])
json.dump(res, open(os.path.join(ROOT, "research/ml_result.json"), "w"), ensure_ascii=False, indent=1)
for r in rows:
    print(f"{r['name']:32s} n={r['n']:6d} 평균 {r['avg']:+.2%} 무작위 {r['base']:+.2%} 차이 {r['edge']:+.2%}p "
          f"목표 {r['hit']:.1%} 연도상회 {r['years_beat']}/{r['years']}")
print("10분위(낮음→높음):", " ".join(f"{v:+.2%}" for v in dec.values))
print("중요 지표:", ", ".join(n for n, _ in res["importance"][:10]))
