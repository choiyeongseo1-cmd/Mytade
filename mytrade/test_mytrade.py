"""네트워크 없이 돌리는 테스트: 보유주식 계산 + 가짜 Notion으로 첫 실행/재실행 검증."""
import copy
import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mytrade import sync as S  # noqa: E402
from mytrade.holdings import Trade, compute_holdings, totals  # noqa: E402
from mytrade.notion_api import block_text, plain  # noqa: E402

_ids = itertools.count(1)


def nid():
    return f"id{next(_ids):04d}"


def rt(s, color="default", link=None):
    t = {"type": "text", "text": {"content": s, "link": {"url": link} if link else None},
         "plain_text": s, "annotations": {"color": color}}
    if link:
        t["href"] = link
    return [t]


def para(s):
    return {"id": nid(), "type": "paragraph", "paragraph": {"rich_text": rt(s)}}


def table(rows):
    return {"id": nid(), "type": "table", "table": {"table_width": len(rows[0])},
            "_children": [{"id": nid(), "type": "table_row", "table_row": {"cells": [rt(c) for c in r]}} for r in rows]}


class FakeNotion:
    dry_run = False

    def __init__(self, page_id, page_blocks, dbs):
        self.page_id = page_id
        self.blocks = {page_id: page_blocks}
        self.dbs = dbs          # db_id -> {"props": {...}, "rows": [...]}
        self.writes = []        # (op, target)
        for b in page_blocks:
            if "_children" in b:
                self.blocks[b["id"]] = b.pop("_children")

    def _locate(self, bid):
        for parent, kids in self.blocks.items():
            for i, b in enumerate(kids):
                if b["id"] == bid:
                    return parent, i
        raise KeyError(bid)

    def children(self, bid):
        return copy.deepcopy(self.blocks.get(bid, []))

    def _mk(self, b):
        b = copy.deepcopy(b)
        b["id"] = nid()
        body = b[b["type"]]
        if b["type"] == "image":
            return b
        for k in ("rich_text",):
            if k in body:
                body[k] = [dict(t, plain_text=t["text"]["content"], annotations=t.get("annotations", {})) for t in body[k]]
        if b["type"] == "table_row":
            body["cells"] = [[dict(t, plain_text=t["text"]["content"], annotations=t.get("annotations", {})) for t in c] for c in body["cells"]]
        kids = body.pop("children", None)
        if kids is not None:
            self.blocks[b["id"]] = [self._mk(k) for k in kids]
        return b

    def append_children(self, bid, children, after=None):
        self.writes.append(("append", bid, [c["type"] for c in children]))
        kids = self.blocks.setdefault(bid, [])
        new = [self._mk(c) for c in children]
        if after:
            i = next(i for i, b in enumerate(kids) if b["id"] == after)
            kids[i + 1:i + 1] = new
        else:
            kids.extend(new)
        return copy.deepcopy(new)

    def update_block(self, bid, body):
        self.writes.append(("update_block", bid))
        parent, i = self._locate(bid)
        b = self.blocks[parent][i]
        t = b["type"]
        if t == "image":
            b[t] = copy.deepcopy(body[t]) | {"type": "external"}
        elif t == "table_row":
            b[t]["cells"] = [[dict(x, plain_text=x["text"]["content"], annotations=x.get("annotations", {})) for x in c] for c in body[t]["cells"]]
        else:
            b[t]["rich_text"] = [dict(x, plain_text=x["text"]["content"], annotations=x.get("annotations", {})) for x in body[t]["rich_text"]]

    def delete_block(self, bid):
        self.writes.append(("delete_block", bid))
        parent, i = self._locate(bid)
        b = self.blocks[parent][i]
        assert b["type"] != "table", "표 블록을 지우면 안 됨"
        del self.blocks[parent][i]

    def query_database(self, db_id, body=None):
        return iter(copy.deepcopy([r for r in self.dbs[db_id]["rows"] if not r.get("archived")]))

    def get_database(self, db_id):
        return {"properties": copy.deepcopy(self.dbs[db_id]["props"])}

    def update_database(self, db_id, body):
        self.writes.append(("update_database", db_id))
        props = self.dbs[db_id]["props"]
        for k, v in body["properties"].items():
            if "name" in v and k in props:
                props[v["name"]] = props.pop(k)
            else:
                props[k] = {"type": next(iter(v))}

    def create_database(self, body):
        self.writes.append(("create_database", body["title"][0]["text"]["content"]))
        db_id = nid()
        # 열이 빈 채로 만들어지는 상황을 흉내: 제목 열(Name)만 생김
        self.dbs[db_id] = {"props": {"Name": {"type": "title"}}, "rows": []}
        self.blocks[self.page_id].append({"id": db_id, "type": "child_database",
                                          "child_database": {"title": body["title"][0]["text"]["content"]}})
        return {"id": db_id}

    def create_page(self, body):
        db_id = body["parent"]["database_id"]
        assert db_id not in (DIARY_DB, TRADES_DB), "읽기 전용 DB에 쓰면 안 됨"
        self.writes.append(("create_page", db_id))
        row = {"id": nid(), "properties": self._props(body["properties"])}
        self.dbs[db_id]["rows"].append(row)

    def update_page(self, page_id, body):
        for db_id in (DIARY_DB, TRADES_DB):
            assert all(r["id"] != page_id for r in self.dbs[db_id]["rows"]), "읽기 전용 DB 수정 금지"
        self.writes.append(("update_page", page_id))
        for d in self.dbs.values():
            for r in d["rows"]:
                if r["id"] == page_id:
                    if body.get("archived"):
                        r["archived"] = True
                    if "properties" in body:
                        r["properties"] = self._props(body["properties"])

    @staticmethod
    def _props(p):
        out = {}
        for k, v in p.items():
            t = next(iter(v))
            if t in ("title", "rich_text"):
                out[k] = {"type": t, t: [dict(x, plain_text=x["text"]["content"]) for x in v[t]]}
            else:
                out[k] = {"type": t, t: v[t]}
        return out


DIARY_DB, TRADES_DB = "diarydb", "tradesdb"


def trade_row(rid, date, name, ticker, side, qty, price, cat, reason, diary):
    return {"id": rid, "created_time": f"{date}T00:00:00Z", "properties": {
        "날짜": {"type": "date", "date": {"start": date}},
        "종목이름": {"type": "title", "title": rt(name)},
        "티커": {"type": "rich_text", "rich_text": rt(ticker)},
        "매수/매도": {"type": "select", "select": {"name": side}},
        "수량": {"type": "number", "number": qty},
        "단가": {"type": "number", "number": price},
        "분류": {"type": "select", "select": {"name": cat}},
        "사유": {"type": "rich_text", "rich_text": rt(reason)},
        "매매일기": {"type": "relation", "relation": [{"id": diary}]},
    }}


def diary_row(rid, date, content):
    return {"id": rid, "created_time": f"{date}T00:00:00Z", "properties": {
        "제목": {"type": "title", "title": rt(f"매매일기 ({date})")},
        "날짜": {"type": "date", "date": {"start": date}},
        "내용": {"type": "rich_text", "rich_text": rt(content)},
    }}


def build():
    page = "page"
    blocks = [
        {"id": nid(), "type": "paragraph", "paragraph": {"rich_text": rt("📅 작성일자: 2026-12-13") + rt("\n💰 ...")}},
        {"id": nid(), "type": "divider", "divider": {}},
        {"id": nid(), "type": "heading_3", "heading_3": {"rich_text": rt("📝 매매일기 (2026-10-06) ") + rt("more", "gray", "https://x/view")}},
        para("옛 문단1"), para("옛 문단2"), para("옛 문단3"),
        para("📋 매매일지"),
        table([["날짜", "종목이름", "티커", "매수/매도", "수량", "단가", "분류", "사유"]] + [["old"] * 8] * 4),
        {"id": nid(), "type": "divider", "divider": {}},
        {"id": DIARY_DB, "type": "child_database", "child_database": {"title": "매매일기"}},
        {"id": TRADES_DB, "type": "child_database", "child_database": {"title": "매매일지"}},
    ]
    d1, d2 = "diary-0915", "diary-1006"
    trades = [
        trade_row("t1", "2026-09-01", "TIGER 미국S&P500", "360750", "매수", 7, 26120, "국내ETF-해외", "a", d1),
        trade_row("t2", "2026-09-01", "ACE 미국나스닥100", "367380", "매수", 4, 30730, "국내ETF-해외", "b", d1),
        trade_row("t3", "2026-09-01", "TIGER 미국배당다우존스", "458730", "매수", 5, 15100, "국내ETF-해외", "c", d1),
        trade_row("t4", "2026-09-01", "TIGER 200", "102110", "매수", 1, 108170, "국내ETF", "d", d1),
        trade_row("t5", "2026-10-06", "TIGER 미국S&P500", "360750", "매수", 8, 25975, "국내ETF-해외", "월", d2),
        trade_row("t6", "2026-10-06", "ACE 미국나스닥100", "367380", "매수", 3, 31845, "국내ETF-해외", "월", d2),
        trade_row("t7", "2026-10-06", "TIGER 미국배당다우존스", "458730", "매수", 6, 13975, "국내ETF-해외", "월", d2),
        trade_row("t8", "2026-10-06", "TIGER 200", "102110", "매수", 1, 111055, "국내ETF", "월", d2),
    ]
    dbs = {
        DIARY_DB: {"props": {}, "rows": [diary_row(d1, "2026-09-15", "구"), diary_row(d2, "2026-10-06", "첫 문단\n\n둘째 문단")]},
        TRADES_DB: {"props": {}, "rows": trades},
    }
    return FakeNotion(page, blocks, dbs)


PRICES = {"360750": 26000.0, "367380": 32000.0, "458730": 14000.0, "102110": 112000.0}


UPLOADS = []


class Tests(unittest.TestCase):
    def setUp(self):
        S.latest_price = lambda t: PRICES.get(t)
        os.environ["MYCHART_TOKEN"] = "test"
        UPLOADS.clear()
        S.GH.upload = lambda png, *a: UPLOADS.append(png)

    def test_category_totals_and_png(self):
        from mytrade.chart import category_totals, render_png
        from mytrade.holdings import Holding
        hs = [Holding("A", "1", 10, 100, "국내ETF", 110), Holding("B", "2", 5, 100, "국내ETF-해외", 100),
              Holding("C", "3", 1, 100, "해외ETF", 0)]
        t = category_totals(hs)
        self.assertEqual(list(t), ["국내ETF", "국내ETF-해외"])   # 0원 분류 제외
        png = render_png(hs)
        self.assertTrue(png.startswith(b"\x89PNG"))
        with open("/tmp/category_ratio.png", "wb") as f:
            f.write(png)

    def test_weighted_average_and_sell(self):
        ts = [
            Trade("a", "2026-01-01", "X", "1", "매수", 10, 100, "국내종목"),
            Trade("b", "2026-02-01", "X", "1", "매수", 10, 200, "국내종목"),
            Trade("c", "2026-03-01", "X", "1", "매도", 5, 999, "국내종목"),
            Trade("d", "2026-03-01", "Y", "2", "매수", 3, 50, "국내종목"),
            Trade("e", "2026-04-01", "Y", "2", "매도", 3, 60, "국내종목"),
        ]
        h = compute_holdings(ts)
        self.assertEqual(list(h), ["1"])
        self.assertEqual(h["1"].qty, 15)
        self.assertAlmostEqual(h["1"].avg_price, 150)     # 매도로 매입가 변하지 않음
        h["1"].eval_price = 160
        self.assertAlmostEqual(h["1"].profit, 150)
        self.assertAlmostEqual(h["1"].rate, 150 / 2250 * 100)
        self.assertAlmostEqual(totals(list(h.values()))[2], 150 / 2250 * 100)

    def test_first_run_then_rerun(self):
        n = build()
        S.run(n, "page")
        page = n.blocks["page"]
        types = [b["type"] for b in page]
        # 보유주식 제목+표가 매매일지 표 바로 뒤, 데이터베이스보다 위에
        hi = next(i for i, b in enumerate(page) if b["type"] == "heading_3" and block_text(b) == "💼 보유주식")
        self.assertEqual(page[hi - 1]["type"], "table")
        self.assertEqual(page[hi + 1]["type"], "table")
        self.assertLess(hi, types.index("child_database"))
        # 보유주식 DB는 맨 아래에 생성, 열 보완 + 제목 열 이름 변경
        self.assertEqual(page[-1]["type"], "child_database")
        hdb = page[-1]["id"]
        props = n.dbs[hdb]["props"]
        self.assertIn("종목이름", props)
        self.assertNotIn("Name", props)
        for c in ["티커", "평가금액", "수익", "수익률", "보유수량", "매입가", "평가단가", "분류"]:
            self.assertIn(c, props)
        self.assertEqual(len([r for r in n.dbs[hdb]["rows"] if not r.get("archived")]), 4)
        # S&P500: (7*26120 + 8*25975)/15
        sp = next(r for r in n.dbs[hdb]["rows"] if plain(r["properties"]["티커"]["rich_text"]) == "360750")
        self.assertAlmostEqual(sp["properties"]["매입가"]["number"], round((7 * 26120 + 8 * 25975) / 15, 2))
        self.assertEqual(sp["properties"]["보유수량"]["number"], 15)
        # 일기 문단 2개로 정리, more 링크 유지
        heading = next(b for b in page if b["type"] == "heading_3" and block_text(b).startswith("📝"))
        self.assertTrue(any(t.get("text", {}).get("link") for t in heading["heading_3"]["rich_text"]))
        self.assertIn("첫 문단", [block_text(b) for b in page])
        self.assertNotIn("옛 문단3", [block_text(b) for b in page])
        # 매매일지 표는 10/06 거래 4건
        log_table = page[hi - 1]["id"]
        rows = n.blocks[log_table]
        self.assertEqual(len(rows), 5)
        self.assertEqual(plain(rows[1]["table_row"]["cells"][0]), "2026-10-06")
        # 요약 갱신
        self.assertIn("총평가금액", block_text(page[0]))
        holdings_table_id = page[hi + 1]["id"]

        # ---- 재실행: 매도 추가 → 표 블록은 그대로, 행만 갱신 ----
        n.dbs[TRADES_DB]["rows"].append(trade_row("t9", "2026-11-01", "TIGER 200", "102110", "매도", 2, 115000, "국내ETF", "전량", "diary-1006"))
        n.writes.clear()
        S.run(n, "page")
        page = n.blocks["page"]
        self.assertFalse(any(w[0] == "create_database" for w in n.writes))
        hi2 = next(i for i, b in enumerate(page) if block_text(b) == "💼 보유주식")
        self.assertEqual(page[hi2 + 1]["id"], holdings_table_id)       # 같은 표 블록
        self.assertEqual(len(n.blocks[holdings_table_id]), 1 + 3)      # 헤더 + 3종목 (TIGER 200 제거)
        self.assertEqual(len([r for r in n.dbs[hdb]["rows"] if not r.get("archived")]), 3)
        self.assertEqual(sum(1 for b in page if block_text(b) == "💼 보유주식"), 1)

    def test_chart_section(self):
        n = build()
        S.run(n, "page")
        page = n.blocks["page"]
        ci = next(i for i, b in enumerate(page) if block_text(b) == "📊 분류별 비율")
        hi = next(i for i, b in enumerate(page) if block_text(b) == "💼 보유주식")
        self.assertEqual(ci, hi + 2)                      # 보유주식 표 바로 아래
        img = page[ci + 1]
        self.assertEqual(img["type"], "image")
        url1 = img["image"]["external"]["url"]
        self.assertIn("raw.githubusercontent.com/choiyeongseo1-cmd/mychart/main/charts/category_ratio.png?t=", url1)
        self.assertEqual(len(UPLOADS), 1)
        # 재실행: 같은 이미지 블록의 링크만 바뀜
        from mytrade import config as C
        from datetime import datetime
        C.now_kst = lambda: datetime(2030, 1, 1, 9, 30, tzinfo=C.KST)
        S.run(n, "page")
        page = n.blocks["page"]
        self.assertEqual(sum(1 for b in page if b["type"] == "image"), 1)
        img2 = next(b for b in page if b["type"] == "image")
        self.assertEqual(img2["id"], img["id"])
        self.assertTrue(img2["image"]["external"]["url"].endswith("?t=203001010930"))
        self.assertEqual(len(UPLOADS), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
