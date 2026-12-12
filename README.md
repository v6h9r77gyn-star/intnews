# INTnews

세계의 분쟁·외교·경제·재난을 **1차 출처에서 직접 모아** 보여주는 독립 국제정치 뉴스 데스크.
로그인·회원가입·유료 구독 없이 GitHub Pages 정적 사이트로 돈다.

- 사이트: https://v6h9r77gyn-star.github.io/intnews/
- 데이터 갱신: GitHub Actions가 30분마다 `scripts/update_feeds.py`를 실행하고 `data/*.json`을 커밋·배포한다.

## 무엇을 어디서 가져오나

| 영역 | 출처 |
| --- | --- |
| 국제·정치·경제 뉴스 | 연합뉴스, 한겨레, 경향신문, SBS, 매일경제, 노컷뉴스 RSS |
| 한국어 외신 | BBC 코리아 RSS |
| 외신 (한국어 자동 번역) | BBC World, 알자지라, 가디언, NPR RSS |
| 시장 시세·차트 | CNBC Quote / Chart API |
| 암호화폐 | CoinGecko |
| 경제 캘린더 | ForexFactory, Nasdaq |
| 미국 소비자물가 | U.S. Bureau of Labor Statistics |
| 지진 | USGS Earthquake Hazards Program |
| 사이버 취약점 | CISA KEV Catalog |
| 도시 생활비 | Numbeo |

기사 전문은 복제하지 않는다. RSS가 준 제목·요약만 싣고 모든 기사에 원문 링크를 붙인다.
지도 좌표는 기사에 나온 지명을 기준으로 자동 추정한다.

운영자 칼럼은 `data/columns.json` 하나로 관리한다. `columns` 배열에 객체를 하나 더하면
`#/columns` 목록과 `#/columns/<slug>` 상세가 바로 생긴다. 수집 스크립트는 이 파일을 건드리지 않는다.

## 구조

```
index.html                 화면 (다크/라이트, 글자 크기, 지도, 검색, 저장)
worldmap.js                세계 지도 윤곽선 데이터
data/feed.json             기사 목록 + 본문 요약
data/home.json             홈 구성(속보·주요뉴스·연속보도·트렌드·전광판·지도)
data/market.json           시세·지표·캘린더·주목 일정
data/map-events.json       지도 사건 핀
data/insight.json          도시 생활비·분야별 브리핑
data/sources.json          수집 출처 집계
data/trends.json           실시간/일간 트렌드
data/columns.json          운영자 칼럼 (제목·부제·본문·인용·작성자·태그)
scripts/update_feeds.py    수집·분류·번역·지오코딩 파이프라인
scripts/gazetteer.py       지명 사전
.github/workflows/update-news.yml  주기 수집 + Pages 배포
```

## 로컬에서

```bash
python3 scripts/update_feeds.py
python3 -m http.server 8000
# http://127.0.0.1:8000/
```

브라우저 저장소(localStorage)에 저장·읽음·테마·글자 크기만 남는다.
