"""FinanceDataReader로 최신 가격을 조회한다."""
from __future__ import annotations

import logging
from datetime import timedelta

from .config import now_kst

log = logging.getLogger(__name__)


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
