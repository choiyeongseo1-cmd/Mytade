"""진입점: python -m mytrade.sync [--dry-run]

1. 매매일기·매매일지 데이터베이스를 읽기만 한다 (수정·삭제하지 않음).
2. 매매일지 전체를 처음부터 다시 적용해 보유주식을 계산한다.
3. FinanceDataReader로 가격을 조회해 평가금액·수익·수익률을 계산한다.
4. 보유주식 데이터베이스(없으면 생성)와 페이지 본문을 갱신한다.
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import config as C
from .holdings import Holding, Trade, compute_holdings, totals
from .notion_api import Notion, plain
from . import github_upload as GH
from .chart import render_png
from .page_sync import norm, sync_chart_section, sync_page
from .blocks import update_extra_blocks
from .prices import history, latest_price

log = logging.getLogger("mytrade")


class KSTFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        from datetime import datetime
        return datetime.fromtimestamp(record.created, C.KST).strftime("%Y-%m-%d %H:%M:%S KST")


# ---- 페이지 안의 데이터베이스 찾기 ---------------------------------------
def find_child_databases(n: Notion, page_id: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for b in n.children(page_id):
        if b["type"] == "child_database":
            out.setdefault(b["child_database"]["title"].strip(), b["id"])
    return out


# ---- 읽기 전용: 매매일지 / 매매일기 -------------------------------------
def prop_text(p: dict) -> str:
    t = p.get("type")
    if t in ("title", "rich_text"):
        return plain(p.get(t))
    if t == "select":
        return (p.get("select") or {}).get("name", "")
    if t == "number":
        return "" if p.get("number") is None else str(p["number"])
    return ""


def read_trades(n: Notion, db_id: str) -> list[Trade]:
    trades = []
    for row in n.query_database(db_id):
        p = row["properties"]
        title_key = next((k for k, v in p.items() if v["type"] == "title"), "종목이름")
        trades.append(Trade(
            page_id=row["id"],
            date=((p.get("날짜", {}).get("date") or {}).get("start") or "")[:10],
            name=prop_text(p.get(title_key, {})).strip(),
            ticker=prop_text(p.get("티커", {})).strip(),
            side=prop_text(p.get("매수/매도", {})).strip(),
            qty=float(p.get("수량", {}).get("number") or 0),
            price=float(p.get("단가", {}).get("number") or 0),
            category=prop_text(p.get("분류", {})).strip(),
            reason=prop_text(p.get("사유", {})).strip(),
            created_time=row.get("created_time", ""),
            diary_ids=[norm(r["id"]) for r in p.get("매매일기", {}).get("relation", [])],
        ))
    return trades


def read_latest_diary(n: Notion, db_id: str) -> dict | None:
    rows = list(n.query_database(db_id))
    if not rows:
        return None
    def key(r):
        d = (r["properties"].get("날짜", {}).get("date") or {}).get("start") or ""
        return (d, r.get("created_time", ""))
    return max(rows, key=key)


# ---- 보유주식 데이터베이스 ------------------------------------------------
def holdings_schema() -> dict:
    won = {"number": {"format": "won"}}
    return {
        "티커": {"rich_text": {}},
        "평가금액": won,
        "수익": won,
        "수익률": {"number": {"format": "percent"}},
        "보유수량": {"number": {"format": "number"}},
        "매입가": won,
        "평가단가": won,
        "분류": {"select": {"options": [{"name": c} for c in C.CATEGORIES]}},
    }


def ensure_holdings_db(n: Notion, page_id: str, existing: dict[str, str]) -> str:
    db_id = existing.get(C.HOLDINGS_DB_TITLE)
    if not db_id:
        created = n.create_database({
            "parent": {"type": "page_id", "page_id": page_id},
            "is_inline": True,
            "title": [{"type": "text", "text": {"content": C.HOLDINGS_DB_TITLE}}],
            "properties": {"Name": {"title": {}}},
        })
        db_id = created["id"]
        log.info("보유주식 데이터베이스를 새로 만들었습니다: %s", db_id)
    ensure_holdings_columns(n, db_id)
    return db_id


def ensure_holdings_columns(n: Notion, db_id: str) -> None:
    """만든 직후(그리고 매 실행마다) 열이 다 있는지 확인하고 빠진 열을 채운다."""
    if n.dry_run and db_id == "dry-run":
        return
    props = n.get_database(db_id).get("properties", {})
    patch: dict = {}
    title_name = next((k for k, v in props.items() if v["type"] == "title"), None)
    if title_name and title_name != "종목이름":
        patch[title_name] = {"name": "종목이름"}       # 기본 제목 열 이름을 바꿈 (새로 추가하지 않음)
    for name, spec in holdings_schema().items():
        if name not in props:
            patch[name] = spec
    if patch:
        n.update_database(db_id, {"properties": patch})
        log.info("보유주식 열 보완: %s", ", ".join(patch))
        if n.dry_run:
            return
        props = n.get_database(db_id).get("properties", {})
        missing = [c for c in C.HOLDINGS_COLUMNS if c not in props]
        if missing:
            raise RuntimeError(f"보유주식 데이터베이스에 열이 여전히 없습니다: {missing}")


def holding_props(h: Holding) -> dict:
    return {
        "종목이름": {"title": [{"type": "text", "text": {"content": h.name}}]},
        "티커": {"rich_text": [{"type": "text", "text": {"content": h.ticker}}]},
        "평가금액": {"number": round(h.eval_amount)},
        "수익": {"number": round(h.profit)},
        "수익률": {"number": round(h.rate / 100, 6)},     # percent 형식: 0.0007 → 0.07%
        "보유수량": {"number": h.qty},
        "매입가": {"number": round(h.avg_price, 2)},
        "평가단가": {"number": round(h.eval_price, 2)},
        "분류": {"select": {"name": h.category} if h.category else None},
    }


def read_holdings_rows(n: Notion, db_id: str) -> dict[str, list[dict]]:
    rows: dict[str, list[dict]] = {}
    if n.dry_run and db_id == "dry-run":
        return rows
    for r in n.query_database(db_id):
        p = r["properties"]
        k = prop_text(p.get("티커", {})).strip() or prop_text(p.get("종목이름", {})).strip()
        rows.setdefault(k, []).append(r)
    return rows


def sync_holdings_db(n: Notion, db_id: str, holdings: list[Holding], rows: dict[str, list[dict]]) -> None:
    keep = set()
    for h in holdings:
        k = h.ticker or h.name
        keep.add(k)
        existing = rows.get(k, [])
        if existing:
            n.update_page(existing[0]["id"], {"properties": holding_props(h)})
            for dup in existing[1:]:
                n.update_page(dup["id"], {"archived": True})
        else:
            n.create_page({"parent": {"database_id": db_id}, "properties": holding_props(h)})
    for k, rs in rows.items():
        if k not in keep:
            for r in rs:                     # 전량 매도된 종목 행은 제거
                n.update_page(r["id"], {"archived": True})


# ---- 실행 -------------------------------------------------------------------
def run(n: Notion, page_id: str) -> None:
    dbs = find_child_databases(n, page_id)
    diary_db = dbs.get(C.DIARY_DB_TITLE)
    trades_db = dbs.get(C.TRADES_DB_TITLE)
    if not diary_db or not trades_db:
        raise SystemExit(f"페이지에서 '{C.DIARY_DB_TITLE}'/'{C.TRADES_DB_TITLE}' 데이터베이스를 찾지 못했습니다: {list(dbs)}")

    trades = read_trades(n, trades_db)
    diary = read_latest_diary(n, diary_db)
    log.info("매매일지 %d건, 최신 매매일기: %s", len(trades),
             plain(diary["properties"].get("제목", {}).get("title")) if diary else "없음")

    held = compute_holdings(trades)
    holdings_db = ensure_holdings_db(n, page_id, dbs)
    prev = read_holdings_rows(n, holdings_db)

    for k, h in held.items():
        price = latest_price(h.ticker) if h.ticker else None
        if price is None:
            old = prev.get(k, [{}])[0].get("properties", {}).get("평가단가", {}).get("number")
            price = float(old) if old else h.avg_price
            log.warning("%s 가격 조회 실패 → %s원 사용", h.name, f"{price:,.0f}")
        h.eval_price = price

    holdings = sorted(held.values(), key=lambda h: h.eval_amount, reverse=True)
    summary = totals(holdings)
    for h in holdings:
        log.info("%s %s주 매입가 %.2f 평가단가 %.0f 수익 %.0f (%.2f%%)",
                 h.name, h.qty, h.avg_price, h.eval_price, h.profit, h.rate)
    log.info("총평가금액 %.0f, 총수익 %.0f, 총수익률 %.2f%%", *summary)

    sync_holdings_db(n, holdings_db, holdings, prev)

    diary_trades = []
    if diary:
        did = norm(diary["id"])
        diary_trades = sorted([t for t in trades if did in t.diary_ids], key=lambda t: (t.date, t.created_time))
    sync_page(n, page_id, diary_db, diary, diary_trades, holdings, summary)
    errors = update_charts(n, page_id, trades, holdings)
    if errors:
        raise SystemExit("일부 블록 갱신 실패: " + " / ".join(errors))
    log.info("완료")


def make_uploader(n: Notion):
    """이미지를 mychart의 charts/<파일이름>에 덮어쓰고, 끝에 실행 시각을 붙인 공개 링크를 돌려준다."""
    token, repo, path, branch = GH.settings()
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    stamp = C.now_kst().strftime("%Y%m%d%H%M")

    def upload(png: bytes, filename: str) -> str:
        p = f"{folder}/{filename}" if folder else filename
        if n.dry_run:
            log.info("[dry-run] %s %d바이트, 업로드는 하지 않음", p, len(png))
        else:
            GH.upload(png, token, repo, p, branch, f"{filename} 갱신 {stamp} KST")
        return f"{GH.raw_url(repo, p, branch)}?t={stamp}"
    return token, upload


def update_charts(n: Notion, page_id: str, trades: list[Trade], holdings: list[Holding]) -> list[str]:
    """분류별 비율 + 추가 블록 ①②③ 이미지를 mychart에 덮어쓰고 Notion 이미지 링크를 바꾼다."""
    token, upload = make_uploader(n)
    if not token:
        log.warning("MYCHART_TOKEN이 없어 이미지 블록들은 건너뜁니다.")
        return []
    errors = []
    try:
        url = upload(render_png(holdings), GH.settings()[2].rsplit("/", 1)[-1])
        if not n.dry_run:
            sync_chart_section(n, page_id, url)
        log.info("분류별 비율 이미지 링크: %s", url)
    except Exception as e:
        log.exception("분류별 비율 실패")
        errors.append(f"분류별 비율: {e}")
    if n.dry_run:
        return errors
    errors += update_extra_blocks(n, page_id, trades, holdings, upload, history)
    return errors


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="My Trading Log 동기화")
    ap.add_argument("--dry-run", action="store_true", help="Notion에 쓰지 않고 계산 결과만 출력")
    args = ap.parse_args(argv)

    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(KSTFormatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])

    run(Notion(C.get_token(), dry_run=args.dry_run), C.get_page_id())


if __name__ == "__main__":
    main()
