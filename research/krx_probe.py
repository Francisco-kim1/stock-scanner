"""KRX 응답 시간 점검 (인증키 값은 출력하지 않음)."""
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scanner import config as C, krx  # noqa: E402

key = krx._api_key()
for d in sys.argv[1:]:
    for mk, ep in C.ENDPOINTS.items():
        t = time.time()
        try:
            r = requests.get(f"{C.KRX_BASE_URL}/{ep}.json", params={"basDd": d}, headers={"AUTH_KEY": key}, timeout=90)
            n = len(r.json().get("OutBlock_1") or []) if r.headers.get("content-type", "").startswith("application/json") else "non-json"
            print(d, mk, r.status_code, f"{time.time()-t:.1f}s", n, flush=True)
        except Exception as e:  # noqa: BLE001
            print(d, mk, type(e).__name__, f"{time.time()-t:.1f}s", flush=True)
