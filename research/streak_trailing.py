import glob, numpy as np, pandas as pd
fs=sorted(glob.glob("data/daily/*.csv.gz"))
h=pd.concat([pd.read_csv(f,dtype={"code":str,"date":str},usecols=["date","code","name","open","high","low","close","volume","value"]) for f in fs])
h=h[~h.name.astype(str).str.contains("스팩")]
P={c:h.pivot_table(index="date",columns="code",values=c,aggfunc="last").sort_index() for c in ["open","high","low","close","volume","value"]}
C=P["close"].where(P["close"]>0); O=P["open"].where(P["open"]>0,C); Hh=P["high"].where(P["high"]>0,C); Lw=P["low"].where(P["low"]>0,C)
r1=C.pct_change(fill_method=None); val=P["value"].fillna(0).rolling(20,min_periods=15).mean()
disc=(r1.abs()>0.3); dpast=disc.rolling(130,min_periods=1).max().astype(bool); dfut=disc[::-1].rolling(42,min_periods=1).max()[::-1].shift(-1).fillna(0).astype(bool)
elig=(val>=5e8)&(P["volume"].fillna(0)>0)&~dpast&~dfut
up=(r1>0).to_numpy(); st=np.zeros(up.shape,int)
for i in range(1,len(up)): st[i]=np.where(up[i],st[i-1]+1,0)
S=pd.DataFrame(st,index=C.index,columns=C.columns)
sig=elig&(S>=8)&(S<=12)&(S.shift(1)<8)
Ov,Hv,Lv,Cv=O.values,Hh.values,Lw.values,C.values; T=len(C)
def trade(t,j):
    if t+1>=T or np.isnan(Ov[t+1,j]): return np.nan
    e=Ov[t+1,j]; peak=e
    for k in range(t+1,min(T,t+41)):
        if np.isnan(Lv[k,j]): continue
        stop=max(e*0.9,peak*0.8)
        if k>t+1 and Ov[k,j]<=stop: return Ov[k,j]/e-1-0.003
        if Lv[k,j]<=stop: return stop/e-1-0.003
        peak=max(peak,Hv[k,j])
    if t+40>=T: return np.nan
    last=t+40
    return Cv[last,j]/e-1-0.003
dates=list(C.index); rng=np.random.default_rng(1)
rows=[]
ti,ji=np.where(sig.values)
for t,j in zip(ti,ji):
    r=trade(t,j)
    if np.isnan(r): continue
    pool=np.where(elig.values[t])[0]; rb=[trade(t,k) for k in rng.choice(pool,min(10,len(pool)),replace=False)]
    rows.append((dates[t][:4],r,np.nanmean(rb)))
d=pd.DataFrame(rows,columns=["year","r","rand"])
g=d.groupby("year").agg(n=("r","size"),avg=("r","mean"),rand=("rand","mean")); g["edge"]=g.avg-g.rand
print(f"전체 n={len(d)} 평균 {d.r.mean():+.2%} 무작위 {d.rand.mean():+.2%} 차이 {d.r.mean()-d.rand.mean():+.2%}p 수익거래 {(d.r>0).mean():.0%}")
print(g.to_string(formatters={"avg":"{:+.2%}".format,"rand":"{:+.2%}".format,"edge":"{:+.2%}".format}))
# ── 시장 국면별 ──
liq=(val>=5e8)
mr20=(C/C.shift(20)-1).where(liq).mean(axis=1); br=(C>C.rolling(60,min_periods=60).mean()).where(liq).mean(axis=1)
mr5=(C/C.shift(5)-1).where(liq).mean(axis=1)
rows2=[]
for (t,j) in zip(ti,ji):
    pass
d2=[]
k=0
for t,j in zip(ti,ji):
    r=trade(t,j)
    if np.isnan(r): continue
    d2.append((dates[t][:4],r,mr20.iloc[t],br.iloc[t],mr5.iloc[t]))
d2=pd.DataFrame(d2,columns=["year","r","mr20","br","mr5"]); d2["rand"]=d["rand"].values
for nm,m in [("시장 20일 상승 중(>0)",d2.mr20>0),("시장 20일 하락 중(<=0)",d2.mr20<=0),("60일선 위 종목 50%↑",d2.br>=0.5),("60일선 위 종목 50%↓",d2.br<0.5),("시장 20일 >0 & 50%↑",(d2.mr20>0)&(d2.br>=0.5))]:
    s=d2[m]; ys=s.groupby("year").r.mean()
    print(f"{nm:24s} n={len(s):5d} 평균 {s.r.mean():+.2%} 무작위 {s.rand.mean():+.2%} | 플러스 연도 {(ys>0).sum()}/{len(ys)} | 2015~20 {s[s.year<='2020'].r.mean():+.2%} 2021~24 {s[(s.year>='2021')&(s.year<='2024')].r.mean():+.2%} 2025~26 {s[s.year>='2025'].r.mean():+.2%}")
