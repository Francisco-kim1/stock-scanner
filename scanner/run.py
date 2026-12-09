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
    status["version"] = "v0.3 일목+연속상승 — ⚠ 538일 검증: 평균 +1.04%로 무작위 선택(+1.19%)과 비슷, 우위 미확인 → 관찰·연구용"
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
        dict(name="구름대 돌파", w=f"{C.W_CLOUD_BREAK}점", d="일목: 최근 3일 내 종가가 구름(선행스팬1·2) 위로 올라섬"),
        dict(name="구름 위", w=f"{C.W_ABOVE_CLOUD}점", d="일목: 종가가 구름 상단 위"),
        dict(name="후행스팬", w=f"{C.W_CHIKOU}점", d="일목: 오늘 종가가 26일 전 주가보다 높음"),
        dict(name="전환선 우위", w=f"{C.W_TENKAN}점", d="일목: 전환선(9일) > 기준선(26일)"),
        dict(name="미래 양운", w=f"{C.W_FUTURE_CLOUD}점", d="일목: 26일 뒤 구름이 양운 (선행스팬1 > 선행스팬2)"),
        dict(name="연속 상승", w=f"{C.W_STREAK}점", d=f"{C.STREAK_MIN}~{C.STREAK_MIN+2}거래일째 연속 상승"),
        dict(name="정배열", w=f"{C.W_ALIGN}점", d="5일선 > 20일선 > 60일선"),
        dict(name="거래량 돌파", w=f"{C.W_BREAKOUT}점", d=f"20일 신고가 + 거래량 {C.BREAKOUT_VOL_MULT:g}배 + 정배열"),
        dict(name="고점 추격 감점", w=f"-{C.W_CHASE_PENALTY}점", d=f"60일 최고가 -5% 이내이면서 일간 변동성 {C.VOLATILITY_MIN*100:g}% 이상"),
        dict(name="기본 필터", w="필수",
             d=f"20일 평균 거래대금 {C.MIN_AVG_VALUE_20D/1e8:g}억원 이상, 당일 +{C.DAY_POP_MAX*100:g}% 이상 급등·스팩·최근 분할/병합 종목 제외, {C.MIN_SCORE}점 이상"),
        dict(name="매도 기준", w="고정",
             d=f"목표 +{C.TARGET_RETURN*100:g}% / 손절 -{C.STOP_LOSS*100:g}% / {C.MAX_HOLD_DAYS}거래일 경과 시 정리"),
    ]

if __name__ == "__main__":
    sys.exit(main())
