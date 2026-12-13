# mytrade

Notion **My Trading Log** 페이지를 매매일기·매매일지 데이터베이스와 항상 같은 상태로 유지하는 프로그램입니다.
GitHub Actions가 매시 30분(KST)에 자동으로 실행합니다.

## 하는 일

1. **매매일기·매매일지 데이터베이스는 읽기만 합니다.** 그 안의 기록을 수정하거나 삭제하지 않습니다.
2. 매매일지 전체를 날짜순으로 처음부터 다시 적용해 보유주식을 계산합니다.
   - 매수: 이미 있는 종목이면 보유수량을 더하고, 매입가를 수량 가중평균으로 다시 계산합니다. 새 종목이면 행을 추가합니다.
   - 매도: 보유수량에서 매도수량을 뺍니다. 0이 되면 그 종목 행을 지웁니다. 매입가는 바꾸지 않습니다.
3. FinanceDataReader로 최신 가격(평가단가)을 조회합니다.
   - 평가금액 = 평가단가 × 보유수량
   - 수익 = 평가금액 − 매입가 × 보유수량
   - 수익률 = 수익 ÷ (매입가 × 보유수량) × 100
   - 가격 조회에 실패하면 직전 평가단가를 쓰고, 그것도 없으면 매입가를 씁니다.
4. Notion을 갱신합니다.
   - **상단 요약**: 작성일자(갱신 시각, KST), 총평가금액, 총수익, 총수익률(총수익 ÷ 총매입금액 × 100)
   - **최신 매매일기**: 제목의 날짜와 본문 문단(제목 줄의 more 링크는 그대로 둠)
   - **매매일지 표**: 최신 매매일기에 연결된 매매기록
   - **💼 보유주식 표**: 매매일지 표 바로 아래, 데이터베이스들보다 위
   - **📊 분류별 비율**: 보유주식 표 바로 아래. 분류별 평가금액 합계를 원형 차트와 표로 그린 이미지(평가금액 0원 분류 제외)
   - **🎯 목표 비중 리밸런싱 가이드**: 목표 비중(config.py의 TARGET_WEIGHTS)과 현재·매수 후 비중 막대차트, 현재가로 계산한 다음 달 50만 원 매수 수량 표
   - **📈 내 적립식 성과 vs 다른 선택**: 실제 매매일지와 종가로 계산한 날짜별 수익률 — 내 포트폴리오 / S&P500만 / KOSPI200만 / 첫 달에 한 번에
   - **💊 약대생의 제약·바이오 워치**: 셀트리온·삼성바이오로직스·유한양행·한미약품·알테오젠·TIGER 헬스케어의 6개월 추이(KOSPI200 비교), 52주 고점 대비, 매달 10%를 헬스케어 ETF에 넣었을 때의 수익률
   - **보유주식 데이터베이스**: 페이지 맨 아래

추가 블록 세 개는 [제목 · 자동 요약 문장 · 이미지]로 이루어지고, PDF로 내보내도 그대로 보이도록 토글을 쓰지 않습니다.
이미지는 mychart의 `charts/rebalance.png`, `charts/performance.png`, `charts/pharma.png`에 덮어씁니다.
한 블록이 실패해도 나머지는 갱신하고, 실행 결과는 실패로 표시해 로그에서 원인을 볼 수 있게 합니다.

분류별 비율 이미지는 실행할 때마다 새로 그려서 **공개 저장소 `mychart`의 같은 경로(`charts/category_ratio.png`)에 덮어씁니다.**
Notion 이미지 블록은 `https://raw.githubusercontent.com/<계정>/mychart/main/charts/category_ratio.png?t=<실행 시각>` 링크를 가리키고,
실행할 때마다 `?t=` 뒤 시각만 바꿉니다. 이미지 블록이 없으면 만들고, 있으면 그 블록의 링크만 바꿉니다.

처음 실행할 때 보유주식 데이터베이스나 본문 표가 없으면 새로 만듭니다.
데이터베이스를 만든 직후에는 열을 확인해서 빠진 열을 채웁니다. 이때 기본 제목 열의 이름을 `종목이름`으로 바꿉니다.
그다음 실행부터는 표 블록을 지우거나 새로 만들지 않고, 표 안의 행만 고칩니다.

보유주식 열: 종목이름 · 티커 · 평가금액 · 수익 · 수익률 · 보유수량 · 매입가 · 평가단가 · 분류
데이터베이스의 수익률 열은 Notion의 퍼센트 형식이라 0.0007로 저장되고 0.07%로 보입니다.

## 설정 (처음 한 번)

1. **Notion Integration 만들기**: https://www.notion.so/profile/integrations 에서 Internal integration을 만들고 토큰을 복사합니다. 권한은 콘텐츠 읽기·업데이트·삽입이 필요합니다.
2. **페이지 연결**: Notion에서 My Trading Log 페이지 오른쪽 위 `•••` → `연결`(Connections)에서 방금 만든 Integration을 추가합니다. 연결하지 않으면 404 오류가 납니다.
3. **GitHub 저장소**: private 저장소 `mytrade`에 이 파일들을 올립니다.
4. **Secret 등록**: 저장소 `Settings → Secrets and variables → Actions → New repository secret`
   - Name: `NOTION_TOKEN`
   - Secret: 1번에서 복사한 토큰
5. **mychart 저장소**: 공개(Public) 저장소 `mychart`를 만들고, README를 추가해 `main` 브랜치가 생기게 합니다.
6. **mychart용 토큰**: GitHub `Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token`
   - Repository access: Only select repositories → `mychart`
   - Permissions: Contents → **Read and write**
   - 만든 토큰을 mytrade 저장소 Secret `MYCHART_TOKEN`으로 등록합니다. (없으면 이미지 부분만 건너뜁니다.)
   - 저장소 이름이나 계정이 다르면 workflow `env`에 `MYCHART_REPO: 계정/mychart`를 넣습니다.
7. (선택) 다른 페이지를 쓰려면 workflow의 `env`에 `PAGE_ID`를 넣습니다. 넣지 않으면 지금의 My Trading Log 페이지를 씁니다.

## 실행

- **자동**: 매시 30분. GitHub의 예약 실행은 몇 분 늦게 시작될 수 있습니다.
- **바로 반영**: 저장소 `Actions → Sync My Trading Log → Run workflow`
- **로컬**:
  ```bash
  pip install -r requirements.txt
  export NOTION_TOKEN=secret_xxx
  python -m mytrade.sync --dry-run   # Notion에 쓰지 않고 계산 결과만 출력
  python -m mytrade.sync
  ```
- **테스트**(네트워크 없이): `python tests/test_mytrade.py`

## 페이지에서 찾는 표식

프로그램은 아래 문구로 본문 블록을 찾습니다. 페이지에서 이 문구를 바꾸면 해당 부분이 갱신되지 않습니다.

| 블록 | 표식 |
|---|---|
| 상단 요약 | `작성일자`가 들어간 첫 문단 |
| 최신 매매일기 제목 | `📝 매매일기`로 시작하는 제목 |
| 매매일지 표 | `📋 매매일지` 문단 다음의 첫 표 |
| 보유주식 표 | `💼 보유주식` 제목 바로 다음 표 |
| 데이터베이스 | 페이지 안의 `매매일기`, `매매일지`, `보유주식` 데이터베이스 |

## 참고

- 시간은 모두 한국 표준시(KST, UTC+9)로 표기합니다.
- private 저장소의 GitHub Actions는 무료 사용 시간이 정해져 있습니다. 하루 24번, 한 번에 1분 정도면 한 달에 약 720분입니다.
- 패키지 이름: 코드에서는 `import FinanceDataReader`, 설치할 때는 `finance-datareader`입니다.
