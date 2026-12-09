"""실행 진입점.

  python -m scanner.run                # 매일: 새 데이터 수집 → 분석 → 웹페이지 데이터 생성
  python -m scanner.run --backfill 300 # 처음 1회: 과거 300거래일 채우기
  python -m scanner.run --test         # KRX 공개 샘플키로 접속만 확인 (인증키 불필요)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import config as C
from . import krx
from .evaluate import backtest, track_picks
from .signals import compute, to_wide, today_candidates

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"
PICKS = ROOT / "data" / "picks"


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def connection_test() -> int:
    print("KRX 공개 샘플 엔드포인트로 접속 테스트…")
    try:
        df = krx.fetch_day(C.KRX_SAMPLE_DATE, sample=True)
    except Exception as e:  # noqa: BLE001
        print(f"❌ 실패: {e}")
        return 1
    print(f"✅ 성공: {C.KRX_SAMPLE_DATE} 기준 {len(df)}종목 수신 (코스피+코스닥)")
    print(df.head(3).to_string())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", type=int, default=0)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="수집 없이 저장된 데이터로만 분석")
    a = ap.parse_args()
    if a.test:
        return connection_test()

    status = dict(updated_at=datetime.now(krx.KST).strftime("%Y-%m-%d %H:%M"), error=None, added=[])
    if not a.no_fetch:
        try:
            status["added"] = krx.update(backfill_trading_days=a.backfill)
        except Exception as e:  # noqa: BLE001 — 수집 실패해도 기존 데이터로 페이지는 갱신
            status["error"] = str(e)
            print(f"⚠ 수집 오류: {e}")

    hist = krx.load_history()
    if hist.empty:
        status["error"] = status["error"] or "저장된 데이터가 없습니다. 먼저 --backfill을 실행하세요."
        _dump(SITE / "data.json", dict(status=status, as_of=None, candidates=[]))
        print(status["error"])
        return 0

    w = to_wide(hist)
    sig = compute(w)
    as_of = sig["score"].index[-1]
    cands = today_candidates(w, sig, as_of)
    _dump(PICKS / f"{as_of}.json", [{k: c[k] for k in ("code", "name", "score", "stage")} for c in cands])

    picks = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(PICKS.glob("*.json"))}
    tracker = track_picks(w, sig, {d: v for d, v in picks.items() if d != as_of})
    bt = backtest(w, sig)

    status["history_days"] = len(w["close"].index)
    status["universe"] = int(w["close"].iloc[-1].notna().sum())
    br = float(sig["breadth"].iloc[-1])
    status["market"] = dict(breadth=round(br, 4), regime="상승국면" if br >= 0.5 else "하락국면",
                            breadth_20d=[round(float(x), 4) for x in sig["breadth"].iloc[-20:].fillna(0)])
    status["version"] = "v0.2 모멘텀 — ⚠ 검증 결과 무작위 종목 선택보다 나은 성과가 확인되지 않음: 관찰·연구용으로만 사용"
    _dump(SITE / "data.json", dict(status=status, as_of=as_of, candidates=cands,
                                   rules=_rules_text(), tracker=tracker, backtest=bt))
    print(f"기준일 {as_of}: 후보 {len(cands)}종목 / 분석 {status['universe']}종목 / 이력 {status['history_days']}일")

    # 오늘 화면을 먼저 만든 뒤, 과거 데이터가 목표보다 적으면 조금씩 이어서 채움 (다음 날 분석부터 반영)
    if not a.no_fetch and a.backfill == 0 and len(krx.stored_dates()) < C.BACKFILL_TARGET:
        try:
            got = krx.update(backfill_trading_days=C.BACKFILL_TARGET, max_new=C.BACKFILL_PER_RUN, recent=False)
            print(f"과거 데이터 이어 받기: {len(got)}일 추가 (보유 {len(krx.stored_dates())}일 / 목표 {C.BACKFILL_TARGET}일)")
        except Exception as e:  # noqa: BLE001
            print(f"과거 데이터 이어 받기 중단: {e}")
    return 0


def _rules_text() -> list[dict]:
    return [
        dict(name="정배열", w="20점", d="5일선 > 20일선 > 60일선 (상승 추세 유지)"),
        dict(name="고가권", w="10~20점", d="60일 최고가 대비 -5% 이내 20점, -10% 이내 10점"),
        dict(name="추세 형성", w="10~15점",
             d=f"20일 상승률 {C.TREND20_MIN*100:g}~{C.TREND20_MAX*100:g}% 15점, {C.TREND20_MAX*100:g}% 초과 10점"),
        dict(name="변동성", w="15점", d=f"일간 수익률 표준편차 {C.VOLATILITY_MIN*100:g}% 이상"),
        dict(name="강세 출발", w="5~15점",
             d=f"당일 +{C.DAY_POP_MIN*100:g}~{C.DAY_POP_MAX*100:g}% 15점, +3~{C.DAY_POP_MIN*100:g}% 5점"),
        dict(name="거래량 돌파", w="10점", d=f"20일 신고가 + 거래량 {C.BREAKOUT_VOL_MULT:g}배 + 정배열"),
        dict(name="거래량 증가", w="5점", d=f"최근 5일 거래량이 60일 평균의 {C.VOL5_MULT:g}배 이상"),
        dict(name="기본 필터", w="필수",
             d=f"20일 평균 거래대금 {C.MIN_AVG_VALUE_20D/1e8:g}억원 이상, 60일 최고가 대비 -10% 이내, "
               f"당일 +{C.DAY_POP_MAX*100:g}% 이상 급등·스팩·최근 분할/병합 종목 제외, {C.MIN_SCORE}점 이상"),
        dict(name="매도 기준", w="고정",
             d=f"목표 +{C.TARGET_RETURN*100:g}% / 손절 -{C.STOP_LOSS*100:g}% / {C.MAX_HOLD_DAYS}거래일 경과 시 정리"),
    ]

if __name__ == "__main__":
    sys.exit(main())
