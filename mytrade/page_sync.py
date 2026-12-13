"""My Trading Log 페이지 본문(상단 요약·최신 매매일기·매매일지 표·보유주식 표)을 갱신한다.

규칙
- 표 블록은 한 번 만들어지면 지우지 않고, 표 안의 행만 수정·추가·삭제한다.
- 보유주식 제목+표는 처음 실행될 때 매매일지 표 바로 아래(데이터베이스들보다 위)에 만든다.
"""
from __future__ import annotations

import logging
from typing import Any

from . import config as C
from .holdings import Holding, Trade
from .notion_api import Notion, block_text, plain, text

log = logging.getLogger(__name__)


def norm(i: str) -> str:
    return (i or "").replace("-", "")


# ---- 숫자 표기 ----------------------------------------------------------
def won(x: float, sign: bool = False) -> str:
    v = round(x)
    s = f"{v:,}원"
    return f"+{s}" if sign and v > 0 else s


def pct(x: float) -> str:
    s = f"{x:.2f}%"
    return f"+{s}" if round(x, 2) > 0 else s


def num(x: float) -> str:
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.4f}".rstrip("0").rstrip(".")


def updown_color(x: float) -> str:
    return "red" if round(x) > 0 else "blue" if round(x) < 0 else "default"


# ---- 셀 / 행 ------------------------------------------------------------
Cell = tuple[str, str]   # (텍스트, 색)


def cell_rt(c: Cell) -> list[dict]:
    return text(c[0], color=c[1])


def row_block(cells: list[Cell]) -> dict:
    return {"object": "block", "type": "table_row", "table_row": {"cells": [cell_rt(c) for c in cells]}}


def cells_of(row: dict) -> list[Cell]:
    out = []
    for rt in row["table_row"]["cells"]:
        color = "default"
        for t in rt:
            col = (t.get("annotations") or {}).get("color", "default")
            if col != "default":
                color = col
        out.append((plain(rt), color))
    return out


def trade_row(t: Trade) -> list[Cell]:
    side_color = "red" if t.side == "매수" else "blue" if t.side == "매도" else "default"
    return [
        (t.date, "default"), (t.name, "default"), (t.ticker, "default"),
        (t.side, side_color), (num(t.qty), "default"), (f"{round(t.price):,}", "default"),
        (t.category, "default"), (t.reason, "default"),
    ]


def holding_row(h: Holding) -> list[Cell]:
    c = updown_color(h.profit)
    return [
        (h.name, "default"), (h.ticker, "default"), (won(h.eval_amount), "default"),
        (won(h.profit, sign=True), c), (pct(h.rate), c), (num(h.qty), "default"),
        (won(h.avg_price), "default"), (won(h.eval_price), "default"), (h.category, "default"),
    ]


def header(cols: list[str]) -> list[Cell]:
    return [(c, "default") for c in cols]


# ---- 표 행 동기화 ---------------------------------------------------------
def sync_table_rows(n: Notion, table_id: str, head: list[Cell], rows: list[list[Cell]]) -> None:
    """표 블록은 그대로 두고, 머리행 + 데이터 행만 맞춘다."""
    wanted = [head] + rows
    existing = n.children(table_id)
    for i, cells in enumerate(wanted):
        if i < len(existing):
            if cells_of(existing[i]) != cells:
                n.update_block(existing[i]["id"], {"table_row": {"cells": [cell_rt(c) for c in cells]}})
    if len(wanted) > len(existing):
        n.append_children(table_id, [row_block(c) for c in wanted[len(existing):]])
    for extra in existing[len(wanted):]:
        n.delete_block(extra["id"])


# ---- 본문 구조 찾기 -------------------------------------------------------
def find_index(blocks: list[dict], pred, start: int = 0) -> int:
    for i in range(start, len(blocks)):
        if pred(blocks[i]):
            return i
    return -1


def is_heading_with(prefix: str):
    return lambda b: b["type"].startswith("heading_") and block_text(b).strip().startswith(prefix)


def sync_page(n: Notion, page_id: str, diary_db_id: str, latest_diary: dict | None,
              diary_trades: list[Trade], holdings: list[Holding], summary: tuple[float, float, float]) -> None:
    blocks = n.children(page_id)

    # 1) 상단 요약 (작성일자 = 갱신 시각)
    total_eval, total_profit, total_rate = summary
    stamp = C.now_kst().strftime("%Y-%m-%d %H:%M (KST)")
    line1 = f"📅 작성일자: {stamp}"
    line2 = f"💰 총평가금액: {won(total_eval)}  |  📊 총수익: {won(total_profit, sign=True)}  |  🚀 총수익률: {pct(total_rate)}"
    si = find_index(blocks, lambda b: b["type"] == "paragraph" and C.SUMMARY_MARKER in block_text(b))
    if si >= 0:
        n.update_block(blocks[si]["id"], {"paragraph": {"rich_text": text(line1, bold=True) + text("\n" + line2, bold=True)}})
    else:
        log.warning("상단 요약(작성일자) 문단을 찾지 못했습니다.")

    # 2) 최신 매매일기 제목 + 본문 문단
    hi = find_index(blocks, is_heading_with(C.DIARY_HEADING_PREFIX))
    li = find_index(blocks, lambda b: b["type"] == "paragraph" and block_text(b).strip() == C.TRADES_LABEL,
                    hi + 1 if hi >= 0 else 0)
    if hi >= 0 and latest_diary is not None:
        sync_diary(n, page_id, blocks, hi, li, diary_db_id, latest_diary)
        blocks = n.children(page_id)    # 문단 수가 바뀌었을 수 있으므로 다시 읽음
        li = find_index(blocks, lambda b: b["type"] == "paragraph" and block_text(b).strip() == C.TRADES_LABEL)
    elif hi < 0:
        log.warning("'%s' 제목을 찾지 못해 매매일기 본문은 건너뜁니다.", C.DIARY_HEADING_PREFIX)

    # 3) 매매일기에 연결된 매매일지 표
    ti = find_index(blocks, lambda b: b["type"] == "table", li + 1) if li >= 0 else -1
    if ti >= 0:
        sync_table_rows(n, blocks[ti]["id"], header(C.TRADES_COLUMNS), [trade_row(t) for t in diary_trades])
    else:
        log.warning("매매일지 표를 찾지 못했습니다.")

    # 4) 보유주식 제목 + 표 (없으면 처음 한 번 생성, 이후엔 행만 갱신)
    blocks = n.children(page_id)
    first_db = find_index(blocks, lambda b: b["type"] == "child_database")
    hh = find_index(blocks, is_heading_with(C.HOLDINGS_HEADING))
    hrows = [holding_row(h) for h in holdings]
    if hh >= 0:
        nxt = blocks[hh + 1] if hh + 1 < len(blocks) else None
        if nxt is not None and nxt["type"] == "table":
            sync_table_rows(n, nxt["id"], header(C.HOLDINGS_COLUMNS), hrows)
        else:
            n.append_children(page_id, [new_table(header(C.HOLDINGS_COLUMNS), hrows)], after=blocks[hh]["id"])
            log.info("보유주식 표 블록을 새로 만들었습니다.")
    else:
        ti = find_index(blocks, lambda b: b["type"] == "table",
                        find_index(blocks, lambda b: b["type"] == "paragraph" and block_text(b).strip() == C.TRADES_LABEL))
        if ti >= 0:
            anchor = blocks[ti]["id"]
        else:
            limit = first_db if first_db >= 0 else len(blocks)
            anchor = blocks[limit - 1]["id"] if limit > 0 else None
        new = [
            {"object": "block", "type": "heading_3", "heading_3": {"rich_text": text(C.HOLDINGS_HEADING)}},
            new_table(header(C.HOLDINGS_COLUMNS), hrows),
        ]
        n.append_children(page_id, new, after=anchor)
        log.info("보유주식 제목과 표 블록을 새로 만들었습니다.")


def sync_chart_section(n: Notion, page_id: str, image_url: str) -> None:
    """'📊 분류별 비율' 제목 + 이미지 블록. 이미지 블록이 있으면 링크만 바꾸고, 없으면 만든다.
    위치: 보유주식 표 바로 아래."""
    blocks = n.children(page_id)
    image = {"type": "external", "external": {"url": image_url}}
    ch = find_index(blocks, is_heading_with(C.CHART_HEADING))
    if ch >= 0:
        nxt = blocks[ch + 1] if ch + 1 < len(blocks) else None
        if nxt is not None and nxt["type"] == "image":
            n.update_block(nxt["id"], {"image": {"external": {"url": image_url}}})
        else:
            n.append_children(page_id, [{"object": "block", "type": "image", "image": image}], after=blocks[ch]["id"])
            log.info("분류별 비율 이미지 블록을 새로 만들었습니다.")
        return

    hh = find_index(blocks, is_heading_with(C.HOLDINGS_HEADING))
    if hh >= 0 and hh + 1 < len(blocks) and blocks[hh + 1]["type"] == "table":
        anchor = blocks[hh + 1]["id"]
    else:
        first_db = find_index(blocks, lambda b: b["type"] == "child_database")
        limit = first_db if first_db >= 0 else len(blocks)
        anchor = blocks[limit - 1]["id"] if limit > 0 else None
    n.append_children(page_id, [
        {"object": "block", "type": "heading_3", "heading_3": {"rich_text": text(C.CHART_HEADING)}},
        {"object": "block", "type": "image", "image": image},
    ], after=anchor)
    log.info("분류별 비율 제목과 이미지 블록을 새로 만들었습니다.")


def _section_end(blocks: list[dict], hi: int) -> int:
    """제목 hi 아래 본문(문단·이미지·표)의 마지막 블록 위치."""
    j = hi
    while j + 1 < len(blocks) and blocks[j + 1]["type"] in ("paragraph", "image", "table"):
        j += 1
    return j


def sync_section(n: Notion, page_id: str, heading: str, summary: str, image_url: str, prev_heading: str,
                 purpose: str = "") -> None:
    """[제목 · ('왜 만들었나' + 요약) 문단 · 이미지] 섹션. 없으면 prev_heading 섹션 바로 아래에 만들고,
    있으면 문단 내용과 이미지 링크만 바꾼다."""
    rich = (text(f"왜 만들었나: {purpose}", color="gray") + text("\n" + summary)) if purpose else text(summary)
    summary = plain(rich)
    para = {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich}}
    image = {"object": "block", "type": "image", "image": {"type": "external", "external": {"url": image_url}}}
    blocks = n.children(page_id)
    hi = find_index(blocks, is_heading_with(heading))
    if hi < 0:
        pi = find_index(blocks, is_heading_with(prev_heading))
        if pi >= 0:
            anchor = blocks[_section_end(blocks, pi)]["id"]
        else:
            first_db = find_index(blocks, lambda b: b["type"] == "child_database")
            limit = first_db if first_db >= 0 else len(blocks)
            anchor = blocks[limit - 1]["id"] if limit > 0 else None
        n.append_children(page_id, [
            {"object": "block", "type": "heading_3", "heading_3": {"rich_text": text(heading)}}, para, image,
        ], after=anchor)
        log.info("'%s' 섹션을 새로 만들었습니다.", heading)
        return

    nxt = blocks[hi + 1] if hi + 1 < len(blocks) else None
    if nxt is not None and nxt["type"] == "paragraph":
        if block_text(nxt) != summary:
            n.update_block(nxt["id"], {"paragraph": {"rich_text": rich}})
        last = nxt
    else:
        last = n.append_children(page_id, [para], after=blocks[hi]["id"])[0]
        blocks = n.children(page_id)
        hi = find_index(blocks, is_heading_with(heading))
    img_i = hi + 2
    if img_i < len(blocks) and blocks[img_i]["type"] == "image":
        n.update_block(blocks[img_i]["id"], {"image": {"external": {"url": image_url}}})
    else:
        n.append_children(page_id, [image], after=last["id"])


def new_table(head: list[Cell], rows: list[list[Cell]]) -> dict:
    return {
        "object": "block", "type": "table",
        "table": {
            "table_width": len(head), "has_column_header": True, "has_row_header": False,
            "children": [row_block(head)] + [row_block(r) for r in rows],
        },
    }


def sync_diary(n: Notion, page_id: str, blocks: list[dict], hi: int, li: int,
               diary_db_id: str, diary: dict) -> None:
    props = diary["properties"]
    date = (props.get("날짜", {}).get("date") or {}).get("start", "")[:10]
    content = plain(props.get("내용", {}).get("rich_text"))

    # 제목: "📝 매매일기 (날짜) " + 기존 more 링크 유지
    heading = blocks[hi]
    htype = heading["type"]
    links: list[dict[str, Any]] = []
    for t in heading[htype].get("rich_text", []):
        url = (t.get("text") or {}).get("link") or ({"url": t["href"]} if t.get("href") else None)
        if url:
            links.append({"type": "text", "text": {"content": t.get("plain_text", "more"), "link": url},
                          "annotations": t.get("annotations", {})})
    if not links:
        links = text("more", color="gray", link=f"https://www.notion.so/{norm(diary_db_id)}")
    rich = text(f"{C.DIARY_HEADING_PREFIX} ({date}) ") + links
    if plain(rich) != block_text(heading):
        n.update_block(heading["id"], {htype: {"rich_text": rich}})

    # 본문 문단: 제목과 '📋 매매일지' 사이
    end = li if li >= 0 else find_index(blocks, lambda b: b["type"] in ("table", "divider", "child_database"), hi + 1)
    if end < 0:
        end = len(blocks)
    paras = [b for b in blocks[hi + 1:end] if b["type"] == "paragraph"]
    wanted = [p.strip() for p in content.replace("\r\n", "\n").split("\n\n") if p.strip()] or [""]
    for i, p in enumerate(wanted):
        if i < len(paras):
            if block_text(paras[i]) != p:
                n.update_block(paras[i]["id"], {"paragraph": {"rich_text": text(p)}})
    if len(wanted) > len(paras):
        after = paras[-1]["id"] if paras else heading["id"]
        n.append_children(page_id, [
            {"object": "block", "type": "paragraph", "paragraph": {"rich_text": text(p)}}
            for p in wanted[len(paras):]
        ], after=after)
    for extra in paras[len(wanted):]:
        n.delete_block(extra["id"])
