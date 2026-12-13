"""추가 블록 ①②③의 계산 (가격 데이터는 바깥에서 넣어준다 → 네트워크 없이 테스트 가능)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

import pandas as pd

from . import config as C
from .holdings import Holding, Trade


# =============================================================================
# ① 목표 비중 리밸런싱 가이드
# =============================================================================
@dataclass
class RebalanceRow:
    ticker: str
    name: str
    target: float          # 목표비중 (0~1)
    current: float         # 현재비중
    price: float           # 현재가
    value: float           # 현재 평가금액
    buy_qty: int = 0
    buy_amount: float = 0.0
    after: float = 0.0     # 매수 후 비중

    @property
    def gap_pp(self) -> float:
        """현재 - 목표 (%p). 음수면 부족."""
        return (self.current - self.target) * 100


@dataclass
class RebalancePlan:
    rows: list[RebalanceRow]
    budget: float
    spent: float

    @property
    def leftover(self) -> float:
        return self.budget - self.spent


def rebalance_plan(holdings: list[Holding], prices: dict[str, float],
                   targets: dict[str, tuple[str, float]] | None = None,
                   budget: float = C.MONTHLY_BUDGET) -> RebalancePlan:
    """예산으로 목표 비중에 가장 가까워지도록 정수 주식 수를 정한다.
    1) 매수 후 총액 기준으로 부족한 금액에 비례해 예산을 나눈다.
    2) 남은 돈으로 '부족 금액이 가장 큰 종목'부터 1주씩 더 산다."""
    targets = targets or C.TARGET_WEIGHTS
    held = {h.ticker: h for h in holdings}
    rows: list[RebalanceRow] = []
    for t, (name, w) in targets.items():
        h = held.get(t)
        price = float(prices.get(t) or (h.eval_price if h else 0) or 0)
        rows.append(RebalanceRow(t, h.name if h else name, w, 0.0, price, h.eval_amount if h else 0.0))
    others = sum(h.eval_amount for h in holdings if h.ticker not in targets)
    total = sum(r.value for r in rows) + others
    for r in rows:
        r.current = r.value / total if total else 0.0

    final_total = total + budget
    need = {r.ticker: max(0.0, r.target * final_total - r.value) for r in rows}
    need_sum = sum(need.values())
    cash = budget
    for r in rows:
        if r.price <= 0 or need_sum <= 0:
            continue
        alloc = budget * need[r.ticker] / need_sum
        r.buy_qty = int(alloc // r.price)
        cash -= r.buy_qty * r.price
    while True:                                    # 남은 돈으로 1주씩 채우기
        def gap(r):
            return r.target * final_total - (r.value + r.buy_qty * r.price)
        cand = [r for r in rows if 0 < r.price <= cash and gap(r) > 0]
        if not cand:
            break
        best = max(cand, key=gap)
        best.buy_qty += 1
        cash -= best.price
    spent = budget - cash
    after_total = total + spent
    for r in rows:
        r.buy_amount = r.buy_qty * r.price
        r.after = (r.value + r.buy_amount) / after_total if after_total else 0.0
    return RebalancePlan(rows, budget, spent)


# =============================================================================
# 가격 이력 도우미
# =============================================================================
PriceFetcher = Callable[[str, str], "pd.Series | None"]   # (티커, 시작일 YYYY-MM-DD) → 종가 Series


def price_frame(tickers: list[str], start: str, fetch: PriceFetcher) -> pd.DataFrame:
    cols = {}
    for t in dict.fromkeys(tickers):
        s = fetch(t, start)
        if s is not None and len(s):
            cols[t] = s
    if not cols:
        return pd.DataFrame()
    df = pd.DataFrame(cols).sort_index()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df.ffill()


def close_on(df: pd.DataFrame, ticker: str, d: str) -> float | None:
    """그날 종가(휴장일이면 직전 거래일, 그 전 데이터가 없으면 처음 거래일)."""
    if ticker not in df:
        return None
    s = df[ticker].dropna()
    if s.empty:
        return None
    ts = pd.Timestamp(d)
    before = s[s.index <= ts]
    return float(before.iloc[-1] if len(before) else s.iloc[0])


# =============================================================================
# ② 내 적립식 성과 vs 다른 선택
# =============================================================================
@dataclass
class Event:
    date: str
    ticker: str
    shares: float        # +매수 / -매도
    cash: float          # +입금(매수 금액) / -출금(매도 금액)


@dataclass
class Scenario:
    name: str
    events: list[Event] = field(default_factory=list)


def _cash(t: Trade) -> float:
    return t.qty * t.price


def build_scenarios(trades: list[Trade], df: pd.DataFrame) -> list[Scenario]:
    trades = sorted([t for t in trades if t.ticker and t.qty > 0 and t.side in ("매수", "매도")],
                    key=lambda t: (t.date, t.created_time))
    if not trades:
        return []
    mine = Scenario("내 포트폴리오")
    for t in trades:
        sign = 1 if t.side == "매수" else -1
        mine.events.append(Event(t.date, t.ticker, sign * t.qty, sign * _cash(t)))

    def only(ticker: str, name: str) -> Scenario:
        sc = Scenario(name)
        for t in trades:
            p = close_on(df, ticker, t.date)
            if not p:
                continue
            sign = 1 if t.side == "매수" else -1
            sc.events.append(Event(t.date, ticker, sign * _cash(t) / p, sign * _cash(t)))
        return sc

    # 첫 매수일에 같은 총 매수금액을 실제 종목 구성대로 한 번에 넣었다면
    first = trades[0].date
    lump = Scenario(f"{first[5:7].lstrip('0')}월에 한 번에 넣었다면")
    by_ticker: dict[str, float] = {}
    for t in trades:
        if t.side == "매수":
            by_ticker[t.ticker] = by_ticker.get(t.ticker, 0) + _cash(t)
    for tk, amount in by_ticker.items():
        p = close_on(df, tk, first)
        if p:
            lump.events.append(Event(first, tk, amount / p, amount))

    return [mine, only(*C.BENCH_SP500), only(*C.BENCH_KOSPI200), lump]


def with_healthcare(trades: list[Trade], df: pd.DataFrame, share: float = C.HEALTHCARE_SHARE) -> Scenario:
    """매번 같은 돈을 쓰되 그중 share만큼은 헬스케어 ETF를 샀다면."""
    hc = C.HEALTHCARE_ETF[0]
    sc = Scenario(f"헬스케어 ETF {int(share * 100)}% 편입 시")
    for t in sorted(trades, key=lambda t: (t.date, t.created_time)):
        if not t.ticker or t.qty <= 0 or t.side not in ("매수", "매도"):
            continue
        sign = 1 if t.side == "매수" else -1
        sc.events.append(Event(t.date, t.ticker, sign * t.qty * (1 - share), sign * _cash(t) * (1 - share)))
        p = close_on(df, hc, t.date)
        if p:
            sc.events.append(Event(t.date, hc, sign * _cash(t) * share / p, sign * _cash(t) * share))
    return sc


def scenario_series(sc: Scenario, df: pd.DataFrame, end: pd.Timestamp | None = None) -> pd.DataFrame:
    """날짜별 평가금액·순투입금·수익률(%). 수익 = 평가금액 + 매도로 회수한 돈 − 매수에 넣은 돈."""
    if not sc.events or df.empty:
        return pd.DataFrame(columns=["value", "deposit", "withdraw", "rate"])
    start = pd.Timestamp(min(e.date for e in sc.events))
    idx = df.index[(df.index >= start) & ((df.index <= end) if end is not None else True)]
    if len(idx) == 0 or idx[0] > start:
        idx = idx.insert(0, start) if start not in idx else idx
    rows = []
    for d in idx:
        shares: dict[str, float] = {}
        dep = wd = 0.0
        for e in sc.events:
            if pd.Timestamp(e.date) <= d:
                shares[e.ticker] = shares.get(e.ticker, 0) + e.shares
                if e.cash > 0:
                    dep += e.cash
                else:
                    wd += -e.cash
        value = sum(q * (close_on(df, tk, d.strftime("%Y-%m-%d")) or 0) for tk, q in shares.items())
        rate = (value + wd - dep) / dep * 100 if dep else 0.0
        rows.append((d, value, dep, wd, rate))
    return pd.DataFrame(rows, columns=["date", "value", "deposit", "withdraw", "rate"]).set_index("date")


# =============================================================================
# ③ 제약·바이오 워치
# =============================================================================
@dataclass
class WatchRow:
    ticker: str
    name: str
    price: float
    ret_6m: float          # 6개월 수익률 %
    from_high: float       # 52주 고점 대비 %
    vs_kospi: float        # KOSPI200 대비 초과수익 %p


def watch_table(df: pd.DataFrame, names: dict[str, str], bench: str, today: date) -> tuple[list[WatchRow], pd.DataFrame]:
    six = pd.Timestamp(today - timedelta(days=183))
    year = pd.Timestamp(today - timedelta(days=365))
    norm = {}
    rets = {}
    for t in df.columns:
        s = df[t].dropna()
        s6 = s[s.index >= six]
        if s6.empty:
            continue
        norm[t] = s6 / s6.iloc[0] * 100
        rets[t] = (s6.iloc[-1] / s6.iloc[0] - 1) * 100
    bench_ret = rets.get(bench, 0.0)
    rows = []
    for t, name in names.items():
        if t not in rets:
            continue
        s = df[t].dropna()
        high = s[s.index >= year].max()
        rows.append(WatchRow(t, name, float(s.iloc[-1]), rets[t],
                             (s.iloc[-1] / high - 1) * 100 if high else 0.0, rets[t] - bench_ret))
    rows.sort(key=lambda r: r.ret_6m, reverse=True)
    return rows, pd.DataFrame(norm)


def latest_rate(series: pd.DataFrame) -> float:
    return float(series["rate"].iloc[-1]) if len(series) else 0.0


def fmt_pct(x: float) -> str:
    return f"{x:+.2f}%" if round(x, 2) != 0 else "0.00%"


def is_number(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))
