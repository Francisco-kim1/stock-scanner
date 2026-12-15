"""단타 검증용 1분봉 수집 (시세 조회 전용).

대상: research/kis_candidates.txt (모델 상위 10종목/일) + 같은 날 무작위 10종목(전날 거래대금 5억↑, 스팩 제외, 고정 시드)
저장: data/minute/YYYYMMDD.csv.gz  (group=model|random, code, time, open, high, low, close, volume)
이미 받은 날은 건너뜀(중단 후 재실행 가능).
"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))
import kis_client as K  # noqa: E402

OUT = ROOT / "data" / "minute"
DAILY = ROOT / "data" / "daily"


def day_bars(code, ymd):
    rows, hh = [], "153000"
    for _ in range(6):
        j = K.minute_bars_day(code, ymd, hh)
        out = [r for r in (j.get("output2") or []) if r.get("stck_bsop_date") == ymd]
        if not out:
            break
        rows += out
        first = min(r["stck_cntg_hour"] for r in out)
        if first <= "090000":
            break
        t = pd.Timestamp(f"{ymd} {first[:2]}:{first[2:4]}:00") - pd.Timedelta(minutes=1)
        hh = t.strftime("%H%M%S")
        time.sleep(0.06)
    return rows


def main():
    # 사용: kis_minute_collect.py [후보파일] [저장폴더] [norandom]   (기본: kis_candidates.txt → data/minute, 무작위 포함)
    global OUT
    cfile = sys.argv[1] if len(sys.argv) > 1 else "kis_candidates.txt"
    if len(sys.argv) > 2:
        OUT = ROOT / "data" / sys.argv[2]
    with_random = not (len(sys.argv) > 3 and sys.argv[3] == "norandom")
    OUT.mkdir(parents=True, exist_ok=True)
    days = sorted(p.name[:8] for p in DAILY.glob("*.csv.gz"))
    cand = {}
    for line in (ROOT / "research" / cfile).read_text().split():
        d, codes = line.split(":")
        cand[d] = codes.split(",")
    n = 0
    for d, codes in sorted(cand.items()):
        f = OUT / f"{d}.csv.gz"
        if f.exists():
            continue
        prev = days[days.index(d) - 1] if d in days else max(x for x in days if x < d)
        pdf = pd.read_csv(DAILY / f"{prev}.csv.gz", dtype={"code": str})
        pool = pdf[(pd.to_numeric(pdf["value"], errors="coerce") >= 5e8) & ~pdf["name"].astype(str).str.contains("스팩")]["code"].tolist()
        pool = [c for c in pool if c not in codes]
        rnd = random.Random(int(d)).sample(pool, min(10, len(pool))) if with_random else []
        recs = []
        for grp, lst in (("model", codes), ("random", rnd)):
            for c in lst:
                try:
                    for r in day_bars(c, d):
                        recs.append(dict(group=grp, code=c, time=r["stck_cntg_hour"], open=r["stck_oprc"], high=r["stck_hgpr"],
                                         low=r["stck_lwpr"], close=r["stck_prpr"], volume=r["cntg_vol"]))
                except Exception as e:  # noqa: BLE001
                    print(f"{d} {c} 실패: {e}", flush=True)
                time.sleep(0.06)
        pd.DataFrame(recs).to_csv(f, index=False, compression="gzip")
        n += 1
        print(f"{d}: {len(recs):,}행 (누적 {n}일)", flush=True)


if __name__ == "__main__":
    main()
