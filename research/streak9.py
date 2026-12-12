"""9일 연속 상승 신호 분석 (3,000거래일, 무작위 비교).

신호: 종가가 9거래일 연속 전일 종가보다 높아진 날(연속 9일째). 다음날 시가 매수.
비교: 연속 5~12일째 각각, 9일째 세부 조건(거래량·누적상승률·시장국면·기간), 청산 규칙 변형.
무작위: 같은 날 같은 개수를 거래 가능 종목에서 뽑기(1,000회). 청산 변형표의 무작위는 기대값(정확 계산).
매매 결과 계산은 research/compare_v03.py (앱 원본 백테스트와 일치 검증됨).
실행: python research/streak9.py   (2026-12-12 클라우드 실행, 약 3분)
결과(2015-04~2026-12): 9일째 1,576건 평균 +1.82% / 무작위 +1.05% / 무작위보다 나은 비율 92.9% (95% 기준 미달)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
import compare_v03 as cv  # noqa: E402
from compare_3000 import DAILY, FWD, STEP, WARM, load  # noqa: E402
from scanner import config as C  # noqa: E402
from scanner.signals import compute, to_wide  # noqa: E402

SEEDS = 1000
BASE = (0.20, 0.10)
GRID = [(t, s) for t in (0.10, 0.15, 0.20, 0.30) for s in (0.05, 0.10, 0.15)]
OOS_FROM = "20220101"


def main():
    all_dates = sorted(p.name[:8] for p in DAILY.glob("*.csv.gz"))
    T = len(all_dates)
    rows = []        # 연속 5~12일째 후보 (청산 규칙별 결과 포함)
    pool = {}        # 날짜 → {청산규칙: (수익률 배열, 결과 배열)}
    for c0 in range(WARM, T - 1, STEP):
        c1 = min(c0 + STEP, T - 1)
        l0, l1 = c0 - WARM, min(c1 + FWD, T)
        w = to_wide(load(all_dates[l0:l1]))
        sig = compute(w)
        dates = list(w["close"].index)
        Cl, V = w["close"], w["volume"].fillna(0)
        streak = sig["streak"].to_numpy()
        elig = sig["score"].notna().to_numpy()
        ret9 = (Cl / Cl.shift(9) - 1).to_numpy()
        vratio = (V.rolling(9).mean() / V.shift(9).rolling(20, min_periods=15).mean().replace(0, np.nan)).to_numpy()
        breadth = sig["breadth"].to_numpy()
        codes = np.array(Cl.columns)
        mkt = w["meta"]["market"].reindex(codes).to_numpy()
        res_by = {}
        for tg, sl in GRID:
            C.TARGET_RETURN, C.STOP_LOSS = tg, sl
            res_by[(tg, sl)] = cv.outcomes(w)
        C.TARGET_RETURN, C.STOP_LOSS = BASE
        for t in range(c0 - l0, c1 - l0):
            d = dates[t]
            pool[d] = {}
            for k, (r, q) in res_by.items():
                ok = elig[t] & ~np.isnan(r[t])
                pool[d][k] = (r[t, ok].astype(np.float32), q[t, ok].astype(np.int8))
            cand = np.flatnonzero(elig[t] & (streak[t] >= 5) & (streak[t] <= 12))
            for i in cand:
                rb, qb = res_by[BASE]
                if np.isnan(rb[t, i]):
                    continue
                row = dict(date=d, t_glob=l0 + t, code=codes[i], market=mkt[i], streak=int(streak[t, i]),
                           ret9=float(ret9[t, i]), vratio=float(vratio[t, i]),
                           regime="상승국면" if breadth[t] >= 0.5 else "하락국면")
                for (tg, sl), (r, q) in res_by.items():
                    row[f"r_{tg}_{sl}"], row[f"q_{tg}_{sl}"] = float(r[t, i]), int(q[t, i])
                rows.append(row)
        print(f"구간 {dates[c0 - l0]}~{dates[c1 - l0 - 1]} 완료", flush=True)
        del w, sig, res_by

    df = pd.DataFrame(rows)
    rng = np.random.default_rng(42)
    bk = f"{BASE[0]}_{BASE[1]}"

    def cooldown(sub):
        """같은 종목 20거래일 재신호 제외."""
        keep, last = [], {}
        for idx, code, tg in zip(sub.index, sub["code"], sub["t_glob"]):
            if tg - last.get(code, -10**9) >= C.SIGNAL_COOLDOWN:
                keep.append(idx)
                last[code] = tg
        return sub.loc[keep]

    def evaluate(sub, key=bk, sample=True):
        sub = cooldown(sub.sort_values(["t_glob", "code"]))
        r, q = sub[f"r_{key}"], sub[f"q_{key}"]
        if len(sub) == 0:
            return dict(trades=0)
        out = dict(trades=int(len(sub)), avg_ret=round(float(r.mean()), 4), median_ret=round(float(r.median()), 4),
                   hit_rate=round(float((q == 1).mean()), 4), stop_rate=round(float((q == 2).mean()), 4))
        tk = tuple(float(x) for x in key.split("_"))
        cnt = sub.groupby("date").size()
        exp = sum(n * float(pool[d][tk][0].mean()) for d, n in cnt.items()) / cnt.sum()
        out["random_avg_ret"] = round(exp, 4)
        out["edge"] = round(out["avg_ret"] - exp, 4)
        if sample:
            sums = np.zeros(SEEDS)
            for d, n in cnt.items():
                pr = pool[d][tk][0]
                sums += pr[rng.integers(0, pr.size, size=(SEEDS, n))].sum(axis=1)
            avg = sums / cnt.sum()
            out["random_p5_p95"] = [round(float(np.percentile(avg, 5)), 4), round(float(np.percentile(avg, 95)), 4)]
            out["beats_random_pct"] = round(float((avg < out["avg_ret"]).mean()), 3)
        return out

    rep = dict(period=[min(pool), max(pool)], assumptions="다음날 시가 매수, 기본 +20%/-10%/40거래일, 비용 0.3%, "
               "같은 종목 20거래일 재신호 제외, 분할매수 미반영")
    s9 = df[df["streak"] == 9]
    rep["streak_curve"] = {f"{n}일째": evaluate(df[df["streak"] == n]) for n in range(5, 13)}
    rep["s9_total"] = evaluate(s9)
    rep["s9_in_sample_2015_2021"] = evaluate(s9[s9["date"] < OOS_FROM])
    rep["s9_out_sample_2022_2026"] = evaluate(s9[s9["date"] >= OOS_FROM])
    rep["s9_regime"] = {k: evaluate(g) for k, g in s9.groupby("regime")}
    rep["s9_market"] = {k: evaluate(g) for k, g in s9.groupby("market")}
    vb = pd.cut(s9["vratio"], [0, 1.0, 1.5, 2.5, np.inf], labels=["1배 미만", "1~1.5배", "1.5~2.5배", "2.5배 이상"])
    rep["s9_volume"] = {str(k): evaluate(g) for k, g in s9.groupby(vb, observed=True)}
    rb = pd.cut(s9["ret9"], [-1, 0.10, 0.20, 0.35, np.inf], labels=["10% 미만", "10~20%", "20~35%", "35% 이상"])
    rep["s9_gain9"] = {str(k): evaluate(g) for k, g in s9.groupby(rb, observed=True)}
    rep["s9_by_year"] = {y: evaluate(g, sample=False) for y, g in s9.groupby(s9["date"].str[:4])}
    rep["s9_exit_grid"] = {f"+{int(tg*100)}% / -{int(sl*100)}%": evaluate(s9, f"{tg}_{sl}", sample=False)
                           for tg, sl in GRID}
    (ROOT / "research" / "streak9.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
