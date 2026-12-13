"""매매기록으로 보유주식을 계산하는 순수 로직 (Notion·네트워크와 무관)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class Trade:
    page_id: str
    date: str            # YYYY-MM-DD
    name: str
    ticker: str
    side: str            # "매수" 또는 "매도"
    qty: float
    price: float
    category: str
    reason: str = ""
    created_time: str = ""
    diary_ids: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return (self.ticker or self.name).strip()


@dataclass
class Holding:
    name: str
    ticker: str
    qty: float
    avg_price: float     # 매입가: 1주당 매입단가 (수량 가중평균)
    category: str
    eval_price: float = 0.0   # 평가단가: 현재 조회된 1주당 가격

    @property
    def cost(self) -> float:
        return self.avg_price * self.qty

    @property
    def eval_amount(self) -> float:
        return self.eval_price * self.qty

    @property
    def profit(self) -> float:
        return self.eval_amount - self.cost

    @property
    def rate(self) -> float:
        """수익률(%) = 수익 ÷ (매입가 × 보유수량) × 100"""
        return self.profit / self.cost * 100 if self.cost else 0.0


def compute_holdings(trades: list[Trade]) -> dict[str, Holding]:
    """매매일지 전체를 날짜순으로 처음부터 다시 적용해 보유주식을 만든다."""
    held: dict[str, Holding] = {}
    for t in sorted(trades, key=lambda x: (x.date, x.created_time)):
        if not t.key or t.qty <= 0:
            log.warning("건너뜀(종목/수량 없음): %s", t)
            continue
        h = held.get(t.key)
        if t.side == "매수":
            if h is None:
                held[t.key] = Holding(t.name, t.ticker, t.qty, t.price, t.category)
            else:
                new_qty = h.qty + t.qty
                h.avg_price = (h.avg_price * h.qty + t.price * t.qty) / new_qty
                h.qty = new_qty
        elif t.side == "매도":
            if h is None:
                log.warning("보유하지 않은 종목 매도: %s %s", t.date, t.name)
                continue
            if t.qty > h.qty:
                log.warning("보유수량보다 많이 매도: %s %s (%s > %s)", t.date, t.name, t.qty, h.qty)
            h.qty -= t.qty          # 매입가는 바꾸지 않는다
            if h.qty <= 1e-9:
                del held[t.key]
        else:
            log.warning("매수/매도 값이 없음: %s %s", t.date, t.name)
    return held


def totals(holdings: list[Holding]) -> tuple[float, float, float]:
    """(총평가금액, 총수익, 총수익률%) — 총수익률 = 총수익 ÷ 총매입금액 × 100"""
    total_eval = sum(h.eval_amount for h in holdings)
    total_cost = sum(h.cost for h in holdings)
    total_profit = total_eval - total_cost
    rate = total_profit / total_cost * 100 if total_cost else 0.0
    return total_eval, total_profit, rate
