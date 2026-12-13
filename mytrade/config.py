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
REBALANCE_HEADING = "🎯 목표 비중 리밸런싱 가이드"
PERFORMANCE_HEADING = "📈 내 적립식 성과 vs 다른 선택"
PHARMA_HEADING = "💊 약대생의 제약·바이오 워치"

# 추가 블록마다 '왜 만들었나' (Notion 요약 문단 첫 줄에 회색으로 표시)
PURPOSES = {
    "rebalance": "9월에 정한 목표 비중(40·25·20·15%)을 지키려면 매달 50만 원을 종목별로 몇 주씩 사야 하는지 "
                 "현재가로 바로 알고 싶어서",
    "performance": "'지수 ETF를 매달 나눠 산다'는 내 원칙이 다른 선택보다 정말 나았는지 실제 매매기록과 가격으로 확인하려고",
    "pharma": "약대생으로서 잘 아는 제약·바이오 산업이 지수가 약할 때도 버티는지 보고, "
              "다음 투자 후보로 내 포트폴리오에 넣을지 판단하려고",
}

# ① 목표 비중 (매매일기 2026-09-15에 정한 비중) 과 매달 적립 금액
TARGET_WEIGHTS = {            # 티커: (이름, 목표비중)
    "360750": ("TIGER 미국S&P500", 0.40),
    "367380": ("ACE 미국나스닥100", 0.25),
    "458730": ("TIGER 미국배당다우존스", 0.20),
    "102110": ("TIGER 200", 0.15),
}
MONTHLY_BUDGET = 500_000

# ② 비교 대상
BENCH_SP500 = ("360750", "S&P500만 샀다면")
BENCH_KOSPI200 = ("102110", "KOSPI200만 샀다면")

# ③ 제약·바이오 워치리스트
PHARMA_STOCKS = [
    ("068270", "셀트리온"),
    ("207940", "삼성바이오로직스"),
    ("000100", "유한양행"),
    ("128940", "한미약품"),
    ("196170", "알테오젠"),
]
HEALTHCARE_ETF = ("143860", "TIGER 헬스케어")
KOSPI200_PROXY = ("102110", "KOSPI200")
HEALTHCARE_SHARE = 0.10       # '헬스케어 ETF를 10% 넣었다면' 가정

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
