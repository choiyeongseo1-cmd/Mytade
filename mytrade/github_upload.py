"""공개 저장소 mychart에 이미지를 같은 경로로 덮어써서 올린다 (GitHub Contents API)."""
from __future__ import annotations

import base64
import logging
import os

import requests

log = logging.getLogger(__name__)

DEFAULT_REPO = "choiyeongseo1-cmd/mychart"
DEFAULT_PATH = "charts/category_ratio.png"
DEFAULT_BRANCH = "main"


def settings() -> tuple[str, str, str, str]:
    token = os.environ.get("MYCHART_TOKEN", "").strip()
    repo = os.environ.get("MYCHART_REPO", "").strip() or DEFAULT_REPO
    path = os.environ.get("MYCHART_PATH", "").strip() or DEFAULT_PATH
    branch = os.environ.get("MYCHART_BRANCH", "").strip() or DEFAULT_BRANCH
    return token, repo, path, branch


def raw_url(repo: str, path: str, branch: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{branch}/{path}"


def upload(png: bytes, token: str, repo: str, path: str, branch: str, message: str) -> None:
    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    r = requests.get(api, headers=headers, params={"ref": branch}, timeout=30)
    if r.status_code not in (200, 404):
        raise RuntimeError(f"mychart 조회 실패 {r.status_code}: {r.text}")
    body = {"message": message, "content": base64.b64encode(png).decode(), "branch": branch}
    if r.status_code == 200:
        body["sha"] = r.json()["sha"]          # 같은 경로 파일 덮어쓰기
    r = requests.put(api, headers=headers, json=body, timeout=60)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"mychart 업로드 실패 {r.status_code}: {r.text}")
    log.info("mychart에 이미지 업로드: %s/%s", repo, path)
