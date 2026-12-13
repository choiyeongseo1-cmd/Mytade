"""추가 블록 ①②③: 데이터 계산 → 이미지 → mychart 업로드 → Notion 섹션 갱신."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Callable

from . import config as C
from .analysis import (build_scenarios, fmt_pct, latest_rate, price_frame, rebalance_plan,
                       scenario_series, watch_table, with_healthcare, close_on)
from .extra_charts import _short, render_performance, render_pharma, render_rebalance
from .holdings import Holding, Trade
from .notion_api import Notion
from .page_sync import sync_section

log = logging.getLogger(__name__)

Uploader = Callable[[bytes, str], str]      # (png, 파일이름) → 공개 링크(?t=실행시각 포함)


def update_extra_blocks(n: Notion, page_id: str, trades: list[Trade], holdings: list[Holding],
                        upload: Uploader, fetch) -> list[str]:
    """세 블록을 차례로 갱신한다. 하나가 실패해도 나머지는 진행하고, 실패 목록을 돌려준다."""
    today = C.now_kst().date()
    first_trade = min((t.date for t in trades if t.date), default=today.isoformat())
    start = min(first_trade, (today - timedelta(days=380)).isoformat())
    tickers = ([h.ticker for h in holdings] + list(C.TARGET_WEIGHTS) + [t.ticker for t in trades]
               + [t for t, _ in C.PHARMA_STOCKS] + [C.HEALTHCARE_ETF[0], C.KOSPI200_PROXY[0]])
    df = price_frame([t for t in tickers if t], start, fetch)
    errors: list[str] = []

    # ① 목표 비중 리밸런싱 가이드
    try:
        prices = {t: (close_on(df, t, today.isoformat()) or 0) for t in C.TARGET_WEIGHTS}
        prices.update({h.ticker: h.eval_price for h in holdings if h.eval_price})
        plan = rebalance_plan(holdings, prices)
        buys = ", ".join(f"{_short(r.name)} {r.buy_qty}주" for r in plan.rows if r.buy_qty) or "매수 없음"
        low = min(plan.rows, key=lambda r: r.gap_pp)
        summary = (f"다음 달 {plan.budget:,.0f}원 매수 가이드 → {buys} (남는 돈 {plan.leftover:,.0f}원). "
                   f"목표보다 가장 부족한 종목은 {_short(low.name)}({low.gap_pp:+.1f}%p)입니다.")
        url = upload(render_rebalance(plan), "rebalance.png")
        sync_section(n, page_id, C.REBALANCE_HEADING, summary, url, C.CHART_HEADING, C.PURPOSES["rebalance"])
    except Exception as e:
        log.exception("① 리밸런싱 가이드 실패")
        errors.append(f"리밸런싱 가이드: {e}")

    # ② 내 적립식 성과 vs 다른 선택
    series = {}
    try:
        scenarios = build_scenarios(trades, df)
        series = {sc.name: scenario_series(sc, df) for sc in scenarios}
        if not series:
            raise RuntimeError("매매기록이 없습니다")
        mine = series["내 포트폴리오"]
        dep = mine["deposit"].iloc[-1]
        parts = ", ".join(f"{k} {fmt_pct(latest_rate(v))}" for k, v in series.items())
        best = max(series, key=lambda k: latest_rate(series[k]))
        summary = f"넣은 돈 {dep:,.0f}원 기준 수익률 — {parts}. 지금까지 가장 좋았던 선택: {best}."
        url = upload(render_performance(series), "performance.png")
        sync_section(n, page_id, C.PERFORMANCE_HEADING, summary, url, C.REBALANCE_HEADING, C.PURPOSES["performance"])
    except Exception as e:
        log.exception("② 적립식 성과 비교 실패")
        errors.append(f"적립식 성과 비교: {e}")

    # ③ 약대생의 제약·바이오 워치
    try:
        names = dict(C.PHARMA_STOCKS)
        names[C.HEALTHCARE_ETF[0]] = C.HEALTHCARE_ETF[1]
        cols = [t for t in list(names) + [C.KOSPI200_PROXY[0]] if t in df]
        rows, norm = watch_table(df[cols], names, C.KOSPI200_PROXY[0], today)
        if not rows:
            raise RuntimeError("제약·바이오 가격을 가져오지 못했습니다")
        mine_rate = latest_rate(series.get("내 포트폴리오")) if series.get("내 포트폴리오") is not None else \
            latest_rate(scenario_series(build_scenarios(trades, df)[0], df))
        hc_rate = latest_rate(scenario_series(with_healthcare(trades, df), df))
        top = rows[0]
        summary = (f"6개월 수익률 1위는 {top.name} {fmt_pct(top.ret_6m)} (KOSPI200 대비 {top.vs_kospi:+.1f}%p). "
                   f"매달 {int(C.HEALTHCARE_SHARE * 100)}%를 {C.HEALTHCARE_ETF[1]}에 넣었다면 "
                   f"내 수익률은 {fmt_pct(mine_rate)} → {fmt_pct(hc_rate)}였습니다.")
        url = upload(render_pharma(norm, rows, names, mine_rate, hc_rate), "pharma.png")
        sync_section(n, page_id, C.PHARMA_HEADING, summary, url, C.PERFORMANCE_HEADING, C.PURPOSES["pharma"])
    except Exception as e:
        log.exception("③ 제약·바이오 워치 실패")
        errors.append(f"제약·바이오 워치: {e}")

    return errors
