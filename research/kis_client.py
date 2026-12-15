"""한국투자증권 KIS Open API — 시세 조회 전용 클라이언트 (주문 기능 없음).

키: %LOCALAPPDATA%\\stock-scanner\\kis_app_key.txt, kis_app_secret.txt (값은 출력하지 않음)
환경: kis_env.txt 에 'real' 또는 'paper' (probe 로 자동 판정 후 저장)
토큰: 하루 1회 발급 원칙 → kis_token.json 에 캐시(만료 전 재사용)
실행: python research/kis_client.py probe      # 실전/모의 서버 판정 + 토큰 발급 + 삼성전자 분봉 1회 조회
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "stock-scanner"
URL = {"real": "https://openapi.koreainvestment.com:9443", "paper": "https://openapivts.koreainvestment.com:29443"}


def _read(name):
    return (DIR / name).read_text(encoding="ascii").strip()


def env():
    f = DIR / "kis_env.txt"
    return f.read_text().strip() if f.exists() else None


def token(e=None, force=False):
    e = e or env()
    cache = DIR / f"kis_token_{e}.json"
    if cache.exists() and not force:
        c = json.loads(cache.read_text())
        if datetime.fromisoformat(c["expires"]) > datetime.now() + timedelta(minutes=30):
            return c["token"]
    r = requests.post(f"{URL[e]}/oauth2/tokenP", timeout=30,
                      json={"grant_type": "client_credentials", "appkey": _read("kis_app_key.txt"),
                            "appsecret": _read("kis_app_secret.txt")})
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(f"토큰 발급 실패({e}): HTTP {r.status_code} {j.get('error_code', '')} {j.get('error_description', j.get('msg1', ''))}")
    exp = datetime.now() + timedelta(seconds=int(j.get("expires_in", 86400)))
    cache.write_text(json.dumps(dict(token=j["access_token"], expires=exp.isoformat())))
    return j["access_token"]


def get(path, tr_id, params, e=None):
    e = e or env()
    h = {"authorization": f"Bearer {token(e)}", "appkey": _read("kis_app_key.txt"),
         "appsecret": _read("kis_app_secret.txt"), "tr_id": tr_id, "custtype": "P",
         "content-type": "application/json; charset=utf-8"}
    for attempt in range(5):
        r = requests.get(f"{URL[e]}{path}", headers=h, params=params, timeout=30)
        j = r.json()
        if str(j.get("rt_cd")) == "0":
            return j
        msg = str(j.get("msg1", ""))
        if "초당" in msg or "EGW00201" in str(j.get("msg_cd")):
            time.sleep(1.2 * (attempt + 1))
            continue
        raise RuntimeError(f"KIS 오류 {j.get('msg_cd')}: {msg}")
    raise RuntimeError("KIS 호출 제한으로 재시도 실패")


def minute_bars_day(code, ymd, hhmmss="153000", e=None):
    """과거 일자 분봉(1분) — 주식일별분봉조회. 1회 최대 120개, 시각 역순."""
    return get("/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice", "FHKST03010230",
               dict(FID_COND_MRKT_DIV_CODE="J", FID_INPUT_ISCD=code, FID_INPUT_HOUR_1=hhmmss,
                    FID_INPUT_DATE_1=ymd, FID_PW_DATA_INCU_YN="N", FID_FAKE_TICK_INCU_YN=""), e)


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        ok = None
        for e in ("real", "paper"):
            try:
                token(e, force=True)
                print(f"{e}: 토큰 발급 성공")
                ok = e
                break
            except Exception as ex:  # noqa: BLE001
                print(f"{e}: {ex}")
        if ok:
            (DIR / "kis_env.txt").write_text(ok)
            for d in ("20261214", "20251215", "20251201"):
                try:
                    j = minute_bars_day("005930", d, e=ok)
                    rows = j.get("output2") or []
                    print(d, "분봉", len(rows), "개", (rows[0].get("stck_bsop_date"), rows[0].get("stck_cntg_hour"), rows[-1].get("stck_cntg_hour")) if rows else "")
                except Exception as ex:  # noqa: BLE001
                    print(d, "조회 실패:", ex)
                time.sleep(1.1)
