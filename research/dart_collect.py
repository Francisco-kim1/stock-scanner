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


DILUTE_KW = ["유상증자결정", "전환사채권발행결정", "신주인수권부사채권발행결정", "교환사채권발행결정", "전환청구권행사",
             "신주인수권행사", "교환청구권행사", "추가상장", "감자결정", "무상증자결정", "주식등의대량보유상황보고서"]


def collect_types(bgn: str, end: str, merge: bool = False):
    """주요사항보고(B)·거래소공시(I) 목록 중 희석·자본변동 관련 제목만 저장 → data/dart/dilute_list.csv
    merge=True: 기존 목록에 이어 붙임(매일 갱신용)"""
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / "dilute_list.csv"
    rows = []
    b, e = datetime.strptime(bgn, "%Y%m%d").date(), datetime.strptime(end, "%Y%m%d").date()
    for ty in ("B", "I"):
        for s, t in chunks(b, e):
            page = 1
            while True:
                j = get("list", bgn_de=s.strftime("%Y%m%d"), end_de=t.strftime("%Y%m%d"), pblntf_ty=ty,
                        page_no=page, page_count=100)
                lst = j.get("list") or []
                rows += [r for r in lst if any(k in str(r.get("report_nm", "")).replace(" ", "") for k in DILUTE_KW)]
                tp = int(j.get("total_page") or 0)
                if page >= tp or not lst:
                    break
                page += 1
                time.sleep(0.12)
            print(f"{ty} {s}~{t}: 누적 {len(rows):,}건", flush=True)
    new = pd.DataFrame(rows)
    if merge and f.exists():
        new = pd.concat([pd.read_csv(f, dtype=str), new.astype(str)], ignore_index=True)
    new.drop_duplicates("rcept_no").to_csv(f, index=False, encoding="utf-8-sig")
    print(f"저장 {f} ({len(rows):,}건)")


def first_reports():
    """회사별·보고자별 첫 대량보유 보고(정정 제외), 2014-11 ~ 2024-12-15"""
    l = pd.read_csv(OUT / "d001_list.csv", dtype=str)
    m = l[l["report_nm"].str.contains("대량보유") & (l["stock_code"].fillna("").str.strip() != "")].copy()
    m = m[~m["report_nm"].str.contains(r"\[")].sort_values("rcept_no").drop_duplicates(["corp_code", "flr_nm"])
    return m[(m["rcept_dt"] >= "20141101") & (m["rcept_dt"] < "20241216")]


def collect_docs():
    """첫 보고 원문(document.xml) 앞부분 텍스트 저장 → data/dart/docs/part_NNNN.csv.gz (500건 단위, 이어받기)"""
    import io
    import re
    import zipfile
    d = OUT / "docs"
    d.mkdir(parents=True, exist_ok=True)
    done = set()
    for p in d.glob("part_*.csv.gz"):
        done |= set(pd.read_csv(p, dtype=str)["rcept_no"])
    todo = [r for r in first_reports().itertuples() if r.rcept_no not in done]
    print(f"남은 원문 {len(todo):,}건", flush=True)
    buf, part = [], len(list(d.glob("part_*.csv.gz")))
    for n, r in enumerate(todo, 1):
        txt = ""
        for attempt in range(4):
            try:
                resp = requests.get(f"{BASE}/document.xml", params={"crtfc_key": key(), "rcept_no": r.rcept_no}, timeout=60)
                if resp.headers.get("content-type", "").startswith("application/json") or resp.content[:1] == b"{":
                    st = resp.json().get("status")
                    if str(st) == "020":
                        raise SystemExit("DART 하루 요청 한도 초과 — 내일 이어서")
                    txt = f"ERROR {st}"
                    break
                z = zipfile.ZipFile(io.BytesIO(resp.content))
                b = z.read(z.namelist()[0])
                try:
                    x = b.decode("utf-8")
                except UnicodeDecodeError:
                    x = b.decode("cp949", errors="ignore")
                t = re.sub(r"<[^>]+>", " ", x)
                txt = re.sub(r"\s+", " ", t.replace("&cr;", " "))[:4000]
                break
            except SystemExit:
                raise
            except Exception as e:  # noqa: BLE001
                txt = f"ERROR {type(e).__name__}"
                time.sleep(5 * (attempt + 1))
        buf.append(dict(rcept_no=r.rcept_no, rcept_dt=r.rcept_dt, corp_code=r.corp_code, stock_code=r.stock_code,
                        corp_name=r.corp_name, flr_nm=r.flr_nm, report_nm=r.report_nm, text=txt))
        if len(buf) >= 500 or n == len(todo):
            pd.DataFrame(buf).to_csv(d / f"part_{datetime.now():%Y%m%d%H%M%S}_{os.getpid()}_{part:04d}.csv.gz", index=False, compression="gzip")
            part += 1
            buf = []
            print(f"원문 {n:,}/{len(todo):,}", flush=True)
        time.sleep(0.1)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "update":   # 매일: 최근 14일 희석 공시를 기존 목록에 추가
        today = date.today()
        collect_types((today - timedelta(days=14)).strftime("%Y%m%d"), today.strftime("%Y%m%d"), merge=True)
        sys.exit(0)
    if cmd == "types":
        collect_types(sys.argv[2], sys.argv[3])
    if cmd == "docs":
        try:
            collect_docs()
        except SystemExit as e:
            print(e)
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
