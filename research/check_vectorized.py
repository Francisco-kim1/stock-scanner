"""compare_v03.outcomes(벡터화)가 scanner.evaluate.backtest(원본)와 같은 결과를 내는지 확인."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from scanner import config as C, krx  # noqa: E402
from scanner.evaluate import backtest  # noqa: E402
from scanner.signals import compute, to_wide  # noqa: E402
import compare_v03 as cv  # noqa: E402

w = to_wide(krx.load_history())
sig = compute(w)
bt = backtest(w, sig)["summary"]
ret, res = cv.outcomes(w)
score = sig["score"].to_numpy(dtype=float)
elig = ~np.isnan(score)
sel = cv.pick(elig & (score >= C.MIN_SCORE), np.nan_to_num(score), C.MAX_CANDIDATES)
print("원본  :", {k: bt[k] for k in ("trades", "hit_rate", "stop_rate", "expire_rate", "avg_ret")})
print("벡터화:", cv.stats(ret, res, sel))
