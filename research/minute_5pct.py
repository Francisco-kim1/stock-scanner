"""1분봉으로 목표 +5% 판정 (2026-12-24).

자료: data/minute_os (급락반등 신호 다음날, 일 최대 10종목, 2025-12-15~2026-12-10),
      data/minute (변동성 모델 상위 10 + 무작위 10, 같은 기간). 시세만, 주문 없음.
매수: 신호 다음날 09:00 첫 분봉 시가. 비용 0.3%.
(1) 당일 청산: +5% 목표 / 손절 -3%·-5%·없음, 미도달 시 종가
(2) 원칙 전략: 첫날은 분봉으로 목표·손절 순서 판정, 이후 일봉으로 +5% / -10% / 20거래일
"""
import glob, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load, COST, ROOT

d = load()
dates = d["dates"]; di = {x: i for i, x in enumerate(dates)}
C, O, H, L, r1 = d["C"], d["O"], d["H"], d["L"], d["r1"]
liq = d["val20"] >= 5e8
ret5 = C / C.shift(5) - 1; mr5 = ret5.where(liq).mean(axis=1)

def load_min(folder):
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, f"data/{folder}/*.csv.gz"))):
        m = pd.read_csv(f, dtype={"code": str, "time": str}); m["date"] = os.path.basename(f)[:8]; out.append(m)
    m = pd.concat(out); m["time"] = m["time"].str.zfill(6)
    return m.sort_values(["date", "code", "time"])

def first_cross(g, e, tp, sl):
    """분봉 순서대로 목표/손절 중 먼저 닿는 것. 같은 분봉에서 둘 다면 손절(보수적)."""
    hi, lo = g["high"].to_numpy(float), g["low"].to_numpy(float)
    t_hit = np.argmax(hi >= e * (1 + tp)) if (hi >= e * (1 + tp)).any() else None
    t_stop = (np.argmax(lo <= e * (1 - sl)) if (lo <= e * (1 - sl)).any() else None) if sl else None
    if t_stop is not None and (t_hit is None or t_stop <= t_hit): return "stop", -sl, t_stop
    if t_hit is not None: return "hit", tp, t_hit
    return "close", g["close"].to_numpy(float)[-1] / e - 1, None

def daily_continue(code, i0, e, tp=0.05, sl=0.10, hold=20):
    """첫날(i0) 이후 일봉으로 목표/손절/기간."""
    for k in range(i0 + 1, min(len(dates), i0 + hold)):
        o, h, l = O.iat[k, O.columns.get_loc(code)], H.iat[k, H.columns.get_loc(code)], L.iat[k, L.columns.get_loc(code)]
        if np.isnan(o): continue
        if o <= e * (1 - sl): return o / e - 1, "stop", k - i0
        if o >= e * (1 + tp): return o / e - 1, "hit", k - i0
        if l <= e * (1 - sl): return -sl, "stop", k - i0
        if h >= e * (1 + tp): return tp, "hit", k - i0
    k = min(len(dates) - 1, i0 + hold - 1)
    c = C.iat[k, C.columns.get_loc(code)]
    return (c / e - 1, "time", k - i0) if c > 0 else (np.nan, "na", 0)

rows = []
for folder in ("minute_os", "minute"):
    m = load_min(folder)
    for (dt, code, grp), g in m.groupby(["date", "code", "group"]):
        g = g[g["time"] >= "090000"]
        if len(g) < 30 or dt not in di or code not in C.columns: continue
        e = float(g["open"].iloc[0])
        if not e > 0: continue
        i0 = di[dt]; s = i0 - 1
        dcl = C.iat[i0, C.columns.get_loc(code)]; mcl = float(g["close"].iloc[-1])
        fac = dcl / mcl if (dcl > 0 and mcl > 0) else np.nan          # 분봉(수정주가)·일봉(원주가) 기준 차이 보정
        rec = dict(src=folder, group=grp if folder == "minute" else "급락반등", date=dt, code=code,
                   crash=bool(mr5.iat[s] <= -0.05), gapdown=bool(e < C.iat[s, C.columns.get_loc(code)]),
                   maxup=float(g["high"].max() / e - 1), fac=float(fac))
        for sl in (0.03, 0.05, None):
            res, r, t = first_cross(g, e, 0.05, sl)
            rec[f"day_{sl}"] = r - COST; rec[f"dayres_{sl}"] = res
            if sl is None: rec["t_hit"] = t
        # 원칙 전략: 첫날 분봉으로 +5%/-10% 판정 → 미결이면 일봉으로 이어감
        res, r, t = first_cross(g, e, 0.05, 0.10)
        if res in ("hit", "stop"): rec["rule"] = r - COST; rec["rule_res"] = res; rec["rule_days"] = 1
        else:
            rr, how, nd = daily_continue(code, i0, e * fac); rec["rule"] = rr - COST; rec["rule_res"] = how; rec["rule_days"] = nd + 1
        rows.append(rec)
df = pd.DataFrame(rows)
df.to_csv(os.path.join(ROOT, "research/minute_5pct.csv"), index=False)

def show(name, s):
    if len(s) == 0: return
    print(f"\n[{name}] {len(s)}건 | 장중 +5% 한 번이라도 도달 {(s.maxup >= 0.05).mean():.0%} "
          f"(도달 시 중앙 {np.nanmedian(s.t_hit):.0f}분 후)")
    for sl in (0.03, 0.05, None):
        lab = f"-{int(sl*100)}%" if sl else "없음"
        x = s[f"day_{sl}"]; res = s[f"dayres_{sl}"]
        print(f"  당일청산 +5%/손절{lab:4s}: 성공 {(res=='hit').mean():.0%} 손절 {(res=='stop').mean():.0%} 평균 {x.mean():+.2%} 수익거래 {(x>0).mean():.0%} 최악 {x.min():+.1%}")
    x = s["rule"]
    print(f"  원칙전략 +5%/-10%/20일(첫날 분봉 판정): 성공 {(s.rule_res=='hit').mean():.0%} 손절 {(s.rule_res=='stop').mean():.0%} "
          f"기간만료 {(s.rule_res=='time').mean():.0%} 평균 {x.mean():+.2%} 수익거래 {(x>0).mean():.0%} 최악 {x.min():+.1%} 평균보유 {s.rule_days.mean():.1f}일")

os_ = df[df.src == "minute_os"]
show("급락반등 전체", os_)
show("급락반등 · 시장급락(-5%↓) 때", os_[os_.crash])
show("① 시장급락 + 다음날 갭하락 (원칙 전략 대상)", os_[os_.crash & os_.gapdown])
show("급락반등 · 시장 정상", os_[~os_.crash])
mm = df[df.src == "minute"]
for gname in sorted(mm.group.unique()):
    show(f"분봉자료 {gname}", mm[mm.group == gname])

# ── 점검: 분할 등 가격 불연속 제외 + 같은 거래를 일봉만으로 판정했을 때와 비교 ──
el = d["elig"]
def elig_ok(r):
    s = di[r.date] - 1
    return bool(el.iat[s, el.columns.get_loc(r.code)])
df["elig"] = df.apply(elig_ok, axis=1)
def daily_only(r):
    i0 = di[r.date]; j = C.columns.get_loc(r.code); e = O.iat[i0, j]
    if not e > 0: return np.nan
    # 첫날: 일봉 저가가 손절 닿으면 손절 우선(보수적), 아니면 고가로 목표 판정
    if L.iat[i0, j] <= e * 0.9: return -0.10 - COST
    if H.iat[i0, j] >= e * 1.05: return 0.05 - COST
    rr, how, nd = daily_continue(r.code, i0, e); return rr - COST
df["rule_daily"] = df.apply(daily_only, axis=1)
print("\n[점검: 분할 등 제외 후, 같은 거래를 분봉 판정 vs 일봉 판정]")
for name, s in (("급락반등 전체", df[(df.src=='minute_os') & df.elig]),
                ("① 시장급락+갭하락", df[(df.src=='minute_os') & df.elig & df.crash & df.gapdown]),
                ("무작위", df[(df.src=='minute') & (df.group=='random') & df.elig]),
                ("변동성 모델", df[(df.src=='minute') & (df.group=='model') & df.elig])):
    print(f"  {name:14s} n={len(s):5d} | 분봉판정 성공 {(s.rule>0).mean():.0%} 평균 {s.rule.mean():+.2%} 최악 {s.rule.min():+.1%} "
          f"| 일봉판정 성공 {(s.rule_daily>0).mean():.0%} 평균 {s.rule_daily.mean():+.2%}")
df.to_csv(os.path.join(ROOT, "research/minute_5pct.csv"), index=False)
