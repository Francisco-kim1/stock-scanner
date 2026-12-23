import numpy as np, pandas as pd
z=np.load("research/ml_panel.npz"); names=list(z["names"]); X=z["X"]; y=z["y"].astype(float); t=z["t"]; dates=z["dates"]
col=lambda k: X[:,names.index(k)]
df=pd.DataFrame(dict(t=t,y=y,mr5=col("mkt_ret5"),mv=col("mkt_volat20"),mb=col("mkt_breadth60"),r5=col("ret5"),r1=col("ret1"),dil=z["dil"],cap=col("log_cap")))
df["year"]=[int(dates[i][:4]) for i in df.t]
day=df.groupby("t").agg(y=("y","mean"),mr5=("mr5","first"),mv=("mv","first"),mb=("mb","first"),year=("year","first"),n=("y","size"))
day=day[day.year>=2015]
print("전체 거래일",len(day),"평균(아무 종목 동일비중, +12/-5/10일)",f"{day.y.mean():+.2%}")
bins=[-1,-0.08,-0.05,-0.03,0,0.03,1]
day["b"]=pd.cut(day.mr5,bins)
g=day.groupby("b",observed=True).agg(days=("y","size"),avg=("y","mean"),win=("y",lambda s:(s>0).mean()))
print("\n[시장 5일 평균 수익률 구간별: 그날 아무 종목이나 산 평균]"); print(g.to_string(formatters={"avg":"{:+.2%}".format,"win":"{:.0%}".format}))
# 연도별: 시장급락일(mr5<=-5%) vs 나머지
day["crash"]=day.mr5<=-0.05
yt=day.groupby(["year","crash"]).y.agg(["size","mean"]).unstack()
print("\n[연도별] 급락일 수/평균 vs 일반일 평균"); print(yt.to_string(float_format=lambda v:f"{v:+.3f}" if abs(v)<1 else f"{v:.0f}"))
# 급락일 종목 선택: 전체 / 낙폭 하위10% / 대형주
cr=df[df.t.isin(day.index[day.crash])].copy()
cr["drk"]=cr.groupby("t").r5.rank(pct=True)
cr["crk"]=cr.groupby("t").cap.rank(pct=True)
for nm,m in [("급락일 전 종목",cr.y.notna()),("급락일 종목 5일 낙폭 하위 10%",cr.drk<=0.1),("급락일 낙폭 상위(덜 빠진) 10%",cr.drk>=0.9),("급락일 시총 상위 10%",cr.crk>=0.9),("급락일 희석공시 제외",~cr.dil)]:
    s=cr[m]; yr=s.groupby("year").y.mean()
    print(f"{nm:28s} n={len(s):7d} 평균 {s.y.mean():+.2%} | 2015~21 {s[s.year<=2021].y.mean():+.2%} | 2022~26 {s[s.year>=2022].y.mean():+.2%} | 2025 {yr.get(2025,np.nan):+.2%} 2026 {yr.get(2026,np.nan):+.2%}")
