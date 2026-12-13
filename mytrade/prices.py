"""FinanceDataReader로 최신 가격을 조회한다."""
from __future__ import annotations

import logging
from datetime import timedelta

from .config import now_kst

log = logging.getLogger(__name__)


_HISTORY: dict[tuple[str, str], object] = {}


def history(ticker: str, start: str):
    """start(YYYY-MM-DD)부터의 종가 Series. 실패하면 None. 같은 실행 안에서는 한 번만 조회."""
    key = (ticker, start)
    if key not in _HISTORY:
        import FinanceDataReader as fdr
        try:
            _HISTORY[key] = fdr.DataReader(ticker, start)["Close"].dropna()
        except Exception as e:
            log.warning("가격 이력 조회 실패 %s: %s", ticker, e)
            _HISTORY[key] = None
    return _HISTORY[key]


def latest_price(ticker: str) -> float | None:
    """가장 최근 종가(장중이면 그날 현재가에 가까운 값). 실패하면 None."""
    import FinanceDataReader as fdr  # pip 패키지 이름은 finance-datareader

    start = (now_kst() - timedelta(days=20)).strftime("%Y-%m-%d")
    try:
        df = fdr.DataReader(ticker, start)
        close = df["Close"].dropna()
        if close.empty:
            return None
        return float(close.iloc[-1])
    except Exception as e:  # 네트워크·종목코드 오류 등
        log.warning("가격 조회 실패 %s: %s", ticker, e)
        return None
