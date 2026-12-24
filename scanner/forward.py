"""모의(전진) 검증 장부 — ① 시장급락 반등 신호를 실제 다음날 시세로 채점 (주문 없음).

- 매일 실행 시 오늘 ① 신호(화면에 보인 최대 10종목)를 data/forward/signals.csv에 기록
- 다음 거래일 시가가 신호일 종가보다 낮으면(갭하락) 시가 매수로 간주, 아니면 '매수 안 함'
- 청산: +5% 목표 / -10% 손절 / 20거래일 (일봉 기준, 같은 날 둘 다 닿으면 손절, 시가 갭은 시가 체결)
- 비용 0.3% 차감. 손익분기 성공률(약 68.7%)과 비교
- 참고용 '최근 1년 재현': FORWARD_START 이전 1년을 같은 규칙으로 다시 계산(사후 계산이므로 모의와 구분)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import rules

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "data" / "forward" / "signals.csv"
COST = 0.003


def record(as_of: str, items: list[dict]) -> None:
    if as_of < C.FORWARD_START or not items:
        return
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame([dict(as_of=as_of, code=c["code"], name=c["name"], close=c["close"]) for c in items])
    if LEDGER.exists():
        new = pd.concat([pd.read_csv(LEDGER, dtype={"as_of": str, "code": str}), new])
    new.drop_duplicates(["as_of", "code"], keep="last").sort_values(["as_of", "code"]).to_csv(LEDGER, index=False)


def _grade(w, dates, as_of, code, close):
    di = dates.index(as_of)
    if di + 1 >= len(dates):
        return dict(status="대기", note="다음날 시가 확인 전")
    O, H, L, Cl = (w[k][code] for k in ("open", "high", "low", "close"))
    e = float(O.iat[di + 1])
    if not e > 0:
        return dict(status="매수 안 함", note="다음날 거래 없음")
    if e >= close:
        return dict(status="매수 안 함", note=f"갭하락 아님 (시가 {e/close-1:+.1%})", entry=e)
    tp, sl = e * (1 + C.CRASH_TP), e * (1 - C.CRASH_SL)
    for k in range(di + 1, min(len(dates), di + 1 + C.CRASH_HOLD)):
        o, h, l = float(O.iat[k]), float(H.iat[k]), float(L.iat[k])
        if not o > 0:
            continue
        held = k - di
        if k > di + 1 and o <= sl:
            return dict(status="손절", ret=o / e - 1 - COST, entry=e, days=held, exit_date=dates[k])
        if k > di + 1 and o >= tp:
            return dict(status="성공", ret=o / e - 1 - COST, entry=e, days=held, exit_date=dates[k])
        if l <= sl:
            return dict(status="손절", ret=-C.CRASH_SL - COST, entry=e, days=held, exit_date=dates[k])
        if h >= tp:
            return dict(status="성공", ret=C.CRASH_TP - COST, entry=e, days=held, exit_date=dates[k])
    last = min(len(dates), di + 1 + C.CRASH_HOLD) - 1
    r = float(Cl.iat[last]) / e - 1 - COST
    if di + C.CRASH_HOLD >= len(dates):
        return dict(status="보유 중", ret=r, entry=e, days=last - di, exit_date=None)
    return dict(status="기간 만료", ret=r, entry=e, days=C.CRASH_HOLD, exit_date=dates[last])


def _summary(rows):
    done = [r for r in rows if r["status"] in ("성공", "손절", "기간 만료")]
    n = len(done)
    win = sum(1 for r in done if r["ret"] > 0)
    return dict(signals=len(rows), bought=sum(1 for r in rows if "ret" in r), done=n,
                open=sum(1 for r in rows if r["status"] == "보유 중"),
                success=round(win / n, 4) if n else None,
                avg=round(float(np.mean([r["ret"] for r in done])), 4) if n else None,
                worst=round(float(min(r["ret"] for r in done)), 4) if n else None,
                days=len({r["as_of"] for r in done}),
                breakeven=round(C.CRASH_BREAKEVEN, 4))


def build(w, s) -> dict:
    dates = list(w["close"].index)
    # 1) 실제 모의 장부
    live = []
    if LEDGER.exists():
        for x in pd.read_csv(LEDGER, dtype={"as_of": str, "code": str}).itertuples():
            if x.as_of in dates and x.code in w["close"].columns:
                live.append(dict(as_of=x.as_of, code=x.code, name=x.name, close=float(x.close),
                                 **_grade(w, dates, x.as_of, x.code, float(x.close))))
    # 2) 최근 1년 재현 (참고)
    start_i = max(0, (dates.index(C.FORWARD_START) if C.FORWARD_START in dates else len(dates)) - 250)
    end = C.FORWARD_START
    meta = w["meta"]
    replay = []
    for d in dates[start_i:]:
        if d >= end:
            break
        row = s["crash"].loc[d]
        codes = list(row[row].index)
        if not codes:
            continue
        dil = rules.dilution_codes(d, dates)
        codes = [c for c in sorted(codes, key=lambda c: s["ret5"].at[d, c]) if c not in dil][:C.CRASH_MAX_PER_DAY]
        for c in codes:
            cl = float(w["close"].at[d, c])
            replay.append(dict(as_of=d, code=c, name=str(meta.at[c, "name"]), close=cl, **_grade(w, dates, d, c, cl)))
    clean = lambda rs: [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rs]
    return dict(start=C.FORWARD_START, rule=f"+{C.CRASH_TP*100:g}% / -{C.CRASH_SL*100:g}% / {C.CRASH_HOLD}거래일",
                live=dict(summary=_summary(live), rows=clean(live[::-1])),
                replay=dict(summary=_summary(replay), rows=clean(replay[::-1][:60]),
                            period=f"{replay[0]['as_of']}~{replay[-1]['as_of']}" if replay else ""))
