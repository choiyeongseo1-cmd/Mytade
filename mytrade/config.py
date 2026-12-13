"""설정값. 토큰은 환경변수(GitHub Secrets의 NOTION_TOKEN)로만 받는다."""
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# My Trading Log 페이지 ID (환경변수 PAGE_ID로 바꿀 수 있음)
DEFAULT_PAGE_ID = "435674d8a49c819081e9f41dcd013357"

DIARY_DB_TITLE = "매매일기"
TRADES_DB_TITLE = "매매일지"
HOLDINGS_DB_TITLE = "보유주식"

# 페이지 본문 블록을 찾는 표식
SUMMARY_MARKER = "작성일자"
DIARY_HEADING_PREFIX = "📝 매매일기"
TRADES_LABEL = "📋 매매일지"
HOLDINGS_HEADING = "💼 보유주식"
CHART_HEADING = "📊 분류별 비율"

CATEGORIES = ["국내종목", "국내ETF", "해외종목", "국내ETF-해외", "해외ETF"]

TRADES_COLUMNS = ["날짜", "종목이름", "티커", "매수/매도", "수량", "단가", "분류", "사유"]
HOLDINGS_COLUMNS = ["종목이름", "티커", "평가금액", "수익", "수익률", "보유수량", "매입가", "평가단가", "분류"]


def now_kst() -> datetime:
    return datetime.now(KST)


def get_token() -> str:
    token = os.environ.get("NOTION_TOKEN", "").strip()
    if not token:
        raise SystemExit("NOTION_TOKEN 환경변수가 없습니다. GitHub Secrets에 NOTION_TOKEN을 등록하세요.")
    return token


def get_page_id() -> str:
    return os.environ.get("PAGE_ID", "").strip() or DEFAULT_PAGE_ID
