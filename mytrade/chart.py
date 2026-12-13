"""분류별 비율 이미지(원형 차트 + 표)를 만든다."""
from __future__ import annotations

import io
import logging
from collections import OrderedDict

from . import config as C
from .holdings import Holding

log = logging.getLogger(__name__)

KOREAN_FONTS = ["NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "Malgun Gothic", "AppleGothic"]
COLORS = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2"]


def category_totals(holdings: list[Holding]) -> "OrderedDict[str, float]":
    """분류별 평가금액 합계. 평가금액이 0원인 분류는 뺀다."""
    sums: dict[str, float] = {}
    for h in holdings:
        cat = h.category or "미분류"
        sums[cat] = sums.get(cat, 0.0) + h.eval_amount
    order = C.CATEGORIES + sorted(k for k in sums if k not in C.CATEGORIES)
    return OrderedDict((k, sums[k]) for k in order if round(sums.get(k, 0)) > 0)


def _use_korean_font(plt) -> None:
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in KOREAN_FONTS:
        if name in names:
            plt.rcParams["font.family"] = name
            break
    else:
        log.warning("한글 글꼴을 찾지 못했습니다. 글자가 깨질 수 있습니다.")
    plt.rcParams["axes.unicode_minus"] = False


def render_png(holdings: list[Holding]) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _use_korean_font(plt)
    totals = category_totals(holdings)
    total = sum(totals.values())
    stamp = C.now_kst().strftime("%Y-%m-%d %H:%M KST")

    fig = plt.figure(figsize=(10, 4.6), dpi=150)
    fig.suptitle(f"분류별 비율  ·  {stamp} 기준", fontsize=13, fontweight="bold")

    if not totals:
        fig.text(0.5, 0.5, "보유 종목이 없습니다", ha="center", va="center", fontsize=14)
    else:
        labels = list(totals)
        values = list(totals.values())
        colors = [COLORS[i % len(COLORS)] for i in range(len(labels))]

        ax = fig.add_axes([0.02, 0.05, 0.45, 0.82])
        ax.pie(values, colors=colors, startangle=90, counterclock=False,
               autopct=lambda p: f"{p:.1f}%" if p >= 3 else "",
               pctdistance=0.65, wedgeprops={"edgecolor": "white", "linewidth": 1.5},
               textprops={"fontsize": 10, "color": "white", "fontweight": "bold"})
        ax.set_aspect("equal")

        tx = fig.add_axes([0.5, 0.08, 0.47, 0.78])
        tx.axis("off")
        rows = [["", k, f"{round(v):,}원", f"{v / total * 100:.1f}%"] for k, v in totals.items()]
        rows.append(["", "합계", f"{round(total):,}원", "100.0%"])
        table = tx.table(cellText=rows, colLabels=["", "분류", "평가금액", "비율"],
                         colWidths=[0.06, 0.38, 0.34, 0.2], loc="center", cellLoc="center")
        table.auto_set_font_size(False)
        table.set_fontsize(11)
        table.scale(1, 1.8)
        for (r, c), cell in table.get_celld().items():
            cell.set_edgecolor("#DDDDDD")
            if r == 0:
                cell.set_facecolor("#F1F1EF")
                cell.set_text_props(fontweight="bold")
            elif r == len(rows):
                cell.set_text_props(fontweight="bold")
            elif c == 0:
                cell.set_facecolor(colors[r - 1])

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    return buf.getvalue()
