"""v0.3 / 구름돌파 단독 / 7일 연속상승 단독 vs 무작위 선택 비교 (연구용, 매일 실행과 무관).

실행: .venv\\Scripts\\python.exe research\\compare_v03.py
매매 가정은 scanner.evaluate.simulate 와 동일(다음날 시가 매수, +20%/-10%/40거래일, 비용 0.3%)하되
전 종목·전 일자 결과를 한 번에 계산(벡터화)해서 무작위 선택을 수백 번 반복할 수 있게 함.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import config as C  # noqa: E402
from scanner import krx  # noqa: E402
from scanner.signals import compute, to_wide  # noqa: E402

START = 130
SEEDS = 300
OUT = ROOT / "research"


def shift_up(X, k):
    Y = np.full_like(X, np.nan)
    if k < len(X):
        Y[: len(X) - k] = X[k:]
    return Y


def outcomes(w):
    """모든 (신호일 t, 종목) 쌍의 결과. ret: 수익률(NaN=진행중·매수불가), res: 1목표 2손절 3만료."""
    O, H, L, Cl = (w[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    T, N = O.shape
    entry = shift_up(O, 1)
    entry[~(entry > 0)] = np.nan
    stop, target = entry * (1 - C.STOP_LOSS), entry * (1 + C.TARGET_RETURN)
    ret = np.full((T, N), np.nan)
    res = np.zeros((T, N), dtype=np.int8)
    done = np.isnan(entry)
    last_close = np.full((T, N), np.nan)
    with np.errstate(invalid="ignore"):
        for k in range(C.MAX_HOLD_DAYS):
            j = 1 + k
            Oj, Hj, Lj, Cj = shift_up(O, j), shift_up(H, j), shift_up(L, j), shift_up(Cl, j)
            valid = ~np.isnan(Hj) & ~done
            last_close = np.where(valid, Cj, last_close)
            if k > 0:
                m = valid & (Oj <= stop)
                ret[m], res[m] = Oj[m] / entry[m] - 1, 2
                done |= m
                valid &= ~m
                m = valid & (Oj >= target)
                ret[m], res[m] = Oj[m] / entry[m] - 1, 1
                done |= m
                valid &= ~m
            m = valid & (Lj <= stop)
            ret[m], res[m] = -C.STOP_LOSS, 2
            done |= m
            valid &= ~m
            m = valid & (Hj >= target)
            ret[m], res[m] = C.TARGET_RETURN, 1
            done |= m
    finished = (np.arange(T) + C.MAX_HOLD_DAYS < T)[:, None]
    m = ~done & finished & ~np.isnan(entry)
    ret[m], res[m] = last_close[m] / entry[m] - 1, 3
    ret = ret - C.COST
    ret[res == 0] = np.nan
    return ret, res


def pick(mask, prio, cap=None):
    """날짜별 우선순위 순 선택 + 같은 종목 20거래일 재신호 제외 (evaluate.backtest와 같은 방식)."""
    T, N = mask.shape
    sel = np.zeros((T, N), bool)
    last = np.full(N, -10**9)
    for t in range(START, T - 1):
        idx = np.flatnonzero(mask[t])
        if idx.size == 0:
            continue
        # 원본(evaluate.backtest)과 같은 pandas 정렬 → 동점 종목 순서까지 일치
        s = pd.Series(prio[t, idx], index=idx).sort_values(ascending=False)
        idx = s.index.to_numpy()[:cap] if cap else s.index.to_numpy()
        idx = idx[t - last[idx] >= C.SIGNAL_COOLDOWN]
        sel[t, idx] = True
        last[idx] = t
    return sel


def stats(ret, res, sel):
    ok = sel & ~np.isnan(ret)
    v, q = ret[ok], res[ok]
    if v.size == 0:
        return dict(trades=0)
    return dict(trades=int(v.size), avg_ret=round(float(v.mean()), 4), median_ret=round(float(np.median(v)), 4),
                hit_rate=round(float((q == 1).mean()), 4), stop_rate=round(float((q == 2).mean()), 4),
                expire_rate=round(float((q == 3).mean()), 4))


def random_dist(ret, res, pool, counts, rng):
    """날짜별로 전략과 같은 개수를 거래 가능 종목 중 무작위로 뽑았을 때의 평균수익률 분포."""
    T = len(counts)
    pools = [np.flatnonzero(pool[t]) for t in range(T)]
    avgs, hits = [], []
    for _ in range(SEEDS):
        vals, rs = [], []
        for t in range(START, T - 1):
            n = int(counts[t])
            if n == 0 or pools[t].size == 0:
                continue
            ch = rng.choice(pools[t], size=min(n, pools[t].size), replace=False)
            vals.append(ret[t, ch])
            rs.append(res[t, ch])
        v = np.concatenate(vals)
        avgs.append(v.mean())
        hits.append((np.concatenate(rs) == 1).mean())
    a = np.array(avgs)
    return dict(avg_ret_mean=round(float(a.mean()), 4), avg_ret_p5=round(float(np.percentile(a, 5)), 4),
                avg_ret_p95=round(float(np.percentile(a, 95)), 4),
                hit_rate_mean=round(float(np.mean(hits)), 4)), a


def main():
    hist = krx.load_history()
    w = to_wide(hist)
    sig = compute(w)
    dates = list(w["close"].index)
    T = len(dates)
    print(f"이력 {T}거래일 ({dates[0]}~{dates[-1]}), 검증 구간 {dates[START]}~{dates[-1]}")
    ret, res = outcomes(w)
    score = sig["score"].to_numpy(dtype=float)
    elig = ~np.isnan(score)
    pool = elig & ~np.isnan(ret)
    avgval = np.nan_to_num(sig["avgval20"].to_numpy(dtype=float))
    strategies = {
        "v0.3 (60점 이상, 하루 30개)": pick(elig & (score >= C.MIN_SCORE), np.nan_to_num(score), C.MAX_CANDIDATES),
        "구름돌파 단독 (최근 3일)": pick(elig & sig["cloud_break3"].to_numpy(bool), avgval),
        "7일 연속상승 단독 (7~9일째)": pick(elig & sig["streak7"].to_numpy(bool), avgval),
    }
    half = START + (T - START) // 2
    br = (sig["breadth"].to_numpy(dtype=float) >= 0.5)[:, None]
    rng = np.random.default_rng(42)
    report = dict(period=[dates[START], dates[-1]], half_split=dates[half], history_days=T, seeds=SEEDS,
                  assumptions="신호 다음날 시가 매수, +20%/-10%/40거래일, 비용 0.3%, 같은 종목 20거래일 재신호 제외",
                  strategies=[])
    for name, sel in strategies.items():
        s = stats(ret, res, sel)
        counts = (sel & ~np.isnan(ret)).sum(axis=1)
        rnd, dist = random_dist(ret, res, pool, counts, rng)
        s["pct_rank_vs_random"] = round(float((dist < s["avg_ret"]).mean()), 3) if s["trades"] else None
        first, second = sel.copy(), sel.copy()
        first[half:], second[:half] = False, False
        s["first_half"], s["second_half"] = stats(ret, res, first), stats(ret, res, second)
        s["up_regime"], s["down_regime"] = stats(ret, res, sel & br), stats(ret, res, sel & ~br)
        report["strategies"].append(dict(name=name, result=s, random=rnd))
        print(f"\n[{name}]\n  {s}\n  무작위(같은 날 같은 개수, {SEEDS}회): {rnd}")
    allv = ret[START:T - 1][pool[START:T - 1]]
    report["all_eligible"] = dict(trades=int(allv.size), avg_ret=round(float(allv.mean()), 4),
                                  hit_rate=round(float((res[START:T - 1][pool[START:T - 1]] == 1).mean()), 4))
    print(f"\n전체 거래가능 종목-일 평균: {report['all_eligible']}")
    (OUT / "compare_v03.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
