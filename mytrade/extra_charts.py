"""추가 블록 ①②③ 이미지 (차트 + 표를 한 장에)."""
from __future__ import annotations

import io

import pandas as pd

from . import config as C
from .analysis import RebalancePlan, WatchRow, fmt_pct
from .chart import _use_korean_font

BLUE, ORANGE, GREEN, RED, GRAY, PURPLE = "#4C78A8", "#F58518", "#54A24B", "#E45756", "#9D9D9D", "#B279A2"
UP, DOWN = "#D62728", "#1F5FBF"          # 한국식: 상승 빨강, 하락 파랑


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _use_korean_font(plt)
    return plt


def _png(fig, plt) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def _style_table(table, nrows: int, bold_last: bool = False, font: int = 10, scale: float = 1.7):
    table.auto_set_font_size(False)
    table.set_fontsize(font)
    table.scale(1, scale)
    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor("#DDDDDD")
        if r == 0:
            cell.set_facecolor("#F1F1EF")
            cell.set_text_props(fontweight="bold")
        elif bold_last and r == nrows:
            cell.set_text_props(fontweight="bold")


def _color_sign(table, col: int, values: list[float]):
    for i, v in enumerate(values, start=1):
        if round(v, 2) > 0:
            table[i, col].get_text().set_color(UP)
        elif round(v, 2) < 0:
            table[i, col].get_text().set_color(DOWN)


def _stamp() -> str:
    return C.now_kst().strftime("%Y-%m-%d %H:%M KST")


def _short(name: str) -> str:
    """'TIGER 미국S&P500' → '미국S&P500'. 'TIGER 200'처럼 숫자만 남으면 원래 이름을 쓴다."""
    out = name
    for p in ("TIGER ", "ACE ", "KODEX "):
        out = out.replace(p, "")
    return name if out.strip().isdigit() else out


# ---- ① ------------------------------------------------------------------------
def render_rebalance(plan: RebalancePlan) -> bytes:
    plt = _plt()
    fig = plt.figure(figsize=(12, 5.2), dpi=150)
    fig.suptitle(f"목표 비중 리밸런싱 가이드  ·  다음 달 {plan.budget:,.0f}원 매수 계획  ·  {_stamp()} 기준",
                 fontsize=13, fontweight="bold")
    rows = plan.rows
    names = [_short(r.name) for r in rows]

    ax = fig.add_axes([0.13, 0.12, 0.3, 0.72])
    import numpy as np
    y = np.arange(len(rows))
    h = 0.26
    ax.barh(y - h, [r.target * 100 for r in rows], h, color=GRAY, label="목표")
    ax.barh(y, [r.current * 100 for r in rows], h, color=BLUE, label="현재")
    ax.barh(y + h, [r.after * 100 for r in rows], h, color=ORANGE, label="매수 후")
    for i, r in enumerate(rows):
        ax.text(r.current * 100 + 0.5, i, f"{r.current * 100:.1f}%", va="center", fontsize=8, color=BLUE)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.set_xlabel("비중 (%)")
    ax.legend(loc="lower right", fontsize=9, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="x", color="#EEEEEE")

    tx = fig.add_axes([0.46, 0.08, 0.53, 0.78])
    tx.axis("off")
    cells = [[_short(r.name), f"{r.target * 100:.0f}%", f"{r.current * 100:.1f}%", f"{r.gap_pp:+.1f}%p",
              f"{r.price:,.0f}원", f"{r.buy_qty}주", f"{r.buy_amount:,.0f}원", f"{r.after * 100:.1f}%"]
             for r in rows]
    cells.append(["합계", "100%", "", "", "", f"{sum(r.buy_qty for r in rows)}주",
                  f"{plan.spent:,.0f}원", f"남는 돈 {plan.leftover:,.0f}원"])
    t = tx.table(cellText=cells, colLabels=["종목", "목표", "현재", "차이", "현재가", "매수 수량", "매수 금액", "매수 후"],
                 colWidths=[0.2, 0.08, 0.09, 0.1, 0.12, 0.1, 0.13, 0.18], loc="center", cellLoc="center")
    _style_table(t, len(cells), bold_last=True)
    _color_sign(t, 3, [r.gap_pp for r in rows])
    for i, r in enumerate(rows, start=1):
        if r.buy_qty:
            t[i, 5].set_facecolor("#FFF4E5")
    return _png(fig, plt)


# ---- ② ------------------------------------------------------------------------
def render_performance(series: dict[str, pd.DataFrame]) -> bytes:
    plt = _plt()
    fig = plt.figure(figsize=(12, 5.2), dpi=150)
    fig.suptitle(f"내 적립식 성과 vs 다른 선택  ·  같은 날 같은 금액을 넣었다면?  ·  {_stamp()} 기준",
                 fontsize=13, fontweight="bold")
    colors = [UP, BLUE, GREEN, PURPLE, ORANGE]
    ax = fig.add_axes([0.06, 0.12, 0.5, 0.72])
    for (name, s), col in zip(series.items(), colors):
        if len(s):
            ax.plot(s.index, s["rate"], color=col, lw=2.6 if name == "내 포트폴리오" else 1.5, label=name)
    ax.axhline(0, color="#999999", lw=0.8, ls="--")
    ax.set_ylabel("수익률 (%)")
    ax.legend(fontsize=9, frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(color="#EEEEEE")
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%y.%m.%d"))
    fig.autofmt_xdate(rotation=0, ha="center")

    tx = fig.add_axes([0.6, 0.1, 0.39, 0.76])
    tx.axis("off")
    cells, rates = [], []
    for name, s in series.items():
        if not len(s):
            continue
        last = s.iloc[-1]
        profit = last["value"] + last["withdraw"] - last["deposit"]
        rates.append(last["rate"])
        cells.append([name, f"{last['deposit']:,.0f}원", f"{last['value']:,.0f}원",
                      f"{profit:+,.0f}원", fmt_pct(last["rate"])])
    t = tx.table(cellText=cells, colLabels=["시나리오", "넣은 돈", "평가금액", "수익", "수익률"],
                 colWidths=[0.34, 0.17, 0.17, 0.16, 0.13], loc="center", cellLoc="center")
    _style_table(t, len(cells), scale=2.0)
    _color_sign(t, 3, rates)
    _color_sign(t, 4, rates)
    if cells:
        for c in range(5):
            t[1, c].set_facecolor("#FFF4E5")
    return _png(fig, plt)


# ---- ③ ------------------------------------------------------------------------
def render_pharma(norm: pd.DataFrame, rows: list[WatchRow], names: dict[str, str],
                  mine_rate: float, hc_rate: float) -> bytes:
    plt = _plt()
    fig = plt.figure(figsize=(12, 5.6), dpi=150)
    fig.suptitle(f"약대생의 제약·바이오 워치  ·  6개월 전 = 100  ·  {_stamp()} 기준",
                 fontsize=13, fontweight="bold")
    palette = [BLUE, ORANGE, GREEN, RED, PURPLE, "#72B7B2"]
    ax = fig.add_axes([0.06, 0.12, 0.47, 0.72])
    bench = C.KOSPI200_PROXY[0]
    i = 0
    for t in norm.columns:
        if t == bench:
            continue
        ax.plot(norm.index, norm[t], color=palette[i % len(palette)], lw=1.4, label=names.get(t, t))
        i += 1
    if bench in norm:
        ax.plot(norm.index, norm[bench], color="black", lw=2.4, label="KOSPI200")
    ax.axhline(100, color="#999999", lw=0.8, ls="--")
    ax.legend(fontsize=8, frameon=False, loc="upper left", ncol=2)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(color="#EEEEEE")
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%y.%m"))

    tx = fig.add_axes([0.56, 0.3, 0.43, 0.56])
    tx.axis("off")
    cells = [[r.name, f"{r.price:,.0f}원", fmt_pct(r.ret_6m), fmt_pct(r.from_high), f"{r.vs_kospi:+.1f}%p"]
             for r in rows]
    t = tx.table(cellText=cells, colLabels=["종목", "현재가", "6개월", "52주 고점 대비", "KOSPI200 대비"],
                 colWidths=[0.28, 0.18, 0.15, 0.2, 0.19], loc="center", cellLoc="center")
    _style_table(t, len(cells), font=9.5, scale=1.55)
    _color_sign(t, 2, [r.ret_6m for r in rows])
    _color_sign(t, 4, [r.vs_kospi for r in rows])

    bx = fig.add_axes([0.56, 0.04, 0.43, 0.22])
    bx.axis("off")
    diff = hc_rate - mine_rate
    cells2 = [["지금 내 포트폴리오", fmt_pct(mine_rate)],
              [f"매달 {int(C.HEALTHCARE_SHARE * 100)}%를 {C.HEALTHCARE_ETF[1]}에 넣었다면", fmt_pct(hc_rate)],
              ["차이", f"{diff:+.2f}%p"]]
    t2 = bx.table(cellText=cells2, colLabels=["내 포트폴리오에 헬스케어를 더했다면?", "수익률"],
                  colWidths=[0.75, 0.25], loc="center", cellLoc="center")
    _style_table(t2, 3, bold_last=True, font=9.5, scale=1.45)
    _color_sign(t2, 1, [mine_rate, hc_rate, diff])
    return _png(fig, plt)
