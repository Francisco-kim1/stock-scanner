import numpy as np, pandas as pd
z=np.load("research/ml_panel.npz"); names=list(z["names"]); X=z["X"]; y=z["y"].astype(float); t=z["t"]; dates=z["dates"]
yr=np.array([int(d[:4]) for d in dates])[t]
keep=yr>=2015
df=pd.DataFrame(X[keep][:, [names.index(k) for k in names if not k.startswith("mkt_") and not k.startswith("rank_")]],
                columns=[k for k in names if not k.startswith("mkt_") and not k.startswith("rank_")])
df["t"]=t[keep]; df["y"]=y[keep]; df["year"]=yr[keep]; df["mr5"]=X[keep][:,names.index("mkt_ret5")]
df["dm"]=df.groupby("t").y.transform("mean"); df["ex"]=df.y-df.dm
rows=[]
for k in [c for c in df.columns if c not in ("t","y","year","mr5","dm","ex")]:
    q=df.groupby("t")[k].rank(pct=True)
    for side,m in (("상위10%",q>=0.9),("하위10%",q<=0.1)):
        s=df[m]; a=s[s.year<=2020].ex.mean(); b=s[(s.year>=2021)&(s.year<=2024)].ex.mean(); c=s[s.year>=2025].ex.mean()
        ys=s.groupby("year").ex.mean(); rows.append((k,side,s.ex.mean(),a,b,c,int((ys>0).sum()),len(ys)))
r=pd.DataFrame(rows,columns=["지표","구간","전체","15~20","21~24","25~26","상회연도","연도"])
r["최저"]=r[["15~20","21~24","25~26"]].min(axis=1)
f={c:"{:+.2%}".format for c in ["전체","15~20","21~24","25~26","최저"]}
pd.set_option("display.width",200)
print(r.sort_values("최저",ascending=False).head(14).to_string(index=False,formatters=f))
