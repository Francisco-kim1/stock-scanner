"""OpenDART 지분공시 수집 (연구용, 인증키 값은 출력하지 않음).

1) list   : 공시검색(list.json) — 지분공시(D) 중 '주식등의대량보유상황보고서'(D001) 목록, 3개월 단위로 전 기간
2) major  : 대량보유 상황(majorstock.json) — 1)에서 나온 회사별 보고 상세(보유비율·증감·보고사유)
저장: data/dart/d001_list.csv, data/dart/majorstock.csv
실행: .venv\\Scripts\\python.exe research\\dart_collect.py list 20140901 20261215
      .venv\\Scripts\\python.exe research\\dart_collect.py major
      .venv\\Scripts\\python.exe research\\dart_collect.py test
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "dart"
BASE = "https://opendart.fss.or.kr/api"


def key() -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return (Path(base) / "stock-scanner" / "dart_key.txt").read_text(encoding="ascii").strip()


def get(ep: str, **params) -> dict:
    params["crtfc_key"] = key()
    for attempt in range(6):
        try:
            r = requests.get(f"{BASE}/{ep}.json", params=params, timeout=60)
            j = r.json()
        except Exception as e:  # noqa: BLE001
            if attempt == 5:
                raise RuntimeError(f"DART 접속 실패: {type(e).__name__}") from None
            time.sleep(5 * 2 ** attempt)
            continue
        st = str(j.get("status"))
        if st in ("000", "013"):          # 정상 / 조회된 데이터 없음
            return j
        if st == "020":                   # 요청 제한 초과
            raise RuntimeError("DART 하루 요청 한도 초과 — 내일 이어서 실행하세요.")
        if st in ("800", "900") and attempt < 5:   # 점검·기타 오류 → 재시도
            time.sleep(10 * (attempt + 1))
            continue
        raise RuntimeError(f"DART 오류 {st}: {j.get('message')}")
    return {}


def chunks(bgn: date, end: date, days=89):
    d = bgn
    while d <= end:
        e = min(d + timedelta(days=days), end)
        yield d, e
        d = e + timedelta(days=1)


def collect_list(bgn: str, end: str):
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / "d001_list.csv"
    rows = []
    b, e = datetime.strptime(bgn, "%Y%m%d").date(), datetime.strptime(end, "%Y%m%d").date()
    for s, t in chunks(b, e):
        page = 1
        while True:
            j = get("list", bgn_de=s.strftime("%Y%m%d"), end_de=t.strftime("%Y%m%d"), pblntf_ty="D",
                    pblntf_detail_ty="D001", page_no=page, page_count=100)
            lst = j.get("list") or []
            rows += lst
            tp = int(j.get("total_page") or 0)
            if page >= tp or not lst:
                break
            page += 1
            time.sleep(0.15)
        print(f"{s}~{t}: 누적 {len(rows):,}건", flush=True)
    df = pd.DataFrame(rows).drop_duplicates("rcept_no")
    df.to_csv(f, index=False, encoding="utf-8-sig")
    print(f"저장 {f} ({len(df):,}건, 상장사 {df['stock_code'].astype(str).str.strip().ne('').sum():,}건)")


def collect_major():
    lst = pd.read_csv(OUT / "d001_list.csv", dtype=str)
    lst = lst[lst["stock_code"].fillna("").str.strip() != ""]
    corps = sorted(lst["corp_code"].unique())
    f = OUT / "majorstock.csv"
    done = set(pd.read_csv(f, dtype=str)["corp_code"]) if f.exists() else set()
    buf = []
    for n, c in enumerate(corps, 1):
        if c in done:
            continue
        j = get("majorstock", corp_code=c)
        for r in j.get("list") or []:
            r["corp_code"] = c
            buf.append(r)
        if n % 200 == 0 or n == len(corps):
            if buf:
                pd.DataFrame(buf).to_csv(f, mode="a", index=False, header=not f.exists(), encoding="utf-8-sig")
                buf = []
            print(f"회사 {n:,}/{len(corps):,}", flush=True)
        time.sleep(0.12)
    if buf:
        pd.DataFrame(buf).to_csv(f, mode="a", index=False, header=not f.exists(), encoding="utf-8-sig")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "test":
        j = get("list", bgn_de="20261201", end_de="20261214", pblntf_ty="D", pblntf_detail_ty="D001", page_count=3)
        print("status", j.get("status"), "total", j.get("total_count"))
        for r in (j.get("list") or [])[:3]:
            print({k: r.get(k) for k in ("corp_code", "corp_name", "stock_code", "report_nm", "rcept_dt", "flr_nm")})
        if j.get("list"):
            m = get("majorstock", corp_code=j["list"][0]["corp_code"])
            print("majorstock fields:", list((m.get("list") or [{}])[0].keys()))
            for r in (m.get("list") or [])[:2]:
                print(r)
    elif cmd == "list":
        collect_list(sys.argv[2], sys.argv[3])
    elif cmd == "major":
        collect_major()
