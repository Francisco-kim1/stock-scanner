"""KRX Open API 수집 + 로컬 저장 (data/daily/YYYYMMDD.csv.gz)."""
from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from . import config as C

KST = ZoneInfo("Asia/Seoul")
ROOT = Path(__file__).resolve().parents[1]
DAILY_DIR = ROOT / "data" / "daily"

COLMAP = {
    "BAS_DD": "date", "ISU_CD": "code", "ISU_NM": "name", "MKT_NM": "market",
    "SECT_TP_NM": "sect", "TDD_OPNPRC": "open", "TDD_HGPRC": "high", "TDD_LWPRC": "low",
    "TDD_CLSPRC": "close", "FLUC_RT": "chg_pct", "ACC_TRDVOL": "volume",
    "ACC_TRDVAL": "value", "MKTCAP": "mktcap", "LIST_SHRS": "shares",
}
NUMERIC = ["open", "high", "low", "close", "chg_pct", "volume", "value", "mktcap", "shares"]


class KRXError(RuntimeError):
    pass


def _api_key() -> str:
    """환경변수 → 저장소 밖 키 파일(%LOCALAPPDATA%\\stock-scanner\\krx_key.txt) 순으로 찾음."""
    key = os.environ.get("KRX_API_KEY", "").strip()
    if key:
        return key
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    f = Path(base) / "stock-scanner" / "krx_key.txt"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def _get(endpoint: str, bas_dd: str, sample: bool = False) -> list[dict]:
    base = C.KRX_SAMPLE_URL if sample else C.KRX_BASE_URL
    key = C.KRX_SAMPLE_KEY if sample else _api_key()
    if not key:
        raise KRXError("KRX 인증키가 없습니다 — 집 PC에서 home-pc\\set_key.ps1 을 실행해 등록하세요.")
    url = f"{base}/{endpoint}.json"
    tries = 6  # 2026-12-11: 장 시작 전후 KRX 응답 지연(ReadTimeout)으로 3회·3초 → 6회·점증 대기(5~80초)
    for attempt in range(tries):
        try:
            r = requests.get(url, params={"basDd": bas_dd}, headers={"AUTH_KEY": key}, timeout=60)
        except requests.RequestException as e:  # 네트워크 오류 → 재시도
            if attempt == tries - 1:
                raise KRXError(f"KRX 접속 실패: {type(e).__name__}") from None
            time.sleep(5 * 2 ** attempt)
            continue
        if r.status_code == 429:
            raise KRXError("KRX 하루 호출 한도(1만 건) 초과 — 내일 다시 실행하세요.")
        if r.status_code in (401, 403):
            raise KRXError("인증 실패 — 인증키 또는 서비스(유가증권/코스닥 일별매매정보) 이용신청 승인 여부를 확인하세요.")
        if r.status_code >= 500 and attempt < tries - 1:
            time.sleep(5 * 2 ** attempt)
            continue
        r.raise_for_status()
        try:
            body = r.json()
        except ValueError:  # 점검 시간 등에 JSON 대신 안내 페이지가 오는 경우
            if attempt < tries - 1:
                time.sleep(10)
                continue
            raise KRXError("KRX가 데이터 대신 안내 페이지를 보냈습니다 (자정 전후 점검 시간일 수 있음) — 다음 실행 때 이어서 받습니다.") from None
        code = str(body.get("respCode") or "")
        if code:
            raise KRXError(f"KRX 응답 오류 {code}: 서비스 이용신청 승인 여부를 확인하세요.")
        return body.get("OutBlock_1") or []
    return []


def _clean(rows: list[dict], market: str) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).rename(columns=COLMAP)
    df = df[[c for c in COLMAP.values() if c in df.columns]].copy()
    df["market"] = market
    df["code"] = df["code"].astype(str).str.strip()
    # 12자리 표준코드가 오면 6자리 단축코드로 변환
    df["code"] = df["code"].where(df["code"].str.len() == 6, df["code"].str[3:9])
    for c in NUMERIC:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", "").replace({"-": None, "": None}),
                                  errors="coerce")
    return df


def fetch_day(bas_dd: str, sample: bool = False) -> pd.DataFrame:
    frames = []
    for market, ep in C.ENDPOINTS.items():
        frames.append(_clean(_get(ep, bas_dd, sample), market))
        time.sleep(C.REQUEST_PAUSE_SEC)
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def stored_dates() -> list[str]:
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(p.name[:8] for p in DAILY_DIR.glob("*.csv.gz"))


def save_day(df: pd.DataFrame, bas_dd: str) -> None:
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(DAILY_DIR / f"{bas_dd}.csv.gz", index=False, compression="gzip")


def update(backfill_trading_days: int = 0, log=print, max_new: int | None = None, recent: bool = True) -> list[str]:
    """새 거래일 데이터를 받아 저장. backfill_trading_days>0이면 과거로 채움(max_new: 이번에 추가할 최대 일수)."""
    have = set(stored_dates())
    today = datetime.now(KST).date()
    added: list[str] = []

    def try_day(d: date) -> bool:
        s = d.strftime("%Y%m%d")
        if s in have or d.weekday() >= 5:
            return s in have
        df = fetch_day(s)
        if df.empty:          # 휴장일 또는 아직 미갱신
            return False
        save_day(df, s)
        have.add(s)
        added.append(s)
        log(f"  저장: {s} ({len(df)}종목)")
        return True

    # 1) 최근: 마지막 저장일 이후 ~ 어제
    if recent:
        last = max(have) if have else None
        start = datetime.strptime(last, "%Y%m%d").date() + timedelta(days=1) if last else today - timedelta(days=10)
        d = start
        while d < today:
            try_day(d)
            d += timedelta(days=1)

    # 2) 과거 채우기
    if backfill_trading_days > 0:
        target = backfill_trading_days
        d = datetime.strptime(min(have), "%Y%m%d").date() - timedelta(days=1) if have else today - timedelta(days=1)
        misses = 0
        n0 = len(added)
        while len(have) < target and misses < 30 and d.year >= 2010:
            if max_new is not None and len(added) - n0 >= max_new:
                break
            ok = try_day(d)
            misses = 0 if ok else misses + (1 if d.weekday() < 5 else 0)
            d -= timedelta(days=1)
    return added


def load_history(n_days: int = C.HISTORY_TRADING_DAYS) -> pd.DataFrame:
    dates = stored_dates()[-n_days:]
    frames = [pd.read_csv(DAILY_DIR / f"{s}.csv.gz", dtype={"code": str, "date": str}) for s in dates]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df["date"] = df["date"].astype(str).str.replace("/", "").str.replace("-", "")
    return df
