"""3,000거래일 비교: v0.3 / 구름돌파 단독 / 7일 연속상승 단독 vs 무작위 선택.

메모리 보호를 위해 구간(약 1,000 신호일)별로 나눠 계산. 각 구간은 앞쪽 130일(지표 준비)과
뒤쪽 40일(결과 확인)을 겹쳐 불러오므로 신호일은 한 번씩만 집계됨.
매매 결과 계산은 research/compare_v03.py(앱 원본 백테스트와 일치 검증됨)를 그대로 사용.
한계: 같은 종목 20거래일 재신호 제외 규칙이 구간 경계에서 초기화됨(경계 2곳, 영향 미미).
실행: python research/compare_3000.py   (2026-12-11 클라우드에서 실행, 약 2분 / 메모리 7GB 이내)
결과(2015-04~2026-12, 무작위 1,000회): v0.3 평균 -0.27%(무작위 -0.01%), 구름돌파 +0.04%(+0.15%),
7일 연속상승 +1.00%(+0.67%, 무작위보다 나은 비율 86.7% — 통계적 우위 기준 95% 미달)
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
from scanner import config as C  # noqa: E402
from scanner.signals import compute, to_wide  # noqa: E402

DAILY = ROOT / "data" / "daily"
WARM, FWD, STEP = 130, C.MAX_HOLD_DAYS + 1, 1000
SEEDS = 1000
COLS = ["date", "code", "name", "market", "open", "high", "low", "close", "volume", "value", "mktcap"]
NAMES = ["v0.3", "cloud", "streak7"]
LABEL = {"v0.3": "v0.3 (60점 이상, 하루 최대 30개)", "cloud": "구름돌파 단독 (최근 3일 내)",
         "streak7": "7일 연속상승 단독 (7~9일째)"}


def load(dates):
    fr = [pd.read_csv(DAILY / f"{d}.csv.gz", usecols=lambda c: c in COLS, dtype={"code": str, "date": str})
          for d in dates]
    df = pd.concat(fr, ignore_index=True)
    df["date"] = df["date"].astype(str).str.replace("/", "").str.replace("-", "")
    return df


def main():
    all_dates = sorted(p.name[:8] for p in DAILY.glob("*.csv.gz"))
    T = len(all_dates)
    trades = []              # (전략, 신호일, 종목, 수익률, 결과, 국면)
    pool_days = []           # (신호일, 거래가능 종목 수익률 배열, 결과 배열, {전략: 개수})
    for c0 in range(WARM, T - 1, STEP):
        c1 = min(c0 + STEP, T - 1)
        l0, l1 = c0 - WARM, min(c1 + FWD, T)
        w = to_wide(load(all_dates[l0:l1]))
        sig = compute(w)
        dates = list(w["close"].index)
        ret, res = cv.outcomes(w)
        score = sig["score"].to_numpy(dtype=float)
        elig = ~np.isnan(score)
        inrange = np.zeros(len(dates), bool)
        inrange[c0 - l0:c1 - l0] = True
        cv.START = c0 - l0
        avgval = np.nan_to_num(sig["avgval20"].to_numpy(dtype=float))
        sels = {
            "v0.3": cv.pick(elig & (score >= C.MIN_SCORE) & inrange[:, None], np.nan_to_num(score), C.MAX_CANDIDATES),
            "cloud": cv.pick(elig & sig["cloud_break3"].to_numpy(bool) & inrange[:, None], avgval),
            "streak7": cv.pick(elig & sig["streak7"].to_numpy(bool) & inrange[:, None], avgval),
        }
        breadth = sig["breadth"].to_numpy(dtype=float)
        pool = elig & ~np.isnan(ret)
        codes = np.array(w["close"].columns)
        for t in np.flatnonzero(inrange):
            cnt = {}
            for nm, sel in sels.items():
                ok = np.flatnonzero(sel[t] & ~np.isnan(ret[t]))
                cnt[nm] = len(ok)
                rg = "상승국면" if breadth[t] >= 0.5 else "하락국면"
                trades += [(nm, dates[t], codes[i], float(ret[t, i]), int(res[t, i]), rg) for i in ok]
            p = np.flatnonzero(pool[t])
            if p.size:
                pool_days.append((dates[t], ret[t, p].astype(np.float32), res[t, p].astype(np.int8), cnt))
        print(f"구간 {dates[c0 - l0]}~{dates[c1 - l0 - 1]} 완료 (불러온 {len(dates)}일, 종목 {len(codes)})", flush=True)
        del w, sig, ret, res, score, elig, sels, pool

    tr = pd.DataFrame(trades, columns=["strategy", "date", "code", "ret", "res", "regime"])
    tr["year"] = tr["date"].str[:4]
    rng = np.random.default_rng(42)
    out = dict(period=[pool_days[0][0], pool_days[-1][0]], signal_days=len(pool_days), history_days=T,
               seeds=SEEDS, assumptions="신호 다음날 시가 매수, 목표 +20% / 손절 -10% / 40거래일 만료, 비용 0.3%, "
                                         "같은 종목 20거래일 재신호 제외, 분할매수 미반영", strategies={})

    def s(df):
        if df.empty:
            return dict(trades=0)
        return dict(trades=int(len(df)), avg_ret=round(float(df["ret"].mean()), 4),
                    median_ret=round(float(df["ret"].median()), 4),
                    hit_rate=round(float((df["res"] == 1).mean()), 4), stop_rate=round(float((df["res"] == 2).mean()), 4),
                    expire_rate=round(float((df["res"] == 3).mean()), 4))

    for nm in NAMES:
        d = tr[tr["strategy"] == nm]
        # 무작위: 같은 날 같은 개수를 거래 가능 종목 중에서 뽑음 (복원추출 근사, 하루 30개 vs 수천 종목이라 차이 미미)
        sums, hits, n_all = np.zeros(SEEDS), np.zeros(SEEDS), 0
        exp_year, n_year = {}, {}
        for day, r, q, cnt in pool_days:
            n = cnt[nm]
            if n == 0:
                continue
            idx = rng.integers(0, r.size, size=(SEEDS, n))
            sums += r[idx].sum(axis=1)
            hits += (q[idx] == 1).sum(axis=1)
            n_all += n
            y = day[:4]
            exp_year[y] = exp_year.get(y, 0.0) + n * float(r.mean())
            n_year[y] = n_year.get(y, 0) + n
        avg = sums / n_all
        res = s(d)
        res["random_avg_ret"] = round(float(avg.mean()), 4)
        res["random_avg_ret_p5_p95"] = [round(float(np.percentile(avg, 5)), 4), round(float(np.percentile(avg, 95)), 4)]
        res["random_hit_rate"] = round(float((hits / n_all).mean()), 4)
        res["beats_random_pct"] = round(float((avg < res["avg_ret"]).mean()), 3)
        res["by_year"] = []
        for y, g in d.groupby("year"):
            r = s(g)
            r["year"], r["random_avg_ret"] = y, round(exp_year[y] / n_year[y], 4)
            res["by_year"].append(r)
        res["by_regime"] = {k: s(g) for k, g in d.groupby("regime")}
        out["strategies"][LABEL[nm]] = res
        print(f"\n[{LABEL[nm]}] {json.dumps({k: v for k, v in res.items() if k not in ('by_year',)}, ensure_ascii=False)}")
        for r in res["by_year"]:
            print(f"   {r['year']}: {r['trades']:5d}건 평균 {r['avg_ret']:+.2%} (무작위 {r['random_avg_ret']:+.2%}) "
                  f"목표 {r['hit_rate']:.0%} 손절 {r['stop_rate']:.0%}")
    allr = np.concatenate([p[1] for p in pool_days])
    allq = np.concatenate([p[2] for p in pool_days])
    out["all_eligible"] = dict(stock_days=int(allr.size), avg_ret=round(float(allr.mean()), 4),
                               hit_rate=round(float((allq == 1).mean()), 4))
    print(f"\n전체 거래가능 종목-일: {out['all_eligible']}")
    (ROOT / "research" / "compare_3000.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tr.to_csv(ROOT / "research" / "compare_3000_trades.csv.gz", index=False, compression="gzip")


if __name__ == "__main__":
    main()
