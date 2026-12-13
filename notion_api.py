"""Notion 공식 REST API를 requests로 감싼 얇은 클라이언트."""
from __future__ import annotations

import logging
import time
from typing import Any, Iterator

import requests

log = logging.getLogger(__name__)

API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


class NotionError(RuntimeError):
    pass


class Notion:
    def __init__(self, token: str, dry_run: bool = False):
        self.dry_run = dry_run
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        })

    # ---- 저수준 요청 -------------------------------------------------
    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        if self.dry_run and method != "GET" and not path.endswith("/query"):
            log.info("[dry-run] %s %s", method, path)
            return {"id": "dry-run", "results": [], "properties": {}}
        for attempt in range(6):
            r = self.s.request(method, API + path, json=body, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                wait = float(r.headers.get("Retry-After", 2 ** attempt))
                log.warning("Notion %s %s → %s, %.0f초 후 재시도", method, path, r.status_code, wait)
                time.sleep(wait)
                continue
            if r.status_code >= 400:
                raise NotionError(f"{method} {path} → {r.status_code}: {r.text}")
            return r.json()
        raise NotionError(f"{method} {path}: 재시도 한도 초과")

    def get(self, path: str) -> dict:
        return self.request("GET", path)

    def post(self, path: str, body: dict) -> dict:
        return self.request("POST", path, body)

    def patch(self, path: str, body: dict) -> dict:
        return self.request("PATCH", path, body)

    def delete(self, path: str) -> dict:
        return self.request("DELETE", path)

    # ---- 블록 ---------------------------------------------------------
    def children(self, block_id: str) -> list[dict]:
        out, cursor = [], None
        while True:
            q = f"/blocks/{block_id}/children?page_size=100"
            if cursor:
                q += f"&start_cursor={cursor}"
            data = self.get(q)
            out.extend(data.get("results", []))
            if not data.get("has_more"):
                return out
            cursor = data["next_cursor"]

    def append_children(self, block_id: str, children: list[dict], after: str | None = None) -> list[dict]:
        """children을 block_id 아래에 붙인다. after가 있으면 그 블록 바로 뒤에 넣는다."""
        results: list[dict] = []
        for i in range(0, len(children), 100):
            body: dict[str, Any] = {"children": children[i:i + 100]}
            if after:
                body["after"] = after
            data = self.patch(f"/blocks/{block_id}/children", body)
            got = data.get("results", [])
            results.extend(got)
            if got and after:
                after = got[-1]["id"]
        return results

    def update_block(self, block_id: str, body: dict) -> dict:
        return self.patch(f"/blocks/{block_id}", body)

    def delete_block(self, block_id: str) -> dict:
        return self.delete(f"/blocks/{block_id}")

    # ---- 데이터베이스 -------------------------------------------------
    def query_database(self, database_id: str, body: dict | None = None) -> Iterator[dict]:
        body = dict(body or {})
        body["page_size"] = 100
        while True:
            data = self.post(f"/databases/{database_id}/query", body)
            yield from data.get("results", [])
            if not data.get("has_more"):
                return
            body["start_cursor"] = data["next_cursor"]

    def get_database(self, database_id: str) -> dict:
        return self.get(f"/databases/{database_id}")

    def update_database(self, database_id: str, body: dict) -> dict:
        return self.patch(f"/databases/{database_id}", body)

    def create_database(self, body: dict) -> dict:
        return self.post("/databases", body)

    def create_page(self, body: dict) -> dict:
        return self.post("/pages", body)

    def update_page(self, page_id: str, body: dict) -> dict:
        return self.patch(f"/pages/{page_id}", body)


# ---- rich text 도우미 -------------------------------------------------
def plain(rich: list[dict] | None) -> str:
    return "".join(t.get("plain_text") or t.get("text", {}).get("content", "") for t in (rich or []))


def text(content: str, bold: bool = False, color: str = "default", link: str | None = None) -> list[dict]:
    """2000자 제한에 맞춰 잘라서 rich_text 목록을 만든다."""
    content = content or ""
    pieces = [content[i:i + 2000] for i in range(0, len(content), 2000)] or [""]
    out = []
    for p in pieces:
        t: dict[str, Any] = {"type": "text", "text": {"content": p}}
        if link:
            t["text"]["link"] = {"url": link}
        ann = {}
        if bold:
            ann["bold"] = True
        if color != "default":
            ann["color"] = color
        if ann:
            t["annotations"] = ann
        out.append(t)
    return out


def block_text(block: dict) -> str:
    body = block.get(block.get("type", ""), {})
    return plain(body.get("rich_text"))
